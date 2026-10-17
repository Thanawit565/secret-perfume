"""ออเดอร์ (F6, PRD §21.4, §20.2, §20.5)

- token สุ่ม 32 bytes แสดงครั้งเดียว เก็บเฉพาะ hash · token ผิด/ไม่มี = เหมือนไม่มีออเดอร์ (404)
- สัดส่วนสูตรคำนวณใหม่ฝั่ง server เสมอ ไม่เชื่อค่าจากหน้าเว็บ
- ชื่อ/ช่องทางติดต่อ: ต้องมีความยินยอม (consents) และมีวันลบ (delete_after)
"""
import hashlib
import hmac
import secrets
from datetime import date, timedelta
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.config import get_settings
from app.engine.config import DEFAULT
from app.engine.repo import load_for
from app.engine.rules import evaluate


def new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_order(conn: psycopg.Connection, order_id: UUID, token: str | None) -> dict | None:
    """คืนออเดอร์เฉพาะเมื่อ token ถูก — ไม่บอกว่าออเดอร์มีอยู่จริงถ้า token ผิด"""
    if not token:
        return None
    row = conn.execute(
        """SELECT o.*, b.selection, b.ratios, b.metrics, b.perfume_name, b.mood_text_th
           FROM orders o JOIN blends b ON b.id = o.blend_id WHERE o.id = %s""",
        (order_id,),
    ).fetchone()
    if row is None or not hmac.compare_digest(row["access_token_hash"], hash_token(token)):
        return None
    return row


def create_blend(conn: psycopg.Connection, selection: dict[str, list[str]]) -> tuple[UUID, dict]:
    """ประเมินสูตรด้วย rule engine แล้วบันทึก (BlendError ไหลออกไปให้ผู้เรียกตอบ 422)"""
    kb, pairs = load_for(conn, [s for v in selection.values() for s in v])
    result = evaluate(selection, kb, pairs, DEFAULT)
    sel = {t: sorted(selection.get(t) or []) for t in ("top", "heart", "base")}
    row = conn.execute(
        "INSERT INTO blends (selection, ratios, metrics) VALUES (%s, %s, %s) RETURNING id",
        (Jsonb(sel), Jsonb({"ingredients": result["ingredients"], "concentrate_pct": result["concentrate_pct"],
                            "alcohol_pct": result["alcohol_pct"], "warnings": result["warnings"],
                            "safety_flags": result["safety_flags"]}), Jsonb(result["metrics"])),
    ).fetchone()
    return row["id"], result


def create_order(conn: psycopg.Connection, blend_id: UUID, size: str, name: str, contact: str) -> tuple[UUID, str]:
    s = get_settings()
    token, token_hash = new_token()
    order = conn.execute(
        """INSERT INTO orders (blend_id, size_ml, customer_name, contact, amount_thb, payment_mode, access_token_hash, delete_after)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (blend_id, DEFAULT.sizes_ml[size], name.strip(), contact.strip(), DEFAULT.price_thb[size], s.PAYMENT_MODE,
         token_hash, date.today() + timedelta(days=s.RETENTION_DAYS_ORDER)),
    ).fetchone()
    conn.execute(
        "INSERT INTO consents (subject_ref, purpose, notice_version) VALUES (%s, 'order_contact', %s)",
        (str(order["id"]), s.PRIVACY_NOTICE_VERSION),
    )
    return order["id"], token


def public_order(row: dict) -> dict:
    """ข้อมูลที่เจ้าของออเดอร์เห็น — ไม่ส่งช่องทางติดต่อเต็มกลับไป (ไม่จำเป็นต้องใช้บนหน้าเว็บ)"""
    contact = row["contact"]
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "payment_mode": row["payment_mode"],
        "size_ml": row["size_ml"],
        "amount_thb": float(row["amount_thb"]),
        "created_at": row["created_at"].isoformat(),
        "paid_at": row["paid_at"].isoformat() if row["paid_at"] else None,
        "customer_name": row["customer_name"],
        "contact_hint": (contact[:2] + "•••" + contact[-2:]) if len(contact) > 6 else "•••",
        "blend": {"selection": row["selection"], "ratios": row["ratios"], "metrics": row["metrics"]},
        "mood_card": {"perfume_name": row["perfume_name"], "mood_text_th": row["mood_text_th"]} if row["mood_text_th"] else None,
    }
