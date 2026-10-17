"""FastAPI entrypoint — M0: แค่ /health (ปลุก backend ตอน HF Space หลับ, PRD §9)"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import admin, blend, chat, ingredients, orders, privacy

settings = get_settings()

app = FastAPI(title="Secret Perfume API", docs_url="/docs" if settings.is_dev else None, redoc_url=None)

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
