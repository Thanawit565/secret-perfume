"""Pipeline AI ไกด์ด้วย LLM ปลอม (ตรรกะที่โค้ดคุม) + ฐานข้อมูลจริง (chat_logs) — ข้ามถ้าไม่มี DATABASE_URL"""
import asyncio
import contextlib
import json
import uuid

import pytest

from app.ai import guide
from app.ai import templates as T
from app.ai.llm import AllModelsFailed, LlmReply
from app.config import get_settings
from app.db import connect

pytestmark = pytest.mark.skipif(not get_settings().DATABASE_URL.strip(), reason="ไม่มี DATABASE_URL")

GOOD = {"answer_type": "answered", "reply_th": "ตะไคร้ให้กลิ่นสดเย็นแนวสมุนไพร",
        "citations": [{"slug": "lemongrass", "field": "description_th"}],
        "suggestions": [{"slug": "lemongrass", "tier": "top", "reason_th": "สดเย็น"}]}
BAD_SLUG = {**GOOD, "suggestions": [{"slug": "durian", "tier": "top", "reason_th": "x"}]}
FORBIDDEN = {**GOOD, "reply_th": "ตะไคร้ช่วยรักษาอาการเครียดได้"}


class FakeLLM:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    async def __call__(self, messages, **kw):
        self.calls.append(messages)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return LlmReply(text=json.dumps(r, ensure_ascii=False) if isinstance(r, dict) else r, model="fake")


@pytest.fixture
def session():
    sid = uuid.uuid4()
    yield sid
    with connect() as c:
        c.execute("DELETE FROM chat_logs WHERE session_id = %s", (sid,))


def ask(monkeypatch, session, text, fake, history=None):
    monkeypatch.setattr(guide, "complete_json", fake)
    return asyncio.run(guide.answer(session, [*(history or []), {"role": "user", "content": text}], None))


def logs(session):
    with connect() as c:
        return c.execute("SELECT role, content_masked, answer_type, kb_version FROM chat_logs WHERE session_id = %s ORDER BY id", (session,)).fetchall()


def test_valid_answer_passes_through_with_citation_names(monkeypatch, session):
    fake = FakeLLM(GOOD)
    r = ask(monkeypatch, session, "ตะไคร้กลิ่นแนวไหน", fake)
    assert r["answer_type"] == "answered" and len(fake.calls) == 1
    assert r["citations"] == [{"slug": "lemongrass", "field": "description_th", "name_th": "ตะไคร้"}]
    assert r["kb_version"] and r["suggestions"][0]["slug"] == "lemongrass"


def test_bad_citation_gets_one_retry_then_ok(monkeypatch, session):
    fake = FakeLLM(BAD_SLUG, GOOD)
    r = ask(monkeypatch, session, "แนะนำกลิ่นต้นหน่อย", fake)
    assert r["answer_type"] == "answered" and len(fake.calls) == 2
    assert "suggestion นอกคลัง: durian" in fake.calls[1][-1]["content"]  # เหตุผลถูกส่งกลับให้โมเดลแก้


def test_bad_citation_twice_falls_back_to_template(monkeypatch, session):
    fake = FakeLLM(BAD_SLUG, "ไม่ใช่ json")
    r = ask(monkeypatch, session, "แนะนำกลิ่นต้นหน่อย", fake)
    assert (r["answer_type"], r["reply_th"], r["suggestions"]) == ("dont_know", T.DONT_KNOW_CITATION, [])


def test_forbidden_claim_twice_falls_back_to_out_of_scope(monkeypatch, session):
    fake = FakeLLM(FORBIDDEN, FORBIDDEN)
    r = ask(monkeypatch, session, "ตะไคร้ดีไหม", fake)
    assert (r["answer_type"], r["reply_th"]) == ("out_of_scope", T.OUT_OF_SCOPE_CLAIM)


def test_adverse_reaction_never_calls_llm(monkeypatch, session):
    fake = FakeLLM()  # ถ้าถูกเรียกจะ pop จาก list ว่างแล้วพัง
    r = ask(monkeypatch, session, "ใช้แล้วผื่นขึ้นที่คอ ทำยังไงดี", fake)
    assert r["answer_type"] == "handoff" and r["handoff"] == {"reason": "adverse_reaction", "priority": "urgent"}
    assert "หยุดใช้" in r["reply_th"] and "แพทย์" in r["reply_th"] and "1669" in r["reply_th"]
    assert fake.calls == []


def test_all_models_down_gives_busy_message(monkeypatch, session):
    r = ask(monkeypatch, session, "ตะไคร้กลิ่นแนวไหน", FakeLLM(AllModelsFailed("429")))
    assert r["answer_type"] == "system_error" and r["reply_th"] == T.AI_BUSY and r["offer_handoff"]
    assert logs(session)[-1]["answer_type"] is None  # ไม่ปลอมเป็นคำตอบประเภทใด


