"""รัน migration ตามลำดับชื่อไฟล์ใน migrations/ และจำว่ารันไฟล์ไหนไปแล้ว (รันซ้ำได้)

ใช้ role migrator (เจ้าของ schema) เท่านั้น — รันจากเครื่อง dev:
    .venv\\Scripts\\python -m app.scripts.migrate
PRD §21.5: role ของแอป (app_runtime) ห้าม DROP / ALTER
"""
import sys
from pathlib import Path

import psycopg

from app.config import get_settings

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def main() -> None:
    url = get_settings().migrator_url
    if not url:
        sys.exit("ไม่พบ MIGRATOR_DATABASE_URL (หรือ DATABASE_URL) ใน .env")
    with psycopg.connect(url) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
        files = sorted(MIGRATIONS.glob("*.sql"))
        for f in files:
            if f.name in done:
                continue
            with conn.transaction():  # ทั้งไฟล์สำเร็จหรือไม่ก็ไม่เปลี่ยนอะไรเลย
                conn.execute(f.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
            print(f"applied {f.name}")
        print(f"migrations up to date ({len(files)} file(s))")


if __name__ == "__main__":
    main()
