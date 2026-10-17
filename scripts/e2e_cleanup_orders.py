"""ลบออเดอร์ที่ e2e สร้าง (รวม consent และสูตรที่ไม่มีออเดอร์อื่นใช้) — ใช้หลัง scripts/e2e_order.mjs

    .venv\\Scripts\\python -X utf8 scripts\\e2e_cleanup_orders.py <ORDER_IDS คั่นด้วย ,>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import connect  # noqa: E402

ids = [i for i in sys.argv[1].split(",") if i.strip()]
with connect() as c:
    orders = c.execute("SELECT id, blend_id, customer_name FROM orders WHERE id = ANY(%s::uuid[])", (ids,)).fetchall()
    if any(o["customer_name"] != "ทดสอบ อีทูอี" for o in orders):  # กันลบออเดอร์จริงผิดตัว
        sys.exit("พบออเดอร์ที่ไม่ใช่ของ e2e — ไม่ลบอะไรเลย")
    oids = [o["id"] for o in orders]
    blends = list({o["blend_id"] for o in orders} | {r["blend_id"] for r in c.execute(
        "SELECT blend_id FROM order_items WHERE order_id = ANY(%s)", (oids,))})  # สูตรอื่นในตะกร้า
    n_c = c.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", ([str(i) for i in oids],)).rowcount
    n_o = c.execute("DELETE FROM orders WHERE id = ANY(%s)", (oids,)).rowcount  # order_items ลบตาม (CASCADE)
    n_b = c.execute("DELETE FROM blends b WHERE id = ANY(%s) AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.blend_id = b.id) "
                    "AND NOT EXISTS (SELECT 1 FROM order_items i WHERE i.blend_id = b.id)", (blends,)).rowcount
print(f"e2e order cleanup: orders {n_o}, consents {n_c}, blends {n_b}")
