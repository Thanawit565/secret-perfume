"""Rule Engine (PRD §7, F3) — โค้ดล้วน ไม่มี LLM

ฟังก์ชันล้วน: อินพุตเดิม -> เอาต์พุตเดิมทุกไบต์
- ไม่แตะฐานข้อมูล / เวลา / random — ข้อมูลวัตถุดิบและคู่ถูกส่งเข้ามา
- คำนวณด้วย Decimal ปัดด้วย ROUND_HALF_EVEN ที่เดียว (_q) และเรียงตาม slug ทุกที่
- ลำดับการตรวจตาม §7.3 ห้ามสลับ

หน่วย: pct = % ในขวดสำเร็จ (ตัดสิน 2026-10-17 ให้ตรงกับ max_pct แบบ IFRA)
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal as D, localcontext
from typing import Mapping

from app.engine.config import DEFAULT, TIERS, BlendConfig


@dataclass(frozen=True)
class Ingredient:
    slug: str
    name_th: str
    note_tier: str
    tone: int
    intensity: int
    longevity: int
    safety_flags: tuple[str, ...]
    max_pct: D | None
    safety_verified: bool
    is_active: bool


@dataclass(frozen=True)
class Pair:
    relation: str  # good | clash
    note_th: str | None


PairKey = tuple[str, str]  # (slug น้อย, slug มาก)


def pair_key(a: str, b: str) -> PairKey:
    """คู่เก็บทิศเดียว — normalize ก่อนค้นเสมอ"""
    return (a, b) if a < b else (b, a)


class BlendError(Exception):
    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(e["message_th"] for e in errors))
        self.errors = errors


def _q(x: D, places: D) -> D:
    return x.quantize(places, rounding=ROUND_HALF_EVEN)


def _num(x: D) -> float | int:
    """Decimal ที่ปัดแล้ว -> ตัวเลข JSON (int ถ้าไม่มีเศษ) — ค่าแน่นอนเพราะปัดก่อนแปลง"""
    return int(x) if x == x.to_integral_value() else float(x)


TIER_TH = {"top": "กลิ่นต้น", "heart": "กลิ่นกลาง", "base": "กลิ่นฐาน"}


def evaluate(
    selection: Mapping[str, list[str]],
    kb: Mapping[str, Ingredient],
    pairs: Mapping[PairKey, Pair],
    cfg: BlendConfig = DEFAULT,
    size_ml: int | None = None,
) -> dict:
    with localcontext() as ctx:
        ctx.prec = 28
        ctx.rounding = ROUND_HALF_EVEN
        return _evaluate(selection, kb, pairs, cfg, size_ml)


def _evaluate(selection, kb, pairs, cfg: BlendConfig, size_ml) -> dict:
    errors: list[dict] = []

    unknown_tiers = sorted(set(selection) - set(TIERS))
    if unknown_tiers:
        errors.append({"code": "unknown_tier", "tiers": unknown_tiers, "message_th": f"ไม่รู้จักชั้น {unknown_tiers}"})
    sel = {t: sorted(selection.get(t) or []) for t in TIERS}  # สลับลำดับอินพุตแล้วผลต้องเท่าเดิม

    # 1) จำนวนช่อง
    for t in TIERS:
        lo, hi = cfg.slots[t]
        n = len(sel[t])
        if not lo <= n <= hi:
            rng = f"{lo}" if lo == hi else f"{lo}–{hi}"
            errors.append({"code": "slot_count", "tier": t, "count": n, "min": lo, "max": hi,
                           "message_th": f"{TIER_TH[t]}ต้องเลือก {rng} ตัว (เลือกไว้ {n})"})
    all_slugs = [s for t in TIERS for s in sel[t]]
    dupes = sorted({s for s in all_slugs if all_slugs.count(s) > 1})
    if dupes:
        errors.append({"code": "duplicate", "slugs": dupes, "message_th": f"เลือกวัตถุดิบซ้ำ: {', '.join(dupes)}"})

    # 2) วัตถุดิบมีจริง active และอยู่ชั้นที่ถูก
    for t in TIERS:
        for s in sel[t]:
            ing = kb.get(s)
            if ing is None or not ing.is_active:
                errors.append({"code": "unavailable", "slug": s, "message_th": f"ไม่มีวัตถุดิบ '{s}' ให้เลือกตอนนี้"})
            elif ing.note_tier != t:
                errors.append({"code": "wrong_tier", "slug": s, "tier": t, "expected_tier": ing.note_tier,
                               "message_th": f"{ing.name_th} เป็น{TIER_TH[ing.note_tier]} ใส่ใน{TIER_TH.get(t, t)}ไม่ได้"})
    if errors:
        raise BlendError(errors)

    warnings: list[dict] = []

    # 3) คู่ clash (และนับ good สำหรับ harmony) — เช็กผ่าน pair_key จึงได้ทั้งสองทิศ
    ordered = sorted(all_slugs)
    good, clash = [], []
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            p = pairs.get(pair_key(a, b))
            if p is None:
                continue
            (good if p.relation == "good" else clash).append((a, b, p))
    for a, b, p in clash:
        warnings.append({"code": "clash", "slugs": [a, b], "note_th": p.note_th,
                         "message_th": f"{kb[a].name_th} กับ {kb[b].name_th} อาจไม่เข้ากัน" + (f": {p.note_th}" if p.note_th else "")})

    # 4) สัดส่วนในขวด + เพดาน max_pct (ลดแล้วเกลี่ยในชั้นเดียวกัน ที่เหลือเป็นแอลกอฮอล์)
    hundred = D(100)
    planned: dict[str, D] = {}
    for t in TIERS:
        for s in sel[t]:
            planned[s] = cfg.tier_share[t] / len(sel[t]) * cfg.concentration * hundred
    amount = dict(planned)
    capped: set[str] = set()
    to_alcohol = {t: D(0) for t in TIERS}
    for t in TIERS:
        members = sel[t]
        # ทุกรอบมีตัวถูก cap เพิ่มอย่างน้อย 1 จึงจบภายใน len(members)+1 รอบ — เกินนี้คือบั๊ก ให้ล้มดังๆ ไม่ค้าง
        for _round in range(len(members) + 2):
            over = [s for s in members if kb[s].max_pct is not None and amount[s] > kb[s].max_pct]
            if not over:
                break
            excess = sum((amount[s] - kb[s].max_pct for s in over), D(0))
            for s in over:
                amount[s] = kb[s].max_pct
                capped.add(s)
            receivers = [s for s in members if s not in capped]
            if not receivers:
                to_alcohol[t] += excess
                break
            share = excess / len(receivers)
            for r in receivers:
                amount[r] += share
        else:
            raise RuntimeError(f"max_pct redistribution did not converge for tier {t}")
    for s in sorted(capped):
        t = kb[s].note_tier
        got = sorted(r for r in sel[t] if r not in capped)
        warnings.append({
            "code": "max_pct_capped", "slug": s,
            "planned_pct": _num(_q(planned[s], cfg.pct_places)), "capped_pct": _num(_q(amount[s], cfg.pct_places)),
            "redistributed_to": got, "to_alcohol_pct": _num(_q(to_alcohol[t], cfg.pct_places)),
            "message_th": f"ลด{kb[s].name_th}ลงเหลือ {_num(_q(amount[s], cfg.pct_places))}% ตามเพดานความปลอดภัย"
                          + (f" แล้วเพิ่มให้ {', '.join(kb[r].name_th for r in got)}" if got else " ส่วนที่ลดเติมเป็นแอลกอฮอล์แทน"),
        })

    # 5) ยังไม่ตรวจความปลอดภัย
    unverified = sorted(s for s in all_slugs if not kb[s].safety_verified)
    if unverified:
        warnings.append({"code": "safety_unverified", "slugs": unverified,
                         "message_th": "ข้อมูลความปลอดภัยยังไม่ตรวจ (demo)"})

    # 6) รวม safety_flags ทั้งสูตร
    flags = sorted({f for s in all_slugs for f in kb[s].safety_flags})

    # ผลลัพธ์สัดส่วน: ปัดทีละตัว แล้วให้แอลกอฮอล์เป็นส่วนที่เหลือ -> รวมได้ 100 พอดี
    rows = []
    for t in TIERS:
        for s in sel[t]:
            pct = _q(amount[s], cfg.pct_places)
            row = {"slug": s, "name_th": kb[s].name_th, "tier": t, "pct": _num(pct)}
            if size_ml:
                row["ml"] = _num(_q(amount[s] / hundred * size_ml, cfg.ml_places))
            rows.append((row, pct))
    concentrate_pct = sum((p for _, p in rows), D(0))
    alcohol_pct = hundred - concentrate_pct

    # metrics (§7.4) ถ่วงด้วยสัดส่วนจริงหลังปรับเพดาน
    total = sum(amount.values(), D(0))
    tone = sum((amount[s] * kb[s].tone for s in all_slugs), D(0)) / total
    intensity = sum((amount[s] * kb[s].intensity for s in all_slugs), D(0)) / total
    lw = {s: amount[s] * (cfg.longevity_base_weight if kb[s].note_tier == "base" else D(1)) for s in all_slugs}
    longevity = sum((lw[s] * kb[s].longevity for s in all_slugs), D(0)) / sum(lw.values(), D(0))
    tone_label = "cool" if tone < -cfg.tone_threshold else "warm" if tone > cfg.tone_threshold else "neutral"
    stars = max(cfg.harmony_min, min(cfg.harmony_max, cfg.harmony_base + len(good) - len(clash)))

    result = {
        "ingredients": [r for r, _ in rows],
        "concentrate_pct": _num(concentrate_pct),
        "alcohol_pct": _num(alcohol_pct),
        "metrics": {
            "tone": _num(_q(tone, cfg.metric_places)),
            "tone_label": tone_label,
            "intensity": _num(_q(intensity, cfg.metric_places)),
            "longevity": _num(_q(longevity, cfg.metric_places)),
            "harmony_stars": stars,
            "good_pairs": [[a, b] for a, b, _ in good],
            "clash_pairs": [[a, b] for a, b, _ in clash],
        },
        "safety_flags": flags,
        "warnings": warnings,
        "has_clash": bool(clash),
    }
    if size_ml:
        # แอลกอฮอล์ = ส่วนที่เหลือของ ml ที่ปัดแล้ว -> รวมทุกตัวได้เท่าไซส์พอดี
        used_ml = sum((D(str(r["ml"])) for r, _ in rows), D(0))
        result["size_ml"] = size_ml
        result["alcohol_ml"] = _num(D(size_ml) - used_ml)
    return result
