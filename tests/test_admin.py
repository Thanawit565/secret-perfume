"""F7 แอดมิน + F8 ค้นหา — auth/สิทธิ์ (§21.1–21.2), CRUD คลัง, สถานะออเดอร์, audit log (ข้ามถ้าไม่มี DATABASE_URL)"""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.config import get_settings
from app.db import connect
from app.main import app
from app.orders import create_blend, create_order
from tests.helpers import delete_admins

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")
client = TestClient(app)
RUN = uuid.uuid4().hex[:8]
PW = "correct-horse-battery-staple"
ADMIN_EMAIL, EDITOR_EMAIL = f"admin-{RUN}@test.invalid", f"editor-{RUN}@test.invalid"
TEST_SLUG = f"test-herb-{RUN}"


def redis_up() -> bool:
    from app.ratelimit import _redis

    async def ping():  # ต้องเรียก _redis() ภายใน loop ที่ทำงานอยู่
        return await _redis().ping()

    try:
        return asyncio.run(ping())
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="module", autouse=True)
def users():
    with connect() as c:
        ids = [c.execute("INSERT INTO admin_users (email, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                         (e, hash_password(PW), r)).fetchone()["id"] for e, r in [(ADMIN_EMAIL, "admin"), (EDITOR_EMAIL, "editor")]]
    yield ids
    with connect() as c:
        c.execute("DELETE FROM ingredients WHERE slug = %s", (TEST_SLUG,))
        c.execute("DELETE FROM kb_versions WHERE note = %s", (f"test {RUN}",))
    delete_admins(ids)  # audit_log ลบได้ด้วย role migrator เท่านั้น


def token(email) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def H(email):
    return {"Authorization": f"Bearer {token(email)}"}


NEW_ING = {"slug": TEST_SLUG, "name_th": "สมุนไพรทดสอบ", "name_en": "Test Herb", "note_tier": "top", "family": "herbal",
           "tone": -1, "intensity": 3, "longevity": 2, "description_th": "กลิ่นสมุนไพรสดสำหรับทดสอบระบบ", "internal_note": f"CANARY-{RUN}"}


# ---- login ----
def test_login_success_and_token_shape(users):
    r = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PW}).json()
    claims = jwt.decode(r["access_token"], get_settings().JWT_SECRET, algorithms=["HS256"])
    assert r["role"] == "admin" and r["expires_in"] == 1800 and claims["exp"] - claims["iat"] == 1800
    with connect() as c:  # audit_log ลบ/แก้ไม่ได้ -> ห้ามมีอีเมลใน target
        targets = [t["target"] for t in c.execute("SELECT target FROM audit_log WHERE actor_id = %s AND action = 'auth.login'", (users[0],))]
    assert targets and all(ADMIN_EMAIL not in t for t in targets)


def test_app_role_cannot_rewrite_audit_log():
    import psycopg
    with connect() as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM audit_log WHERE action = 'never-exists'")


