"""แยก role ฐานข้อมูลตาม PRD §21.5 — รันจากเครื่อง dev หลัง migrate:
    .venv\\Scripts\\python -m app.scripts.create_runtime_role

- สร้าง (หรือเปลี่ยนรหัสของ) role app_runtime: อ่าน/เขียนข้อมูลได้ แต่ไม่ได้เป็นเจ้าของตาราง -> DROP/ALTER ไม่ได้
- อัปเดต .env: DATABASE_URL = app_runtime, MIGRATOR_DATABASE_URL = owner เดิม
- สำรอง .env เดิมเป็น .env.bak-<เวลา> (ถูก gitignore ด้วย .env.*)
- ไม่พิมพ์รหัสผ่านหรือ connection string ออกหน้าจอ
"""
import secrets
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
from psycopg import sql

from app.config import Settings

ROLE = "app_runtime"
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def runtime_url(owner_url: str, password: str) -> str:
    p = urlsplit(owner_url)
    host = p.hostname + (f":{p.port}" if p.port else "")
    return urlunsplit((p.scheme, f"{ROLE}:{quote(password, safe='')}@{host}", p.path, p.query, ""))


def set_env(lines: list[str], key: str, value: str) -> list[str]:
    out, found = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == key:
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key}={value}")
    return out


def main() -> None:
    s = Settings()
    owner_url = s.migrator_url
    if not owner_url:
        sys.exit("ไม่พบ DATABASE_URL ใน .env")
    owner_user = urlsplit(owner_url).username
    if owner_user == ROLE:
        sys.exit("MIGRATOR_DATABASE_URL ชี้ไปที่ app_runtime — ต้องเป็น role เจ้าของ schema")

    password = secrets.token_urlsafe(32)
    with psycopg.connect(owner_url) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone()
        verb = "ALTER" if exists else "CREATE"
        conn.execute(sql.SQL(verb + " ROLE {} WITH LOGIN PASSWORD {}").format(sql.Identifier(ROLE), sql.Literal(password)))
        db = conn.execute("SELECT current_database()").fetchone()[0]
        r = sql.Identifier(ROLE)
        for stmt in [
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(db), r),
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(r),
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(r),
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(r),
            sql.SQL("REVOKE INSERT, UPDATE, DELETE ON schema_migrations FROM {}").format(r),
            sql.SQL("REVOKE UPDATE, DELETE ON audit_log FROM {}").format(r),  # เขียนเพิ่มได้อย่างเดียว (migration 004)
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}").format(sql.Identifier(owner_user), r),
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {}").format(sql.Identifier(owner_user), r),
        ]:
            conn.execute(stmt)
    print(f"{verb.lower()}d role {ROLE} and granted data-only privileges")

    backup = ENV_PATH.with_name(f".env.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(ENV_PATH, backup)
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    lines = set_env(lines, "MIGRATOR_DATABASE_URL", owner_url)
    lines = set_env(lines, "DATABASE_URL", runtime_url(owner_url, password))
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"updated .env (backup: {backup.name}) — DATABASE_URL now uses {ROLE}")
    print(f"ไฟล์สำรอง {backup.name} มี secret จริง — ตรวจว่า .env ใช้ได้แล้วให้ลบทิ้ง (ไม่ถูก git track แต่ไม่ควรวางค้าง)")


if __name__ == "__main__":
    main()
