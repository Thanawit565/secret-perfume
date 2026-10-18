"""F6 สั่งซื้อ — POST /api/orders, GET /api/orders/{id}?t= (PRD §11)

ชำระเงิน: โหมด promptpay = QR + แนบสลิป (แอดมินตรวจ) · โหมด mock = ปุ่มจำลอง (ใช้ในเทสต์/dev)
หลังจัดส่ง ลูกค้ากด "ได้รับของแล้ว" เอง (ผู้ใช้ตัดสิน 2026-10-18)
"""
import re
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from app.db import get_conn
from app.engine.config import DEFAULT
from app.engine.repo import load_for
from app.engine.rules import BlendError, evaluate
from app.orders import MAX_ITEMS, Shipping, create_blend, create_cart_order, find_order, public_order
from app.payment import SlipError, decode_slip, masked_id, promptpay_payload, qr_svg_data_uri
from app.queue import enqueue, enqueue_order_jobs
from app.ratelimit import allow
from app.routers.blend import Selection

router = APIRouter(prefix="/api/orders", tags=["orders"])
ORDER_LIMIT_PER_MIN = 5
MAX_BOTTLES = 10
NOT_FOUND = "ไม่พบออเดอร์นี้"  # ข้อความเดียวกันทั้งกรณีไม่มีและ token ผิด (§21.4)


class Reorder(BaseModel):
    order_id: UUID
    token: str = Field(min_length=10, max_length=200)
    position: int = Field(0, ge=0, le=9)  # ขวดที่เท่าไรในออเดอร์เดิม


class CartItem(BaseModel):
    selection: Selection | None = None
    reorder: Reorder | None = None
    size: Literal["trial", "full"]
    qty: int = Field(1, ge=1, le=5)
    accept_clash: bool = False


class OrderRequest(BaseModel):
    # ตะกร้า: items · ทางเดิม (1 ขวด): selection หรือ reorder + size
    items: list[CartItem] | None = Field(None, min_length=1, max_length=MAX_ITEMS)
    selection: Selection | None = None
    reorder: Reorder | None = None
    size: Literal["trial", "full"] | None = None
    customer_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=9, max_length=20)
    ship_address: str = Field(min_length=10, max_length=300)
    ship_postcode: str = Field(pattern=r"^\d{5}$")
    line_id: str | None = Field(None, max_length=50)
    consent: bool
    accept_clash: bool = False

    @field_validator("phone")
    @classmethod
    def thai_phone(cls, v: str) -> str:
        digits = re.sub(r"[\s\-]", "", v)
        if not re.fullmatch(r"0\d{8,9}", digits):
            raise ValueError("เบอร์โทรต้องเป็นตัวเลข 9–10 หลัก ขึ้นต้นด้วย 0")
        return digits


def _err(code: str, message_th: str, status: int = 422):
    raise HTTPException(status, detail={"errors": [{"code": code, "message_th": message_th}]})


def _cart(req: OrderRequest) -> list[CartItem]:
    if req.items is not None:
        if req.selection or req.reorder:
            _err("bad_request", "ส่งได้อย่างใดอย่างหนึ่ง: ตะกร้า (items) หรือสูตรเดียว")
        return req.items
    if (req.selection is None) == (req.reorder is None) or req.size is None:
        _err("bad_request", "ต้องส่งสูตร (selection) หรือออเดอร์เดิม (reorder) อย่างใดอย่างหนึ่ง พร้อมไซส์")
    return [CartItem(selection=req.selection, reorder=req.reorder, size=req.size, accept_clash=req.accept_clash)]


def _resolve(conn: psycopg.Connection, item: CartItem, label: str):
    """คืน blend_id ของรายการ — สูตรคำนวณใหม่ฝั่ง server เสมอ"""
    if (item.selection is None) == (item.reorder is None):
        _err("bad_request", f"{label}: ต้องมีสูตรหรือออเดอร์เดิมอย่างใดอย่างหนึ่ง")
    if item.reorder:
        original = find_order(conn, item.reorder.order_id, item.reorder.token)
        src = next((i for i in original["items"] if i["position"] == item.reorder.position), None) if original else None
        if src is None:
            raise HTTPException(404, detail=NOT_FOUND)
        sel = src["selection"]
        kb, pairs = load_for(conn, [s for v in sel.values() for s in v])
        try:
            evaluate(sel, kb, pairs, DEFAULT)  # วัตถุดิบเดิมยังมีให้สั่งอยู่ไหม
        except BlendError as e:
            raise HTTPException(422, detail={"errors": e.errors}) from e
        return src["blend_id"]  # สูตรเดิม = mood card เดิม
    try:
        blend_id, result = create_blend(conn, item.selection.model_dump())
    except BlendError as e:
        raise HTTPException(422, detail={"errors": [{**x, "message_th": f"{label}: {x['message_th']}"} for x in e.errors]}) from e
    if result["has_clash"] and not item.accept_clash:
        _err("clash_not_accepted", f"{label}: สูตรนี้มีคู่ที่อาจไม่เข้ากัน กรุณายืนยันก่อนสั่ง")
    return blend_id


