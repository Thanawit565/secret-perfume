"""ช่องทางของลูกค้า: ขอให้ทีมงานติดต่อกลับจากแชท (§22.5) และหน้าติดต่อทีมงาน (รวมเรื่องข้อมูลส่วนตัว §20.6)"""
from typing import Literal
from uuid import UUID, uuid4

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
    from app.ai.templates import ADVERSE_REACTION
    from app.privacy.retention import BLEND_DAYS, HANDOFF_CONTACT_DAYS, MAX_CONTACT_DAYS, PRIVACY_CONTACT_DAYS, SLIP_DAYS

    s = get_settings()
    return {"version": s.PRIVACY_NOTICE_VERSION, "retention_days": {
        "order_contact": s.RETENTION_DAYS_ORDER, "chat": s.RETENTION_DAYS_CHAT, "blend": BLEND_DAYS,
        "handoff_contact_after_close": HANDOFF_CONTACT_DAYS, "privacy_contact_after_resolve": PRIVACY_CONTACT_DAYS,
        "contact_max": MAX_CONTACT_DAYS, "slip_after_review": SLIP_DAYS},
        "handoff_sla": s.HANDOFF_SLA_TEXT, "privacy_response_days": 7,
        "adverse_reaction_th": ADVERSE_REACTION}  # หน้าติดต่อใช้ข้อความเดียวกับแชท (§22.4 template)


class HandoffIn(BaseModel):
    session_id: UUID
    reason: Literal["user_request", "repeated_unknown", "complaint", "adverse_reaction"]
    contact: str = Field(min_length=3, max_length=200)
    consent: bool


@router.post("/api/handoff", status_code=201, dependencies=[Depends(_limit("handoff", 5))])
async def create_handoff(body: HandoffIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    if not body.consent:  # §20.5
        raise HTTPException(422, detail=CONSENT_REQUIRED)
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


CONSENT_REQUIRED = {"errors": [{"code": "consent_required",
                                 "message_th": "ต้องยินยอมให้เก็บช่องทางติดต่อเพื่อให้ทีมงานติดต่อกลับก่อน"}]}
CONTACT_REASON = {"general": "general", "order": "complaint", "adverse_reaction": "adverse_reaction"}


class ContactIn(BaseModel):
    topic: Literal["general", "order", "adverse_reaction", "privacy"]
    privacy_type: Literal["access", "delete", "correct", "withdraw_consent"] | None = None
    message: str = Field("", max_length=1000)
    contact: str = Field(min_length=3, max_length=200)
    consent: bool = False


@router.post("/api/contact", status_code=201, dependencies=[Depends(_limit("contact", 5))])
async def create_contact(body: ContactIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """หน้าติดต่อทีมงาน (ผู้ใช้ตัดสิน 2026-10-18) — ข้อความอิสระ mask ก่อนเก็บเสมอ (§20.4)"""
    s = get_settings()
    message = mask_pii(body.message.strip()) or None
    if body.topic == "privacy":
        # ฐานทางกฎหมายคือการใช้สิทธิ์ตาม PDPA — ไม่ต้องขอความยินยอมแยก · ยืนยันตัวตนก่อนลบที่หน้าแอดมิน
        if not body.privacy_type:
            raise HTTPException(422, detail={"errors": [{"code": "privacy_type_required",
                                                        "message_th": "เลือกว่าต้องการทำอะไรกับข้อมูลของคุณ"}]})
        row = conn.execute("INSERT INTO privacy_requests (type, contact, detail) VALUES (%s, %s, %s) RETURNING id",
                           (body.privacy_type, body.contact.strip(), message)).fetchone()
        conn.commit()
        queued = await enqueue("notify_privacy", str(row["id"]), job_id=f"privacy:{row['id']}")
        return {"id": str(row["id"]), "notified": queued,
                "message_th": "ได้รับเรื่องแล้ว ทีมงานจะติดต่อกลับทางช่องทางที่ให้ไว้ภายใน 7 วัน เพื่อยืนยันตัวตนก่อนดำเนินการ"}

    if not body.consent:  # §20.5
        raise HTTPException(422, detail=CONSENT_REQUIRED)
    if not message:
        raise HTTPException(422, detail={"errors": [{"code": "message_required", "message_th": "พิมพ์ข้อความที่ต้องการแจ้งทีมงาน"}]})
    reason = CONTACT_REASON[body.topic]
    priority = "urgent" if reason == "adverse_reaction" else "normal"
    # ไม่มีแชทผูก -> session_id สุ่มใหม่ (บทสนทนาว่าง)
    row = conn.execute(
        "INSERT INTO handoff_requests (session_id, reason, priority, contact, message, source) "
        "VALUES (%s, %s, %s, %s, %s, 'contact') RETURNING id",
        (uuid4(), reason, priority, body.contact.strip(), message)).fetchone()
    consent = conn.execute(
        "INSERT INTO consents (subject_ref, purpose, notice_version) VALUES (%s, 'handoff_contact', %s) RETURNING id",
        (str(row["id"]), s.PRIVACY_NOTICE_VERSION)).fetchone()
    conn.execute("UPDATE handoff_requests SET consent_id = %s WHERE id = %s", (consent["id"], row["id"]))
    conn.commit()  # ก่อน enqueue
    queued = await enqueue("notify_handoff", str(row["id"]), job_id=f"handoff:{row['id']}")
    return {"id": str(row["id"]), "priority": priority, "notified": queued,
            "message_th": f"ได้รับเรื่องแล้ว ทีมงานจะติดต่อกลับ{s.HANDOFF_SLA_TEXT}"}
