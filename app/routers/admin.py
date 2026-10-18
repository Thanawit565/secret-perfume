"""F7 แอดมิน (PRD §11, §21) — ทุก endpoint ต้องล็อกอิน + role ตามเมทริกซ์ §21.1 และบันทึก audit_log

editor: คลังวัตถุดิบ (รวม internal_note) · admin: ทุกอย่าง + publish kb + ออเดอร์
คิว handoff / คำขอ PDPA อยู่ใน M5b
"""
import json
import re
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from app.auth import audit, login, require_role
from app.compliance.claims import find_forbidden
from app.db import get_conn
from app.kb import FAMILIES
from app.payment import CARRIERS, TRACKING_RE
from app.queue import enqueue
from app.ratelimit import allow

router = APIRouter(tags=["admin"])
EDITORS = require_role("editor", "admin")
ADMINS = require_role("admin")
ING_COLS = ("slug", "name_th", "name_en", "note_tier", "family", "tone", "intensity", "longevity", "description_th",
            "plant_info_th", "safety_flags", "max_pct", "safety_verified", "is_active", "source_ref", "source_url",
            "verified_by", "verified_at", "internal_note")
EMBED_FIELDS = ("name_th", "family", "description_th")
# ปุ่ม "เลื่อนสถานะ" ทั่วไป: new -> paid เฉพาะออเดอร์โหมด mock (พร้อมเพย์ต้องผ่านการตรวจสลิป)
# mixing -> shipped ต้องกรอกขนส่ง + เลขพัสดุ (/ship) · shipped -> delivered ลูกค้ากดเอง
NEXT_STATUS = {"new": "paid", "paid": "mixing"}
ORDER_STATUSES = ("new", "slip_submitted", "paid", "mixing", "shipped", "delivered")


# ---------------- auth ----------------
class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


