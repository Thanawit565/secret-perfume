"""arq jobs (PRD §10) — idempotent, retry เมื่อ 429, ไม่ส่ง PII — LLM/Telegram ปลอม + ฐานข้อมูลจริง"""
import asyncio
import json

import pytest
from arq import Retry

from app import jobs
from app.ai.llm import AllModelsFailed, LlmReply
from app.config import get_settings
from app.db import connect
from app.orders import create_blend, create_order
from app.worker import requeue_pending

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")
SEL = {"top": ["lemongrass"], "heart": ["jasmine"], "base": ["sandalwood"]}
GOOD = {"perfume_name": "ป่าหลังฝน", "mood_text_th": "กลิ่นตะไคร้สดเย็นเปิดทาง มะลินุ่มนวลอยู่ตรงกลาง แล้วไม้จันทน์อุ่นๆ ปิดท้าย น่าจะให้ความรู้สึกสงบ ลองลุ้นดูนะ"}


@pytest.fixture
def order_row():
    with connect() as c:
        blend_id, _ = create_blend(c, SEL)
        order_id, _ = create_order(c, blend_id, "trial", "สมชาย ใจดี", "0899999999")
    yield {"order_id": str(order_id), "blend_id": str(blend_id)}
    with connect() as c:
        c.execute("DELETE FROM consents WHERE subject_ref = %s", (str(order_id),))
        c.execute("DELETE FROM orders WHERE id = %s", (order_id,))
        c.execute("DELETE FROM blends WHERE id = %s", (blend_id,))


def fake_llm(monkeypatch, *replies):
    calls = []

    async def fake(messages, **kw):
        calls.append(messages)
        r = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(r, Exception):
            raise r
        return LlmReply(text=json.dumps(r, ensure_ascii=False), model="fake")

    monkeypatch.setattr(jobs, "complete_json", fake)
    return calls


def blend(blend_id):
    with connect() as c:
        return c.execute("SELECT perfume_name, mood_text_th, mood_source FROM blends WHERE id = %s", (blend_id,)).fetchone()


# ---- write_mood_card ----
def test_mood_card_written_then_idempotent(monkeypatch, order_row):
    calls = fake_llm(monkeypatch, GOOD)
    assert asyncio.run(jobs.write_mood_card({"job_try": 1}, order_row["blend_id"])).startswith("written (ai)")
    assert blend(order_row["blend_id"]) == {"perfume_name": GOOD["perfume_name"], "mood_text_th": GOOD["mood_text_th"], "mood_source": "ai"}
    assert asyncio.run(jobs.write_mood_card({"job_try": 1}, order_row["blend_id"])).startswith("skip")
    assert len(calls) == 1  # รอบสองไม่เรียก LLM ซ้ำ
    prompt = calls[0][0]["content"]
    assert "สมชาย" not in prompt and "0899999999" not in prompt  # C4: ไม่มีข้อมูลลูกค้าใน prompt
    assert "ตะไคร้" in prompt and "{{" not in prompt


def test_mood_card_invalid_twice_uses_template(monkeypatch, order_row):
    bad = {**GOOD, "mood_text_th": GOOD["mood_text_th"] + " เสริมด้วยวานิลลาหอมหวาน"}  # วัตถุดิบนอกสูตร
    fake_llm(monkeypatch, bad, bad)
    assert "template" in asyncio.run(jobs.write_mood_card({"job_try": 1}, order_row["blend_id"]))
    b = blend(order_row["blend_id"])
    assert b["mood_source"] == "template" and "แนวโน้ม" in b["mood_text_th"] and "ตะไคร้" in b["mood_text_th"]


def test_mood_card_retries_on_rate_limit_then_template_on_last_try(monkeypatch, order_row):
    fake_llm(monkeypatch, AllModelsFailed("429"))
    with pytest.raises(Retry):
        asyncio.run(jobs.write_mood_card({"job_try": 1}, order_row["blend_id"]))
    assert blend(order_row["blend_id"])["mood_text_th"] is None
    assert "template" in asyncio.run(jobs.write_mood_card({"job_try": jobs.MAX_TRIES}, order_row["blend_id"]))


