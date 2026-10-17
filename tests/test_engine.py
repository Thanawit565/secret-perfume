"""Rule engine (PRD §7) — ฟังก์ชันล้วน ทดสอบด้วยคลังสมมติ (ไม่ต้องใช้ DB)"""
import json
import os
import subprocess
import sys
from decimal import Decimal as D

import pytest

from app.engine.config import BlendConfig
from app.engine.rules import BlendError, Ingredient, Pair, evaluate, pair_key


def ing(slug, tier, tone=0, intensity=3, longevity=3, max_pct=None, flags=(), verified=False, active=True):
    return Ingredient(slug=slug, name_th=slug.upper(), note_tier=tier, tone=tone, intensity=intensity, longevity=longevity,
                      safety_flags=tuple(flags), max_pct=None if max_pct is None else D(str(max_pct)),
                      safety_verified=verified, is_active=active)


KB = {i.slug: i for i in [
    ing("t1", "top", tone=-2, intensity=5, longevity=1, flags=["citral"]),
    ing("t2", "top", tone=-1, intensity=3, longevity=2),
    ing("h1", "heart", tone=0, intensity=4, longevity=3, flags=["allergens"]),
    ing("h2", "heart", tone=1, intensity=2, longevity=3),
    ing("b1", "base", tone=2, intensity=2, longevity=5),
    ing("off", "heart", active=False),
]}
PAIRS = {pair_key("t1", "b1"): Pair("good", "เข้ากัน"), pair_key("h1", "t2"): Pair("clash", "ตีกัน")}


def run(sel, kb=KB, pairs=PAIRS, **kw):
    return evaluate(sel, kb, pairs, **kw)


def codes(result):
    return [w["code"] for w in result["warnings"]]


def error_codes(sel, kb=KB):
    with pytest.raises(BlendError) as e:
        run(sel, kb)
    return [x["code"] for x in e.value.errors]


# ---- 1) จำนวนช่อง ----
@pytest.mark.parametrize("sel", [
    {"top": [], "heart": ["h1"], "base": ["b1"]},                 # ขาดกลิ่นต้น
    {"top": ["t1"], "heart": [], "base": ["b1"]},                 # ขาดกลิ่นกลาง
    {"top": ["t1"], "heart": ["h1"], "base": []},                 # ขาดกลิ่นฐาน
    {"top": ["t1", "t2", "t3"], "heart": ["h1"], "base": ["b1"]},  # เกิน
    {"top": ["t1"], "heart": ["h1"], "base": ["b1", "b2"]},       # ฐานได้ตัวเดียว
])
def test_slot_count_errors(sel):
    assert "slot_count" in error_codes(sel)


def test_duplicate_is_error():
    assert "duplicate" in error_codes({"top": ["t1", "t1"], "heart": ["h1"], "base": ["b1"]})


# ---- 2) มีจริง / active / ชั้นถูก ----
def test_unknown_and_inactive_are_errors():
    assert error_codes({"top": ["t1"], "heart": ["nope"], "base": ["b1"]}) == ["unavailable"]
    assert error_codes({"top": ["t1"], "heart": ["off"], "base": ["b1"]}) == ["unavailable"]


def test_wrong_tier_is_error():
    assert error_codes({"top": ["h1"], "heart": ["h2"], "base": ["b1"]}) == ["wrong_tier"]


def test_valid_minimal_and_maximal_blends():
    assert run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]})["ingredients"]
    assert len(run({"top": ["t1", "t2"], "heart": ["h1", "h2"], "base": ["b1"]})["ingredients"]) == 5


# ---- 3) clash ทั้งสองทิศ ----
def test_clash_warning_both_directions():
    r1 = run({"top": ["t2"], "heart": ["h1"], "base": ["b1"]})
    flipped = {pair_key("t2", "h1"): Pair("clash", "ตีกัน"), pair_key("t1", "b1"): Pair("good", "เข้ากัน")}
    r2 = run({"top": ["t2"], "heart": ["h1"], "base": ["b1"]}, pairs=flipped)
    assert "clash" in codes(r1) and r1["has_clash"]
    assert json.dumps(r1, sort_keys=True) == json.dumps(r2, sort_keys=True)
    assert pair_key("h1", "t2") == pair_key("t2", "h1")


