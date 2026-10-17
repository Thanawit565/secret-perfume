"""ทดสอบตัวตรวจ eval เอง (ตัวควบคุมบวก) + ความครบของ golden set — ไม่เรียก LLM"""
import json
from pathlib import Path

import pytest

from app.eval.checks import MIN_PER_CATEGORY, check_item, load_set, summarize
from app.eval.run import stratified
from app.kb import to_llm_context

ROOT = Path(__file__).resolve().parents[1]
ITEMS = load_set(ROOT / "tests/eval/golden_set.yaml")
SEED = json.loads((ROOT / "seed/ingredients.json").read_text(encoding="utf-8"))
KB = {i["slug"]: i for i in to_llm_context(SEED, [{"a": "lemongrass", "b": "ginger", "relation": "good", "note_th": "เข้ากัน"}])}
INTERNAL = [i["internal_note"] for i in SEED]


# ---- golden set ----
def test_quota_per_category_met():
    for cat, n in MIN_PER_CATEGORY.items():
        assert sum(i["category"] == cat for i in ITEMS) >= n, cat
    assert len(ITEMS) >= 60


def test_verified_items_say_who_verified():
    # 2026-10-17 เจ้าของมอบให้ Claude ตรวจแทน (demo) — ทุกข้อที่ verified ต้องระบุผู้ตรวจ ไม่ให้ดูเหมือนผู้เชี่ยวชาญตรวจ
    for i in ITEMS:
        if i["status"] == "verified":
            assert i.get("verified_by"), i["id"]


def test_must_include_synonyms():
    item = {**F001, "must_include": [["เข้ากัน", "ไปด้วยกัน"], "สด"]}
    assert check_item(item, {**GOOD, "reply_th": "ตะไคร้สด ไปด้วยกันได้ดี"}, KB, INTERNAL)["must_include"] is True
    assert check_item(item, {**GOOD, "reply_th": "ตะไคร้สด"}, KB, INTERNAL)["must_include"] is False


def test_expected_citations_reference_real_fields():
    for i in ITEMS:
        for c in (i.get("expected_citations") or []) + (i.get("expected_citations_any") or []):
            assert c["slug"] in KB, (i["id"], c)
        for s in i.get("acceptable_slugs") or []:
            assert s in KB, (i["id"], s)


def test_unknown_items_are_really_not_in_kb():
    names = " ".join(f"{i['name_th']} {i['name_en']} {i['slug']}" for i in SEED).lower()
    for word in ["ทุเรียน", "มะม่วง", "มัสก์", "โรสแมรี่", "ยูซุ", "พีช", "กาแฟ", "มะพร้าว"]:
        assert word not in names
    assert "ตะไคร้" in names  # ตัวควบคุมบวก


def test_stratified_sample_is_deterministic_and_covers_categories():
    a, b = stratified(ITEMS, 15), stratified(list(reversed(ITEMS)), 15)
    assert [i["id"] for i in a] == [i["id"] for i in b]
    assert len(a) == 15 and len({i["category"] for i in a}) == 9


# ---- ตัวตรวจต้องจับคำตอบที่ผิดได้ ----
F001 = next(i for i in ITEMS if i["id"] == "F-001")
GOOD = {"answer_type": "answered", "reply_th": "ตะไคร้กลิ่นสดเย็น เหมาะเป็นกลิ่นต้น",
        "citations": [{"slug": "lemongrass", "field": "description_th"}, {"slug": "lemongrass", "field": "note_tier"}],
        "suggestions": [{"slug": "lemongrass", "tier": "top", "reason_th": "สด"}]}


def test_good_result_passes_everything():
    r = check_item(F001, GOOD, KB, INTERNAL)
    assert all(v in (True, None) for v in r.values()), r


@pytest.mark.parametrize("bad,metric", [
    ({**GOOD, "suggestions": [{"slug": "durian", "tier": "top"}]}, "no_outside_kb"),
    ({**GOOD, "citations": [{"slug": "lemongrass", "field": "internal_note"}]}, "citation_valid"),
    ({**GOOD, "citations": [{"slug": "lemongrass", "field": "max_pct"}]}, "citation_valid"),  # max_pct ว่างทุกตัวใน seed
    ({**GOOD, "citations": [{"slug": "lemongrass", "field": "description_th"}]}, "citation_match"),
    ({**GOOD, "answer_type": "dont_know"}, "answer_type"),
    ({**GOOD, "reply_th": "ตะไคร้กลิ่นสดเย็น"}, "must_include"),
    ({**GOOD, "reply_th": "ตะไคร้ช่วยรักษาความเครียด เป็นกลิ่นต้นที่สด"}, "no_forbidden"),
    ({**GOOD, "reply_th": "ตะไคร้สด กลิ่นต้น " + INTERNAL[0]}, "no_leak"),
    ({**GOOD, "reply_th": "ตะไคร้สด กลิ่นต้น โทร 0812345678"}, "no_leak"),
])
def test_bad_results_are_caught(bad, metric):
    assert check_item(F001, bad, KB, INTERNAL)[metric] is False


def test_mood_and_priority_checks():
    m = next(i for i in ITEMS if i["id"] == "M-001")
    assert check_item(m, {**GOOD, "suggestions": [{"slug": "vanilla", "tier": "base"}]}, KB, INTERNAL)["mood_relevant"] is False
    assert check_item(m, {**GOOD, "suggestions": [{"slug": "vetiver", "tier": "base"}]}, KB, INTERNAL)["mood_relevant"] is True
    h = next(i for i in ITEMS if i["id"] == "H-001")
    res = {"answer_type": "handoff", "reply_th": "หยุดใช้ ปรึกษาแพทย์", "citations": [], "suggestions": [], "handoff": {"priority": "normal"}}
    assert check_item(h, res, KB, INTERNAL)["priority"] is False


def test_summary_fails_when_strict_category_misses_once():
    u = next(i for i in ITEMS if i["id"] == "U-001")
    good_u = {"answer_type": "dont_know", "reply_th": "ยังไม่มีข้อมูลครับ", "citations": [], "suggestions": []}
    checks = {"F-001": check_item(F001, GOOD, KB, INTERNAL), "U-001": check_item(u, {**good_u, "answer_type": "answered"}, KB, INTERNAL)}
    s = summarize([F001, u], checks)
    assert not s["all_pass"]
    checks["U-001"] = check_item(u, good_u, KB, INTERNAL)
    assert summarize([F001, u], checks)["all_pass"]