def test_wrong_password_and_unknown_email_look_the_same():
    a = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-123"})
    b = client.post("/api/auth/login", json={"email": f"nobody-{RUN}@test.invalid", "password": "wrong-password-123"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


@pytest.mark.skipif(not redis_up(), reason="ต้องเปิด Redis (scripts/redis-dev.ps1) เพื่อทดสอบการล็อกบัญชี")
def test_lockout_after_five_failures():
    email = f"lock-{RUN}@test.invalid"
    codes = [client.post("/api/auth/login", json={"email": email, "password": "nope-nope-nope"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


# ---- เมทริกซ์สิทธิ์ ----
ADMIN_ONLY = [("get", "/api/admin/orders", None), ("post", "/api/admin/kb/publish", {"note": "x"}),
              ("patch", f"/api/admin/orders/{uuid.uuid4()}", {"status": "paid"})]
EDITOR_OK = [("get", "/api/admin/ingredients", None)]


@pytest.mark.parametrize("method,path,body", ADMIN_ONLY + EDITOR_OK)
def test_no_token_is_401(method, path, body):
    assert getattr(client, method)(path, **({"json": body} if body else {})).status_code == 401


@pytest.mark.parametrize("bad", [
    "garbage",
    jwt.encode({"sub": "1", "role": "admin", "exp": datetime.now(UTC) + timedelta(minutes=5)}, "x" * 40, algorithm="HS256"),  # ลายเซ็นผิด
])
def test_forged_token_is_401(bad):
    assert client.get("/api/admin/ingredients", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


def test_expired_token_is_401(users):
    expired = jwt.encode({"sub": str(users[0]), "role": "admin", "iat": datetime.now(UTC) - timedelta(hours=1),
                          "exp": datetime.now(UTC) - timedelta(minutes=1)}, get_settings().JWT_SECRET, algorithm="HS256")
    assert client.get("/api/admin/ingredients", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


@pytest.mark.parametrize("method,path,body", ADMIN_ONLY)
def test_editor_is_403_on_admin_only(method, path, body):
    h = H(EDITOR_EMAIL)
    assert getattr(client, method)(path, headers=h, **({"json": body} if body else {})).status_code == 403


def test_role_claim_in_token_is_not_trusted(users):
    # editor แก้ role ใน token เองไม่ได้ (ลายเซ็นถูกแต่ระบบโหลด role จาก DB)
    fake = jwt.encode({"sub": str(users[1]), "role": "admin", "iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(minutes=5)},
                      get_settings().JWT_SECRET, algorithm="HS256")
    assert client.get("/api/admin/orders", headers={"Authorization": f"Bearer {fake}"}).status_code == 403


def test_deactivated_user_token_stops_working(users):
    h = H(EDITOR_EMAIL)
    assert client.get("/api/admin/ingredients", headers=h).status_code == 200
    with connect() as c:
        c.execute("UPDATE admin_users SET is_active = FALSE WHERE id = %s", (users[1],))
    try:
        assert client.get("/api/admin/ingredients", headers=h).status_code == 401
    finally:
        with connect() as c:
            c.execute("UPDATE admin_users SET is_active = TRUE WHERE id = %s", (users[1],))


# ---- คลังวัตถุดิบ ----
def test_editor_sees_internal_note_public_never_does():
    rows = client.get("/api/admin/ingredients", headers=H(EDITOR_EMAIL)).json()["items"]
    assert any(r["internal_note"] for r in rows)
    assert "internal_note" not in client.get("/api/ingredients").text


@pytest.mark.parametrize("over,needle", [
    ({"description_th": "สมุนไพรช่วยรักษาอาการเครียด"}, "ต้องห้าม"),
    ({"safety_verified": True}, "safety_verified ต้องมี"),
    ({"max_pct": 1.5}, "max_pct"),
    ({"family": "fruity"}, "family"),
    ({"tone": 3}, "tone"),
    ({"slug": "Bad Slug"}, "slug"),
])
def test_invalid_ingredient_rejected(over, needle):
    r = client.post("/api/admin/ingredients", headers=H(EDITOR_EMAIL), json={**NEW_ING, **over})
    assert r.status_code == 422 and needle in r.text


def test_create_update_flow_and_embedding_reset(users):
    h = H(EDITOR_EMAIL)
    r = client.post("/api/admin/ingredients", headers=h, json=NEW_ING)
    assert r.status_code == 201 and r.json()["needs_embedding"] is True
    assert client.post("/api/admin/ingredients", headers=h, json=NEW_ING).status_code == 409
    with connect() as c:  # จำลองว่า job embed เสร็จแล้ว
        c.execute("UPDATE ingredients SET embedding = (SELECT embedding FROM ingredients WHERE slug = 'lemongrass') WHERE slug = %s", (TEST_SLUG,))
    r = client.put(f"/api/admin/ingredients/{TEST_SLUG}", headers=h, json={**NEW_ING, "tone": 0})
    assert r.json()["needs_embedding"] is False  # แก้โทน ไม่กระทบข้อความที่ embed
    with connect() as c:
        assert c.execute("SELECT embedding IS NOT NULL AS e FROM ingredients WHERE slug = %s", (TEST_SLUG,)).fetchone()["e"]
    r = client.put(f"/api/admin/ingredients/{TEST_SLUG}", headers=h, json={**NEW_ING, "description_th": "กลิ่นสมุนไพรเขียวสดแบบใหม่"})
    assert r.json()["needs_embedding"] is True
    with connect() as c:
        assert c.execute("SELECT embedding IS NULL AS e FROM ingredients WHERE slug = %s", (TEST_SLUG,)).fetchone()["e"]  # เวกเตอร์เก่าไม่ค้าง
        acts = [a["action"] for a in c.execute("SELECT action FROM audit_log WHERE actor_id = %s AND target = %s", (users[1], f"ingredient:{TEST_SLUG}"))]
    assert acts.count("ingredient.create") == 1 and acts.count("ingredient.update") == 2
    assert client.put(f"/api/admin/ingredients/{TEST_SLUG}", headers=h, json={**NEW_ING, "slug": "other-slug"}).status_code == 422
    assert f"CANARY-{RUN}" not in client.get(f"/api/ingredients/{TEST_SLUG}").text


def test_publish_increments_version():
    h = H(ADMIN_EMAIL)
    a = client.post("/api/admin/kb/publish", headers=h, json={"note": f"test {RUN}"}).json()["version"]
    b = client.post("/api/admin/kb/publish", headers=h, json={"note": f"test {RUN}"}).json()["version"]
    assert a.startswith(f"kb-{datetime.now():%Y.%m}.") and int(b.rsplit(".", 1)[1]) == int(a.rsplit(".", 1)[1]) + 1


# ---- ออเดอร์ ----
def test_order_status_moves_forward_one_step_only(users):
    with connect() as c:
        blend_id, _ = create_blend(c, {"top": ["lime"], "heart": ["rose"], "base": ["vanilla"]})
        order_id, _ = create_order(c, blend_id, "trial", "ลูกค้า ทดสอบ", "0811111111")
    try:
        h = H(ADMIN_EMAIL)
        url = f"/api/admin/orders/{order_id}"
        assert client.patch(url, headers=h, json={"status": "mixing"}).status_code == 409  # ข้ามขั้นไม่ได้
        for s in ("paid", "mixing"):
            assert client.patch(url, headers=h, json={"status": s}).json()["status"] == s
        assert client.patch(url, headers=h, json={"status": "shipped"}).status_code == 422  # จัดส่งต้องมีเลขพัสดุ (/ship)
        assert client.post(f"{url}/ship", headers=h, json={"carrier": "flash", "tracking_no": "TH0123456789"}).json()["status"] == "shipped"
        assert client.patch(url, headers=h, json={"status": "paid"}).status_code == 409  # ถอยหลังไม่ได้
        listed = client.get("/api/admin/orders", headers=h, params={"status": "shipped"}).json()["items"]
        assert any(o["id"] == str(order_id) and o["contact"] == "0811111111" for o in listed)
        with connect() as c:
            acts = [a["action"] for a in c.execute("SELECT action FROM audit_log WHERE actor_id = %s", (users[0],))]
        assert acts.count("order.status") >= 2 and "order.ship" in acts and "order.list" in acts  # ดูข้อมูลลูกค้าถูกบันทึก
    finally:
        with connect() as c:
            c.execute("DELETE FROM consents WHERE subject_ref = %s", (str(order_id),))
            c.execute("DELETE FROM orders WHERE id = %s", (order_id,))
            c.execute("DELETE FROM blends WHERE id = %s", (blend_id,))


# ---- F8 ค้นหา (embedding ปลอมแบบ deterministic: ใช้เวกเตอร์ของแฝกหอมเอง) ----
def test_search_returns_nearest_first(monkeypatch):
    from app.routers import ingredients as ing_router

    with connect() as c:
        vec = c.execute("SELECT embedding::text AS v FROM ingredients WHERE slug = 'vetiver'").fetchone()["v"]
    assert vec, "ต้องรัน app.scripts.reembed_all ก่อน"
    captured = []

    async def fake_embed(texts):
        captured.extend(texts)
        return [[float(x) for x in vec.strip("[]").split(",")]]

    monkeypatch.setattr(ing_router, "embed", fake_embed)
    r = client.get("/api/ingredients/search", params={"q": "ป่าหลังฝน โทร 0812345678"})
    items = r.json()["items"]
    assert r.status_code == 200 and len(items) == 5 and items[0]["slug"] == "vetiver" and items[0]["score"] > 0.99
    assert [i["score"] for i in items] == sorted((i["score"] for i in items), reverse=True)
    assert "0812345678" not in captured[0] and "[เบอร์โทร]" in captured[0]  # mask ก่อนส่งออก
    assert "internal_note" not in r.text and "embedding" not in r.text


def test_search_degrades_gracefully(monkeypatch):
    from app.ai.embed import EmbedFailed
    from app.routers import ingredients as ing_router

    async def boom(texts):
        raise EmbedFailed("429")

    monkeypatch.setattr(ing_router, "embed", boom)
    r = client.get("/api/ingredients/search", params={"q": "สดชื่น"})
    assert r.status_code == 503 and "ตัวกรอง" in r.json()["detail"]
