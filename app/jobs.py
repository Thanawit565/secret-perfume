"""arq jobs (PRD §10) — ทุก job idempotent: รันซ้ำแล้วผลไม่เพี้ยน (มี retry)

ห้ามถือ connection ฐานข้อมูลข้ามการรอ LLM / เครือข่าย (บทเรียน M3: Neon ตัด connection ที่ค้าง)
"""
import json
import logging
import re
from pathlib import Path

from arq import Retry

from app.ai.llm import AllModelsFailed, complete_json
from app.compliance.claims import find_forbidden
from app.config import get_settings
from app.db import connect
from app.kb import LLM_COLUMNS_SQL, to_llm_context
from app.notify import telegram

log = logging.getLogger("jobs")
TIER_TH = {"top": "กลิ่นต้น", "heart": "กลิ่นกลาง", "base": "กลิ่นฐาน"}
TONE_TH = {"cool": "โทนเย็น", "neutral": "โทนกลาง", "warm": "โทนอุ่น"}
RETRY_DEFER_S = 20
MAX_TRIES = 3  # ใช้ร่วมกับ WorkerSettings.max_tries — ครั้งสุดท้ายใช้ข้อความสำรองแทนการ retry
ROOT = Path(__file__).resolve().parents[1]


# ---------------- write_mood_card ----------------
async def write_mood_card(ctx: dict, blend_id: str) -> str:
    with connect() as conn:
        blend = conn.execute("SELECT id, selection, metrics, perfume_name, mood_text_th FROM blends WHERE id = %s", (blend_id,)).fetchone()
        if blend is None:
            return "missing"
        if blend["mood_text_th"] and blend["perfume_name"]:
            return "skip: already written"  # idempotent
        slugs = [s for t in ("top", "heart", "base") for s in blend["selection"].get(t, [])]
        rows = conn.execute(f"SELECT {LLM_COLUMNS_SQL} FROM ingredients", ()).fetchall()
    kb = {i["slug"]: i for i in to_llm_context(rows)}
    items = [kb[s] for s in slugs if s in kb]

    try:
        name, text = await _ai_mood(items, blend["metrics"], kb)
        source = "ai"
    except AllModelsFailed:
        if ctx.get("job_try", 1) < MAX_TRIES:
            raise Retry(defer=RETRY_DEFER_S * ctx.get("job_try", 1))  # 429/ล่ม -> ลองใหม่ภายหลัง
        name, text, source = *_template_mood(items, blend["metrics"], blend_id), "template"
    except _InvalidMood as e:
        log.info("mood card rejected twice (%s) -> template", e)
        name, text, source = *_template_mood(items, blend["metrics"], blend_id), "template"

    with connect() as conn:
        updated = conn.execute(
            "UPDATE blends SET perfume_name = %s, mood_text_th = %s, mood_source = %s WHERE id = %s AND mood_text_th IS NULL",
            (name, text, source, blend_id),
        ).rowcount
    return f"{'written' if updated else 'skip: written concurrently'} ({source})"


class _InvalidMood(Exception):
    pass


def _prompt(items: list[dict], metrics: dict) -> str:
    raw = (ROOT / "prompts" / "mood_card.th.md").read_text(encoding="utf-8")
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.S).strip()
    summary = json.dumps([{"name_th": i["name_th"], "ชั้น": TIER_TH[i["note_tier"]], "family": i["family"],
                           "description_th": i["description_th"]} for i in items], ensure_ascii=False)
    return (raw.replace("{{blend_summary}}", summary)
               .replace("{{tone_label}}", TONE_TH[metrics["tone_label"]])
               .replace("{{intensity}}", str(metrics["intensity"]))
               .replace("{{longevity}}", str(metrics["longevity"]))
               .replace("{{harmony_stars}}", str(metrics["harmony_stars"])))


def validate_mood(data: dict | None, items: list[dict], kb: dict[str, dict]) -> list[str]:
    if not isinstance(data, dict):
        return ["ไม่ใช่ JSON"]
    name, text = data.get("perfume_name"), data.get("mood_text_th")
    problems = []
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
        problems.append("perfume_name ต้องยาว 1–30 ตัวอักษร")
    if not isinstance(text, str) or not 20 <= len(text.strip()) <= 600:
        problems.append("mood_text_th ต้องยาว 20–600 ตัวอักษร")
        return problems
    both = f"{name} {text}"
    problems += [f"ข้อความต้องห้าม: {f}" for f in find_forbidden(both)]
    if "%" in both or "เปอร์เซ็นต์" in both:
        problems.append("ห้ามระบุสัดส่วน/เปอร์เซ็นต์")
    inside = {i["name_th"] for i in items}
    rest = both
    for other in sorted((i["name_th"] for i in kb.values()), key=len, reverse=True):  # ชื่อยาวก่อน
        if other in rest:
            rest = rest.replace(other, " ")
            if other not in inside:
                problems.append(f"เอ่ยถึงวัตถุดิบที่ไม่อยู่ในสูตร: {other}")
    return problems


