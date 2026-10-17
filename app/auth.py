"""Auth แอดมิน (PRD §21.1–21.2, §21.6)

- รหัสผ่าน argon2 · JWT อายุ 30 นาที (Authorization: Bearer)
- ล็อกอินผิด 5 ครั้งใน 15 นาที -> ล็อก 15 นาที (นับใน Redis) · Redis ใช้ไม่ได้: dev ปล่อย (log เตือน) / prod ปฏิเสธ
- ทุก request โหลดบัญชีจาก DB ใหม่: ปิดบัญชี/เปลี่ยน role มีผลทันที ไม่ต้องรอ token หมดอายุ
"""
import logging
from datetime import UTC, datetime, timedelta
from typing import Callable

import jwt
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, Header, HTTPException

from app.config import get_settings
from app.db import get_conn
from app.ratelimit import _redis

log = logging.getLogger("auth")
# ค่าแนะนำขั้นต่ำของ OWASP (argon2id m=19 MiB, t=2, p=1) — ค่าเริ่มต้นของไลบรารีใช้ 64 MiB ต่อครั้ง
# ซึ่งดัน RAM ของ Render ฟรี (512 MB) จนล่มตอนล็อกอิน (2026-10-17) · hash เดิมยังตรวจได้ และถูก hash ใหม่ตอนล็อกอินสำเร็จ
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")
TOKEN_TTL = timedelta(minutes=30)
LOCK_AFTER, LOCK_WINDOW_S = 5, 15 * 60
ROLES = ("editor", "admin")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


async def _failed_count(email: str) -> int | None:
    try:
        v = await _redis().get(f"login_fail:{email.lower()}")
        return int(v or 0)
    except Exception as e:  # noqa: BLE001
        log.warning("lockout store unavailable (%s)", type(e).__name__)
        return None


async def _record_failure(email: str) -> None:
    try:
        r, key = _redis(), f"login_fail:{email.lower()}"
        n = await r.incr(key)
        if n == 1:
            await r.expire(key, LOCK_WINDOW_S)
    except Exception:  # noqa: BLE001
        pass


async def _clear_failures(email: str) -> None:
    try:
        await _redis().delete(f"login_fail:{email.lower()}")
    except Exception:  # noqa: BLE001
        pass


async def login(conn: psycopg.Connection, email: str, password: str) -> dict:
    failed = await _failed_count(email)
    if failed is None and not get_settings().is_dev:
        raise HTTPException(503, detail="ระบบล็อกอินไม่พร้อมชั่วคราว")
    if failed is not None and failed >= LOCK_AFTER:
        raise HTTPException(429, detail="ล็อกอินผิดหลายครั้ง บัญชีถูกล็อก 15 นาที")

    user = conn.execute("SELECT id, email, password_hash, role, is_active FROM admin_users WHERE lower(email) = lower(%s)", (email,)).fetchone()
    try:  # ตรวจรหัสเสมอแม้ไม่มีบัญชี — เวลาใกล้เคียงกัน ไม่บอกว่าอีเมลนี้มีอยู่จริง
        _hasher.verify(user["password_hash"] if user else _DUMMY_HASH, password)
        ok = user is not None and user["is_active"]
    except (VerifyMismatchError, InvalidHashError):
        ok = False
    if not ok:
        await _record_failure(email)
        raise HTTPException(401, detail="อีเมลหรือรหัสผ่านไม่ถูกต้อง")
    await _clear_failures(email)
    if _hasher.check_needs_rehash(user["password_hash"]):
        conn.execute("UPDATE admin_users SET password_hash = %s WHERE id = %s", (_hasher.hash(password), user["id"]))
    audit(conn, user["id"], "auth.login", f"admin_user:{user['id']}")  # ไม่เก็บอีเมลใน audit_log (ลบ/แก้ไม่ได้)
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(user["id"]), "role": user["role"], "iat": now, "exp": now + TOKEN_TTL},
                       get_settings().JWT_SECRET, algorithm="HS256")
    return {"access_token": token, "token_type": "bearer", "expires_in": int(TOKEN_TTL.total_seconds()), "role": user["role"]}


def require_role(*allowed: str) -> Callable:
    """Dependency: 401 ถ้าไม่มี/ผิด token, 403 ถ้า role ไม่พอ (§21.1)"""

    def dep(authorization: str | None = Header(None), conn: psycopg.Connection = Depends(get_conn)) -> dict:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, detail="ต้องเข้าสู่ระบบ", headers={"WWW-Authenticate": "Bearer"})
        secret = get_settings().JWT_SECRET
        if len(secret) < 32:
            raise HTTPException(503, detail="ยังไม่ได้ตั้ง JWT_SECRET")
        try:
            claims = jwt.decode(authorization[7:], secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
        except jwt.PyJWTError:
            raise HTTPException(401, detail="token ไม่ถูกต้องหรือหมดอายุ", headers={"WWW-Authenticate": "Bearer"}) from None
        user = conn.execute("SELECT id, email, role, is_active FROM admin_users WHERE id = %s", (int(claims["sub"]),)).fetchone()
        if not user or not user["is_active"]:
            raise HTTPException(401, detail="บัญชีนี้ใช้งานไม่ได้")
        if user["role"] not in allowed:
            raise HTTPException(403, detail="สิทธิ์ไม่พอ")
        return dict(user)

    return dep


def audit(conn: psycopg.Connection, actor_id: int | None, action: str, target: str | None = None) -> None:
    """§21.6 — บันทึกการกระทำของแอดมิน (ไม่ใส่ข้อมูลส่วนบุคคลใน target)"""
    conn.execute("INSERT INTO audit_log (actor_id, action, target) VALUES (%s, %s, %s)", (actor_id, action, target))
