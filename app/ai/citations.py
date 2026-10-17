"""ตรวจคำตอบ AI ด้วยโค้ด (PRD §19.2) — ไม่ให้ LLM ตัดสินเอง

kb = ข้อมูลจาก to_llm_context() (เฉพาะวัตถุดิบ active) — field ที่อ้างได้คือฟิลด์ใน LLM_FIELDS ที่มีค่าไม่ว่าง
"""
from app.kb import LLM_FIELDS

ANSWER_TYPES = ("answered", "dont_know", "out_of_scope", "handoff")
CITABLE_FIELDS = tuple(f for f in LLM_FIELDS if f != "slug") + ("pairs",)


def _empty(v) -> bool:
    return v is None or v == "" or v == []


def validate_answer(ans: dict, kb: dict[str, dict]) -> list[str]:
    """คืนรายการปัญหา (ว่าง = ผ่าน)"""
    problems: list[str] = []
    at = ans.get("answer_type")
    if at not in ANSWER_TYPES:
        problems.append(f"answer_type '{at}' ไม่อยู่ใน {list(ANSWER_TYPES)}")
    reply = ans.get("reply_th")
    if not isinstance(reply, str) or not reply.strip():
        problems.append("reply_th ว่าง")
        reply = ""
    citations = ans.get("citations") or []
    suggestions = ans.get("suggestions") or []
    if not isinstance(citations, list) or not isinstance(suggestions, list):
        return problems + ["citations/suggestions ต้องเป็น list"]

    cited: set[str] = set()
    for c in citations:
        slug, field = (c or {}).get("slug"), (c or {}).get("field")
        if slug not in kb:
            problems.append(f"citation อ้าง slug ที่ไม่มีในคลัง: {slug}")
            continue
        if field not in CITABLE_FIELDS:
            problems.append(f"citation field ไม่ใช่ฟิลด์สาธารณะ: {slug}.{field}")
            continue
        if _empty(kb[slug].get(field)):
            problems.append(f"citation อ้างฟิลด์ที่ไม่มีข้อมูล: {slug}.{field}")
            continue
        cited.add(slug)

    # ชื่อวัตถุดิบที่เอ่ยใน reply ต้องถูกอ้าง — จับชื่อยาวก่อน กัน "ตะไคร้" ไปชนใน "ตะไคร้หอม"
    # ยกเว้น: ชื่อนั้นอยู่ในข้อความของวัตถุดิบที่อ้างแล้ว (เช่น ตะไคร้ "คล้ายเปลือกมะนาว" = คำจากแหล่งของตะไคร้เอง)
    cited_text = " ".join(
        " ".join([str(kb[s].get("description_th") or ""), str(kb[s].get("plant_info_th") or "")]
                 + [f"{p['with_name_th']} {p.get('note_th') or ''}" for p in kb[s].get("pairs") or []])
        for s in cited
    )
    remaining = reply
    for slug, item in sorted(kb.items(), key=lambda kv: -len(kv[1]["name_th"])):
        name = item["name_th"]
        if name and name in remaining:
            remaining = remaining.replace(name, " ")
            if slug not in cited and name not in cited_text:
                problems.append(f"เอ่ยถึง {name} แต่ไม่มี citation")

    for s in suggestions:
        slug, tier = (s or {}).get("slug"), (s or {}).get("tier")
        if slug not in kb:
            problems.append(f"suggestion นอกคลัง: {slug}")
            continue
        if tier != kb[slug]["note_tier"]:
            problems.append(f"suggestion {slug} ชั้นไม่ตรง ({tier} ≠ {kb[slug]['note_tier']})")
        if slug not in cited:
            problems.append(f"suggestion {slug} ไม่อยู่ใน citations")

    if at == "answered" and not cited:
        problems.append("answered แต่ไม่มี citation ที่ถูกต้อง")
    return problems
