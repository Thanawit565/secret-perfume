"""ทดสอบ hook ด้วยเคสที่ต้องบล็อก (ตัวควบคุมบวก) และเคสที่ต้องผ่าน

รัน: python -X utf8 .claude/hooks/test_hooks.py   (จากโฟลเดอร์โปรเจกต์ใน PowerShell หรือ Git Bash)
หมายเหตุ: ค่า secret ปลอมและชื่อบริการต้องห้ามถูกประกอบจากชิ้นส่วน ไม่งั้น hook ของเซสชันจะบล็อกไฟล์ทดสอบนี้เอง
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FAKE_GEMINI = "AIza" + "A" * 35
FAKE_PG = "post" + "gres://app:" + "Zq8vLm2x" + "Pq9@ep-x.neon.tech/db"
PLACEHOLDER_PG = "post" + "gres://user:<password>@host/db"


def run(script: str, event: dict) -> int:
    p = subprocess.run(
        [sys.executable, "-X", "utf8", os.path.join(HERE, script)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return p.returncode


def bash(cmd: str, cwd: str = ROOT) -> dict:
    return {"tool_input": {"command": cmd}, "cwd": cwd}


def write(path: str, content: str) -> dict:
    return {"tool_input": {"file_path": path, "content": content}}


cases = []  # (ชื่อ, ผลที่คาด, ผลจริง)

# guard_secrets
cases += [
    ("secret ในไฟล์ .py -> บล็อก", 2, run("guard_secrets.py", write("a.py", f"k='{FAKE_GEMINI}'"))),
    ("Gemini key รูปแบบ AQ. -> บล็อก", 2, run("guard_secrets.py", write("a.py", "k='" + "AQ" + "." + "Ab8Rx" * 10 + "'"))),
    ("ข้อความ 'AQ.' สั้นๆ ไม่ใช่ key -> ผ่าน", 0, run("guard_secrets.py", write("a.md", "AQ.1 หัวข้อ"))),
    ("secret ใน .env -> ผ่าน", 0, run("guard_secrets.py", write(".env", f"K={FAKE_GEMINI}"))),
    ("secret ใน .env.example -> บล็อก", 2, run("guard_secrets.py", write(".env.example", f"K={FAKE_GEMINI}"))),
    ("URL placeholder -> ผ่าน", 0, run("guard_secrets.py", write("README.md", PLACEHOLDER_PG))),
    ("URL รหัสผ่านจริง -> บล็อก", 2, run("guard_secrets.py", write("a.py", FAKE_PG))),
    ("ชื่อตัวแปรอย่างเดียว -> ผ่าน", 0, run("guard_secrets.py", write("a.py", 'os.environ["GEMINI_API_KEY"]'))),
    ("Telegram token ในไฟล์ .py -> บล็อก", 2, run("guard_secrets.py", write("a.py", "t='" + "123456789:" + "AA" + "b" * 33 + "'"))),
    ("Telegram chat id อย่างเดียว -> ผ่าน", 0, run("guard_secrets.py", write("a.py", "TELEGRAM_ADMIN_CHAT_ID = os.environ['TELEGRAM_ADMIN_CHAT_ID']"))),
]

# guard_bash
ven = "ver" + "cel"
gc = "g" + "cloud"
cases += [
    (f"npx {ven} -> บล็อก", 2, run("guard_bash.py", bash(f"npx {ven} deploy"))),
    (f"{gc} billing -> บล็อก", 2, run("guard_bash.py", bash(f"{gc} billing accounts list"))),
    ("git add .env -> บล็อก", 2, run("guard_bash.py", bash("git add .env"))),
    ("git add .env.example -> ผ่าน", 0, run("guard_bash.py", bash("git add .env.example"))),
    ("pytest -> ผ่าน", 0, run("guard_bash.py", bash("python -m pytest -q"))),
    ("git push นอก repo -> ผ่าน (ไม่บล็อก)", 0, run("guard_bash.py", bash("git push origin main", cwd=tempfile.gettempdir()))),
]

# check_content
with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, "seed"))
    os.makedirs(os.path.join(tmp, "app", "compliance"))
    with open(os.path.join(ROOT, "app", "compliance", "forbidden_claims.yaml"), encoding="utf-8") as f:
        y = f.read()
    with open(os.path.join(tmp, "app", "compliance", "forbidden_claims.yaml"), "w", encoding="utf-8") as f:
        f.write(y)

    def content(name: str, text: str) -> int:
        p = os.path.join(tmp, "seed", name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return run("check_content.py", {"tool_input": {"file_path": p}, "cwd": tmp})

    good = {
        "slug": "lemongrass", "name_th": "ตะไคร้", "name_en": "Lemongrass", "note_tier": "top",
        "family": "citrus/herbal", "tone": -1, "intensity": 3, "longevity": 2,
        "description_th": "กลิ่นสดเย็นแนวสมุนไพร", "safety_flags": ["citral"], "safety_verified": False,
    }

    def seed(**over):
        return json.dumps([{**good, **over}], ensure_ascii=False)

    cases += [
        ("seed ปกติ -> ผ่าน", 0, content("ingredients.json", seed())),
        ("ใส่ max_pct โดยไม่ verify -> บล็อก", 2, content("ingredients.json", seed(max_pct=1.5))),
        ("verified=true แต่ไม่มีแหล่งที่มา -> บล็อก", 2, content("ingredients.json", seed(safety_verified=True, max_pct=1.5))),
        ("tone เกินช่วง -> บล็อก", 2, content("ingredients.json", seed(tone=3))),
        ("คำบรรยาย 'ช่วยรักษา' -> บล็อก", 2, content("ingredients.json", seed(description_th="ช่วยรักษาอาการเครียด"))),
        ("'รักษาความลุ้น' (คนละความหมาย) -> ผ่าน", 0, content("ingredients.json", seed(description_th="กลิ่นสดเย็น รักษาความลุ้นไว้"))),
        ("'ไม่ได้ช่วยรักษา' (ปฏิเสธ) -> ผ่าน", 0, content("x.md", "น้ำหอมนี้ไม่ได้ช่วยรักษาโรคใด")),
        ("'ดีที่สุด 100%' -> บล็อก", 2, content("x.md", "กลิ่นที่ดีที่สุด 100%")),
    ]

bad = 0
for name, expected, actual in cases:
    ok = expected == actual
    bad += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  (คาด {expected} ได้ {actual})"))
print(f"\n{len(cases) - bad}/{len(cases)} ผ่าน")
sys.exit(1 if bad else 0)