@router.post("", status_code=201)
async def place_order(req: OrderRequest, request: Request, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    ip = request.client.host if request.client else "unknown"
    if not await allow("order", ip, ORDER_LIMIT_PER_MIN):
        _err("rate_limited", "สั่งถี่เกินไป รอสักครู่แล้วลองใหม่", 429)
    if not req.consent:  # §20.5: ต้องยินยอมก่อนเก็บชื่อ/ช่องทางติดต่อ
        _err("consent_required", "ต้องยินยอมให้เก็บชื่อ ที่อยู่ และเบอร์โทรเพื่อจัดส่งและติดต่อเรื่องคำสั่งซื้อก่อน")
    cart = _cart(req)
    if sum(i.qty for i in cart) > MAX_BOTTLES:
        _err("too_many", f"สั่งได้ไม่เกิน {MAX_BOTTLES} ขวดต่อออเดอร์")

    try:
        resolved = [(_resolve(conn, item, f"ขวดที่ {n}"), item.size, item.qty) for n, item in enumerate(cart, 1)]
    except HTTPException:
        conn.rollback()  # ไม่ทิ้งสูตรกำพร้าไว้เมื่อรายการใดรายการหนึ่งไม่ผ่าน
        raise
    ship = Shipping(req.ship_address, req.ship_postcode, req.line_id)
    order_id, token = create_cart_order(conn, resolved, req.customer_name, req.phone, ship)
    conn.commit()  # ต้องบันทึกก่อนส่งงานเข้า queue ไม่งั้น worker อาจหาออเดอร์ไม่เจอ
    queued = await enqueue_order_jobs(str(order_id), *dict.fromkeys(str(b) for b, _, _ in resolved))
    return {
        "order_id": str(order_id),
        "token": token,  # แสดงครั้งเดียว — เก็บแค่ hash
        "order_url": f"/order?id={order_id}&t={token}",
        "jobs_queued": queued,
        "payment_mode": get_settings().PAYMENT_MODE,
    }


@router.get("/{order_id}")
def get_order(order_id: UUID, t: str | None = Query(None), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    row = find_order(conn, order_id, t)
    if row is None:
        raise HTTPException(404, detail=NOT_FOUND)
    return public_order(row)


@router.post("/{order_id}/pay-mock")
def pay_mock(order_id: UUID, t: str | None = Query(None), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    if get_settings().PAYMENT_MODE != "mock":
        raise HTTPException(404, detail="ไม่มีการจำลองการชำระเงินในโหมดนี้")
    row = find_order(conn, order_id, t)
    if row is None:
        raise HTTPException(404, detail=NOT_FOUND)
    if row["status"] == "new":  # จ่ายซ้ำไม่เปลี่ยนอะไร
        conn.execute("UPDATE orders SET status = 'paid', paid_at = now() WHERE id = %s AND status = 'new'", (order_id,))
        conn.commit()
        row = find_order(conn, order_id, t)
    return public_order(row)


def _owned(conn: psycopg.Connection, order_id: UUID, t: str | None) -> dict:
    row = find_order(conn, order_id, t)
    if row is None:
        raise HTTPException(404, detail=NOT_FOUND)
    return row


@router.get("/{order_id}/payment")
def payment_info(order_id: UUID, t: str | None = Query(None), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """QR พร้อมเพย์ของออเดอร์ — ยอดเงินจากฐานข้อมูลเท่านั้น"""
    s = get_settings()
    row = _owned(conn, order_id, t)
    if row["payment_mode"] != "promptpay" or not s.PROMPTPAY_ID.strip():
        raise HTTPException(404, detail="ออเดอร์นี้ไม่ได้ชำระด้วยพร้อมเพย์")
    amount = float(row["amount_thb"])
    return {"amount_thb": amount, "promptpay_hint": masked_id(s.PROMPTPAY_ID),
            "qr_svg": qr_svg_data_uri(promptpay_payload(s.PROMPTPAY_ID, amount)), "notice_th": s.PAYMENT_NOTICE_TH or None}


class SlipIn(BaseModel):
    image_b64: str = Field(min_length=10, max_length=3_000_000)  # ~2 MB หลัง decode


@router.post("/{order_id}/slip")
async def upload_slip(order_id: UUID, body: SlipIn, request: Request, t: str | None = Query(None),
                      conn: psycopg.Connection = Depends(get_conn)) -> dict:
    ip = request.client.host if request.client else "unknown"
    if not await allow("slip", ip, 5):
        _err("rate_limited", "ส่งถี่เกินไป รอสักครู่แล้วลองใหม่", 429)
    row = _owned(conn, order_id, t)
    if row["payment_mode"] != "promptpay":
        _err("bad_request", "ออเดอร์นี้ไม่ได้ชำระด้วยพร้อมเพย์")
    if row["status"] != "new":
        _err("bad_status", "ออเดอร์นี้ส่งสลิปแล้ว หรือชำระเงินเรียบร้อยแล้ว", 409)
    try:
        raw, mime, sha = decode_slip(body.image_b64)
    except SlipError as e:
        _err("bad_slip", str(e))
    slip = conn.execute("INSERT INTO payment_slips (order_id, image, mime, sha256) VALUES (%s, %s, %s, %s) RETURNING id",
                        (order_id, raw, mime, sha)).fetchone()
    conn.execute("UPDATE orders SET status = 'slip_submitted', slip_reject_reason = NULL WHERE id = %s AND status = 'new'", (order_id,))
    conn.commit()  # ก่อน enqueue
    await enqueue("notify_slip", slip["id"], job_id=f"slip:{slip['id']}")
    return public_order(find_order(conn, order_id, t))


@router.post("/{order_id}/received")
def mark_received(order_id: UUID, t: str | None = Query(None), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """ลูกค้ากดว่าได้รับของแล้ว (shipped -> delivered) กดซ้ำไม่เปลี่ยนอะไร"""
    row = _owned(conn, order_id, t)
    if row["status"] not in ("shipped", "delivered"):
        _err("bad_status", "ยังกดได้รับของไม่ได้ — ออเดอร์ยังไม่ได้จัดส่ง", 409)
    conn.execute("UPDATE orders SET status = 'delivered', delivered_at = now() WHERE id = %s AND status = 'shipped'", (order_id,))
    conn.commit()
    return public_order(find_order(conn, order_id, t))
