"""Rate limit ต้องทำงานข้าม event loop ได้ (บั๊กที่เจอ: client ผูก loop แรก -> RuntimeError -> prod ปฏิเสธทุก request)"""
import asyncio
import uuid

import pytest

from app import ratelimit


def redis_up() -> bool:
    async def ping():  # ต้องเรียก _redis() ภายใน loop ที่ทำงานอยู่
        return await ratelimit._redis().ping()

    try:
        return asyncio.run(ping())
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.real_ratelimit


@pytest.mark.skipif(not redis_up(), reason="ต้องเปิด Redis (scripts/redis-dev.ps1)")
def test_api_returns_429_after_limit():
    # ตัวควบคุมบวกระดับ API: เทสต์อื่นปิด rate limit ไว้ ข้อนี้พิสูจน์ว่าตัวจริงตอบ 429 ได้
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routers.ingredients import SEARCH_LIMIT_PER_MIN

    client = TestClient(app)
    codes = [client.get("/api/ingredients/search", params={"q": ""}).status_code for _ in range(1)]  # q ว่าง = 422 ก่อนถึง limit
    assert codes == [422]
    import app.routers.ingredients as ing

    async def fake_embed(texts):
        return [[0.0] * 768]

    ing.embed, real = fake_embed, ing.embed
    try:
        statuses = [client.get("/api/ingredients/search", params={"q": "สดชื่น"}, headers={"X-Test": "1"}).status_code
                    for _ in range(SEARCH_LIMIT_PER_MIN + 2)]
    finally:
        ing.embed = real
    assert 429 in statuses and statuses.index(429) >= SEARCH_LIMIT_PER_MIN - 1


@pytest.mark.skipif(not redis_up(), reason="ต้องเปิด Redis (scripts/redis-dev.ps1)")
def test_counter_works_across_event_loops(monkeypatch, caplog):
    ip = f"test-{uuid.uuid4().hex}"
    results = [asyncio.run(ratelimit.allow("unit", ip, 2)) for _ in range(3)]  # asyncio.run = loop ใหม่ทุกครั้ง
    assert results == [True, True, False]  # นับจริงข้าม loop (ไม่ได้ตกไปทาง "store unavailable")
    assert "unavailable" not in caplog.text


def test_store_down_fails_closed_in_prod(monkeypatch):
    class Down:
        async def incr(self, key):
            raise ConnectionError("down")

    monkeypatch.setattr(ratelimit, "_redis", lambda: Down())
    monkeypatch.setattr(ratelimit.get_settings(), "ENV", "prod")
    assert asyncio.run(ratelimit.allow("unit", "1.2.3.4", 10)) is False
    monkeypatch.setattr(ratelimit.get_settings(), "ENV", "dev")
    assert asyncio.run(ratelimit.allow("unit", "1.2.3.4", 10)) is True
