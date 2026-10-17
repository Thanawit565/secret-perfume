"""ตรวจ DoD ของ M2 ในเบราว์เซอร์จริง (Edge headless) — เปิด API (:7860) และ `astro preview` (:4321) ไว้ก่อน

    .venv\\Scripts\\python -X utf8 scripts\\verify_m2.py            # backend เปิดอยู่
    .venv\\Scripts\\python -X utf8 scripts\\verify_m2.py --down     # ตัวควบคุม: ปิด backend แล้วต้องขึ้นสถานะ down

สูตรถูกใส่ผ่าน URL (?top=..&heart=..&base=..&size=..) แล้วอ่าน DOM หลัง JS ทำงาน เทียบกับ /api/blend/validate
"""
import html
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API, WEB = "http://localhost:7860", "http://localhost:4321"
EDGE = next(p for p in [Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")] if p.exists())
SHOTS = ROOT / "eval_results" / "m2_screens"
failures: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        failures.append(msg)


def edge(args: list[str]) -> str:
    return subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=120).stdout


def dom(query: str) -> str:
    return edge(["--virtual-time-budget=8000", "--dump-dom", f"{WEB}/builder{query}"])


def api_validate(top, heart, base, size="trial") -> dict:
    req = urllib.request.Request(f"{API}/api/blend/validate", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"selection": {"top": top, "heart": heart, "base": base}, "size": size}).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def status(d: str) -> str | None:
    m = re.search(r'data-testid="result" data-status="(\w+)"', d)
    return m.group(1) if m else None


def table_rows(d: str) -> list[tuple[str, str, str]]:
    body = re.search(r"<tbody>(.*?)</tbody>", d, re.S)
    if not body:
        return []
    return [tuple(html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S))
            for row in re.findall(r"<tr>(.*?)</tr>|<tr class=[^>]*>(.*?)</tr>", body.group(1), re.S) for row in [row[0] or row[1]]]


if "--down" in sys.argv:
    d = dom("?top=lemongrass&heart=jasmine&base=sandalwood")
    check(status(d) == "down", f"ตัวควบคุม: backend ปิด -> สถานะ {status(d)} (ต้องเป็น down)")
    sys.exit(1 if failures else 0)

# 1) ยังไม่เลือก -> เริ่มที่ขั้นกลิ่นต้น และขั้นผลลัพธ์ยังเข้าไม่ได้ (builder แบบทีละขั้น 2026-10-18)
d = dom("")
check(bool(re.search(r'data-step="top"[^>]*aria-current="step"', d)), "ยังไม่เลือก -> เริ่มที่ขั้นที่ 1 กลิ่นต้น")
check(bool(re.search(r'<button[^>]*disabled=""[^>]*data-step="result"', d)), "ยังไม่เลือก -> ขั้นผลลัพธ์ถูกปิด")

# 2) สูตรปกติ: ตัวเลขในหน้า = API
d = dom("?top=lemongrass&heart=jasmine&base=sandalwood")
api = api_validate(["lemongrass"], ["jasmine"], ["sandalwood"])
check(status(d) == "ok", f"สูตรปกติ -> สถานะ {status(d)}")
rows = table_rows(d)
expected = [(i["name_th"], str(i["ml"]), str(i["pct"])) for i in api["ingredients"]] + [("แอลกอฮอล์", str(api["alcohol_ml"]), str(api["alcohol_pct"]))]
check(rows == expected, f"ตาราง ml/% ตรงกับ API: {rows}")
stars = "★" * api["metrics"]["harmony_stars"] + "☆" * (5 - api["metrics"]["harmony_stars"])
shown = re.search(r'data-testid="stars"[^>]*>((?:<span[^>]*>[★☆]</span>)+)', d)
check(bool(shown) and re.sub(r"<[^>]+>", "", shown.group(1)) == stars, f"ดาว {stars} ตรงกับ API")
check('data-testid="clash-warning"' not in d, "ไม่มีคู่ตีกัน -> ไม่มีคำเตือนก่อนสั่ง")
check("ข้อมูลความปลอดภัยยังไม่ตรวจ (demo)" in d and "ซิทรัล (citral)" in d, "แสดงป้ายความปลอดภัยและสารที่ควรระวัง")

