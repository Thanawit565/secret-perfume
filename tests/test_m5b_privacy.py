"""M5b: ลบตามระยะเวลา (§20.2), สิทธิ์เจ้าของข้อมูล (§20.6), ส่งต่อทีมงาน (§22.5) — ฐานข้อมูลจริง"""
import asyncio
import json
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.auth import hash_password
from app.config import get_settings
from app.db import connect
from app.main import app
from app.orders import create_blend, create_order
from app.privacy.retention import normalize_contact, purge_expired
from tests.helpers import delete_admins

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")
client = TestClient(app)
RUN = uuid.uuid4().hex[:8]
PW = "correct-horse-battery-staple"
SEL = {"top": ["lime"], "heart": ["rose"], "base": ["vanilla"]}


@pytest.fixture(scope="module")
def tokens():
    emails = {"admin": f"m5b-admin-{RUN}@test.invalid", "editor": f"m5b-editor-{RUN}@test.invalid"}
    with connect() as c:
        ids = [c.execute("INSERT INTO admin_users (email, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                         (e, hash_password(PW), r)).fetchone()["id"] for r, e in emails.items()]
    toks = {r: client.post("/api/auth/login", json={"email": e, "password": PW}).json()["access_token"] for r, e in emails.items()}
    yield {r: {"Authorization": f"Bearer {t}"} for r, t in toks.items()}
    delete_admins(ids)


def make_order(contact="0812345678", days_until_delete=90):
    with connect() as c:
        blend_id, _ = create_blend(c, SEL)
        order_id, _ = create_order(c, blend_id, "trial", "ทดสอบ เอ็มห้าบี", contact)
        c.execute("UPDATE orders SET delete_after = %s WHERE id = %s", (date.today() + timedelta(days=days_until_delete), order_id))
    return str(order_id), str(blend_id)


def cleanup(order_ids=(), blend_ids=(), sessions=(), privacy_ids=(), handoff_ids=()):
    with connect() as c:
        c.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", (list(order_ids),))
        c.execute("DELETE FROM orders WHERE id = ANY(%s::uuid[])", (list(order_ids),))
        c.execute("DELETE FROM blends WHERE id = ANY(%s::uuid[])", (list(blend_ids),))
        hs = [str(r["id"]) for r in c.execute("DELETE FROM handoff_requests WHERE session_id = ANY(%s::uuid[]) "
                                                "OR id = ANY(%s::uuid[]) RETURNING id",
                                                (list(sessions), list(handoff_ids)))]  # ก่อน consents (FK)
        c.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", (hs,))
        c.execute("DELETE FROM chat_logs WHERE session_id = ANY(%s::uuid[])", (list(sessions),))
        c.execute("DELETE FROM privacy_requests WHERE id = ANY(%s::uuid[])", (list(privacy_ids),))


# ---------------- purge_expired_data ----------------
def test_purge_removes_only_expired_and_is_idempotent():
    old_order, old_blend = make_order(days_until_delete=-2)  # -2: วันที่เครื่อง (ไทย) นำวันที่ DB (UTC) ได้ถึง 1 วันหลังเที่ยงคืน
    new_order, new_blend = make_order(days_until_delete=30)
    old_s, new_s, closed_old_s = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with connect() as c:
        c.execute("INSERT INTO chat_logs (session_id, role, content_masked, created_at) VALUES (%s,'user','เก่า', now() - interval '31 days'),"
                  " (%s,'user','ใหม่', now() - interval '29 days')", (old_s, new_s))
        h_old = c.execute("INSERT INTO handoff_requests (session_id, reason, contact, status, closed_at) VALUES (%s,'user_request','line: a','closed', now() - interval '31 days') RETURNING id", (closed_old_s,)).fetchone()["id"]
        c.execute("INSERT INTO consents (subject_ref, purpose, notice_version) VALUES (%s,'handoff_contact','t')", (str(h_old),))
        h_new = c.execute("INSERT INTO handoff_requests (session_id, reason, contact, status, closed_at) VALUES (%s,'user_request','line: b','closed', now() - interval '5 days') RETURNING id", (new_s,)).fetchone()["id"]
        p_old = c.execute("INSERT INTO privacy_requests (type, contact, status, resolved_at) VALUES ('access','line: c','resolved', now() - interval '31 days') RETURNING id").fetchone()["id"]
        orphan = c.execute("INSERT INTO blends (selection, ratios, metrics, created_at) VALUES ('{}','{}','{}', now() - interval '400 days') RETURNING id").fetchone()["id"]
    try:
        with connect() as c:
            first = purge_expired(c)
        with connect() as c:
            assert c.execute("SELECT count(*) AS n FROM orders WHERE id = %s", (old_order,)).fetchone()["n"] == 0
            assert c.execute("SELECT count(*) AS n FROM consents WHERE subject_ref = %s", (old_order,)).fetchone()["n"] == 0
            assert c.execute("SELECT count(*) AS n FROM orders WHERE id = %s", (new_order,)).fetchone()["n"] == 1  # ยังไม่หมดอายุ
            assert c.execute("SELECT count(*) AS n FROM chat_logs WHERE session_id = %s", (old_s,)).fetchone()["n"] == 0
            assert c.execute("SELECT count(*) AS n FROM chat_logs WHERE session_id = %s", (new_s,)).fetchone()["n"] == 1
            assert c.execute("SELECT contact FROM handoff_requests WHERE id = %s", (h_old,)).fetchone()["contact"] is None
            assert c.execute("SELECT count(*) AS n FROM consents WHERE subject_ref = %s", (str(h_old),)).fetchone()["n"] == 0
            assert c.execute("SELECT contact FROM handoff_requests WHERE id = %s", (h_new,)).fetchone()["contact"] == "line: b"
            p = c.execute("SELECT contact, type, status FROM privacy_requests WHERE id = %s", (p_old,)).fetchone()
            assert p == {"contact": None, "type": "access", "status": "resolved"}  # เก็บหลักฐานว่าดำเนินการแล้ว
            assert c.execute("SELECT count(*) AS n FROM blends WHERE id = %s", (orphan,)).fetchone()["n"] == 0
            assert c.execute("SELECT count(*) AS n FROM blends WHERE id = %s", (new_blend,)).fetchone()["n"] == 1
            last = c.execute("SELECT target FROM audit_log WHERE action = 'data.purge' ORDER BY id DESC LIMIT 1").fetchone()["target"]
        assert first["orders"] >= 1 and first["chat_logs"] >= 1 and first["handoff_contacts"] >= 1
        assert json.loads(last) == first  # audit log บันทึกจำนวนที่ลบตรงกับที่ลบจริง
        with connect() as c:
            second = purge_expired(c)
        assert all(v == 0 for v in second.values()), second  # idempotent
    finally:
        cleanup([old_order, new_order], [old_blend, new_blend], [old_s, new_s, closed_old_s], [str(p_old)])


def test_purge_job_and_thai_time_cron():
    from app.worker import THAI_TZ, WorkerSettings

    assert THAI_TZ.utcoffset(None) == timedelta(hours=7) and WorkerSettings.timezone is THAI_TZ
    job = WorkerSettings.cron_jobs[0]
    assert job.name.endswith("purge_expired_data") and job.hour == 3 and job.minute == 0
    assert set(json.loads(asyncio.run(jobs.purge_expired_data({})))) >= {"orders", "chat_logs", "handoff_contacts", "privacy_contacts"}


# ---------------- ส่งต่อทีมงาน ----------------
def test_handoff_requires_consent_and_sets_priority_server_side():
    s = uuid.uuid4()
    try:
        r = client.post("/api/handoff", json={"session_id": str(s), "reason": "user_request", "contact": "line: x", "consent": False})
        assert r.status_code == 422 and "consent_required" in r.text
        assert client.post("/api/handoff", json={"session_id": str(s), "reason": "privacy", "contact": "line: x", "consent": True}).status_code == 422
        urgent = client.post("/api/handoff", json={"session_id": str(s), "reason": "adverse_reaction", "contact": "line: x", "consent": True}).json()
        normal = client.post("/api/handoff", json={"session_id": str(s), "reason": "complaint", "contact": "line: x", "consent": True}).json()
        assert urgent["priority"] == "urgent" and normal["priority"] == "normal"
        assert get_settings().HANDOFF_SLA_TEXT in urgent["message_th"]
        with connect() as c:
            row = c.execute("SELECT consent_id FROM handoff_requests WHERE id = %s", (urgent["id"],)).fetchone()
            assert c.execute("SELECT purpose FROM consents WHERE id = %s", (row["consent_id"],)).fetchone()["purpose"] == "handoff_contact"
    finally:
        cleanup(sessions=[s])


def test_handoff_and_privacy_notifications_have_no_pii(monkeypatch):
    s = uuid.uuid4()
    sent = []
    monkeypatch.setattr(jobs.telegram, "configured", lambda: True)

    async def fake_send(text):
        sent.append(text)

    monkeypatch.setattr(jobs.telegram, "send", fake_send)
    h = client.post("/api/handoff", json={"session_id": str(s), "reason": "adverse_reaction", "contact": "0899999999", "consent": True}).json()
    p = client.post("/api/contact", json={"topic": "privacy", "privacy_type": "delete", "contact": "0877777777", "message": "ลบข้อมูลของสมชาย"}).json()
    try:
        assert asyncio.run(jobs.notify_handoff({"job_try": 1}, h["id"])) == "sent"
        assert asyncio.run(jobs.notify_handoff({"job_try": 1}, h["id"])).startswith("skip")  # idempotent
        assert asyncio.run(jobs.notify_privacy({"job_try": 1}, p["id"])) == "sent"
        assert sent[0].startswith("🚨 ด่วน") and len(sent) == 2
        for msg in sent:
            assert "0899999999" not in msg and "0877777777" not in msg and "สมชาย" not in msg
    finally:
        cleanup(sessions=[s], privacy_ids=[p["id"]])


# ---------------- สิทธิ์เจ้าของข้อมูล ----------------
def test_privacy_detail_is_masked_on_intake():
    p = client.post("/api/contact", json={"topic": "privacy", "privacy_type": "access", "contact": "line: z", "message": "ผมชื่อ x โทร 081.234.5678 อีเมล a@b.co"}).json()
    try:
        with connect() as c:
            d = c.execute("SELECT detail FROM privacy_requests WHERE id = %s", (p["id"],)).fetchone()["detail"]
        assert "081.234.5678" not in d and "a@b.co" not in d and "[เบอร์โทร]" in d and "[อีเมล]" in d
    finally:
        cleanup(privacy_ids=[p["id"]])


def test_backstop_purges_stale_contacts_regardless_of_status():
    s = uuid.uuid4()
    with connect() as c:
        h = c.execute("INSERT INTO handoff_requests (session_id, reason, contact, status, created_at) VALUES "
                      "(%s,'user_request','line: stale','open', now() - interval '91 days') RETURNING id", (s,)).fetchone()["id"]
        p = c.execute("INSERT INTO privacy_requests (type, contact, detail, status, created_at) VALUES "
                      "('access','line: stale','x','open', now() - interval '91 days') RETURNING id").fetchone()["id"]
        fresh = c.execute("INSERT INTO privacy_requests (type, contact, status) VALUES ('access','line: fresh','open') RETURNING id").fetchone()["id"]
    try:
        with connect() as c:
            purge_expired(c)
        with connect() as c:
            assert c.execute("SELECT contact FROM handoff_requests WHERE id = %s", (h,)).fetchone()["contact"] is None
            assert c.execute("SELECT contact, detail FROM privacy_requests WHERE id = %s", (p,)).fetchone() == {"contact": None, "detail": None}
            assert c.execute("SELECT contact FROM privacy_requests WHERE id = %s", (fresh,)).fetchone()["contact"] == "line: fresh"
    finally:
        cleanup(sessions=[s], privacy_ids=[str(p), str(fresh)])


def test_contact_normalization():
    assert normalize_contact(" 081-234-5678 ") == normalize_contact("+66812345678") == normalize_contact("0812345678")
    assert normalize_contact("Line: Somchai") == "line:somchai"


def test_privacy_delete_cascades_everything(tokens):
    order_id, blend_id = make_order(contact="081-555-0000")
    s = uuid.uuid4()
    other_order, other_blend = make_order(contact="0899990000")  # ของคนอื่น ต้องไม่ถูกลบ
    with connect() as c:
        c.execute("INSERT INTO chat_logs (session_id, role, content_masked) VALUES (%s,'user','ขอคุยกับคน')", (s,))
    client.post("/api/handoff", json={"session_id": str(s), "reason": "complaint", "contact": "+66815550000", "consent": True})
    req = client.post("/api/contact", json={"topic": "privacy", "privacy_type": "delete", "contact": "0815550000"}).json()
    access = client.post("/api/contact", json={"topic": "privacy", "privacy_type": "access", "contact": "0815550000"}).json()
    try:
        found = client.get(f"/api/admin/privacy-requests/{req['id']}/subject", headers=tokens["admin"]).json()
        assert found["orders"] == [order_id] and len(found["handoffs"]) == 1 and found["chat_logs"] == 1  # เจอแม้พิมพ์ต่างรูปแบบ
        assert client.post(f"/api/admin/privacy-requests/{access['id']}/delete-data", headers=tokens["admin"]).status_code == 409
        # ยังไม่ยืนยันตัวตน -> ลบไม่ได้ (กันคนขอลบข้อมูลของคนอื่น)
        blocked = client.post(f"/api/admin/privacy-requests/{req['id']}/delete-data", headers=tokens["admin"])
        assert blocked.status_code == 409 and "ยืนยันตัวตน" in blocked.text
        assert client.post(f"/api/admin/privacy-requests/{req['id']}/verify-identity", headers=tokens["admin"]).status_code == 200
        r = client.post(f"/api/admin/privacy-requests/{req['id']}/delete-data", headers=tokens["admin"]).json()
        assert r["deleted"] == {"consents": 2, "orders": 1, "chat_logs": 1, "handoff_requests": 1}
        with connect() as c:
            assert c.execute("SELECT count(*) AS n FROM orders WHERE id = %s", (order_id,)).fetchone()["n"] == 0
            assert c.execute("SELECT count(*) AS n FROM chat_logs WHERE session_id = %s", (s,)).fetchone()["n"] == 0
            assert c.execute("SELECT count(*) AS n FROM orders WHERE id = %s", (other_order,)).fetchone()["n"] == 1  # คนอื่นยังอยู่
            st = c.execute("SELECT status, resolved_at, contact, detail, identity_verified_at FROM privacy_requests WHERE id = %s", (req["id"],)).fetchone()
            assert st["status"] == "resolved" and st["resolved_at"] and st["identity_verified_at"]
            assert st["contact"] is None and st["detail"] is None  # ขอลบแล้ว ไม่เก็บช่องทางติดต่อต่อ
            assert c.execute("SELECT count(*) AS n FROM audit_log WHERE action = 'privacy.delete' AND target LIKE %s",
                             (f"privacy:{req['id']}%",)).fetchone()["n"] == 1
        assert client.post(f"/api/admin/privacy-requests/{req['id']}/delete-data", headers=tokens["admin"]).status_code == 409
    finally:
        cleanup([order_id, other_order], [blend_id, other_blend], [s], [req["id"], access["id"]])


ADMIN_ONLY = [("get", "/api/admin/handoff"), ("get", "/api/admin/privacy-requests"),
              ("post", f"/api/admin/privacy-requests/{uuid.uuid4()}/verify-identity"),
              ("patch", f"/api/admin/handoff/{uuid.uuid4()}"), ("patch", f"/api/admin/privacy-requests/{uuid.uuid4()}"),
              ("get", f"/api/admin/privacy-requests/{uuid.uuid4()}/subject"), ("post", f"/api/admin/privacy-requests/{uuid.uuid4()}/delete-data")]


@pytest.mark.parametrize("method,path", ADMIN_ONLY)
def test_new_admin_endpoints_access_matrix(tokens, method, path):
    body = {"json": {"status": "in_progress"}} if method == "patch" else {}
    assert getattr(client, method)(path, **body).status_code == 401
    assert getattr(client, method)(path, headers=tokens["editor"], **body).status_code == 403  # editor ห้ามดู handoff/PDPA (§21.1)


def test_handoff_queue_shows_masked_transcript_and_closes(tokens):
    s = uuid.uuid4()
    with connect() as c:
        c.execute("INSERT INTO chat_logs (session_id, role, content_masked, answer_type) VALUES (%s,'user','เบอร์ [เบอร์โทร]', NULL),"
                  " (%s,'assistant','ให้ทีมงานติดต่อกลับได้ครับ','handoff')", (s, s))
    h = client.post("/api/handoff", json={"session_id": str(s), "reason": "user_request", "contact": "line: y", "consent": True}).json()
    try:
        items = client.get("/api/admin/handoff", headers=tokens["admin"]).json()["items"]
        mine = next(i for i in items if i["id"] == h["id"])
        assert [t["text"] for t in mine["transcript"]] == ["เบอร์ [เบอร์โทร]", "ให้ทีมงานติดต่อกลับได้ครับ"]
        assert client.patch(f"/api/admin/handoff/{h['id']}", headers=tokens["admin"], json={"status": "closed"}).json()["status"] == "closed"
        assert client.patch(f"/api/admin/handoff/{h['id']}", headers=tokens["admin"], json={"status": "in_progress"}).status_code == 409
    finally:
        cleanup(sessions=[s])


# ---------------- หน้าติดต่อทีมงาน (2026-10-18) ----------------
def test_contact_form_validation():
    base = {"contact": "line: c", "message": "สอบถามเรื่องไซส์ขวด"}
    assert client.post("/api/contact", json={**base, "topic": "general", "consent": False}).status_code == 422  # §20.5
    r = client.post("/api/contact", json={**base, "topic": "general", "consent": True, "message": "   "})
    assert r.status_code == 422 and "message_required" in r.text
    r = client.post("/api/contact", json={**base, "topic": "privacy"})
    assert r.status_code == 422 and "privacy_type_required" in r.text
    assert client.post("/api/privacy/requests", json={"type": "access", "contact": "line: c"}).status_code in (404, 405)  # รวมเข้าหน้าติดต่อแล้ว


def test_contact_creates_masked_handoff_and_admin_sees_message(tokens):
    urgent = client.post("/api/contact", json={"topic": "adverse_reaction", "contact": "0812223333", "consent": True,
                                               "message": "ใช้แล้วผื่นขึ้น โทรกลับ 081-222-3333 นะ"}).json()
    order = client.post("/api/contact", json={"topic": "order", "contact": "line: o", "consent": True, "message": "ยังไม่ได้ของ"}).json()
    try:
        assert urgent["priority"] == "urgent" and order["priority"] == "normal"
        with connect() as c:
            row = c.execute("SELECT reason, source, message, consent_id FROM handoff_requests WHERE id = %s", (urgent["id"],)).fetchone()
        assert row["reason"] == "adverse_reaction" and row["source"] == "contact" and row["consent_id"] is not None
        assert "081-222-3333" not in row["message"] and "[เบอร์โทร]" in row["message"]
        items = {i["id"]: i for i in client.get("/api/admin/handoff", headers=tokens["admin"]).json()["items"]}
        assert items[order["id"]]["reason"] == "complaint" and items[order["id"]]["message"] == "ยังไม่ได้ของ"
        assert items[order["id"]]["transcript"] == []
        assert "ยังไม่ได้ของ" not in jobs.handoff_message({**items[order["id"]], "id": order["id"]})  # ไม่ส่งข้อความลูกค้าเข้า Telegram
    finally:
        cleanup(handoff_ids=[urgent["id"], order["id"]])


def test_contact_privacy_topic_needs_no_consent_and_masks():
    p = client.post("/api/contact", json={"topic": "privacy", "privacy_type": "delete", "contact": "line: p",
                                          "message": "ลบข้อมูลผม อีเมล a@b.co"})
    try:
        assert p.status_code == 201 and "ยืนยันตัวตน" in p.json()["message_th"]
        with connect() as c:
            row = c.execute("SELECT type, detail FROM privacy_requests WHERE id = %s", (p.json()["id"],)).fetchone()
        assert row["type"] == "delete" and "a@b.co" not in row["detail"]
    finally:
        cleanup(privacy_ids=[p.json()["id"]])


def test_purge_clears_contact_form_message():
    with connect() as c:
        h = c.execute("INSERT INTO handoff_requests (session_id, reason, contact, message, source, status, closed_at) VALUES "
                      "(%s,'general','line: old','ข้อความเก่า','contact','closed', now() - interval '31 days') RETURNING id",
                      (uuid.uuid4(),)).fetchone()["id"]
    try:
        with connect() as c:
            purge_expired(c)
        with connect() as c:
            assert c.execute("SELECT contact, message FROM handoff_requests WHERE id = %s", (h,)).fetchone() == {"contact": None, "message": None}
    finally:
        cleanup(handoff_ids=[str(h)])
