"""การตั้งค่าทั้งหมดมาจาก environment variables (PRD §12) — ไม่ฝังค่าจริง/secret ในโค้ด

ค่าคงที่ของสูตร (สัดส่วน 25/45/30, ความเข้มข้น 15%, ไซส์, ราคา) จะเพิ่มที่นี่ใน M2/M4
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENV: str = "dev"  # dev | prod

    # Secrets (prod: HF Secrets) — ว่างได้ตอน M0
    DATABASE_URL: str = ""  # role app_runtime (อ่าน/เขียนข้อมูล ห้าม DROP/ALTER) — ใช้โดยแอป
    MIGRATOR_DATABASE_URL: str = ""  # role เจ้าของ schema — dev เท่านั้น ห้ามใส่ในเซิร์ฟเวอร์ (§21.5)
    REDIS_URL: str = "redis://localhost:6379"
    GEMINI_API_KEY: str = ""
    JWT_SECRET: str = ""
    # แจ้งเตือนแอดมินผ่าน Telegram bot (ตัดสิน 2026-10-17 แทน Discord) — bot แยกเฉพาะโปรเจกต์นี้
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_ADMIN_CHAT_ID: str = ""

    # Variables
    PRIVACY_NOTICE_VERSION: str = "2026-10-v1"
    RETENTION_DAYS_CHAT: int = 30
    RETENTION_DAYS_ORDER: int = 90
    HANDOFF_SLA_TEXT: str = "ภายใน 24 ชั่วโมง"
    PAYMENT_MODE: str = "mock"  # mock | promptpay
    ALLOWED_ORIGIN: str = "http://localhost:4321"

    # Dev only
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    # ชื่อรุ่นโมเดล — PRD §8.1 ให้ตรวจชื่อจริงก่อนตั้งค่า จึงยังเว้นว่างไว้ (ยังไม่ยืนยัน)
    LLM_MODEL_PRIMARY: str = ""
    LLM_MODEL_FALLBACK: str = ""
    OLLAMA_MODEL: str = ""
    EMBEDDING_MODEL: str = ""

    @property
    def migrator_url(self) -> str:
        # ก่อนแยก role ครั้งแรก DATABASE_URL ยังเป็น owner อยู่
        return (self.MIGRATOR_DATABASE_URL or self.DATABASE_URL).strip()

    @property
    def is_dev(self) -> bool:
        return self.ENV == "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
