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
    body = {"selection": selection, "size": "trial", "customer_name": "ทดสอบ ระบบ", "phone": "0812345678", "ship_address": "99/1 ถนนทดสอบ แขวงทดสอบ เขตทดสอบ กรุงเทพฯ", "ship_postcode": "10110", "consent": True, **over}
    r = client.post("/api/orders", json=body)
    if r.status_code == 201:
        created.append(r.json()["order_id"])
    return r


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    with connect() as c:
        blends = [r["blend_id"] for r in c.execute(
            "SELECT blend_id FROM orders WHERE id = ANY(%s::uuid[]) UNION SELECT blend_id FROM order_items WHERE order_id = ANY(%s::uuid[])",
            (created, created))]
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
                                         "customer_name": "ทดสอบ", "phone": "0812345678", "ship_address": "99/1 ถนนทดสอบ แขวงทดสอบ เขตทดสอบ กรุงเทพฯ", "ship_postcode": "10110", "consent": True})
    assert r.status_code == 201
    created.append(r.json()["order_id"])
    new = client.get(f"/api/orders/{r.json()['order_id']}", params={"t": r.json()["token"]}).json()
    assert (new["size_ml"], new["amount_thb"]) == (30, 1290)
    with connect() as c:
        ids = [x["blend_id"] for x in c.execute("SELECT blend_id FROM orders WHERE id = ANY(%s)", ([body["order_id"], new["id"]],))]
    assert len(set(ids)) == 1  # สูตรเดิม
    bad = client.post("/api/orders", json={"reorder": {"order_id": body["order_id"], "token": "nope" * 5}, "size": "full",
                                           "customer_name": "x", "phone": "0812345678", "ship_address": "99/1 ถนนทดสอบ แขวงทดสอบ เขตทดสอบ กรุงเทพฯ", "ship_postcode": "10110", "consent": True})
    assert bad.status_code == 404


# ---- ตะกร้า (2026-10-18) ----
OTHER = {"top": ["lime"], "heart": ["rose"], "base": ["vanilla"]}


def cart(items, **over):
    body = {"items": items, "customer_name": "ทดสอบ ตะกร้า", "phone": "0812345678", "ship_address": "99/1 ถนนทดสอบ แขวงทดสอบ เขตทดสอบ กรุงเทพฯ", "ship_postcode": "10110", "consent": True, **over}
    r = client.post("/api/orders", json=body)
    if r.status_code == 201:
        created.append(r.json()["order_id"])
    return r


def test_cart_order_has_items_total_and_one_consent():
    r = cart([{"selection": GOOD, "size": "trial", "qty": 2}, {"selection": OTHER, "size": "full"}])
    assert r.status_code == 201, r.text
    body = r.json()
    o = client.get(f"/api/orders/{body['order_id']}", params={"t": body["token"]}).json()
    assert o["amount_thb"] == 290 * 2 + 1290 and o["bottles"] == 3
    assert [(i["position"], i["size_ml"], i["qty"]) for i in o["items"]] == [(0, 5, 2), (1, 30, 1)]
    assert [i["blend"]["selection"] for i in o["items"]] == [GOOD, OTHER]
    with connect() as c:
        n = c.execute("SELECT count(*) AS n FROM consents WHERE subject_ref = %s", (body["order_id"],)).fetchone()["n"]
    assert n == 1


def test_cart_price_comes_from_server_not_client():
    r = cart([{"selection": GOOD, "size": "trial", "unit_price_thb": 1}])  # ฟิลด์แปลกถูกเมิน
    o = client.get(f"/api/orders/{r.json()['order_id']}", params={"t": r.json()["token"]}).json()
    assert o["amount_thb"] == 290


def test_cart_any_bad_item_rejects_whole_order_without_orphans():
    with connect() as c:
        before = c.execute("SELECT count(*) AS n FROM blends").fetchone()["n"]
    r = cart([{"selection": GOOD, "size": "trial"}, {"selection": CLASH, "size": "trial"}])
    assert r.status_code == 422 and "ขวดที่ 2" in r.json()["detail"]["errors"][0]["message_th"]
    r = cart([{"selection": GOOD, "size": "trial"}, {"selection": {"top": ["jasmine"], "heart": ["rose"], "base": ["vanilla"]}, "size": "trial"}])
    assert r.status_code == 422
    with connect() as c:
        assert c.execute("SELECT count(*) AS n FROM blends").fetchone()["n"] == before
    assert cart([{"selection": GOOD, "size": "trial"}, {"selection": CLASH, "size": "trial", "accept_clash": True}]).status_code == 201


def test_cart_limits():
    assert cart([]).status_code == 422
    assert cart([{"selection": GOOD, "size": "trial"}] * 6).status_code == 422
    assert cart([{"selection": GOOD, "size": "trial", "qty": 6}]).status_code == 422
    assert cart([{"selection": GOOD, "size": "trial", "qty": 5}] * 3).json()["detail"]["errors"][0]["code"] == "too_many"
    assert cart([{"selection": GOOD, "size": "trial"}], selection=GOOD, size="trial").status_code == 422  # ส่งสองแบบพร้อมกัน


def test_cart_reorder_item_reuses_blend_by_position():
    first = cart([{"selection": GOOD, "size": "trial"}, {"selection": OTHER, "size": "trial"}]).json()
    ref = {"order_id": first["order_id"], "token": first["token"], "position": 1}
    r = cart([{"reorder": ref, "size": "full"}])
    assert r.status_code == 201
    o = client.get(f"/api/orders/{r.json()['order_id']}", params={"t": r.json()["token"]}).json()
    assert o["items"][0]["blend"]["selection"] == OTHER and o["amount_thb"] == 1290
    assert cart([{"reorder": {**ref, "position": 5}, "size": "full"}]).status_code == 404
    assert cart([{"reorder": {**ref, "token": "nope" * 5}, "size": "full"}]).status_code == 404


def test_cart_deleted_with_order_and_admin_message_counts_bottles():
    from app import jobs
    body = cart([{"selection": GOOD, "size": "trial", "qty": 2}, {"selection": OTHER, "size": "full"}]).json()
    with connect() as c:
        o = c.execute("SELECT * FROM orders WHERE id = %s", (body["order_id"],)).fetchone()
        o["items"] = c.execute("SELECT size_ml, qty FROM order_items WHERE order_id = %s ORDER BY position", (o["id"],)).fetchall()
        msg = jobs.admin_message(o)
        assert "3 ขวด" in msg and "5 ml ×2" in msg and "ทดสอบ" not in msg and "0812345678" not in msg
        c.execute("DELETE FROM consents WHERE subject_ref = %s", (body["order_id"],))
        c.execute("DELETE FROM orders WHERE id = %s", (body["order_id"],))
        assert c.execute("SELECT count(*) AS n FROM order_items WHERE order_id = %s", (body["order_id"],)).fetchone()["n"] == 0
