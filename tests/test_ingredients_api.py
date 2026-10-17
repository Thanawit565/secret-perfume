"""F1 API กับฐานข้อมูลจริง (Neon dev) — ข้ามถ้าไม่มี DATABASE_URL

ต้องโหลด seed ก่อน: python -m app.scripts.load_seed
"""
import json

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import connect
from app.main import app

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")
client = TestClient(app)


def test_list_returns_all_active_in_tier_order():
    body = client.get("/api/ingredients").json()
    assert body["count"] >= 25
    tiers = [i["note_tier"] for i in body["items"]]
    assert tiers == sorted(tiers, key=["top", "heart", "base"].index)


@pytest.mark.parametrize("params,check", [
    ({"tier": "base"}, lambda i: i["note_tier"] == "base"),
    ({"family": "citrus"}, lambda i: "citrus" in i["family"].split("/")),
    ({"tone": "cool"}, lambda i: i["tone"] < 0),
    ({"tone": "warm"}, lambda i: i["tone"] > 0),
    ({"tone": "neutral"}, lambda i: i["tone"] == 0),
    ({"tier": "top", "tone": "warm"}, lambda i: i["note_tier"] == "top" and i["tone"] > 0),
])
def test_filters_return_only_matching_and_not_empty(params, check):
    items = client.get("/api/ingredients", params=params).json()["items"]
    assert items, f"ตัวกรอง {params} ได้ผลว่าง — เทสต์นี้จะไม่พิสูจน์อะไรถ้าว่าง"
    assert all(check(i) for i in items)


def test_family_filter_matches_whole_part_not_substring():
    # 'wood' ไม่ใช่กลุ่ม -> 422 (กันการจับแบบ substring ของ woody)
    assert client.get("/api/ingredients", params={"family": "wood"}).status_code == 422


def test_detail_shows_pairs_from_both_directions():
    a = client.get("/api/ingredients/lemongrass").json()
    b = client.get("/api/ingredients/ginger").json()
    assert {"slug": "ginger", "relation": "good"}.items() <= next(p for p in a["pairs"] if p["slug"] == "ginger").items()
    assert any(p["slug"] == "lemongrass" and p["relation"] == "good" for p in b["pairs"])


def test_unknown_slug_404():
    assert client.get("/api/ingredients/durian").status_code == 404


def test_internal_note_never_leaves_api():
    # ตัวควบคุมบวก: ข้อความนี้ต้องมีอยู่ใน internal_note จริง ไม่งั้นเทสต์ไม่ได้ตรวจอะไร
    with connect() as conn:
        note = conn.execute("SELECT internal_note FROM ingredients WHERE slug = 'lemongrass'").fetchone()["internal_note"]
    assert note and "รอนักปรุงตรวจ" in note

    for path in ["/api/ingredients", "/api/ingredients/lemongrass"]:
        text = json.dumps(client.get(path).json(), ensure_ascii=False)
        assert "internal_note" not in text
        assert "รอนักปรุงตรวจ" not in text
        assert "embedding" not in text and "verified_by" not in text
