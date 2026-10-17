"""ตรวจ DoD ของ M1 แบบปลายทางจริง — ต้องเปิด API (:7860) และ `astro preview` (:4321) ไว้ก่อน

    .venv\\Scripts\\python -X utf8 scripts\\verify_m1.py [โฟลเดอร์เก็บภาพ]

1) HTML ที่ได้โดยไม่รัน JS มีเนื้อหาครบ (urllib ไม่รัน JS)
2) ไฟล์ใน web/dist ไม่มีข้อมูลภายใน (internal_note) — พร้อมตัวควบคุมบวกว่าข้อความนั้นมีอยู่ใน DB จริง
3) ตัวกรองใน Edge headless (รัน JS) แสดงจำนวนตรงกับ API
4) ภาพหน้าจอมือถือ/จอใหญ่ ให้คนดู
"""
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API, WEB = "http://localhost:7860", "http://localhost:4321"
EDGE = next(p for p in [Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")] if p.exists())
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "eval_results" / "m1_screens"
failures: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        failures.append(msg)


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode("utf-8")


def edge(args: list[str]) -> str:
    return subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=120).stdout


items = json.loads(get(f"{API}/api/ingredients"))["items"]

# 1) ไม่รัน JS
html = get(f"{WEB}/ingredients")
missing = [i["name_th"] for i in items if i["name_th"] not in html]
check(not missing, f"หน้า /ingredients (ไม่รัน JS) มีชื่อวัตถุดิบครบ {len(items)} ตัว" + (f" ขาด {missing}" if missing else ""))
check(html.count('data-tier="') == len(items), "จำนวนการ์ดเท่ากับจำนวนจาก API")
d = get(f"{WEB}/ingredients/lemongrass")
lemongrass = next(i for i in items if i["slug"] == "lemongrass")
for text in ["ตะไคร้", lemongrass["description_th"], "ข้อมูลร่าง ยังไม่ตรวจแหล่งที่มา", "ข้อมูลความปลอดภัยยังไม่ตรวจ (demo)", "ซิทรัล (citral)", "/ingredients/ginger"]:
    check(text in d, f"หน้า /ingredients/lemongrass มี “{text[:40]}”")
detail_pages = sorted(p.parent.name for p in (ROOT / "web" / "dist" / "ingredients").glob("*/index.html"))
check(detail_pages == sorted(i["slug"] for i in items), f"มีหน้ารายละเอียดครบ {len(detail_pages)} หน้า ตรงกับ slug จาก API")

# 2) ข้อมูลภายในไม่หลุดเข้า build — ตัวควบคุมบวกก่อน
sys.path.insert(0, str(ROOT))
from app.db import connect  # noqa: E402

with connect() as conn:
    notes = [r["internal_note"] for r in conn.execute("SELECT internal_note FROM ingredients WHERE internal_note IS NOT NULL")]
check(len(notes) == len(items), f"ตัวควบคุมบวก: internal_note มีใน DB {len(notes)} แถว")
needle = "รอนักปรุงตรวจ"
check(any(needle in n for n in notes), f"ตัวควบคุมบวก: ข้อความ “{needle}” อยู่ใน internal_note จริง")
dist_files = [p for p in (ROOT / "web" / "dist").rglob("*") if p.is_file() and p.suffix in {".html", ".js", ".css", ".json"}]
# ข้อมูลจริงห้ามอยู่ในไฟล์ไหนเลย (รวมหน้าแอดมิน)
data_leaks = [str(p.relative_to(ROOT)) for p in dist_files if needle in p.read_text(encoding="utf-8", errors="ignore")]
check(not data_leaks, "web/dist ไม่มีข้อมูล internal_note หลุด (ทุกไฟล์)" + (f": {data_leaks}" if data_leaks else ""))
# ชื่อฟิลด์ internal_note ปรากฏได้เฉพาะในโค้ดหน้าแอดมิน (ฟอร์มแก้วัตถุดิบ ต้องล็อกอินถึงจะดึงข้อมูลได้) — M5
name_leaks = [str(p.relative_to(ROOT)) for p in dist_files if not p.name.startswith("AdminApp.")
              and "internal_note" in p.read_text(encoding="utf-8", errors="ignore")]
check(not name_leaks, "ชื่อฟิลด์ internal_note ไม่อยู่ในหน้าสาธารณะ" + (f": {name_leaks}" if name_leaks else ""))

# 3) ตัวกรองใน Edge (รัน JS) เทียบกับ API
cases = [{}, {"tier": "base"}, {"family": "citrus"}, {"tone": "warm"}, {"tier": "top", "tone": "cool"}, {"family": "earthy"}]
for params in cases:
    expected = len(json.loads(get(f"{API}/api/ingredients?{urllib.parse.urlencode(params)}"))["items"])
    dom = edge(["--virtual-time-budget=5000", "--dump-dom", f"{WEB}/ingredients?{urllib.parse.urlencode(params)}"])
    visible = len(re.findall(r'<li data-tier="[^"]+" data-family="[^"]+" data-tone="[^"]+">', dom))  # ไม่มี hidden
    shown = re.search(r'id="shown"[^>]*>([^<]*)<', dom)
    check(visible == expected and expected > 0, f"ตัวกรอง {params or 'ทั้งหมด'}: เบราว์เซอร์แสดง {visible} · API {expected}")
    check(bool(shown) and shown.group(1) == f"แสดง {expected} รายการ", f"  ข้อความจำนวน: {shown.group(1) if shown else 'ไม่พบ'}")

# 4) ภาพหน้าจอ
# Edge headless บน Windows บังคับหน้าต่างกว้างขั้นต่ำ ~496px: --window-size=390 ได้เลย์เอาต์ 496px ที่ถูกตัด (ภาพหลอกว่าล้นจอ)
# ภาพมือถือจึงถ่ายผ่าน iframe ที่ล็อกความกว้าง 390px
SHOTS.mkdir(parents=True, exist_ok=True)
for name, url, width, height in [("list-mobile", "/ingredients", 390, 1600), ("list-desktop", "/ingredients?tier=heart", 1280, 1100),
                                 ("detail-mobile", "/ingredients/lemongrass", 390, 1400), ("detail-desktop", "/ingredients/vetiver", 1280, 1000)]:
    out = SHOTS / f"{name}.png"
    if width < 500:
        wrapper = SHOTS / f"_{name}.html"
        wrapper.write_text(f'<!doctype html><body style="margin:0"><iframe src="{WEB}{url}" width="{width}" height="{height}" '
                           f'style="border:0;display:block"></iframe></body>', encoding="utf-8")
        target, size = wrapper.as_uri(), f"600,{height}"
    else:
        target, size = f"{WEB}{url}", f"{width},{height}"
    edge([f"--window-size={size}", "--hide-scrollbars", "--allow-file-access-from-files", "--virtual-time-budget=6000", f"--screenshot={out}", target])
    check(out.exists() and out.stat().st_size > 10_000, f"ภาพ {out.name}")

print(f"\n{'ผ่านทั้งหมด' if not failures else f'ไม่ผ่าน {len(failures)} ข้อ'}")
sys.exit(1 if failures else 0)