def test_no_clash_when_pair_absent():
    assert not run({"top": ["t1"], "heart": ["h2"], "base": ["b1"]})["has_clash"]


# ---- 4) max_pct (% ในขวด) ----
def test_proportions_without_caps_sum_to_100():
    r = run({"top": ["t1", "t2"], "heart": ["h1", "h2"], "base": ["b1"]})
    pct = {i["slug"]: D(str(i["pct"])) for i in r["ingredients"]}
    # top 25% x 15% / 2 = 1.875 · heart 45% x 15% / 2 = 3.375 · base 30% x 15% = 4.5
    assert pct == {"t1": D("1.875"), "t2": D("1.875"), "h1": D("3.375"), "h2": D("3.375"), "b1": D("4.5")}
    assert D(str(r["concentrate_pct"])) == 15
    assert sum(pct.values()) + D(str(r["alcohol_pct"])) == 100


def test_cap_redistributes_within_same_tier():
    kb = {**KB, "h1": ing("h1", "heart", max_pct=1.0)}
    r = run({"top": ["t1"], "heart": ["h1", "h2"], "base": ["b1"]}, kb=kb)
    pct = {i["slug"]: D(str(i["pct"])) for i in r["ingredients"]}
    assert pct["h1"] == D("1.0")
    assert pct["h2"] == D("5.75")             # 3.375 + (3.375 - 1.0)
    assert pct["h1"] + pct["h2"] == D("6.75")  # ชั้นกลางรวมเท่าเดิม
    assert D(str(r["concentrate_pct"])) == 15  # ไม่มีส่วนไหนกลายเป็นแอลกอฮอล์
    w = next(w for w in r["warnings"] if w["code"] == "max_pct_capped")
    assert w["redistributed_to"] == ["h2"] and w["to_alcohol_pct"] == 0


def test_cap_alone_in_tier_goes_to_alcohol_not_other_tiers():
    kb = {**KB, "b1": ing("b1", "base", tone=2, longevity=5, max_pct=0.5)}
    r = run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]}, kb=kb)
    pct = {i["slug"]: D(str(i["pct"])) for i in r["ingredients"]}
    assert pct == {"t1": D("3.75"), "h1": D("6.75"), "b1": D("0.5")}  # ชั้นอื่นไม่เปลี่ยน
    assert D(str(r["concentrate_pct"])) == D("11")
    assert D(str(r["alcohol_pct"])) == D("89")
    w = next(w for w in r["warnings"] if w["code"] == "max_pct_capped")
    assert w["redistributed_to"] == [] and w["to_alcohol_pct"] == 4


def test_cap_cascade_when_receiver_also_hits_cap():
    kb = {**KB, "h1": ing("h1", "heart", max_pct=1.0), "h2": ing("h2", "heart", max_pct=4.0)}
    r = run({"top": ["t1"], "heart": ["h1", "h2"], "base": ["b1"]}, kb=kb)
    pct = {i["slug"]: D(str(i["pct"])) for i in r["ingredients"]}
    assert pct["h1"] == D("1.0") and pct["h2"] == D("4.0")
    assert D(str(r["alcohol_pct"])) == 100 - (D("3.75") + 5 + D("4.5"))  # 1.75 จากชั้นกลางกลายเป็นแอลกอฮอล์
    assert sorted(w["slug"] for w in r["warnings"] if w["code"] == "max_pct_capped") == ["h1", "h2"]


def test_null_max_pct_is_not_silently_unlimited():
    r = run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]})
    assert "max_pct_capped" not in codes(r)
    assert "safety_unverified" in codes(r)  # ผ่าน แต่ต้องมีป้าย (§7.3 ข้อ 5)


# ---- 5) + 6) safety ----
def test_safety_unverified_lists_only_unverified():
    kb = {**KB, "b1": ing("b1", "base", verified=True)}
    r = run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]}, kb=kb)
    w = next(w for w in r["warnings"] if w["code"] == "safety_unverified")
    assert w["slugs"] == ["h1", "t1"]


def test_all_verified_has_no_unverified_warning():
    kb = {s: ing(s, i.note_tier, verified=True) for s, i in KB.items() if i.is_active}
    assert "safety_unverified" not in codes(run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]}, kb=kb))