@pytest.mark.parametrize("data,needle", [
    ({"perfume_name": "", "mood_text_th": GOOD["mood_text_th"]}, "perfume_name"),
    ({"perfume_name": "x" * 31, "mood_text_th": GOOD["mood_text_th"]}, "perfume_name"),
    ({**GOOD, "mood_text_th": GOOD["mood_text_th"] + " ช่วยให้หลับสบาย"}, "ต้องห้าม"),
    ({**GOOD, "mood_text_th": GOOD["mood_text_th"] + " มีตะไคร้ 25%"}, "เปอร์เซ็นต์"),
    ({**GOOD, "perfume_name": "เหมือน Chanel"}, "ต้องห้าม"),
    (None, "JSON"),
])
def test_validate_mood_rejects(data, needle):
    items = [{"name_th": n} for n in ("ตะไคร้", "มะลิ", "ไม้จันทน์")]
    kb = {n: {"name_th": n} for n in ("ตะไคร้", "มะลิ", "ไม้จันทน์", "วานิลลา")}
    assert any(needle in p for p in jobs.validate_mood(data, items, kb))
    assert jobs.validate_mood(GOOD, items, kb) == []  # ตัวควบคุม: ของดีต้องผ่าน


# ---- notify_admin ----
def test_admin_message_has_no_pii(order_row):
    with connect() as c:
        o = c.execute("SELECT * FROM orders WHERE id = %s", (order_row["order_id"],)).fetchone()
    msg = jobs.admin_message(o)
    assert o["customer_name"] not in msg and o["contact"] not in msg and "0899999999" not in msg
    assert order_row["order_id"][:8] in msg and "/admin?id=" in msg


def test_notify_sends_once(monkeypatch, order_row):
    sent = []
    monkeypatch.setattr(jobs.telegram, "configured", lambda: True)

    async def fake_send(text):
        sent.append(text)

    monkeypatch.setattr(jobs.telegram, "send", fake_send)
    assert asyncio.run(jobs.notify_admin({"job_try": 1}, order_row["order_id"])) == "sent"
    assert asyncio.run(jobs.notify_admin({"job_try": 1}, order_row["order_id"])).startswith("skip")
    assert len(sent) == 1 and "สมชาย" not in sent[0]


def test_notify_retries_on_telegram_429(monkeypatch, order_row):
    monkeypatch.setattr(jobs.telegram, "configured", lambda: True)

    async def flaky(text):
        raise jobs.telegram.TelegramRetryable("telegram 429")

    monkeypatch.setattr(jobs.telegram, "send", flaky)
    with pytest.raises(Retry):
        asyncio.run(jobs.notify_admin({"job_try": 1}, order_row["order_id"]))
    with connect() as c:
        assert c.execute("SELECT admin_notified_at FROM orders WHERE id = %s", (order_row["order_id"],)).fetchone()["admin_notified_at"] is None


def test_notify_without_telegram_config_is_marked_skipped(monkeypatch, order_row):
    monkeypatch.setattr(jobs.telegram, "configured", lambda: False)
    assert "not configured" in asyncio.run(jobs.notify_admin({"job_try": 1}, order_row["order_id"]))


# ---- embed_ingredient ----
@pytest.fixture
def temp_ingredient():
    slug = "test-embed-job"
    with connect() as c:
        c.execute("DELETE FROM ingredients WHERE slug = %s", (slug,))
        iid = c.execute("""INSERT INTO ingredients (slug, name_th, name_en, note_tier, family, tone, intensity, longevity, description_th)
                           VALUES (%s, 'ทดสอบเอ็มเบด', 'Embed Test', 'top', 'herbal', 0, 3, 3, 'ข้อความเดิม') RETURNING id""", (slug,)).fetchone()["id"]
    yield iid
    with connect() as c:
        c.execute("DELETE FROM ingredients WHERE id = %s", (iid,))