@router.post("/api/auth/login")
async def auth_login(req: LoginRequest, request: Request, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    ip = request.client.host if request.client else "unknown"
    if not await allow("login", ip, 10):
        raise HTTPException(429, detail="ลองเข้าสู่ระบบถี่เกินไป")
    result = await login(conn, req.email.strip(), req.password)
    conn.commit()
    return result


@router.get("/api/auth/me")
def me(user: dict = Depends(EDITORS)) -> dict:
    return {"email": user["email"], "role": user["role"]}


# ---------------- คลังวัตถุดิบ ----------------
class IngredientIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    name_th: str = Field(min_length=1, max_length=60)
    name_en: str = Field(min_length=1, max_length=80)
    note_tier: Literal["top", "heart", "base"]
    family: str
    tone: int = Field(ge=-2, le=2)
    intensity: int = Field(ge=1, le=5)
    longevity: int = Field(ge=1, le=5)
    description_th: str = Field(min_length=5, max_length=400)
    plant_info_th: str | None = Field(None, max_length=300)
    safety_flags: list[str] = Field(default_factory=list, max_length=10)
    max_pct: float | None = Field(None, gt=0, le=100)
    safety_verified: bool = False
    is_active: bool = True
    source_ref: str | None = Field(None, max_length=300)
    source_url: str | None = Field(None, max_length=500)
    verified_by: str | None = Field(None, max_length=100)
    verified_at: datetime | None = None
    internal_note: str | None = Field(None, max_length=1000)

    @field_validator("family")
    @classmethod
    def _family(cls, v: str) -> str:
        if not v or any(f not in FAMILIES for f in v.split("/")):
            raise ValueError(f"family ต้องประกอบจาก {list(FAMILIES)} คั่นด้วย /")
        return v

    @field_validator("safety_flags")
    @classmethod
    def _flags(cls, v: list[str]) -> list[str]:
        if any(not re.fullmatch(r"[a-z0-9_]{2,30}", f) for f in v):
            raise ValueError("safety_flags ใช้ตัวพิมพ์เล็ก/ตัวเลข/_ เท่านั้น")
        return sorted(set(v))

    @model_validator(mode="after")
    def _safety_and_claims(self):
        # §19.4 / CLAUDE.md: ห้ามติดว่าตรวจแล้วโดยไม่มีหลักฐาน และห้ามใส่เพดานโดยไม่ตรวจ
        if self.safety_verified and not all([self.max_pct, self.source_ref, self.verified_by, self.verified_at]):
            raise ValueError("safety_verified ต้องมี max_pct, source_ref, verified_by, verified_at")
        if self.max_pct is not None and not self.safety_verified:
            raise ValueError("ใส่ max_pct ได้เมื่อตรวจความปลอดภัยแล้วเท่านั้น")
        hits = find_forbidden(f"{self.description_th} {self.plant_info_th or ''}")  # §20.9 ข้อความที่ลูกค้าเห็น
        if hits:
            raise ValueError(f"มีข้อความต้องห้าม: {', '.join(hits)}")
        return self


def _row_out(r: dict) -> dict:
    out = {k: r[k] for k in ING_COLS}
    out["max_pct"] = float(out["max_pct"]) if out["max_pct"] is not None else None
    out["verified_at"] = out["verified_at"].isoformat() if out["verified_at"] else None
    out["id"], out["has_embedding"], out["updated_at"] = r["id"], r["has_embedding"], r["updated_at"].isoformat()
    return out


@router.get("/api/admin/ingredients")
def list_all(user: dict = Depends(EDITORS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    rows = conn.execute(f"SELECT id, {', '.join(ING_COLS)}, embedding IS NOT NULL AS has_embedding, updated_at FROM ingredients "
                        "ORDER BY array_position(ARRAY['top','heart','base'], note_tier), slug").fetchall()
    return {"items": [_row_out(r) for r in rows]}


async def _save(conn, body: IngredientIn, user: dict, slug: str | None) -> dict:
    data = body.model_dump()
    if slug is None:
        if conn.execute("SELECT 1 FROM ingredients WHERE slug = %s", (body.slug,)).fetchone():
            raise HTTPException(409, detail="slug นี้มีอยู่แล้ว")
        row = conn.execute(f"INSERT INTO ingredients ({', '.join(ING_COLS)}) VALUES ({', '.join(['%s'] * len(ING_COLS))}) RETURNING id",
                           [data[c] for c in ING_COLS]).fetchone()
        changed_embed, action = True, "ingredient.create"
    else:
        old = conn.execute("SELECT id, name_th, family, description_th FROM ingredients WHERE slug = %s FOR UPDATE", (slug,)).fetchone()
        if old is None:
            raise HTTPException(404, detail="ไม่พบวัตถุดิบ")
        if body.slug != slug:
            raise HTTPException(422, detail="เปลี่ยน slug ไม่ได้ (ออเดอร์/ข้อสอบอ้างอยู่)")
        changed_embed = any(old[f] != data[f] for f in EMBED_FIELDS)
        conn.execute(
            f"UPDATE ingredients SET {', '.join(f'{c} = %s' for c in ING_COLS)}, updated_at = now()"
            + (", embedding = NULL" if changed_embed else "") + " WHERE id = %s",
            [data[c] for c in ING_COLS] + [old["id"]])
        row, action = old, "ingredient.update"
    audit(conn, user["id"], action, f"ingredient:{body.slug}")
    conn.commit()  # บันทึกก่อนส่งงานเข้า queue
    queued = await enqueue("embed_ingredient", row["id"], job_id=f"embed:{row['id']}:{datetime.now():%Y%m%d%H%M%S%f}") if changed_embed else None
    return {"id": row["id"], "slug": body.slug, "embedding_queued": queued, "needs_embedding": changed_embed}


@router.post("/api/admin/ingredients", status_code=201)
async def create_ingredient(body: IngredientIn, user: dict = Depends(EDITORS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return await _save(conn, body, user, None)


@router.put("/api/admin/ingredients/{slug}")
async def update_ingredient(slug: str, body: IngredientIn, user: dict = Depends(EDITORS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return await _save(conn, body, user, slug)


class PublishIn(BaseModel):
    note: str = Field("", max_length=300)


@router.post("/api/admin/kb/publish", status_code=201)
def publish(body: PublishIn, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """§19.5 ออก kb_version ใหม่ (kb-YYYY.MM.N) — แชทบันทึกเวอร์ชันนี้กับทุกคำตอบ"""
    prefix = f"kb-{datetime.now():%Y.%m}."
    n = conn.execute("SELECT count(*) AS n FROM kb_versions WHERE version LIKE %s", (prefix + "%",)).fetchone()["n"]
    version = f"{prefix}{n + 1}"
    conn.execute("INSERT INTO kb_versions (version, note) VALUES (%s, %s)", (version, body.note or None))
    audit(conn, user["id"], "kb.publish", version)
    conn.commit()  # commit ก่อนตอบ — ไม่ให้ผู้ใช้เห็นว่าสำเร็จทั้งที่ยังไม่ได้บันทึก
    return {"version": version}


# ---------------- ส่งต่อทีมงาน (admin เท่านั้น, §22.5) ----------------
@router.get("/api/admin/handoff")
def list_handoff(status: Literal["open", "in_progress", "closed"] | None = None, user: dict = Depends(ADMINS),
                 conn: psycopg.Connection = Depends(get_conn)) -> dict:
    rows = conn.execute(
        "SELECT id, session_id, reason, priority, contact, message, source, status, assigned_to, created_at, closed_at FROM handoff_requests "
        + ("WHERE status = %s " if status else "") + "ORDER BY (priority = 'urgent') DESC, created_at DESC LIMIT 200",
        (status,) if status else ()).fetchall()
    sessions = [r["session_id"] for r in rows]
    logs: dict = {}
    for l in conn.execute("SELECT session_id, role, content_masked, answer_type, kb_version, created_at FROM chat_logs "
                          "WHERE session_id = ANY(%s) ORDER BY id", (sessions,)):
        logs.setdefault(l["session_id"], []).append({"role": l["role"], "text": l["content_masked"], "answer_type": l["answer_type"],
                                                    "kb_version": l["kb_version"]})
    audit(conn, user["id"], "handoff.list", f"status:{status or 'all'} count:{len(rows)}")
    conn.commit()
    return {"items": [{**{k: v for k, v in r.items() if k != "session_id"}, "id": str(r["id"]),
                       "created_at": r["created_at"].isoformat(), "closed_at": r["closed_at"].isoformat() if r["closed_at"] else None,
                       "transcript": logs.get(r["session_id"], [])} for r in rows]}  # บทสนทนาแบบ mask แล้ว (§22.5)


class HandoffStatusIn(BaseModel):
    status: Literal["in_progress", "closed"]


@router.patch("/api/admin/handoff/{handoff_id}")
def set_handoff_status(handoff_id: UUID, body: HandoffStatusIn, user: dict = Depends(ADMINS),
                       conn: psycopg.Connection = Depends(get_conn)) -> dict:
    row = conn.execute("SELECT status FROM handoff_requests WHERE id = %s FOR UPDATE", (handoff_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail="ไม่พบคำขอ")
    if row["status"] == "closed":
        raise HTTPException(409, detail="ปิดเคสแล้ว")
    conn.execute("UPDATE handoff_requests SET status = %s, assigned_to = coalesce(assigned_to, %s), "
                 "closed_at = CASE WHEN %s = 'closed' THEN now() ELSE closed_at END WHERE id = %s",
                 (body.status, user["id"], body.status, handoff_id))
    audit(conn, user["id"], "handoff.status", f"handoff:{handoff_id} {row['status']}->{body.status}")
    conn.commit()
    return {"id": str(handoff_id), "status": body.status}


# ---------------- คำขอใช้สิทธิ์ PDPA (admin เท่านั้น, §20.6) ----------------
@router.get("/api/admin/privacy-requests")
def list_privacy(user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    rows = conn.execute("SELECT id, type, contact, detail, status, resolution_note, created_at, resolved_at, "
                        "identity_verified_at IS NOT NULL AS identity_verified FROM privacy_requests "
                        "ORDER BY (status IN ('open','in_progress')) DESC, created_at DESC LIMIT 200").fetchall()
    audit(conn, user["id"], "privacy.list", f"count:{len(rows)}")
    conn.commit()
    return {"items": [{**r, "id": str(r["id"]), "created_at": r["created_at"].isoformat(),
                       "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] else None,
                       "due_date": (r["created_at"] + timedelta(days=7)).date().isoformat()} for r in rows]}


def _privacy_row(conn, request_id: UUID) -> dict:
    row = conn.execute("SELECT * FROM privacy_requests WHERE id = %s FOR UPDATE", (request_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail="ไม่พบคำขอ")
    return row


@router.get("/api/admin/privacy-requests/{request_id}/subject")
def privacy_subject(request_id: UUID, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """ดูว่าระบบมีข้อมูลอะไรของผู้ขอ (ใช้ตอบคำขอ access และก่อนลบ)"""
    from app.privacy.retention import find_subject

    row = _privacy_row(conn, request_id)
    if not row["contact"]:
        raise HTTPException(410, detail="ช่องทางติดต่อของคำขอนี้ถูกลบตามระยะเวลาแล้ว")
    found = find_subject(conn, row["contact"])
    audit(conn, user["id"], "privacy.lookup", f"privacy:{request_id}")
    conn.commit()
    return {"orders": found["orders"], "handoffs": found["handoffs"], "chat_logs": found["chat_logs"]}


@router.post("/api/admin/privacy-requests/{request_id}/verify-identity")
def privacy_verify(request_id: UUID, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """บันทึกว่าแอดมินยืนยันตัวตนผู้ขอแล้ว (เช่น ติดต่อกลับทางช่องทางนั้นแล้วได้รับการยืนยัน) — ต้องทำก่อนลบ"""
    row = _privacy_row(conn, request_id)
    if row["status"] in ("resolved", "rejected"):
        raise HTTPException(409, detail="คำขอนี้ดำเนินการเสร็จแล้ว")
    conn.execute("UPDATE privacy_requests SET identity_verified_at = now(), identity_verified_by = %s, "
                 "status = CASE WHEN status = 'open' THEN 'in_progress' ELSE status END WHERE id = %s", (user["id"], request_id))
    audit(conn, user["id"], "privacy.verify_identity", f"privacy:{request_id}")
    conn.commit()
    return {"id": str(request_id), "identity_verified": True}


@router.post("/api/admin/privacy-requests/{request_id}/delete-data")
def privacy_delete(request_id: UUID, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """§20.6 ลบครบทุกตาราง + audit — ทำได้กับคำขอประเภท delete / withdraw_consent ที่ยืนยันตัวตนแล้วเท่านั้น"""
    from app.privacy.retention import delete_subject

    row = _privacy_row(conn, request_id)
    if row["type"] not in ("delete", "withdraw_consent"):
        raise HTTPException(409, detail="คำขอประเภทนี้ไม่ใช่การลบข้อมูล")
    if row["status"] in ("resolved", "rejected"):
        raise HTTPException(409, detail="คำขอนี้ดำเนินการเสร็จแล้ว")
    if not row["identity_verified_at"]:  # กันคนส่งคำขอลบข้อมูลของคนอื่น (รีวิว 2026-10-17)
        raise HTTPException(409, detail="ต้องยืนยันตัวตนผู้ขอก่อนลบข้อมูล")
    counts = delete_subject(conn, row["contact"])
    note = "ลบแล้ว: " + ", ".join(f"{k} {v}" for k, v in counts.items())
    # ลูกค้าขอลบ -> ไม่เก็บช่องทางติดต่อ/รายละเอียดในคำขอนี้ต่ออีก 30 วัน (เก็บแค่ประเภท/สถานะ/จำนวนเป็นหลักฐาน)
    conn.execute("UPDATE privacy_requests SET status = 'resolved', resolved_at = now(), resolution_note = %s, "
                 "contact = NULL, detail = NULL WHERE id = %s", (note, request_id))
    audit(conn, user["id"], "privacy.delete", f"privacy:{request_id} {json.dumps(counts)}")
    conn.commit()
    return {"id": str(request_id), "deleted": counts, "status": "resolved"}


class PrivacyStatusIn(BaseModel):
    status: Literal["in_progress", "resolved", "rejected"]
    resolution_note: str = Field("", max_length=500)


@router.patch("/api/admin/privacy-requests/{request_id}")
def set_privacy_status(request_id: UUID, body: PrivacyStatusIn, user: dict = Depends(ADMINS),
                       conn: psycopg.Connection = Depends(get_conn)) -> dict:
    row = _privacy_row(conn, request_id)
    if row["status"] in ("resolved", "rejected"):
        raise HTTPException(409, detail="คำขอนี้ดำเนินการเสร็จแล้ว")
    conn.execute("UPDATE privacy_requests SET status = %s, resolution_note = coalesce(nullif(%s, ''), resolution_note), "
                 "resolved_at = CASE WHEN %s IN ('resolved','rejected') THEN now() ELSE NULL END WHERE id = %s",
                 (body.status, body.resolution_note, body.status, request_id))
    audit(conn, user["id"], "privacy.status", f"privacy:{request_id} {row['status']}->{body.status}")
    conn.commit()
    return {"id": str(request_id), "status": body.status}


# ---------------- ออเดอร์ (admin เท่านั้น) ----------------
@router.get("/api/admin/orders")
def list_orders(status: Literal[ORDER_STATUSES] | None = None, user: dict = Depends(ADMINS),
                conn: psycopg.Connection = Depends(get_conn)) -> dict:
    rows = conn.execute(
        "SELECT o.id, o.status, o.size_ml, o.amount_thb, o.payment_mode, o.customer_name, o.contact, o.line_id, o.ship_address, "
        "o.ship_postcode, o.slip_reject_reason, o.carrier, o.tracking_no, o.shipped_at, o.delivered_at, o.created_at, o.paid_at, "
        "o.delete_after, b.selection, b.perfume_name, "
        "(SELECT coalesce(json_agg(json_build_object('size_ml', i.size_ml, 'qty', i.qty, 'selection', ib.selection, "
        "'perfume_name', ib.perfume_name) ORDER BY i.position), '[]'::json) "
        " FROM order_items i JOIN blends ib ON ib.id = i.blend_id WHERE i.order_id = o.id) AS items, "
        # สลิปล่าสุด + เตือนเมื่อไฟล์เดียวกันเคยถูกส่งกับออเดอร์อื่น (กันสลิปเก่า)
        "(SELECT json_build_object('id', s.id, 'status', s.status, 'created_at', s.created_at, "
        "  'reused', EXISTS (SELECT 1 FROM payment_slips x WHERE x.sha256 = s.sha256 AND x.order_id <> s.order_id)) "
        " FROM payment_slips s WHERE s.order_id = o.id ORDER BY s.id DESC LIMIT 1) AS slip "
        "FROM orders o JOIN blends b ON b.id = o.blend_id "
        + ("WHERE o.status = %s " if status else "") + "ORDER BY (o.status = 'slip_submitted') DESC, o.created_at DESC LIMIT 200",
        (status,) if status else (),
    ).fetchall()
    audit(conn, user["id"], "order.list", f"status:{status or 'all'} count:{len(rows)}")  # ดูข้อมูลลูกค้า = ต้องบันทึก (§21.6)
    conn.commit()

    def iso(v):
        return v.isoformat() if v else None

    return {"items": [{**r, "id": str(r["id"]), "amount_thb": float(r["amount_thb"]), "created_at": r["created_at"].isoformat(),
                       "paid_at": iso(r["paid_at"]), "shipped_at": iso(r["shipped_at"]), "delivered_at": iso(r["delivered_at"]),
                       "delete_after": r["delete_after"].isoformat()} for r in rows],
            "carriers": {k: v[0] for k, v in CARRIERS.items()}}


class StatusIn(BaseModel):
    status: Literal["paid", "mixing"]


@router.patch("/api/admin/orders/{order_id}")
def set_status(order_id: UUID, body: StatusIn, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """เดินหน้าได้ทีละขั้นเท่านั้น"""
    row = conn.execute("SELECT status, payment_mode FROM orders WHERE id = %s FOR UPDATE", (order_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail="ไม่พบออเดอร์")
    if body.status == "paid" and row["payment_mode"] != "mock":
        raise HTTPException(409, detail="ออเดอร์พร้อมเพย์ต้องยืนยันการชำระจากสลิป")
    if NEXT_STATUS.get(row["status"]) != body.status:
        raise HTTPException(409, detail=f"เปลี่ยนจาก {row['status']} เป็น {body.status} ไม่ได้")
    conn.execute("UPDATE orders SET status = %s" + (", paid_at = coalesce(paid_at, now())" if body.status == "paid" else "")
                 + " WHERE id = %s", (body.status, order_id))
    audit(conn, user["id"], "order.status", f"order:{order_id} {row['status']}->{body.status}")
    conn.commit()
    return {"id": str(order_id), "status": body.status}


@router.get("/api/admin/orders/{order_id}/slip/{slip_id}")
def view_slip(order_id: UUID, slip_id: int, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> Response:
    """รูปสลิป — เปิดได้เฉพาะแอดมินที่ล็อกอิน ไม่มีลิงก์สาธารณะ · บันทึกทุกครั้งที่เปิดดู"""
    row = conn.execute("SELECT image, mime FROM payment_slips WHERE id = %s AND order_id = %s", (slip_id, order_id)).fetchone()
    if row is None:
        raise HTTPException(404, detail="ไม่พบสลิป (อาจถูกลบตามระยะเวลาแล้ว)")
    audit(conn, user["id"], "slip.view", f"order:{order_id} slip:{slip_id}")
    conn.commit()
    return Response(bytes(row["image"]), media_type=row["mime"], headers={"Cache-Control": "no-store"})


class PaymentReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = Field("", max_length=200)  # เหตุผลที่ลูกค้าเห็น — ห้ามใส่ข้อมูลส่วนบุคคล


@router.post("/api/admin/orders/{order_id}/payment")
def review_payment(order_id: UUID, body: PaymentReviewIn, user: dict = Depends(ADMINS),
                   conn: psycopg.Connection = Depends(get_conn)) -> dict:
    row = conn.execute("SELECT status FROM orders WHERE id = %s FOR UPDATE", (order_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail="ไม่พบออเดอร์")
    if row["status"] != "slip_submitted":
        raise HTTPException(409, detail="ออเดอร์นี้ไม่ได้รอตรวจสลิป")
    if body.decision == "reject" and not body.reason.strip():
        raise HTTPException(422, detail="ใส่เหตุผลที่ปฏิเสธ (ลูกค้าจะเห็นข้อความนี้)")
    approve = body.decision == "approve"
    conn.execute("UPDATE payment_slips SET status = %s, reviewed_by = %s, reviewed_at = now() "
                 "WHERE order_id = %s AND status = 'pending'", ("approved" if approve else "rejected", user["id"], order_id))
    if approve:
        conn.execute("UPDATE orders SET status = 'paid', paid_at = now(), slip_reject_reason = NULL WHERE id = %s", (order_id,))
    else:
        conn.execute("UPDATE orders SET status = 'new', slip_reject_reason = %s WHERE id = %s", (body.reason.strip(), order_id))
    audit(conn, user["id"], "order.payment", f"order:{order_id} {body.decision}")
    conn.commit()
    return {"id": str(order_id), "status": "paid" if approve else "new"}


class ShipIn(BaseModel):
    carrier: str
    tracking_no: str = Field(min_length=6, max_length=40)

    @field_validator("carrier")
    @classmethod
    def _carrier(cls, v: str) -> str:
        if v not in CARRIERS:
            raise ValueError("ไม่รู้จักขนส่งนี้")
        return v

    @field_validator("tracking_no")
    @classmethod
    def _tracking(cls, v: str) -> str:
        v = v.strip().upper()
        if not TRACKING_RE.fullmatch(v):
            raise ValueError("เลขพัสดุใช้ได้เฉพาะตัวอักษรอังกฤษ ตัวเลข และขีด")
        return v


@router.post("/api/admin/orders/{order_id}/ship")
def ship_order(order_id: UUID, body: ShipIn, user: dict = Depends(ADMINS), conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """mixing -> shipped พร้อมขนส่ง + เลขพัสดุ · แก้เลขได้ขณะยัง shipped (กรอกผิด)"""
    row = conn.execute("SELECT status FROM orders WHERE id = %s FOR UPDATE", (order_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail="ไม่พบออเดอร์")
    if row["status"] not in ("mixing", "shipped"):
        raise HTTPException(409, detail="จัดส่งได้หลังผสมเสร็จ (สถานะกำลังผสม)")
    conn.execute("UPDATE orders SET status = 'shipped', carrier = %s, tracking_no = %s, shipped_at = coalesce(shipped_at, now()) "
                 "WHERE id = %s", (body.carrier, body.tracking_no, order_id))
    audit(conn, user["id"], "order.ship", f"order:{order_id} {row['status']}->shipped {body.carrier}")
    conn.commit()
    return {"id": str(order_id), "status": "shipped", "carrier": body.carrier, "tracking_no": body.tracking_no}