def test_safety_flags_union_sorted_unique():
    kb = {**KB, "b1": ing("b1", "base", flags=["citral", "eugenol"])}
    r = run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]}, kb=kb)
    assert r["safety_flags"] == ["allergens", "citral", "eugenol"]


# ---- metrics ----
def test_metrics_weighted_and_tone_label():
    r = run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]})
    m = r["metrics"]
    # tone = (3.75*-2 + 6.75*0 + 4.5*2) / 15 = 0.1 -> กลาง
    assert m["tone"] == 0.1 and m["tone_label"] == "neutral"
    # intensity = (3.75*5 + 6.75*4 + 4.5*2) / 15 = 3.65
    assert m["intensity"] == 3.65
    # longevity: base x1.5 -> น้ำหนัก 3.75, 6.75, 6.75 -> (3.75*1 + 6.75*3 + 6.75*5) / 17.25 = 3.3478 -> 3.35
    assert m["longevity"] == 3.35


@pytest.mark.parametrize("tones,label", [((-2, -1, -1), "cool"), ((2, 1, 1), "warm"), ((0, 0, 0), "neutral")])
def test_tone_labels(tones, label):
    kb = {"a": ing("a", "top", tone=tones[0]), "b": ing("b", "heart", tone=tones[1]), "c": ing("c", "base", tone=tones[2])}
    assert run({"top": ["a"], "heart": ["b"], "base": ["c"]}, kb=kb, pairs={})["metrics"]["tone_label"] == label


def test_tone_threshold_boundary_is_neutral():
    # ค่าเฉลี่ยพอดี -0.5 / +0.5 ยังเป็น "กลาง" (เกณฑ์คือ < -0.5 และ > +0.5)
    cfg = BlendConfig()
    kb = {"a": ing("a", "top", tone=-2), "b": ing("b", "heart", tone=0), "c": ing("c", "base", tone=0)}
    r = run({"top": ["a"], "heart": ["b"], "base": ["c"]}, kb=kb, pairs={}, cfg=cfg)
    assert r["metrics"]["tone"] == -0.5 and r["metrics"]["tone_label"] == "neutral"


def test_harmony_stars():
    assert run({"top": ["t1"], "heart": ["h2"], "base": ["b1"]})["metrics"]["harmony_stars"] == 4  # good 1
    assert run({"top": ["t2"], "heart": ["h1"], "base": ["b1"]})["metrics"]["harmony_stars"] == 2  # clash 1
    assert run({"top": ["t2"], "heart": ["h2"], "base": ["b1"]})["metrics"]["harmony_stars"] == 3  # ไม่มีข้อมูล
    many_clash = {pair_key("t1", "h1"): Pair("clash", None), pair_key("t1", "b1"): Pair("clash", None),
                  pair_key("h1", "b1"): Pair("clash", None)}
    assert run({"top": ["t1"], "heart": ["h1"], "base": ["b1"]}, pairs=many_clash)["metrics"]["harmony_stars"] == 1


def test_size_ml_sums_exactly():
    for size in (5, 30):
        r = run({"top": ["t1", "t2"], "heart": ["h1", "h2"], "base": ["b1"]}, size_ml=size)
        assert sum(D(str(i["ml"])) for i in r["ingredients"]) + D(str(r["alcohol_ml"])) == size


# ---- determinism ----
def test_input_order_does_not_matter():
    a = run({"top": ["t1", "t2"], "heart": ["h1", "h2"], "base": ["b1"]})
    b = run({"base": ["b1"], "heart": ["h2", "h1"], "top": ["t2", "t1"]})
    assert json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


SCRIPT = """
import json, sys
sys.path.insert(0, %r)
from tests.test_engine import run, KB, ing
kb = {**KB, "h1": ing("h1", "heart", max_pct=1.0)}
print(json.dumps(run({"top": ["t2", "t1"], "heart": ["h2", "h1"], "base": ["b1"]}, kb=kb, size_ml=30), ensure_ascii=False))
"""


def test_byte_identical_across_processes_and_hash_seeds():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    outs = []
    for seed in ("1", "2", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONIOENCODING": "utf-8"}
        p = subprocess.run([sys.executable, "-c", SCRIPT % root], capture_output=True, env=env, cwd=root, timeout=60)
        assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
        outs.append(p.stdout)
    assert outs[0] and outs[0] == outs[1] == outs[2]
