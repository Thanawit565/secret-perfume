"""ออเดอร์ (F6, PRD §21.4, §20.2, §20.5)

- token สุ่ม 32 bytes แสดงครั้งเดียว เก็บเฉพาะ hash · token ผิด/ไม่มี = เหมือนไม่มีออเดอร์ (404)
- สัดส่วนสูตรคำนวณใหม่ฝั่ง server เสมอ ไม่เชื่อค่าจากหน้าเว็บ
- ชื่อ/ช่องทางติดต่อ: ต้องมีความยินยอม (consents) และมีวันลบ (delete_after)
"""
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.config import get_settings
from app.engine.config import DEFAULT
from app.engine.repo import load_for
from app.engine.rules import evaluate
from app.payment import CARRIERS, tracking_url


def new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Shipping:
    address: str
    postcode: str
    line_id: str | None = None


MAX_ITEMS = 5  # ตะกร้า: ไม่เกิน 5 สูตรต่อออเดอร์ (qty ต่อสูตร 1–5 ตาม CHECK ในฐานข้อมูล)


def find_order(conn: psycopg.Connection, order_id: UUID, token: str | None) -> dict | None:
    """คืนออเดอร์เฉพาะเมื่อ token ถูก — ไม่บอกว่าออเดอร์มีอยู่จริงถ้า token ผิด"""
    if not token:
        return None
    row = conn.execute(
        """SELECT o.*, b.selection, b.ratios, b.metrics, b.perfume_name, b.mood_text_th
           FROM orders o JOIN blends b ON b.id = o.blend_id WHERE o.id = %s""",
        (order_id,),
    ).fetchone()
    if row is None or not hmac.compare_digest(row["access_token_hash"], hash_token(token)):
        return None
    row["items"] = order_items(conn, row)
    return row


def order_items(conn: psycopg.Connection, order: dict) -> list[dict]:
    items = conn.execute(
        """SELECT i.position, i.blend_id, i.size_ml, i.qty, i.unit_price_thb,
                  b.selection, b.ratios, b.metrics, b.perfume_name, b.mood_text_th
           FROM order_items i JOIN blends b ON b.id = i.blend_id WHERE i.order_id = %s ORDER BY i.position""",
        (order["id"],),
    ).fetchall()
    if items:
        return items
    # ออเดอร์ที่สร้างก่อน migration 005 / ระหว่าง deploy = 1 ขวดจากแถว orders
    return [{"position": 0, "blend_id": order["blend_id"], "size_ml": order["size_ml"], "qty": 1,
             "unit_price_thb": order["amount_thb"], **{k: order[k] for k in ("selection", "ratios", "metrics", "perfume_name", "mood_text_th")}}]


def create_blend(conn: psycopg.Connection, selection: dict[str, list[str]]) -> tuple[UUID, dict]:
    """ประเมินสูตรด้วย rule engine แล้วบันทึก (BlendError ไหลออกไปให้ผู้เรียกตอบ 422)"""
    kb, pairs = load_for(conn, [s for v in selection.values() for s in v])
    result = evaluate(selection, kb, pairs, DEFAULT)
    sel = {t: sorted(selection.get(t) or []) for t in ("top", "heart", "base")}
    row = conn.execute(
        "INSERT INTO blends (selection, ratios, metrics) VALUES (%s, %s, %s) RETURNING id",
        (Jsonb(sel), Jsonb({"ingredients": result["ingredients"], "concentrate_pct": result["concentrate_pct"],
                            "alcohol_pct": result["alcohol_pct"], "warnings": result["warnings"],
                            "safety_flags": result["safety_flags"]}), Jsonb(result["metrics"])),
    ).fetchone()
    return row["id"], result


def create_order(conn: psycopg.Connection, blend_id: UUID, size: str, name: str, contact: str,
                 ship: Shipping | None = None) -> tuple[UUID, str]:
    """ออเดอร์ 1 ขวด (ทางเดิม)"""
    return create_cart_order(conn, [(blend_id, size, 1)], name, contact, ship)


