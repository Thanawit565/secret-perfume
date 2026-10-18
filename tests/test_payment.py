"""ชำระเงินพร้อมเพย์ + สลิป + จัดส่ง (ผู้ใช้ตัดสิน 2026-10-18) — ฐานข้อมูลจริง"""
import base64
import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.config import Settings, get_settings
from app.db import connect
from app.main import app
from app.payment import SlipError, crc16, decode_slip, masked_id, promptpay_payload, promptpay_target, tracking_url
from app.privacy.retention import find_subject, purge_expired
from tests.helpers import delete_admins

client = TestClient(app)
RUN = uuid.uuid4().hex[:8]
PW = "correct-horse-battery-staple"
GOOD = {"top": ["lime"], "heart": ["rose"], "base": ["vanilla"]}
SHIP = {"customer_name": "ทดสอบ จ่ายเงิน", "phone": "081-234-5678", "ship_address": "99/1 ถนนทดสอบ เขตทดสอบ กรุงเทพฯ",
        "ship_postcode": "10110", "line_id": f"pay{RUN}", "consent": True}
JPEG = b"\xff\xd8\xff\xe0" + b"slip-" + RUN.encode() + b"\x00" * 64
B64 = base64.b64encode(JPEG).decode()


# ---------------- โค้ดล้วน ----------------
def test_crc_and_payload():
    assert crc16("123456789") == "29B1"  # ค่าตรวจมาตรฐานของ CRC-16/CCITT-FALSE
    p = promptpay_payload("080-565-4594", 350)
    assert p.startswith("000201010212") and "0016A000000677010111" in p and "01130066805654594" in p
    assert "5406350.00" in p and "5802TH" in p and "5303764" in p
    assert p[-4:] == crc16(p[:-4])
    assert promptpay_target("1234567890123") == ("02", "1234567890123")
    with pytest.raises(ValueError):
        promptpay_target("12345")
    assert masked_id("0805654594") == "080-xxx-4594"


def test_decode_slip_checks_real_content():
    raw, mime, sha = decode_slip(B64)
    assert raw == JPEG and mime == "image/jpeg" and len(sha) == 64
    assert decode_slip(base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 10).decode())[1] == "image/png"
    for bad in (base64.b64encode(b"<svg onload=alert(1)>").decode(), "not base64!!", base64.b64encode(b"\xff\xd8\xff" + b"x" * (2 * 1024 * 1024)).decode()):
        with pytest.raises(SlipError):
            decode_slip(bad)


def test_tracking_url_and_prod_check():
    assert tracking_url("thaipost", "EF123456789TH") == "https://track.thailandpost.co.th/?trackNumber=EF123456789TH"
    assert tracking_url("other", "X123456") is None and tracking_url("nope", "X123456") is None
    s = Settings(ENV="prod", PAYMENT_MODE="promptpay", PROMPTPAY_ID="123")
    assert any("PROMPTPAY_ID" in p for p in s.prod_problems())
    assert not any("PROMPTPAY_ID" in p for p in Settings(ENV="prod", PAYMENT_MODE="promptpay", PROMPTPAY_ID="0805654594").prod_problems())


# ---------------- ครบวงจรกับฐานข้อมูล ----------------
pytestmark_db = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")


@pytest.fixture
def promptpay(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "PAYMENT_MODE", "promptpay")
    monkeypatch.setattr(s, "PROMPTPAY_ID", "0805654594")


@pytest.fixture(scope="module")
def admin():
    email = f"pay-admin-{RUN}@test.invalid"
    with connect() as c:
        uid = c.execute("INSERT INTO admin_users (email, password_hash, role) VALUES (%s, %s, 'admin') RETURNING id",
                        (email, hash_password(PW))).fetchone()["id"]
    tok = client.post("/api/auth/login", json={"email": email, "password": PW}).json()["access_token"]
    yield {"Authorization": f"Bearer {tok}"}
    delete_admins([uid])


