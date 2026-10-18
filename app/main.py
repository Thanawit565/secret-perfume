"""FastAPI entrypoint — M0: แค่ /health (ปลุก backend ตอน HF Space หลับ, PRD §9)"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import admin, blend, chat, ingredients, orders, privacy

settings = get_settings()
log = logging.getLogger("main")
# สถานะ worker ใน process นี้ ให้ /health บอกได้ (เจอ 2026-10-18: worker หยุดเงียบๆ งานค้างในคิว แต่ /health ยังตอบ ok)
worker_state = {"status": "off", "restarts": 0}


async def run_worker_forever(make_worker, state: dict, backoff_s: float = 5, max_backoff_s: float = 60) -> None:
    """รัน worker ใหม่ทุกครั้งที่ล้มหรือหลุด (เช่น Redis ตัดสาย) — ไม่ให้งานค้างในคิวโดยไม่มีใครทำ"""
    delay = backoff_s
    while True:
        worker = make_worker()
        state["status"] = "running"
        try:
            await worker.async_run()
            log.warning("arq worker stopped unexpectedly; restarting")
        except asyncio.CancelledError:
            await worker.close()
            raise
        except Exception:
            log.exception("arq worker crashed; restarting in %ss", delay)
        finally:
            if state["status"] == "running":
                state["status"] = "restarting"
        try:
            await worker.close()
        except Exception:
            log.exception("arq worker close failed")
        state["restarts"] += 1
        await asyncio.sleep(delay)
        delay = min(delay * 2, max_backoff_s)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """WORKER_IN_API=true: รัน arq worker ใน process เดียวกับ API (Render ฟรี RAM 512 MB)
    แยก process = โหลด litellm สองชุด (~200 MB ต่อชุด) แล้วล่มตอนล็อกอิน (2026-10-17)"""
    task = None
    if settings.worker_in_api:
        from arq.worker import create_worker

        from app.worker import WorkerSettings

        # สัญญาณปิดเป็นของ uvicorn
        task = asyncio.create_task(run_worker_forever(lambda: create_worker(WorkerSettings, handle_signals=False), worker_state))
        log.info("arq worker started in API process")
    try:
        yield
    finally:
        if task:
            task.cancel()
            worker_state["status"] = "off"


app = FastAPI(title="Secret Perfume API", docs_url="/docs" if settings.is_dev else None, redoc_url=None, lifespan=lifespan)

# PRD §11: CORS อนุญาตเฉพาะโดเมนของโปรเจกต์ (*.pages.dev) — dev ใช้ localhost ผ่าน ALLOWED_ORIGIN
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.ALLOWED_ORIGIN],
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
)


app.include_router(ingredients.router)
app.include_router(blend.router)
app.include_router(chat.router)
app.include_router(orders.router)
app.include_router(admin.router)
app.include_router(privacy.router)


@app.get("/health")
def health() -> dict:
    # ไม่เปิดเผยค่าตั้งระบบบน production (รีวิว 2026-10-17) — payment_mode เปิดได้ (บอกว่าเป็น demo)
    body = {"status": "ok", "payment_mode": settings.PAYMENT_MODE}
    if settings.worker_in_api:
        body["worker"] = worker_state["status"]  # running / restarting — ไม่มีรายละเอียดข้อผิดพลาด
        body["worker_restarts"] = worker_state["restarts"]
    if settings.is_dev:
        body["env"] = settings.ENV
    return body