def create_cart_order(conn: psycopg.Connection, items: list[tuple[UUID, str, int]], name: str, contact: str,
                      ship: Shipping | None = None) -> tuple[UUID, str]:
    """items = [(blend_id, size, qty)] — ราคามาจาก config ฝั่ง server เท่านั้น · consent 1 ครั้งต่อออเดอร์
    contact = เบอร์โทร (ออเดอร์ที่มีที่อยู่จัดส่ง)"""
    if not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError(f"items must be 1..{MAX_ITEMS}")
    s = get_settings()
    token, token_hash = new_token()
    first_blend, first_size, _ = items[0]
    total = sum(DEFAULT.price_thb[size] * qty for _, size, qty in items)
    order = conn.execute(
        """INSERT INTO orders (blend_id, size_ml, customer_name, contact, amount_thb, payment_mode, access_token_hash, delete_after,
                              ship_address, ship_postcode, line_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (first_blend, DEFAULT.sizes_ml[first_size], name.strip(), contact.strip(), total, s.PAYMENT_MODE,
         token_hash, date.today() + timedelta(days=s.RETENTION_DAYS_ORDER),
         ship.address.strip() if ship else None, ship.postcode if ship else None,
         (ship.line_id or "").strip() or None if ship else None),
    ).fetchone()
    for pos, (blend_id, size, qty) in enumerate(items):
        conn.execute(
            "INSERT INTO order_items (order_id, position, blend_id, size_ml, qty, unit_price_thb) VALUES (%s, %s, %s, %s, %s, %s)",
            (order["id"], pos, blend_id, DEFAULT.sizes_ml[size], qty, DEFAULT.price_thb[size]),
        )
    conn.execute(
        "INSERT INTO consents (subject_ref, purpose, notice_version) VALUES (%s, 'order_contact', %s)",
        (str(order["id"]), s.PRIVACY_NOTICE_VERSION),
    )
    return order["id"], token


def public_order(row: dict) -> dict:
    """ข้อมูลที่เจ้าของออเดอร์เห็น — ไม่ส่งช่องทางติดต่อเต็มกลับไป (ไม่จำเป็นต้องใช้บนหน้าเว็บ)"""
    contact = row["contact"]
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "payment_mode": row["payment_mode"],
        "size_ml": row["size_ml"],
        "amount_thb": float(row["amount_thb"]),
        "created_at": row["created_at"].isoformat(),
        "paid_at": row["paid_at"].isoformat() if row["paid_at"] else None,
        "slip_reject_reason": row.get("slip_reject_reason"),
        "shipping": {"carrier": row.get("carrier"), "carrier_name": CARRIERS.get(row.get("carrier") or "", (None,))[0],
                     "tracking_no": row.get("tracking_no"), "tracking_url": tracking_url(row.get("carrier"), row.get("tracking_no")),
                     "shipped_at": _iso(row.get("shipped_at")), "delivered_at": _iso(row.get("delivered_at")),
                     "postcode": row.get("ship_postcode")},
        "customer_name": row["customer_name"],
        "contact_hint": (contact[:2] + "•••" + contact[-2:]) if len(contact) > 6 else "•••",
        "blend": {"selection": row["selection"], "ratios": row["ratios"], "metrics": row["metrics"]},
        "mood_card": _mood(row),
        "items": [{"position": i["position"], "size_ml": i["size_ml"], "qty": i["qty"], "unit_price_thb": float(i["unit_price_thb"]),
                   "blend": {"selection": i["selection"], "ratios": i["ratios"], "metrics": i["metrics"]}, "mood_card": _mood(i)}
                  for i in row.get("items") or []],
        "bottles": sum(i["qty"] for i in row.get("items") or []) or 1,
    }


def _iso(v) -> str | None:
    return v.isoformat() if v else None


def _mood(r: dict) -> dict | None:
    return {"perfume_name": r["perfume_name"], "mood_text_th": r["mood_text_th"]} if r["mood_text_th"] else None
