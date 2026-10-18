"""ตรวจ DoD M4 แบบครบวงจรจริง: API -> Redis -> arq worker -> Gemini -> DB (ต้องเปิด Redis, API :7860, worker ไว้ก่อน)

    .venv\\Scripts\\python -X utf8 scripts\\verify_m4_queue.py

สร้างออเดอร์จริงผ่าน API แล้วจับเวลาจนมี mood card + admin_notified_at · ลบข้อมูลทดสอบทิ้งตอนจบ
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import connect  # noqa: E402

API = "http://localhost:7860"


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def get(path):
    with urllib.request.urlopen(API + path, timeout=30) as r:
        return json.load(r)


o = post("/api/orders", {"selection": {"top": ["bergamot-fcf"], "heart": ["lavender"], "base": ["cedarwood"]}, "size": "trial",
                         "customer_name": "ทดสอบ คิว", "phone": "0812345678", "ship_address": "99/1 ถนนทดสอบ แขวงทดสอบ เขตทดสอบ กรุงเทพฯ", "ship_postcode": "10110", "consent": True})
print(f"สร้างออเดอร์ {o['order_id'][:8]} · jobs_queued={o['jobs_queued']}")
t0, ok = time.time(), False
try:
    while time.time() - t0 < 90:
        v = get(f"/api/orders/{o['order_id']}?t={o['token']}")
        with connect() as c:
            notified = c.execute("SELECT admin_notified_at FROM orders WHERE id = %s", (o["order_id"],)).fetchone()["admin_notified_at"]
        if v["mood_card"] and notified:
            ok = True
            break
        time.sleep(3)
    took = time.time() - t0
    print(f"{'PASS' if ok and took <= 60 else 'FAIL'} mood card + แจ้งแอดมิน เสร็จใน {took:.0f}s (DoD ≤ 60s)")
    if v["mood_card"]:
        with connect() as c:
            src = c.execute("SELECT b.mood_source FROM orders o JOIN blends b ON b.id = o.blend_id WHERE o.id = %s", (o["order_id"],)).fetchone()["mood_source"]
        print(f"  ชื่อ: {v['mood_card']['perfume_name']}  (ที่มา: {src})\n  mood: {v['mood_card']['mood_text_th']}")
finally:
    with connect() as c:
        b = c.execute("SELECT blend_id FROM orders WHERE id = %s", (o["order_id"],)).fetchone()["blend_id"]
        c.execute("DELETE FROM consents WHERE subject_ref = %s", (o["order_id"],))
        c.execute("DELETE FROM orders WHERE id = %s", (o["order_id"],))
        c.execute("DELETE FROM blends WHERE id = %s", (b,))
sys.exit(0 if ok and took <= 60 else 1)
