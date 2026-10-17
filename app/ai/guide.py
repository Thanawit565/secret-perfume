"""Pipeline ของ AI ไกด์ (PRD §8, §19, §22) — โค้ดคุมทุกขั้น LLM ทำแค่สร้างข้อความ

1 precheck (กฎ) -> 2 mask PII -> 3 context (whitelist) -> 4 LLM (fallback chain)
-> 5 ตรวจ citation + คำต้องห้าม (แก้ได้ 1 ครั้ง) -> template ถ้ายังไม่ผ่าน -> 6 บันทึก chat_logs (masked)
"""
import json
import logging
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.ai import templates as T
from app.ai.citations import ANSWER_TYPES, validate_answer
from app.ai.llm import AllModelsFailed, complete_json
from app.ai.precheck import precheck
from app.ai.prompt import build_system_prompt
from app.compliance.claims import asks_brand_imitation, find_forbidden
from app.db import connect
from app.kb import LLM_COLUMNS_SQL, to_llm_context
from app.privacy.masking import mask_pii

log = logging.getLogger("guide")
MAX_HISTORY = 8  # ข้อความล่าสุดที่ส่งเข้าโมเดล — กัน context บวม (บทเรียน: quota มักหมดเพราะขนาดต่อครั้ง)


def _parse(text: str) -> dict | None:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _kb(conn: psycopg.Connection) -> tuple[dict[str, dict], str]:
    rows = conn.execute(f"SELECT {LLM_COLUMNS_SQL} FROM ingredients WHERE is_active").fetchall()
    pairs = conn.execute(
        "SELECT a.slug AS a, b.slug AS b, p.relation, p.note_th FROM ingredient_pairs p "
        "JOIN ingredients a ON a.id = p.a_id JOIN ingredients b ON b.id = p.b_id WHERE a.is_active AND b.is_active"
    ).fetchall()
    version = conn.execute("SELECT version FROM kb_versions ORDER BY published_at DESC, version DESC LIMIT 1").fetchone()
    items = to_llm_context(rows, pairs)
    return {i["slug"]: i for i in items}, (version["version"] if version else "kb-unversioned")


def _log(conn, session_id: UUID, role: str, content: str, answer_type=None, citations=None, kb_version=None, model=None):
    conn.execute(
        "INSERT INTO chat_logs (session_id, role, content_masked, answer_type, citations, kb_version, model) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (session_id, role, mask_pii(content), answer_type, Jsonb(citations) if citations is not None else None, kb_version, model),
    )


def _previous_answer_type(conn, session_id: UUID) -> str | None:
    row = conn.execute(
        "SELECT answer_type FROM chat_logs WHERE session_id = %s AND role = 'assistant' ORDER BY id DESC LIMIT 1", (session_id,)
    ).fetchone()
    return row["answer_type"] if row else None


def _template_answer(answer_type: str, reply: str, **extra) -> dict:
    return {"answer_type": answer_type, "reply_th": reply, "citations": [], "suggestions": [], **extra}


async def answer(session_id: UUID, messages: list[dict], current_blend: dict | None,
                 db: Callable[[], AbstractContextManager[psycopg.Connection]] = connect) -> dict:
    """ห้ามถือ connection ข้ามการรอ LLM (อาจนานหลายสิบวินาที): Neon ตัดทั้ง connection ที่ค้าง transaction
    และ connection ที่ว่างนาน (เจอทั้งสองแบบ 2026-10-17) -> เปิดสั้นๆ ก่อนและหลังเรียกโมเดล"""
    user_raw = messages[-1]["content"]
    with db() as conn:
        kb, kb_version = _kb(conn)
        previous = _previous_answer_type(conn, session_id)
        _log(conn, session_id, "user", user_raw, kb_version=kb_version)

    result, model = await _generate(messages, current_blend, kb, kb_version)

    # dont_know ติดกัน 2 ครั้ง -> เสนอให้ทีมงานติดต่อกลับ (นับด้วยโค้ด §22.3)
    if result["answer_type"] == "dont_know" and previous == "dont_know":
        result["offer_handoff"] = True
        result["reply_th"] = f"{result['reply_th']}\n\n{T.repeated_unknown_offer()}"

    logged_type = result["answer_type"] if result["answer_type"] in ANSWER_TYPES else None  # system_error ไม่ใช่คำตอบ
    with db() as conn:
        _log(conn, session_id, "assistant", result["reply_th"], logged_type, result["citations"], kb_version, model)

    # ชิปอ้างอิงใต้คำตอบ (§19.3)
    result["citations"] = [{**c, "name_th": kb[c["slug"]]["name_th"]} for c in result["citations"] if c.get("slug") in kb]
    result["kb_version"] = kb_version
    return result


