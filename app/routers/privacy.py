"""ช่องทางของลูกค้า: ขอให้ทีมงานติดต่อกลับ (§22.5) และขอใช้สิทธิ์ PDPA (§20.6)"""
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import get_conn
from app.privacy.masking import mask_pii
from app.queue import enqueue
from app.ratelimit import allow

router = APIRouter(tags=["privacy"])


def _limit(name: str, per_min: int):
    async def dep(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        if not await allow(name, ip, per_min):
            raise HTTPException(429, detail="ส่งถี่เกินไป รอสักครู่แล้วลองใหม่")
    return dep


@router.get("/api/privacy/notice")
def notice() -> dict:
    """ตัวเลขในหน้า /privacy มาจากที่นี่ (ดึงตอน build) — แก้ config ที่เดียว หน้าเว็บตรงตามเสมอ"""
    from app.privacy.retention import BLEND_DAYS, HANDOFF_CONTACT_DAYS, MAX_CONTACT_DAYS, PRIVACY_CONTACT_DAYS

    s = get_settings()
    return {"version": s.PRIVACY_NOTICE_VERSION, "retention_days": {
        "order_contact": s.RETENTION_DAYS_ORDER, "chat": s.RETENTION_DAYS_CHAT, "blend": BLEND_DAYS,
        "handoff_contact_after_close": HANDOFF_CONTACT_DAYS, "privacy_contact_after_resolve": PRIVACY_CONTACT_DAYS,
        "contact_max": MAX_CONTACT_DAYS},
        "handoff_sla": s.HANDOFF_SLA_TEXT, "privacy_response_days": 7}


class HandoffIn(BaseModel):
    session_id: UUID
    reason: Literal["user_request", "repeated_unknown", "complaint", "adverse_reaction"]
    contact: str = Field(min_length=3, max_length=200)
    consent: bool


@router.post("/api/handoff", status_code=201, dependencies=[Depends(_limit("handoff", 5))])
async def create_handoff(body: HandoffIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    if not body.consent:  # §20.5
        raise HTTPException(422, detail={"errors": [{"code": "consent_required",
                                                    "message_th": "ต้องยินยอมให้เก็บช่องทางติดต่อเพื่อให้ทีมงานติดต่อกลับก่อน"}]})
    s = get_settings()
    priority = "urgent" if body.reason == "adverse_reaction" else "normal"  # กำหนดฝั่ง server เท่านั้น
    row = conn.execute(
        "INSERT INTO handoff_requests (session_id, reason, priority, contact) VALUES (%s, %s, %s, %s) RETURNING id",
        (body.session_id, body.reason, priority, body.contact.strip())).fetchone()
    consent = conn.execute(
        "INSERT INTO consents (subject_ref, purpose, notice_version) VALUES (%s, 'handoff_contact', %s) RETURNING id",
        (str(row["id"]), s.PRIVACY_NOTICE_VERSION)).fetchone()
    conn.execute("UPDATE handoff_requests SET consent_id = %s WHERE id = %s", (consent["id"], row["id"]))
    conn.commit()  # ก่อน enqueue
    queued = await enqueue("notify_handoff", str(row["id"]), job_id=f"handoff:{row['id']}")
    return {"id": str(row["id"]), "priority": priority, "notified": queued,
            "message_th": f"ได้รับเรื่องแล้ว ทีมงานจะติดต่อกลับ{s.HANDOFF_SLA_TEXT}"}  # ห้ามสัญญาเกินที่ทำได้ (§22.5)


class PrivacyIn(BaseModel):
    type: Literal["access", "delete", "correct", "withdraw_consent"]
    contact: str = Field(min_length=3, max_length=200, description="ช่องทางติดต่อเดียวกับที่ให้ไว้ตอนสั่งซื้อ/ขอติดต่อกลับ")
    detail: str | None = Field(None, max_length=500)


@router.post("/api/privacy/requests", status_code=201, dependencies=[Depends(_limit("privacy", 3))])
async def create_privacy_request(body: PrivacyIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    # ฐานทางกฎหมายคือการใช้สิทธิ์ตาม PDPA — ไม่ต้องขอความยินยอมแยก
    # detail เป็นข้อความอิสระ -> mask ก่อนเก็บ (รีวิว 2026-10-17: เดิมเก็บดิบ)
    detail = mask_pii((body.detail or "").strip()) or None
    row = conn.execute("INSERT INTO privacy_requests (type, contact, detail) VALUES (%s, %s, %s) RETURNING id",
                       (body.type, body.contact.strip(), detail)).fetchone()
    conn.commit()
    queued = await enqueue("notify_privacy", str(row["id"]), job_id=f"privacy:{row['id']}")
    return {"id": str(row["id"]), "notified": queued,
            "message_th": "ได้รับคำขอแล้ว ทีมงานจะติดต่อกลับทางช่องทางที่ให้ไว้ภายใน 7 วัน"}
