"""F6 สั่งซื้อ (Demo) — POST /api/orders, GET /api/orders/{id}?t=, POST /api/orders/{id}/pay-mock?t= (PRD §11)"""
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import get_conn
from app.engine.config import DEFAULT
from app.engine.repo import load_for
from app.engine.rules import BlendError, evaluate
from app.orders import create_blend, create_order, find_order, public_order
from app.queue import enqueue_order_jobs
from app.ratelimit import allow
from app.routers.blend import Selection

router = APIRouter(prefix="/api/orders", tags=["orders"])
ORDER_LIMIT_PER_MIN = 5
NOT_FOUND = "ไม่พบออเดอร์นี้"  # ข้อความเดียวกันทั้งกรณีไม่มีและ token ผิด (§21.4)


class Reorder(BaseModel):
    order_id: UUID
    token: str = Field(min_length=10, max_length=200)


class OrderRequest(BaseModel):
    selection: Selection | None = None
    reorder: Reorder | None = None
    size: Literal["trial", "full"]
    customer_name: str = Field(min_length=1, max_length=100)
    contact: str = Field(min_length=3, max_length=200)
    consent: bool
    accept_clash: bool = False


def _err(code: str, message_th: str, status: int = 422):
    raise HTTPException(status, detail={"errors": [{"code": code, "message_th": message_th}]})


@router.post("", status_code=201)
async def place_order(req: OrderRequest, request: Request, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    ip = request.client.host if request.client else "unknown"
    if not await allow("order", ip, ORDER_LIMIT_PER_MIN):
        _err("rate_limited", "สั่งถี่เกินไป รอสักครู่แล้วลองใหม่", 429)
    if not req.consent:  # §20.5: ต้องยินยอมก่อนเก็บชื่อ/ช่องทางติดต่อ
        _err("consent_required", "ต้องยินยอมให้เก็บชื่อและช่องทางติดต่อเพื่อใช้ติดต่อเรื่องคำสั่งซื้อก่อน")
    if (req.selection is None) == (req.reorder is None):
        _err("bad_request", "ต้องส่งสูตร (selection) หรือออเดอร์เดิม (reorder) อย่างใดอย่างหนึ่ง")

    if req.reorder:
        original = find_order(conn, req.reorder.order_id, req.reorder.token)
        if original is None:
            raise HTTPException(404, detail=NOT_FOUND)
        sel = original["selection"]
        kb, pairs = load_for(conn, [s for v in sel.values() for s in v])
        try:
            evaluate(sel, kb, pairs, DEFAULT)  # วัตถุดิบเดิมยังมีให้สั่งอยู่ไหม
        except BlendError as e:
            raise HTTPException(422, detail={"errors": e.errors}) from e
        blend_id = original["blend_id"]  # สูตรเดิม = mood card เดิม
    else:
        try:
            blend_id, result = create_blend(conn, req.selection.model_dump())
        except BlendError as e:
            raise HTTPException(422, detail={"errors": e.errors}) from e
        if result["has_clash"] and not req.accept_clash:
            conn.rollback()
            _err("clash_not_accepted", "สูตรนี้มีคู่ที่อาจไม่เข้ากัน กรุณายืนยันก่อนสั่ง")

    order_id, token = create_order(conn, blend_id, req.size, req.customer_name, req.contact)
    conn.commit()  # ต้องบันทึกก่อนส่งงานเข้า queue ไม่งั้น worker อาจหาออเดอร์ไม่เจอ
    queued = await enqueue_order_jobs(str(order_id), str(blend_id))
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
