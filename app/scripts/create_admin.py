"""สร้าง/รีเซ็ตบัญชีแอดมิน (PRD §21.2) — รันเองใน terminal ของคุณ (รหัสผ่านพิมพ์แบบซ่อน ไม่ผ่านแชท):

    .venv\\Scripts\\python -m app.scripts.create_admin --email you@example.com --role admin
"""
import argparse
import getpass
import sys

from app.auth import ROLES, hash_password
from app.db import connect


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--role", choices=ROLES, required=True)
    args = ap.parse_args()

    pw = getpass.getpass("รหัสผ่าน (อย่างน้อย 12 ตัวอักษร): ")
    if len(pw) < 12:
        sys.exit("รหัสผ่านสั้นเกินไป")
    if getpass.getpass("พิมพ์ซ้ำ: ") != pw:
        sys.exit("รหัสผ่านไม่ตรงกัน")
    with connect() as conn:
        row = conn.execute(
            """INSERT INTO admin_users (email, password_hash, role) VALUES (%s, %s, %s)
               ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash, role = EXCLUDED.role, is_active = TRUE
               RETURNING id, (xmax = 0) AS created""",
            (args.email.strip().lower(), hash_password(pw), args.role),
        ).fetchone()
        conn.execute("INSERT INTO audit_log (actor_id, action, target) VALUES (NULL, %s, %s)",
                     ("admin.create" if row["created"] else "admin.reset", f"admin_user:{row['id']}"))
    print(f"{'สร้าง' if row['created'] else 'รีเซ็ต'}บัญชี {args.email} (role: {args.role}) แล้ว")


if __name__ == "__main__":
    main()
