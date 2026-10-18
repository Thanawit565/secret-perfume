"""worker ใน process API ต้องเปิดใหม่เองเมื่อล้ม (เจอ 2026-10-18: worker หยุดเงียบๆ งานค้างในคิว)"""
import asyncio

import pytest

from app.main import run_worker_forever


class FakeWorker:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.closed = False

    async def async_run(self):
        await self.behaviour()

    async def close(self):
        self.closed = True


def test_worker_restarts_after_crash_and_after_clean_exit():
    made: list[FakeWorker] = []
    forever = asyncio.Event()

    async def crash():
        raise ConnectionError("redis dropped")

    async def clean_exit():
        return None

    async def block():
        await forever.wait()

    plan = [crash, clean_exit, block]

    def make():
        w = FakeWorker(plan[len(made)])
        made.append(w)
        return w

    async def scenario():
        state = {"status": "off", "restarts": 0}
        task = asyncio.create_task(run_worker_forever(make, state, backoff_s=0.01, max_backoff_s=0.02))
        for _ in range(200):
            if len(made) == 3:
                break
            await asyncio.sleep(0.01)
        assert len(made) == 3 and state == {"status": "running", "restarts": 2}
        assert made[0].closed and made[1].closed  # ตัวที่ล้มถูกปิดก่อนเปิดตัวใหม่
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert made[2].closed

    asyncio.run(scenario())


def test_health_reports_worker_status(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setattr(main.settings, "WORKER_IN_API", False)
    body = TestClient(main.app).get("/health").json()
    assert body["status"] == "ok" and "worker" not in body