# 3) คู่ตีกัน -> คำเตือนก่อนสั่ง
d = dom("?top=lemongrass&heart=citronella&base=vetiver")
check('data-testid="clash-warning"' in d and "คำเตือนก่อนสั่ง" in d, "คู่ตีกัน (ตะไคร้ + ตะไคร้หอม) -> ขึ้นคำเตือนก่อนสั่ง")

# 4) เลือกเกินช่องไม่ได้: ใส่กลิ่นต้น 3 ตัว -> เหลือ 2 · เปิดจากลิงก์ที่ขาดกลิ่นกลาง -> พาไปขั้นที่ขาด
# (ปุ่มที่เหลือในชั้นที่เต็มถูกปิด: ตรวจแบบคลิกจริงใน scripts/e2e_order.mjs)
d = dom("?top=lemongrass,lime,ginger&base=sandalwood")
picked = re.search(r'data-testid="bottle-panel"[^>]*data-top="([^"]*)"', d)
check(bool(picked) and len(picked.group(1).split(",")) == 2, f"กลิ่นต้นเลือกได้สูงสุด 2: เลือกอยู่ {picked.group(1) if picked else None}")
check(bool(re.search(r'data-step="heart"[^>]*aria-current="step"', d)), "ลิงก์สูตรที่ขาดกลิ่นกลาง -> เปิดที่ขั้นกลิ่นกลาง")
heart = re.search(r'data-testid="tier-heart"(.*?)</section>', d, re.S)
check(bool(heart) and not re.search(r"<button[^>]*data-slug[^>]*\sdisabled", heart.group(1)), "ชั้นที่ยังไม่เต็มไม่ปิดปุ่มวัตถุดิบ")

# 5) ขวดเต็ม 30 ml
d = dom("?top=lemongrass,ginger&heart=jasmine,rose&base=sandalwood&size=full")
api = api_validate(["lemongrass", "ginger"], ["jasmine", "rose"], ["sandalwood"], size="full")
rows = table_rows(d)
check(status(d) == "ok" and rows[-1] == ("แอลกอฮอล์", str(api["alcohol_ml"]), str(api["alcohol_pct"])), f"ขวดเต็ม: แอลกอฮอล์ {rows[-1] if rows else None} ตรง API")
check(sum(float(r[1]) for r in rows) == 30, f"ml รวมในหน้า = 30 ({sum(float(r[1]) for r in rows)})")

# 6) ภาพหน้าจอ
# หน้านี้มี JS: ภาพผ่าน iframe ถูกถ่ายก่อน JS ใน iframe ทำงานเสร็จเสมอ (ค้าง "กำลังคำนวณ" + สีชิปกลาง transition)
# จึงถ่ายตรงที่ 496px (แคบสุดที่ Edge headless ทำได้ ต่ำกว่าทุก breakpoint = layout มือถือ) — ยังต้องลองมือถือจริง
SHOTS.mkdir(parents=True, exist_ok=True)
for name, q, w, h in [("builder-clash-desktop", "?top=lemongrass&heart=citronella&base=vetiver", 1280, 1300),
                      ("builder-full-496", "?top=lemongrass,ginger&heart=jasmine,rose&base=sandalwood&size=full", 496, 1700)]:
    out = SHOTS / f"{name}.png"
    edge([f"--window-size={w},{h}", "--hide-scrollbars", "--virtual-time-budget=8000", f"--screenshot={out}", f"{WEB}/builder{q}"])
    check(out.exists() and out.stat().st_size > 10_000, f"ภาพ {out.name}")

print(f"\n{'ผ่านทั้งหมด' if not failures else f'ไม่ผ่าน {len(failures)} ข้อ'}")
sys.exit(1 if failures else 0)