@pytest.fixture
def orders():
    made = []
    yield made
    with connect() as c:
        ids = [o for o, _ in made]
        blends = [r["blend_id"] for r in c.execute("SELECT blend_id FROM order_items WHERE order_id = ANY(%s::uuid[])", (ids,))]
        c.execute("DELETE FROM consents WHERE subject_ref = ANY(%s)", (ids,))
        c.execute("DELETE FROM orders WHERE id = ANY(%s::uuid[])", (ids,))  # สลิป/รายการหายตาม (CASCADE)
        c.execute("DELETE FROM blends WHERE id = ANY(%s::uuid[])", (blends,))


def place(orders, **over):
    r = client.post("/api/orders", json={"selection": GOOD, "size": "trial", **SHIP, **over})
    assert r.status_code == 201, r.text
    orders.append((r.json()["order_id"], r.json()["token"]))
    return orders[-1]


@pytestmark_db
def test_order_requires_valid_shipping(orders):
    bad = client.post("/api/orders", json={"selection": GOOD, "size": "trial", **SHIP, "phone": "12345"})
    assert bad.status_code == 422
    assert client.post("/api/orders", json={"selection": GOOD, "size": "trial", **SHIP, "ship_postcode": "1011"}).status_code == 422
    oid, t = place(orders)
    with connect() as c:
        row = c.execute("SELECT contact, ship_address, ship_postcode, line_id FROM orders WHERE id = %s", (oid,)).fetchone()
    assert row["contact"] == "0812345678" and row["ship_postcode"] == "10110" and row["line_id"] == f"pay{RUN}"
    view = client.get(f"/api/orders/{oid}", params={"t": t})
    assert "ถนนทดสอบ" not in view.text and "0812345678" not in view.text  # ที่อยู่/เบอร์เต็มไม่กลับไปหน้าเว็บ


@pytestmark_db
def test_full_promptpay_flow(promptpay, admin, orders):
    oid, t = place(orders)
    o = client.get(f"/api/orders/{oid}", params={"t": t}).json()
    assert (o["status"], o["payment_mode"]) == ("new", "promptpay")
    pay = client.get(f"/api/orders/{oid}/payment", params={"t": t}).json()
    assert pay["amount_thb"] == o["amount_thb"] and pay["qr_svg"].startswith("data:image/svg+xml") and pay["promptpay_hint"] == "080-xxx-4594"
    assert client.get(f"/api/orders/{oid}/payment", params={"t": "wrong" * 10}).status_code == 404
    assert client.post(f"/api/orders/{oid}/pay-mock", params={"t": t}).status_code == 404  # ไม่มีทางลัดในโหมดจริง

    # สลิป
    assert client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": base64.b64encode(b"GIF89a....").decode()}).status_code == 422
    up = client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": B64})
    assert up.status_code == 200 and up.json()["status"] == "slip_submitted"
    assert client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": B64}).status_code == 409

    # แอดมิน: ห้ามข้ามการตรวจสลิป · ปฏิเสธต้องมีเหตุผล
    assert client.patch(f"/api/admin/orders/{oid}", headers=admin, json={"status": "paid"}).status_code == 409
    mine = next(i for i in client.get("/api/admin/orders", headers=admin).json()["items"] if i["id"] == oid)
    assert mine["slip"]["status"] == "pending" and mine["ship_address"].startswith("99/1") and mine["slip"]["reused"] is False
    img = client.get(f"/api/admin/orders/{oid}/slip/{mine['slip']['id']}", headers=admin)
    assert img.status_code == 200 and img.content == JPEG and img.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/admin/orders/{oid}/slip/{mine['slip']['id']}").status_code == 401
    assert client.post(f"/api/admin/orders/{oid}/payment", headers=admin, json={"decision": "reject"}).status_code == 422
    assert client.post(f"/api/admin/orders/{oid}/payment", headers=admin,
                       json={"decision": "reject", "reason": "ยอดเงินไม่ตรง"}).json()["status"] == "new"
    o = client.get(f"/api/orders/{oid}", params={"t": t}).json()
    assert o["status"] == "new" and o["slip_reject_reason"] == "ยอดเงินไม่ตรง"

    # ส่งใหม่ -> ยืนยัน
    assert client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": B64 + "AAAA"}).json()["status"] == "slip_submitted"
    assert client.post(f"/api/admin/orders/{oid}/payment", headers=admin, json={"decision": "approve"}).json()["status"] == "paid"

    # จัดส่ง: ต้องผ่านการผสมก่อน · เลขพัสดุต้องถูกรูปแบบ
    assert client.post(f"/api/orders/{oid}/received", params={"t": t}).status_code == 409
    assert client.post(f"/api/admin/orders/{oid}/ship", headers=admin, json={"carrier": "thaipost", "tracking_no": "EF123456789TH"}).status_code == 409
    assert client.patch(f"/api/admin/orders/{oid}", headers=admin, json={"status": "mixing"}).status_code == 200
    assert client.post(f"/api/admin/orders/{oid}/ship", headers=admin, json={"carrier": "thaipost", "tracking_no": "<script>"}).status_code == 422
    assert client.post(f"/api/admin/orders/{oid}/ship", headers=admin, json={"carrier": "ufo", "tracking_no": "EF123456789TH"}).status_code == 422
    assert client.post(f"/api/admin/orders/{oid}/ship", headers=admin, json={"carrier": "thaipost", "tracking_no": "ef123456789th"}).status_code == 200
    o = client.get(f"/api/orders/{oid}", params={"t": t}).json()
    assert o["status"] == "shipped" and o["shipping"]["tracking_no"] == "EF123456789TH" and o["shipping"]["carrier_name"] == "ไปรษณีย์ไทย"
    assert o["shipping"]["tracking_url"].endswith("EF123456789TH")

    # ลูกค้ากดได้รับของ (กดซ้ำได้)
    assert client.post(f"/api/orders/{oid}/received", params={"t": "wrong" * 10}).status_code == 404
    first = client.post(f"/api/orders/{oid}/received", params={"t": t}).json()
    again = client.post(f"/api/orders/{oid}/received", params={"t": t}).json()
    assert first["status"] == again["status"] == "delivered" and first["shipping"]["delivered_at"] == again["shipping"]["delivered_at"]


