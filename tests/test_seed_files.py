"""ตรวจไฟล์ seed ตาม DoD M1 (ไม่ต้องใช้ฐานข้อมูล)"""
import json
from pathlib import Path

from app.kb import FAMILIES

SEED = Path(__file__).resolve().parents[1] / "seed"
ingredients = json.loads((SEED / "ingredients.json").read_text(encoding="utf-8"))
pairs = json.loads((SEED / "pairs.json").read_text(encoding="utf-8"))
slugs = {i["slug"] for i in ingredients}


def test_at_least_25_ingredients_unique_slug():
    assert len(ingredients) >= 25
    assert len(slugs) == len(ingredients)


def test_every_tier_has_choices():
    for tier in ("top", "heart", "base"):
        assert sum(i["note_tier"] == tier for i in ingredients) >= 3


def test_at_least_20_pairs_with_both_relations():
    assert len(pairs) >= 20
    assert sum(p["relation"] == "good" for p in pairs) >= 8
    assert sum(p["relation"] == "clash" for p in pairs) >= 8


def test_pairs_reference_existing_slugs_and_no_duplicates():
    seen = set()
    for p in pairs:
        assert p["a"] in slugs and p["b"] in slugs and p["a"] != p["b"]
        key = frozenset((p["a"], p["b"]))
        assert key not in seen, key
        seen.add(key)


def test_families_are_known():
    for i in ingredients:
        assert set(i["family"].split("/")) <= set(FAMILIES), i["slug"]


def test_no_guessed_safety_data():
    # CLAUDE.md: ห้ามเดา max_pct / safety_verified จนกว่าจะมีแหล่งที่มา
    for i in ingredients:
        assert i["safety_verified"] is False, i["slug"]
        assert i["max_pct"] is None, i["slug"]
