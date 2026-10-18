"""การตั้งค่าทั้งหมดมาจาก environment variables (PRD §12) — ไม่ฝังค่าจริง/secret ในโค้ด

ค่าคงที่ของสูตร (สัดส่วน 25/45/30, ความเข้มข้น 15%, ไซส์, ราคา) จะเพิ่มที่นี่ใน M2/M4
"""
from functools import lru_cache

from pydantic import field_validator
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
    PROMPTPAY_ID: str = ""  # เบอร์มือถือ 10 หลัก หรือเลข 13 หลัก ที่ผูกพร้อมเพย์ (ตั้งใน env ของแพลตฟอร์ม)
    # ข้อความเล็กที่หน้าชำระเงิน — ว่าง = ไม่แสดง (ตอนเปิดขายจริง) · ผู้ใช้ตัดสิน 2026-10-18
    PAYMENT_NOTICE_TH: str = "ร้านยังไม่เปิดขายจริง กรุณาอย่าโอนเงิน — แนบรูปใดก็ได้เพื่อทดลองระบบ"
    ALLOWED_ORIGIN: str = "http://localhost:4321"
    # worker อยู่ใน process เดียวกับ API ประหยัด RAM — ไม่ตั้ง = เปิดเองเมื่อ ENV=prod (ไม่ต้องพึ่งการ sync ของ Blueprint)
    WORKER_IN_API: bool | None = None

    @property
    def worker_in_api(self) -> bool:
        return self.WORKER_IN_API if self.WORKER_IN_API is not None else not self.is_dev

    # Dev only
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    # ชื่อรุ่นโมเดล — PRD §8.1 ให้ตรวจชื่อจริงก่อนตั้งค่า จึงยังเว้นว่างไว้ (ยังไม่ยืนยัน)
    LLM_MODEL_PRIMARY: str = ""
    LLM_MODEL_FALLBACK: str = ""
    OLLAMA_MODEL: str = ""
    EMBEDDING_MODEL: str = ""

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v):
        # วางค่าในหน้าเว็บของแพลตฟอร์มมักติดขึ้นบรรทัด/แท็บมาด้วย -> header ของ API พัง
        # ("Forbidden control character detected in headers" บน Render 2026-10-17)
        return v.strip() if isinstance(v, str) else v

    @property
    def migrator_url(self) -> str:
        # ก่อนแยก role ครั้งแรก DATABASE_URL ยังเป็น owner อยู่
        return (self.MIGRATOR_DATABASE_URL or self.DATABASE_URL).strip()

    @property
    def is_dev(self) -> bool:
        return self.ENV == "dev"

    def prod_problems(self) -> list[str]:
        """ค่าที่ห้ามพลาดบน production — ผิดแล้วไม่ยอมเปิดเซิร์ฟเวอร์ (ดีกว่าเปิดแล้วรั่ว/ใช้ไม่ได้แบบเงียบๆ)"""
        if self.is_dev:
            return []
        p = []
        if self.MIGRATOR_DATABASE_URL.strip():
            p.append("MIGRATOR_DATABASE_URL ห้ามอยู่บนเซิร์ฟเวอร์ (§21.5)")
        if len(self.JWT_SECRET) < 32:
            p.append("JWT_SECRET ต้องยาวอย่างน้อย 32 ตัวอักษร")
        if not self.ALLOWED_ORIGIN.startswith("https://"):
            p.append("ALLOWED_ORIGIN ต้องเป็นโดเมน https ของหน้าเว็บจริง")
        if not self.REDIS_URL.startswith("rediss://"):
            # Upstash แสดง `redis-cli --tls -u redis://...` — ตัด --tls ทิ้งแล้วได้ redis:// = ต่อแบบไม่เข้ารหัส ถูกตัดสาย (เจอ 2026-10-17)
            p.append("REDIS_URL ต้องขึ้นต้นด้วย rediss:// (s สองตัว = เข้ารหัส) ไม่ใช่ redis:// หรือ https://")
        if self.PAYMENT_MODE not in ("mock", "promptpay"):
            p.append("PAYMENT_MODE ต้องเป็น mock หรือ promptpay")
        if self.PAYMENT_MODE == "promptpay":
            from app.payment import promptpay_target
            try:
                promptpay_target(self.PROMPTPAY_ID)
            except ValueError:
                p.append("PROMPTPAY_ID ต้องเป็นเบอร์มือถือ 10 หลักหรือเลข 13 หลัก")
        for k in ("DATABASE_URL", "GEMINI_API_KEY", "LLM_MODEL_PRIMARY", "EMBEDDING_MODEL"):
            if not getattr(self, k).strip():
                p.append(f"{k} ว่าง")
        for k in ("DATABASE_URL", "REDIS_URL", "GEMINI_API_KEY", "JWT_SECRET", "TELEGRAM_BOT_TOKEN", "TELEGRAM_ADMIN_CHAT_ID", "ALLOWED_ORIGIN"):
            if any(c.isspace() or ord(c) < 32 for c in getattr(self, k)):
                p.append(f"{k} มีช่องว่าง/อักขระที่มองไม่เห็นอยู่ข้างใน (วางค่าใหม่)")  # ไม่พิมพ์ค่าออกมา
        return p


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if problems := s.prod_problems():
        raise RuntimeError("ตั้งค่า production ไม่ครบ: " + " · ".join(problems))
    return s
