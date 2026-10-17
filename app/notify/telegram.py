"""แจ้งเตือนแอดมินผ่าน Telegram Bot API (ตัดสิน 2026-10-17 แทน Discord) — ห้ามส่งข้อมูลส่วนบุคคล (§10, §20)"""
import re

import httpx

from app.config import get_settings

# token ของ Telegram = ตัวเลข:ตัวอักษร — ตรวจก่อนส่งออก กันวางค่าผิด (เคยมีคนวาง Gemini key ลงช่องนี้
# แล้ว key ถูกส่งไป api.telegram.org ใน URL — 2026-10-17)
TOKEN_RE = re.compile(r"\d{6,12}:[A-Za-z0-9_-]{30,}")


class TelegramRetryable(Exception):
    """429 / 5xx / เครือข่ายล่ม -> ให้ arq retry"""


def token_looks_valid(token: str) -> bool:
    return bool(TOKEN_RE.fullmatch(token.strip()))


def configured() -> bool:
    s = get_settings()
    return token_looks_valid(s.TELEGRAM_BOT_TOKEN) and bool(re.fullmatch(r"-?\d{3,20}", s.TELEGRAM_ADMIN_CHAT_ID.strip()))


async def send(text: str) -> None:
    s = get_settings()
    if not configured():  # ไม่ส่งค่าที่ไม่ใช่ token ของ Telegram ออกนอกเครื่องเด็ดขาด
        raise RuntimeError("TELEGRAM_BOT_TOKEN / TELEGRAM_ADMIN_CHAT_ID รูปแบบไม่ถูกต้อง")
    url = f"https://api.telegram.org/bot{s.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, json={"chat_id": s.TELEGRAM_ADMIN_CHAT_ID, "text": text, "disable_web_page_preview": True})
    except httpx.HTTPError as e:
        raise TelegramRetryable(type(e).__name__) from e
    if r.status_code == 429 or r.status_code >= 500:
        raise TelegramRetryable(f"telegram {r.status_code}")
    if r.status_code != 200:  # 400/401/403 = ตั้งค่าผิด retry ไปก็ไม่หาย
        raise RuntimeError(f"telegram {r.status_code}: {r.text[:200]}")
