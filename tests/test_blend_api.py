"""POST /api/blend/validate กับข้อมูล seed จริง — ข้ามถ้าไม่มี DATABASE_URL"""
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")
client = TestClient(app)


def post(top, heart, base, size=None):
    body = {"selection": {"top": top, "heart": heart, "base": base}}
    if size:
        body["size"] = size
    return client.post("/api/blend/validate", json=body)


def test_valid_blend_from_seed():
    r = post(["lemongrass"], ["jasmine"], ["sandalwood"], size="trial")
    assert r.status_code == 200
    body = r.json()
    assert [i["slug"] for i in body["ingredients"]] == ["lemongrass", "jasmine", "sandalwood"]
    assert body["size_ml"] == 5
    assert sum(D(str(i["ml"])) for i in body["ingredients"]) + D(str(body["alcohol_ml"])) == 5
    assert "safety_unverified" in [w["code"] for w in body["warnings"]]
    assert body["safety_flags"] == ["allergens", "citral"]
    assert body["metrics"]["good_pairs"] == [["jasmine", "sandalwood"]]


def test_clash_from_seed_pairs_is_warning_not_error():
    # seed: lemongrass (top) + citronella (heart) = clash
    r = post(["lemongrass"], ["citronella"], ["vetiver"])
    assert r.status_code == 200
    body = r.json()
    assert body["has_clash"] and body["metrics"]["clash_pairs"] == [["citronella", "lemongrass"]]
    assert any(w["code"] == "clash" and "ฉุน" in w["message_th"] for w in body["warnings"])


def test_errors_are_422_with_reasons():
    r = post(["lemongrass", "lime", "ginger"], ["jasmine"], [])
    assert r.status_code == 422
    found = {e["code"] for e in r.json()["detail"]["errors"]}
    assert found == {"slot_count"}
    r = post(["jasmine"], ["rose"], ["vanilla"])
    assert r.status_code == 422 and r.json()["detail"]["errors"][0]["code"] == "wrong_tier"
    assert post(["durian"], ["rose"], ["vanilla"]).status_code == 422


def test_config_endpoint_matches_engine():
    cfg = client.get("/api/blend/config").json()
    assert cfg["slots"]["base"] == {"min": 1, "max": 1}
    assert cfg["sizes_ml"] == {"trial": 5, "full": 30}
