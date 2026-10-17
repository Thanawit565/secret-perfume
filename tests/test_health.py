from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_default_payment_mode_is_mock():
    # demo เท่านั้น: ห้ามเปิดรับเงินจริงโดยไม่ตั้งใจ (PRD §2.2, §15)
    assert client.get("/health").json()["payment_mode"] == "mock"


def test_cors_rejects_unknown_origin():
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
