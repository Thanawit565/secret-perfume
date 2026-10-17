"""PreToolUse (Write|Edit|MultiEdit): กัน secret จริงถูกเขียนลงไฟล์ที่ไม่ใช่ .env

PRD §21.7: HF Space สาธารณะ = โค้ดเปิดเผย, secret อยู่ใน HF Secrets / .env (gitignore) เท่านั้น
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import block, find_secrets, read_event  # noqa: E402

event = read_event()
tool_input = event.get("tool_input", {}) or {}
path = tool_input.get("file_path", "") or ""
base = os.path.basename(path)

# .env จริงเก็บ secret ได้ (ถูก gitignore) — .env.example ต้องเป็น placeholder เท่านั้น
if base == ".env" or (base.startswith(".env.") and base != ".env.example"):
    sys.exit(0)

chunks = []
for key in ("content", "new_string"):
    if tool_input.get(key):
        chunks.append(tool_input[key])
for edit in tool_input.get("edits", []) or []:
    chunks.append(edit.get("new_string", ""))

found = find_secrets("\n".join(chunks))
if found:
    block(
        "BLOCKED (PRD §21.7): พบข้อมูลที่ดูเหมือน secret จริงในเนื้อหาที่จะเขียนลง "
        f"{base or path}: {', '.join(sorted(set(found)))}\n"
        "ให้เก็บค่าจริงใน .env (gitignore) หรือ HF Secrets แล้วอ้างผ่านตัวแปรสภาพแวดล้อมแทน "
        "ถ้าเป็นแค่ตัวอย่าง ให้ใช้ placeholder เช่น postgres://user:<password>@host/db"
    )
