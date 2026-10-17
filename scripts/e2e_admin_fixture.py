"""เตรียม/เก็บกวาดข้อมูลทดสอบสำหรับ scripts/e2e_admin.mjs

    .venv\\Scripts\\python -X utf8 scripts\\e2e_admin_fixture.py setup     # สร้างแอดมิน/editor ชั่วคราว + ออเดอร์ทดสอบ
    .venv\\Scripts\\python -X utf8 scripts\\e2e_admin_fixture.py teardown  # ลบทุกอย่างที่สร้าง

รหัสผ่านสุ่มเขียนลงไฟล์ชั่วคราวใน %TEMP% เท่านั้น (ไม่พิมพ์ออกหน้าจอ) แล้วลบตอน teardown
"""
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import psycopg  # noqa: E402

from app.auth import hash_password  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import connect  # noqa: E402
from app.orders import create_blend, create_order  # noqa: E402

STATE = Path(tempfile.gettempdir()) / "secret-perfume-e2e-admin.json"


def setup() -> None:
    run = secrets.token_hex(4)
    creds = {"run": run, "admin": {"email": f"e2e-admin-{run}@test.invalid", "password": secrets.token_urlsafe(18)},
             "editor": {"email": f"e2e-editor-{run}@test.invalid", "password": secrets.token_urlsafe(18)},
             "slug": f"e2e-herb-{run}"}
    with connect() as c:
        creds["user_ids"] = [c.execute("INSERT INTO admin_users (email, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                                       (creds[r]["email"], hash_password(creds[r]["password"]), r)).fetchone()["id"] for r in ("admin", "editor")]
        blend_id, _ = create_blend(c, {"top": ["pomelo-peel"], "heart": ["champak"], "base": ["benzoin"]})
        order_id, _ = create_order(c, blend_id, "trial", f"ลูกค้า อีทูอี {run}", "line: e2e_admin")
        creds["order_id"], creds["blend_id"] = str(order_id), str(blend_id)
    STATE.write_text(json.dumps(creds), encoding="utf-8")
    os.chmod(STATE, 0o600)
    print(f"setup ok (run {run}) -> {STATE}")


def teardown() -> None:
    if not STATE.exists():
        print("nothing to tear down")
        return
    s = json.loads(STATE.read_text(encoding="utf-8"))
    with connect() as c:
        # ข้อมูลที่ e2e สร้างผ่านหน้าเว็บ: ใช้ช่องทางติดต่อที่มีรหัสรอบนี้ (handoff ก่อน consents เพราะ FK)
        marker = f"%e2e{s['run']}%"
        hs = [str(r["id"]) for r in c.execute("DELETE FROM handoff_requests WHERE contact LIKE %s RETURNING id", (marker,))]
        sess = [r["session_id"] for r in c.execute("SELECT DISTINCT session_id FROM chat_logs WHERE content_masked LIKE %s", (marker,))]
        c.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", (hs,))
        c.execute("DELETE FROM chat_logs WHERE session_id = ANY(%s)", (sess,))
        # คำขอที่ถูกลบตามสิทธิ์แล้วจะไม่มีช่องทางติดต่อเหลือ -> หาจากผู้ยืนยันตัวตน (แอดมินทดสอบรอบนี้) แทน
        c.execute("DELETE FROM privacy_requests WHERE contact LIKE %s OR identity_verified_by = ANY(%s)", (marker, s["user_ids"]))
        c.execute("DELETE FROM consents WHERE subject_ref = %s", (s["order_id"],))
        c.execute("DELETE FROM orders WHERE id = %s", (s["order_id"],))
        c.execute("DELETE FROM blends WHERE id = %s", (s["blend_id"],))
        n = c.execute("DELETE FROM ingredients WHERE slug = %s", (s["slug"],)).rowcount
        k = c.execute("DELETE FROM kb_versions WHERE note = %s", (f"e2e {s['run']}",)).rowcount
    # audit_log ลบได้ด้วย role migrator เท่านั้น (migration 004)
    with psycopg.connect(get_settings().migrator_url) as m:
        m.execute("UPDATE handoff_requests SET assigned_to = NULL WHERE assigned_to = ANY(%s)", (s["user_ids"],))
        m.execute("DELETE FROM audit_log WHERE actor_id = ANY(%s)", (s["user_ids"],))
        m.execute("DELETE FROM admin_users WHERE id = ANY(%s)", (s["user_ids"],))
    STATE.unlink()
    print(f"teardown ok (ingredient removed: {n}, kb versions removed: {k})")


if __name__ == "__main__":
    {"setup": setup, "teardown": teardown}[sys.argv[1]]()
