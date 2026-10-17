"""ลบ chat_logs ที่ e2e สร้าง (ระบุด้วยรหัสรอบที่ติดในข้อความ) — ใช้หลัง scripts/e2e_chat.mjs

    .venv\\Scripts\\python -X utf8 scripts\\e2e_cleanup_chat.py <marker>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import connect  # noqa: E402

marker = sys.argv[1]
if len(marker) < 8:
    sys.exit("marker สั้นเกินไป (กันลบผิด)")
with connect() as c:
    sessions = [r["session_id"] for r in c.execute("SELECT DISTINCT session_id FROM chat_logs WHERE content_masked LIKE %s", (f"%{marker}%",))]
    n = c.execute("DELETE FROM chat_logs WHERE session_id = ANY(%s)", (sessions,)).rowcount
print(f"e2e chat cleanup: {n} rows from {len(sessions)} sessions")
