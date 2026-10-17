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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """WORKER_IN_API=true: รัน arq worker ใน process เดียวกับ API (Render ฟรี RAM 512 MB)
    แยก process = โหลด litellm สองชุด (~200 MB ต่อชุด) แล้วล่มตอนล็อกอิน (2026-10-17)"""
    worker = task = None
    if settings.worker_in_api:
        from arq.worker import create_worker

        from app.worker import WorkerSettings

        worker = create_worker(WorkerSettings, handle_signals=False)  # สัญญาณปิดเป็นของ uvicorn
        task = asyncio.create_task(worker.async_run())
        log.info("arq worker started in API process")
    try:
        yield
    finally:
        if worker:
            await worker.close()
            task.cancel()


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
    if settings.is_dev:
        body["env"] = settings.ENV
    return body