async def _ai_mood(items, metrics, kb) -> tuple[str, str]:
    convo = [{"role": "system", "content": _prompt(items, metrics)}, {"role": "user", "content": "เขียนชื่อน้ำหอมและ mood card ให้สูตรนี้"}]
    problems: list[str] = []
    for attempt in range(2):
        reply = await complete_json(convo)
        try:
            data = json.loads(re.sub(r"^```(?:json)?|```$", "", reply.text.strip(), flags=re.M).strip())
        except json.JSONDecodeError:
            data = None
        problems = validate_mood(data, items, kb)
        if not problems:
            return data["perfume_name"].strip(), data["mood_text_th"].strip()
        convo += [{"role": "assistant", "content": reply.text},
                  {"role": "user", "content": "ไม่ผ่านการตรวจ: " + "; ".join(problems) + " — เขียนใหม่เป็น JSON รูปแบบเดิม"}]
    raise _InvalidMood("; ".join(problems))


def _template_mood(items: list[dict], metrics: dict, blend_id: str) -> tuple[str, str]:
    """ข้อความสำรองแบบ deterministic เมื่อ AI ใช้ไม่ได้ — ยังสื่อว่าเป็นแนวโน้ม"""
    by = {t: [i["name_th"] for i in items if i["note_tier"] == t] for t in TIER_TH}
    name = f"สูตร{TONE_TH[metrics['tone_label']].removeprefix('โทน')} #{str(blend_id)[:4].upper()}"
    text = (f"สูตรนี้มีแนวโน้มเป็นกลิ่น{TONE_TH[metrics['tone_label']]} เปิดด้วย{'และ'.join(by['top'])} "
            f"มี{'และ'.join(by['heart'])}เป็นหัวใจของกลิ่น แล้วจบด้วย{'และ'.join(by['base'])} "
            "— กลิ่นจริงอาจต่างจากที่คาดไว้บ้าง ลองลุ้นดูได้เลย")
    return name, text


# ---------------- embed_ingredient ----------------
async def embed_ingredient(ctx: dict, ingredient_id: int) -> str:
    from app.ai.embed import EmbedFailed, doc_text, embed, to_pg

    with connect() as conn:
        row = conn.execute("SELECT id, name_th, family, description_th FROM ingredients WHERE id = %s", (ingredient_id,)).fetchone()
    if row is None:
        return "missing"
    try:
        [vector] = await embed([doc_text(row)])
    except EmbedFailed as e:
        if ctx.get("job_try", 1) < MAX_TRIES:
            raise Retry(defer=RETRY_DEFER_S * ctx.get("job_try", 1)) from e
        raise
    with connect() as conn:
        # เขียนเฉพาะเมื่อข้อความยังเหมือนตอนที่ embed — ถ้าถูกแก้ระหว่างนั้น ให้ job ที่ตามมาเป็นคนเขียน
        n = conn.execute(
            "UPDATE ingredients SET embedding = %s::vector WHERE id = %s AND name_th = %s AND family = %s AND description_th = %s",
            (to_pg(vector), row["id"], row["name_th"], row["family"], row["description_th"]),
        ).rowcount
    return "embedded" if n else "skip: text changed meanwhile"


# ---------------- notify_admin ----------------
def admin_message(order: dict) -> str:
    """ข้อความถึงแอดมิน — มีแค่เลขออเดอร์ ไซส์ และลิงก์ ห้ามมีชื่อ/ช่องทางติดต่อ (§10, §20)"""
    origin = get_settings().ALLOWED_ORIGIN.rstrip("/")
    items = order.get("items") or [{"size_ml": order["size_ml"], "qty": 1}]
    bottles = sum(i["qty"] for i in items)
    detail = ", ".join(f"{i['size_ml']} ml ×{i['qty']}" for i in items)
    return (f"ออเดอร์ใหม่ #{str(order['id'])[:8]} · {bottles} ขวด ({detail}) · {order['payment_mode']}\n"
            f"{origin}/admin?id={order['id']}")