def test_embed_job_writes_768_dim_vector(monkeypatch, temp_ingredient):
    import app.ai.embed as E
    seen = []

    async def fake(texts):
        seen.extend(texts)
        return [[0.01 * (i % 7) for i in range(E.EMBED_DIM)]]

    monkeypatch.setattr(E, "embed", fake)
    assert asyncio.run(jobs.embed_ingredient({"job_try": 1}, temp_ingredient)) == "embedded"
    assert seen == ["ทดสอบเอ็มเบด herbal ข้อความเดิม"]  # สูตรข้อความตาม §8.6
    with connect() as c:
        assert c.execute("SELECT vector_dims(embedding) AS d FROM ingredients WHERE id = %s", (temp_ingredient,)).fetchone()["d"] == 768


def test_embed_job_does_not_write_stale_vector(monkeypatch, temp_ingredient):
    import app.ai.embed as E

    async def slow_fake(texts):
        with connect() as c:  # ระหว่างคำนวณ มีคนแก้คำบรรยาย
            c.execute("UPDATE ingredients SET description_th = 'ข้อความใหม่' WHERE id = %s", (temp_ingredient,))
        return [[0.1] * E.EMBED_DIM]

    monkeypatch.setattr(E, "embed", slow_fake)
    assert asyncio.run(jobs.embed_ingredient({"job_try": 1}, temp_ingredient)).startswith("skip")
    with connect() as c:
        assert c.execute("SELECT embedding IS NULL AS e FROM ingredients WHERE id = %s", (temp_ingredient,)).fetchone()["e"]


def test_embed_job_retries_then_raises(monkeypatch, temp_ingredient):
    import app.ai.embed as E

    async def boom(texts):
        raise E.EmbedFailed("429")

    monkeypatch.setattr(E, "embed", boom)
    with pytest.raises(Retry):
        asyncio.run(jobs.embed_ingredient({"job_try": 1}, temp_ingredient))
    with pytest.raises(E.EmbedFailed):  # ครั้งสุดท้าย: ไม่มีข้อความสำรอง -> ล้มให้เห็น และ worker จะตามเก็บตอนเริ่มใหม่
        asyncio.run(jobs.embed_ingredient({"job_try": jobs.MAX_TRIES}, temp_ingredient))


# ---- ตามลบข้อมูลเมื่อแพลตฟอร์มหลับข้ามเวลา 03:00 ----
def test_purge_is_due():
    from datetime import UTC, datetime, timedelta

    from app.worker import purge_is_due

    now = datetime(2026, 10, 18, 9, 0, tzinfo=UTC)
    assert purge_is_due(None, now) is True  # ไม่เคยลบเลย
    assert purge_is_due(now - timedelta(hours=25), now) is True
    assert purge_is_due(now - timedelta(hours=3), now) is False


def test_requeue_enqueues_purge_only_when_due():
    class FakeRedis:
        def __init__(self):
            self.fns = []

        async def enqueue_job(self, fn, *args, _job_id):
            self.fns.append(fn)

    from tests.helpers import migrator

    with connect() as c:  # มีการลบเมื่อครู่ -> ไม่ต้องตามลบ
        row_id = c.execute("INSERT INTO audit_log (action, target) VALUES ('data.purge', '{\"test\": true}') RETURNING id").fetchone()["id"]
    try:
        r = FakeRedis()
        asyncio.run(requeue_pending({"redis": r}))
        assert "purge_expired_data" not in r.fns
    finally:  # ฐานข้อมูลเดียวกับ production: บันทึกปลอมค้างไว้ = worker จริงคิดว่าลบแล้วและข้ามการตามลบ
        with migrator() as m:
            m.execute("DELETE FROM audit_log WHERE id = %s", (row_id,))


# ---- worker ตามเก็บงานค้าง ----
def test_requeue_pending_finds_unfinished_work(order_row):
    queued = []

    class FakeRedis:
        async def enqueue_job(self, fn, *args, _job_id):
            queued.append((fn, args[0] if args else None, _job_id))

    asyncio.run(requeue_pending({"redis": FakeRedis()}))
    assert ("write_mood_card", order_row["blend_id"], f"mood:{order_row['blend_id']}") in queued
    assert ("notify_admin", order_row["order_id"], f"notify:{order_row['order_id']}") in queued
