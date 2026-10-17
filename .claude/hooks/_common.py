"""ตัวช่วยร่วมของ hook โปรเจกต์ Secret Perfume (stdlib ล้วน ไม่ต้องติดตั้งอะไร)

โปรโตคอล hook ของ Claude Code: อ่าน JSON จาก stdin, exit 2 + เขียน stderr = บล็อก/ส่งข้อความกลับให้ Claude
"""
import json
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def read_event() -> dict:
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def block(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(2)


# รูปแบบ "ค่าจริง" ของ secret (ไม่ใช่ชื่อตัวแปร) — ตัวแปรอย่าง GEMINI_API_KEY ในโค้ดไม่ถูกจับ
# ตัวเลือกที่เป็น placeholder (xxx, <...>, changeme, ...) ถูกยกเว้นใน is_placeholder()
SECRET_PATTERNS = [
    ("Google/Gemini API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("Google/Gemini API key (รูปแบบ AQ.)", re.compile(r"\bAQ\.[0-9A-Za-z_\-]{40,}")),  # รูปแบบใหม่ที่ AI Studio ออกให้ (เจอ 2026-10-17)
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("Postgres URL ที่มีรหัสผ่าน", re.compile(r"postgres(?:ql)?://[^:\s/@]+:([^@\s]+)@")),
    ("Redis URL ที่มีรหัสผ่าน", re.compile(r"rediss?://[^:\s/@]*:([^@\s]{6,})@")),
    ("Discord webhook", re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[\w\-]{20,}")),
    ("Telegram bot token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_\-]{33}\b")),
    ("Private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT_SECRET ที่กำหนดค่าตรงๆ", re.compile(r"JWT_SECRET\s*[=:]\s*['\"]?([A-Za-z0-9+/_\-]{24,})")),
]

_PLACEHOLDER = re.compile(
    r"(pass(word)?|xxx+|\*{3,}|<[^>]*>|\.\.\.|changeme|example|your[_-]?|secret|token|redacted|\$\{|\{\{)",
    re.IGNORECASE,
)


def is_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER.search(value))


def find_secrets(text: str) -> list[str]:
    """คืนรายชื่อประเภท secret ที่พบ (ไม่คืนค่า secret เพื่อไม่ให้หลุดลง log)"""
    found = []
    for name, rx in SECRET_PATTERNS:
        for m in rx.finditer(text):
            captured = m.group(1) if m.groups() else m.group(0)
            if is_placeholder(captured):
                continue
            found.append(name)
            break
    return found