async def _notify_once(ctx: dict, table: str, ref_id: str, text_of) -> str:
    """แจ้งเตือนครั้งเดียวต่อแถว (idempotent ผ่าน notified_at) — ข้อความห้ามมีข้อมูลส่วนบุคคล"""
    with connect() as conn:
        row = conn.execute(f"SELECT * FROM {table} WHERE id = %s", (ref_id,)).fetchone()
    if row is None:
        return "missing"
    if row["notified_at"]:
        return "skip: already notified"
    if telegram.configured():
        try:
            await telegram.send(text_of(row))
        except telegram.TelegramRetryable as e:
            raise Retry(defer=RETRY_DEFER_S * ctx.get("job_try", 1)) from e
        result = "sent"
    else:
        result = "skipped: telegram not configured"
        log.warning("%s %s: %s", table, ref_id, result)
    with connect() as conn:
        conn.execute(f"UPDATE {table} SET notified_at = now() WHERE id = %s AND notified_at IS NULL", (ref_id,))
    return result


HANDOFF_REASON_TH = {"user_request": "ขอคุยกับทีมงาน", "repeated_unknown": "ไกด์ตอบไม่ได้ซ้ำ", "complaint": "ร้องเรียน/ปัญหาออเดอร์",
                     "adverse_reaction": "แจ้งอาการผิดปกติหลังใช้", "privacy": "เรื่องข้อมูลส่วนบุคคล",
                     "general": "สอบถามทั่วไป"}


def handoff_message(row: dict) -> str:
    origin = get_settings().ALLOWED_ORIGIN.rstrip("/")
    head = "🚨 ด่วน " if row["priority"] == "urgent" else ""
    via = " (หน้าติดต่อ)" if row.get("source") == "contact" else ""  # ไม่ส่งข้อความของลูกค้าเข้า Telegram — ดูในหน้าแอดมิน
    return (f"{head}ลูกค้าขอให้ทีมงานติดต่อกลับ{via} #{str(row['id'])[:8]} · {HANDOFF_REASON_TH.get(row['reason'], row['reason'])}\n"
            f"{origin}/admin?handoff={row['id']}")


def privacy_message(row: dict) -> str:
    origin = get_settings().ALLOWED_ORIGIN.rstrip("/")
    return f"เรื่องข้อมูลส่วนตัว #{str(row['id'])[:8]} · ประเภท {row['type']} (ตอบภายใน 7 วัน)\n{origin}/admin?privacy={row['id']}"


async def notify_handoff(ctx: dict, handoff_id: str) -> str:
    return await _notify_once(ctx, "handoff_requests", handoff_id, handoff_message)


async def notify_privacy(ctx: dict, request_id: str) -> str:
    return await _notify_once(ctx, "privacy_requests", request_id, privacy_message)


def slip_message(row: dict) -> str:
    """มีแค่เลขออเดอร์และลิงก์ — ไม่ส่งรูปสลิป/ชื่อ/ที่อยู่เข้า Telegram"""
    origin = get_settings().ALLOWED_ORIGIN.rstrip("/")
    return f"สลิปรอตรวจ ออเดอร์ #{str(row['order_id'])[:8]}\n{origin}/admin?id={row['order_id']}"


async def notify_slip(ctx: dict, slip_id: int) -> str:
    return await _notify_once(ctx, "payment_slips", slip_id, slip_message)


async def purge_expired_data(ctx: dict) -> str:
    """cron ทุกวัน 03:00 เวลาไทย (§10, §20.2)"""
    from app.privacy.retention import purge_expired

    with connect() as conn:
        counts = purge_expired(conn)
    return json.dumps(counts)


async def notify_admin(ctx: dict, order_id: str) -> str:
    with connect() as conn:
        order = conn.execute("SELECT id, size_ml, payment_mode, admin_notified_at FROM orders WHERE id = %s", (order_id,)).fetchone()
        if order is not None:
            order["items"] = conn.execute(
                "SELECT size_ml, qty FROM order_items WHERE order_id = %s ORDER BY position", (order_id,)).fetchall()
    if order is None:
        return "missing"
    if order["admin_notified_at"]:
        return "skip: already notified"  # idempotent
    if telegram.configured():
        try:
            await telegram.send(admin_message(order))
        except telegram.TelegramRetryable as e:
            raise Retry(defer=RETRY_DEFER_S * ctx.get("job_try", 1)) from e
        result = "sent"
    else:
        result = "skipped: telegram not configured"
        log.warning("notify_admin %s: %s", order_id, result)
    with connect() as conn:
        conn.execute("UPDATE orders SET admin_notified_at = now() WHERE id = %s AND admin_notified_at IS NULL", (order_id,))
    return result