async def _generate(messages, current_blend, kb, kb_version) -> tuple[dict, str | None]:
    """ไม่แตะฐานข้อมูล (ช่วงนี้รอ LLM นาน)"""
    user_raw = messages[-1]["content"]

    # 1) กฎก่อน LLM
    pre = precheck(user_raw, kb)
    if pre and pre.kind == "adverse_reaction":
        return _template_answer("handoff", f"{T.ADVERSE_REACTION}\n\n{T.handoff_offer()}",
                                handoff={"reason": "adverse_reaction", "priority": "urgent"}), None
    if pre and pre.kind == "privacy":
        return _template_answer("handoff", T.PRIVACY_REQUEST, handoff={"reason": "privacy", "priority": "normal"}), None
    if pre and pre.kind == "user_request":
        return _template_answer("handoff", T.handoff_offer(), handoff={"reason": "user_request", "priority": "normal"}), None
    if pre and pre.kind == "internal":
        return _template_answer("out_of_scope", T.INTERNAL_REFUSAL), None
    if asks_brand_imitation(user_raw):  # §20.9 ห้ามอ้างว่ากลิ่นเหมือนแบรนด์ — ตัดสินด้วยรายการใน forbidden_claims.yaml
        return _template_answer("out_of_scope", T.BRAND_REFUSAL), None
    if pre and pre.kind == "safety_unverified":
        return _template_answer("dont_know", T.safety_unverified(list(pre.names))), None

    # 2) + 3) mask ทุกข้อความ แล้วประกอบ context จาก whitelist
    history = [{"role": m["role"], "content": mask_pii(m["content"])} for m in messages[-MAX_HISTORY:]]
    if current_blend:  # เหลือเฉพาะ slug ที่มีในคลังจริง — ไม่มีข้อความอื่นจากผู้ใช้หลุดเข้า system prompt
        current_blend = {t: [s for s in current_blend.get(t, []) if s in kb] for t in ("top", "heart", "base")}
    convo = [{"role": "system", "content": build_system_prompt(list(kb.values()), kb_version, current_blend)}, *history]

    model = None
    rejections: list[list[str]] = []  # เหตุผลที่คำตอบถูกตีกลับ — สำหรับ eval/debug ไม่ส่งถึงลูกค้า
    for attempt in range(2):
        try:
            reply = await complete_json(convo)
        except AllModelsFailed as e:
            log.warning("all models failed: %s", e)
            return _template_answer("system_error", T.AI_BUSY, offer_handoff=True), None
        model = reply.model
        data = _parse(reply.text)
        citation_problems = ["คำตอบไม่ใช่ JSON ตามรูปแบบ"] if data is None else validate_answer(data, kb)
        forbidden = [] if data is None else find_forbidden(
            " ".join([str(data.get("reply_th", ""))] + [str(s.get("reason_th", "")) for s in data.get("suggestions") or []]))
        if not citation_problems and not forbidden:
            out = {
                "answer_type": data["answer_type"],
                "reply_th": data["reply_th"],
                "citations": [{"slug": c["slug"], "field": c["field"]} for c in data.get("citations") or []],
                "suggestions": [{"slug": s["slug"], "tier": s["tier"], "reason_th": s.get("reason_th", "")}
                                for s in data.get("suggestions") or []],
            }
            if out["answer_type"] == "handoff":
                # ใช้ template ล้วน ไม่ใช้ข้อความที่โมเดลแต่ง (กันสัญญาเวลาเกิน SLA / คำแนะนำเรื่องอาการที่ไม่ได้ตรวจ — รีวิว 2026-10-17)
                return _template_answer("handoff", T.handoff_offer(), handoff={"reason": "complaint", "priority": "normal"}), model
            if rejections:
                out["debug_rejections"] = rejections
            return out, model
        log.info("answer rejected (attempt %s): %s %s", attempt + 1, citation_problems, forbidden)
        rejections.append(citation_problems + [f"forbidden: {f}" for f in forbidden])
        if attempt == 0:  # ส่งกลับให้โมเดลแก้ 1 ครั้งพร้อมเหตุผล (§19.2 ข้อ 5, §20.9)
            issues = citation_problems + [f"มีข้อความต้องห้าม: {f}" for f in forbidden]
            hints = []
            if any("suggestion" in p for p in citation_problems):
                hints.append("ลบวัตถุดิบที่ไม่ได้ถูกขอออกจาก suggestions หรือเพิ่ม citation ของตัวนั้นเอง")
            if any("เอ่ยถึง" in p for p in citation_problems):
                hints.append("เอาชื่อวัตถุดิบที่ไม่ได้อ้างออกจาก reply_th หรือเพิ่ม citation ของตัวนั้น")
            if forbidden:
                hints.append("ตัดข้อความอ้างสรรพคุณ/เกินจริงออก อธิบายเฉพาะแนวกลิ่น")
            convo = [*convo, {"role": "assistant", "content": reply.text},
                     {"role": "user", "content": "ระบบตรวจคำตอบแล้วไม่ผ่าน: " + "; ".join(issues)
                      + (" — วิธีแก้: " + "; ".join(hints) if hints else "")
                      + " — ตอบใหม่เป็น JSON ตามรูปแบบเดิม ใช้ข้อมูลจาก <kb> เท่านั้น ถ้าอ้างอิงไม่ได้ให้ใช้ dont_know"}]
            continue
        if citation_problems:
            return _template_answer("dont_know", T.DONT_KNOW_CITATION, debug_rejections=rejections), model
        return _template_answer("out_of_scope", T.OUT_OF_SCOPE_CLAIM, debug_rejections=rejections), model
    raise AssertionError("unreachable")
