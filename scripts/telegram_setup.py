"""ตั้งค่า Telegram (หา chat id + ส่งข้อความทดสอบ) — ไม่พิมพ์ token ออกหน้าจอ

    .venv\\Scripts\\python -X utf8 scripts\\telegram_setup.py

1) ตรวจรูปแบบ token ก่อนส่งออกนอกเครื่อง (กันวางค่าผิด เช่น Gemini key)
2) getMe -> ยืนยันว่า token ใช้ได้ · getUpdates -> หา chat ส่วนตัวที่ทักบอทมา
3) มี chat เดียว -> เขียน TELEGRAM_ADMIN_CHAT_ID ลง .env แล้วส่งข้อความทดสอบ
"""
import asyncio
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings  # noqa: E402
from app.notify import telegram  # noqa: E402
from app.scripts.create_runtime_role import set_env  # noqa: E402

ENV = Path(__file__).resolve().parents[1] / ".env"


def call(token: str, method: str) -> dict:
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}", timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"ok": False, "error_code": e.code, "description": json.load(e).get("description")}


def main() -> None:
    s = Settings()
    token = s.TELEGRAM_BOT_TOKEN.strip()
    if not telegram.token_looks_valid(token):
        sys.exit("TELEGRAM_BOT_TOKEN ไม่ใช่รูปแบบ token ของ Telegram (ต้องเป็น ตัวเลข:ตัวอักษร) — ไม่ได้ส่งค่านี้ออกไปไหน")
    if s.GEMINI_API_KEY and token == s.GEMINI_API_KEY.strip():
        sys.exit("TELEGRAM_BOT_TOKEN ซ้ำกับ GEMINI_API_KEY — วางค่าผิดช่อง")
    me = call(token, "getMe")
    if not me.get("ok"):
        sys.exit(f"token ใช้ไม่ได้: {me.get('error_code')} {me.get('description')}")
    print(f"บอท: @{me['result']['username']} · เข้ากลุ่มได้: {me['result'].get('can_join_groups')}")

    chats = {}
    for u in call(token, "getUpdates").get("result", []):
        m = u.get("message") or u.get("edited_message")
        if m and m["chat"]["type"] == "private":
            chats[m["chat"]["id"]] = m["chat"].get("first_name") or m["chat"].get("username") or "?"
    if not chats:
        sys.exit("ยังไม่มีใครทักบอท — เปิดแชทกับบอทแล้วกด Start หรือพิมพ์ 1 ข้อความ แล้วรันใหม่")
    if len(chats) > 1:
        sys.exit(f"มีหลายคนทักบอท {list(chats.values())} — ระบุ chat id เองใน .env (ตรวจว่าคนอื่นไม่ควรรู้จักบอทนี้)")
    chat_id, name = next(iter(chats.items()))
    ENV.write_text("\n".join(set_env(ENV.read_text(encoding="utf-8").splitlines(), "TELEGRAM_ADMIN_CHAT_ID", str(chat_id))) + "\n",
                   encoding="utf-8")
    print(f"ตั้ง TELEGRAM_ADMIN_CHAT_ID เป็นแชทของ {name} แล้ว")

    from app.config import get_settings
    get_settings.cache_clear()
    asyncio.run(telegram.send("✅ ทดสอบจาก Secret Perfume: ตั้งค่าการแจ้งเตือนแอดมินสำเร็จ (ไม่มีข้อมูลลูกค้าในข้อความ)"))
    print("ส่งข้อความทดสอบแล้ว — เช็กใน Telegram")


if __name__ == "__main__":
    main()
