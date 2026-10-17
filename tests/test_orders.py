"""F6 สั่งซื้อ (Demo) — API กับฐานข้อมูลจริง (ข้ามถ้าไม่มี DATABASE_URL)"""
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import connect
from app.main import app

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")
client = TestClient(app)
GOOD = {"top": ["lemongrass"], "heart": ["jasmine"], "base": ["sandalwood"]}
CLASH = {"top": ["lemongrass"], "heart": ["citronella"], "base": ["vetiver"]}
created: list[str] = []


def order(selection=GOOD, **over):
    body = {"selection": selection, "size": "trial", "customer_name": "ทดสอบ ระบบ", "contact": "0812345678", "consent": True, **over}
    r = client.post("/api/orders", json=body)
    if r.status_code == 201:
        created.append(r.json()["order_id"])
    return r


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    with connect() as c:
        blends = [r["blend_id"] for r in c.execute("SELECT blend_id FROM orders WHERE id = ANY(%s)", (created,))]
        c.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", (created,))
        c.execute("DELETE FROM orders WHERE id = ANY(%s)", (created,))
        c.execute("DELETE FROM blends WHERE id = ANY(%s)", (blends,))


def test_create_and_view_with_token():
    r = order()
    assert r.status_code == 201, r.text
    body = r.json()
    assert len(body["token"]) >= 40 and body["order_url"] == f"/order?id={body['order_id']}&t={body['token']}"
    v = client.get(f"/api/orders/{body['order_id']}", params={"t": body["token"]})
    assert v.status_code == 200
    o = v.json()
    assert (o["status"], o["size_ml"], o["amount_thb"], o["payment_mode"]) == ("new", 5, 290, "mock")
    assert o["contact_hint"] == "08•••78" and "0812345678" not in v.text  # ไม่ส่งช่องทางติดต่อเต็มกลับ
    assert o["blend"]["selection"] == GOOD and o["mood_card"] is None


def test_token_stored_as_hash_consent_recorded_and_retention_set():
    body = order().json()
    with connect() as c:
        row = c.execute("SELECT access_token_hash, delete_after FROM orders WHERE id = %s", (body["order_id"],)).fetchone()
        consent = c.execute("SELECT purpose, notice_version FROM consents WHERE subject_ref = %s", (body["order_id"],)).fetchone()
    assert body["token"] not in row["access_token_hash"] and len(row["access_token_hash"]) == 64
    assert row["delete_after"] == date.today() + timedelta(days=get_settings().RETENTION_DAYS_ORDER)
    assert consent == {"purpose": "order_contact", "notice_version": get_settings().PRIVACY_NOTICE_VERSION}


def test_missing_or_wrong_token_looks_like_no_order():
    body = order().json()
    oid = body["order_id"]
    responses = [client.get(f"/api/orders/{oid}"), client.get(f"/api/orders/{oid}", params={"t": "x" * 43}),
                 client.get(f"/api/orders/{uuid.uuid4()}", params={"t": body["token"]})]
    assert {r.status_code for r in responses} == {404}
    assert len({r.text for r in responses}) == 1  # ข้อความเดียวกัน ไม่บอกว่าออเดอร์มีอยู่จริง


def test_consent_required():
    r = order(consent=False)
    assert r.status_code == 422 and r.json()["detail"]["errors"][0]["code"] == "consent_required"


def test_clash_needs_acceptance_and_leaves_no_orphan_blend():
    with connect() as c:
        before = c.execute("SELECT count(*) AS n FROM blends").fetchone()["n"]
    r = order(CLASH)
    assert r.status_code == 422 and r.json()["detail"]["errors"][0]["code"] == "clash_not_accepted"
    with connect() as c:
        assert c.execute("SELECT count(*) AS n FROM blends").fetchone()["n"] == before  # rollback แล้ว
    assert order(CLASH, accept_clash=True).status_code == 201


def test_invalid_blend_is_422():
    assert order({"top": ["jasmine"], "heart": ["rose"], "base": ["vanilla"]}).status_code == 422


def test_pay_mock_is_idempotent_and_needs_token():
    body = order().json()
    oid, t = body["order_id"], body["token"]
    assert client.post(f"/api/orders/{oid}/pay-mock", params={"t": "wrong" * 10}).status_code == 404
    first = client.post(f"/api/orders/{oid}/pay-mock", params={"t": t}).json()
    second = client.post(f"/api/orders/{oid}/pay-mock", params={"t": t}).json()
    assert first["status"] == second["status"] == "paid" and first["paid_at"] == second["paid_at"]


def test_reorder_full_bottle_reuses_same_blend():
    body = order().json()
    r = client.post("/api/orders", json={"reorder": {"order_id": body["order_id"], "token": body["token"]}, "size": "full",
                                         "customer_name": "ทดสอบ", "contact": "line: test", "consent": True})
    assert r.status_code == 201
    created.append(r.json()["order_id"])
    new = client.get(f"/api/orders/{r.json()['order_id']}", params={"t": r.json()["token"]}).json()
    assert (new["size_ml"], new["amount_thb"]) == (30, 1290)
    with connect() as c:
        ids = [x["blend_id"] for x in c.execute("SELECT blend_id FROM orders WHERE id = ANY(%s)", ([body["order_id"], new["id"]],))]
    assert len(set(ids)) == 1  # สูตรเดิม
    bad = client.post("/api/orders", json={"reorder": {"order_id": body["order_id"], "token": "nope" * 5}, "size": "full",
                                           "customer_name": "x", "contact": "line: x", "consent": True})
    assert bad.status_code == 404