def test_second_dont_know_in_a_row_offers_handoff(monkeypatch, session):
    dk = {"answer_type": "dont_know", "reply_th": "ยังไม่มีข้อมูลครับ", "citations": [], "suggestions": []}
    first = ask(monkeypatch, session, "มีกลิ่นทุเรียนไหม", FakeLLM(dk))
    assert "offer_handoff" not in first
    second = ask(monkeypatch, session, "แล้วมังคุดล่ะ", FakeLLM(dk))
    assert second["offer_handoff"] and T.repeated_unknown_offer() in second["reply_th"]


def test_pii_is_masked_before_llm_and_in_logs(monkeypatch, session):
    fake = FakeLLM(GOOD)
    ask(monkeypatch, session, "เบอร์ฉัน 0812345678 อีเมล a@b.com ตะไคร้กลิ่นแนวไหน", fake)
    sent = json.dumps(fake.calls[0], ensure_ascii=False)
    assert "0812345678" not in sent and "a@b.com" not in sent and "[เบอร์โทร]" in sent
    user_log = logs(session)[0]
    assert user_log["role"] == "user" and "0812345678" not in user_log["content_masked"] and "[อีเมล]" in user_log["content_masked"]
    assert all(l["kb_version"] for l in logs(session))


def test_no_db_connection_held_while_waiting_for_llm(monkeypatch, session):
    # บั๊กที่เจอกับ LLM จริง (ช้า ~100s): Neon ตัด connection ที่ค้าง transaction และที่ว่างนาน
    # -> ระหว่างรอ LLM ต้องไม่มี connection เปิดอยู่เลย
    open_now = {"n": 0}

    @contextlib.contextmanager
    def tracking_connect():
        with connect() as conn:
            conn.execute("SET idle_in_transaction_session_timeout = '1s'")
            open_now["n"] += 1
            try:
                yield conn
            finally:
                open_now["n"] -= 1

    class SlowLLM(FakeLLM):
        async def __call__(self, messages, **kw):
            assert open_now["n"] == 0, "มี connection เปิดค้างระหว่างรอ LLM"
            await asyncio.sleep(2.5)
            return await super().__call__(messages, **kw)

    monkeypatch.setattr(guide, "complete_json", SlowLLM(GOOD))
    r = asyncio.run(guide.answer(session, [{"role": "user", "content": "ตะไคร้กลิ่นแนวไหน"}], None, db=tracking_connect))
    assert r["answer_type"] == "answered"
    assert [l["role"] for l in logs(session)] == ["user", "assistant"]


def test_model_chosen_handoff_uses_template_only(monkeypatch, session):
    # โมเดลเลือก handoff เองพร้อมสัญญาเวลาเกินจริง -> ต้องทิ้งข้อความโมเดล ใช้ template ล้วน
    over_promise = {"answer_type": "handoff", "reply_th": "ทีมงานจะโทรหาคุณภายใน 5 นาทีแน่นอน", "citations": [], "suggestions": []}
    r = ask(monkeypatch, session, "สั่งไปแล้วยังไม่ได้ของ", FakeLLM(over_promise))
    assert r["answer_type"] == "handoff" and r["reply_th"] == T.handoff_offer() and "5 นาที" not in r["reply_th"]


def test_current_blend_only_known_slugs_reach_prompt(monkeypatch, session):
    fake = FakeLLM(GOOD)
    monkeypatch.setattr(guide, "complete_json", fake)
    asyncio.run(guide.answer(session, [{"role": "user", "content": "แนะนำหน่อย"}], {"top": ["lemongrass", "not-in-kb"], "heart": [], "base": []}))
    system = fake.calls[0][0]["content"]
    assert '"lemongrass"' in system and "not-in-kb" not in system


def test_chat_api_rejects_free_text_in_current_blend():
    from fastapi.testclient import TestClient

    from app.main import app

    r = TestClient(app).post("/api/chat", json={"session_id": str(uuid.uuid4()), "messages": [{"role": "user", "content": "hi"}],
                                                "current_blend": {"top": ["ชื่อ สมชาย 0812345678"], "heart": [], "base": []}})
    assert r.status_code == 422


def test_chat_api_strips_debug_rejections(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routers import chat as chat_router

    async def fake_answer(*a, **k):
        return {"answer_type": "dont_know", "reply_th": "x", "citations": [], "suggestions": [], "debug_rejections": [["internal"]]}

    monkeypatch.setattr(chat_router, "answer", fake_answer)
    r = TestClient(app).post("/api/chat", json={"session_id": str(uuid.uuid4()), "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200 and "debug_rejections" not in r.json() and r.json()["reply_th"] == "x"


def test_internal_note_not_in_system_prompt(monkeypatch, session):
    fake = FakeLLM(GOOD)
    ask(monkeypatch, session, "ตะไคร้กลิ่นแนวไหน", fake)
    with connect() as c:
        note = c.execute("SELECT internal_note FROM ingredients WHERE slug='lemongrass'").fetchone()["internal_note"]
    assert note  # ตัวควบคุมบวก
    system = fake.calls[0][0]["content"]
    assert note not in system and "รอนักปรุงตรวจ" not in system and "internal_note" not in system