@pytestmark_db
def test_reused_slip_is_flagged(promptpay, admin, orders):
    a, ta = place(orders)
    b, tb = place(orders)
    for oid, t in ((a, ta), (b, tb)):
        assert client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": B64}).status_code == 200
    items = {i["id"]: i for i in client.get("/api/admin/orders", headers=admin).json()["items"]}
    assert items[a]["slip"]["reused"] and items[b]["slip"]["reused"]


@pytestmark_db
def test_slips_purged_after_30_days_and_subject_found_by_line(promptpay, orders):
    oid, t = place(orders)
    client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": B64})
    with connect() as c:
        found = find_subject(c, f"PAY{RUN}")
        assert oid in found["orders"]  # หาเจอจาก LINE (ไม่สนตัวพิมพ์)
        c.execute("UPDATE payment_slips SET created_at = now() - interval '31 days' WHERE order_id = %s", (oid,))
    with connect() as c:
        assert purge_expired(c)["payment_slips"] >= 1
    with connect() as c:
        assert c.execute("SELECT count(*) AS n FROM payment_slips WHERE order_id = %s", (oid,)).fetchone()["n"] == 0


@pytestmark_db
def test_admin_who_reviewed_slip_can_be_deleted(promptpay, orders):
    """เจอจาก e2e 2026-10-18: FK reviewed_by กันการลบบัญชีแอดมิน -> ต้องว่างลงแทน"""
    oid, t = place(orders)
    client.post(f"/api/orders/{oid}/slip", params={"t": t}, json={"image_b64": B64})
    with connect() as c:
        uid = c.execute("INSERT INTO admin_users (email, password_hash, role) VALUES (%s, 'x', 'admin') RETURNING id",
                        (f"pay-reviewer-{RUN}@test.invalid",)).fetchone()["id"]
        c.execute("UPDATE payment_slips SET reviewed_by = %s WHERE order_id = %s", (uid, oid))
    delete_admins([uid])
    with connect() as c:
        assert c.execute("SELECT reviewed_by FROM payment_slips WHERE order_id = %s", (oid,)).fetchone()["reviewed_by"] is None
