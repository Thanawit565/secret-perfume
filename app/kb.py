"""ฟิลด์สาธารณะของคลังวัตถุดิบ — จุดเดียวที่กำหนดว่าอะไรออกนอกระบบได้ (PRD §21.3)

ใช้กับ API สาธารณะ และ (M3) to_llm_context() — เป็น whitelist: ฟิลด์ใหม่ในตารางจะไม่หลุดออกไปเองจนกว่าจะเพิ่มที่นี่
ห้ามเพิ่ม: internal_note, embedding, verified_by (ชื่อบุคคล)
"""

PUBLIC_FIELDS: tuple[str, ...] = (
    "slug", "name_th", "name_en", "note_tier", "family", "tone", "intensity", "longevity",
    "description_th", "plant_info_th", "safety_flags", "max_pct", "safety_verified",
    "source_ref", "source_url", "verified_at",
)

PUBLIC_COLUMNS_SQL = ", ".join(PUBLIC_FIELDS)

# ฟิลด์ที่ส่งเข้า LLM (§8.5, §21.3) — whitelist แยก: ไม่ต้องมีที่มาของข้อมูล/วันที่ตรวจในพรอมต์
LLM_FIELDS: tuple[str, ...] = (
    "slug", "name_th", "name_en", "note_tier", "family", "tone", "intensity", "longevity",
    "description_th", "plant_info_th", "safety_flags", "safety_verified", "max_pct",
)
LLM_COLUMNS_SQL = ", ".join(LLM_FIELDS)


def to_llm_context(rows: list[dict], pairs: list[dict] | None = None) -> list[dict]:
    """จุดเดียวที่ประกอบข้อมูลคลังส่งให้ LLM — ใช้ whitelist เสมอ (ฟิลด์ใหม่ไม่หลุดเข้าไปเอง)

    pairs: แถว {a, b, relation, note_th} (slug) -> แนบเป็นฟิลด์ `pairs` ของทั้งสองฝั่ง (อ้างอิงได้ด้วย field "pairs")
    """
    names = {r["slug"]: r["name_th"] for r in rows}
    linked: dict[str, list[dict]] = {s: [] for s in names}
    for p in pairs or []:
        if p["a"] in names and p["b"] in names:
            for me, other in ((p["a"], p["b"]), (p["b"], p["a"])):
                linked[me].append({"with": other, "with_name_th": names[other], "relation": p["relation"], "note_th": p["note_th"]})
    out = []
    for r in sorted(rows, key=lambda r: r["slug"]):
        item = {k: r.get(k) for k in LLM_FIELDS}
        if item["max_pct"] is not None:
            item["max_pct"] = float(item["max_pct"])
        item["safety_flags"] = list(item["safety_flags"] or [])
        item["pairs"] = sorted(linked[r["slug"]], key=lambda x: x["with"])
        out.append(item)
    return out

FAMILIES: tuple[str, ...] = ("citrus", "floral", "green", "herbal", "spicy", "woody", "resin", "sweet", "earthy")
TIERS: tuple[str, ...] = ("top", "heart", "base")


def tone_label(tone: int) -> str:
    """ป้ายโทนสำหรับกรอง/แสดงผลรายวัตถุดิบ (ป้ายของทั้งสูตรคำนวณใน rule engine M2)"""
    return "cool" if tone < 0 else "warm" if tone > 0 else "neutral"


def public(row: dict) -> dict:
    out = {k: row[k] for k in PUBLIC_FIELDS}
    if out["max_pct"] is not None:
        out["max_pct"] = float(out["max_pct"])
    if out["verified_at"] is not None:
        out["verified_at"] = out["verified_at"].isoformat()
    out["tone_label"] = tone_label(out["tone"])
    return out
