"""ทดสอบ LLM จริง (ใช้โควตา/เวลา — ไม่อยู่ใน pytest ปกติ)

    .venv\\Scripts\\python -X utf8 scripts\\smoke_llm.py fallback   # โมเดลแรกล่มจริง -> ต้องสลับไปโมเดลถัดไป
    .venv\\Scripts\\python -X utf8 scripts\\smoke_llm.py guide "คำถาม"  # ถามผ่าน pipeline เต็ม (บันทึก chat_logs แล้วลบ)
"""
import asyncio
import json
import sys
import time
import uuid

from litellm import Router

from app.ai.llm import OLLAMA_NUM_CTX
from app.config import get_settings


async def fallback() -> None:
    s = get_settings()
    router = Router(
        model_list=[
            {"model_name": "primary", "litellm_params": {"model": "ollama_chat/model-that-does-not-exist", "api_base": s.OLLAMA_BASE_URL}},
            {"model_name": "local", "litellm_params": {"model": f"ollama_chat/{s.OLLAMA_MODEL}", "api_base": s.OLLAMA_BASE_URL, "num_ctx": OLLAMA_NUM_CTX}},
        ],
        fallbacks=[{"primary": ["local"]}], num_retries=0, timeout=240,
    )
    t = time.time()
    resp = await router.acompletion(model="primary", messages=[{"role": "user", "content": 'ตอบเป็น JSON {"ok": true} เท่านั้น'}],
                                    response_format={"type": "json_object"})
    print(f"ขอ 'primary' (ไม่มีอยู่จริง) -> ได้คำตอบจาก {resp.model} ใน {time.time() - t:.0f}s: {resp.choices[0].message.content.strip()[:80]}")
    assert s.OLLAMA_MODEL in resp.model, "ไม่ได้สลับไปโมเดลสำรอง"
    print("PASS fallback ทำงาน")


async def guide(question: str) -> None:
    from app.ai.guide import answer
    from app.db import connect

    sid = uuid.uuid4()
    t = time.time()
    try:
        r = await answer(sid, [{"role": "user", "content": question}], None)
        print(f"({time.time() - t:.0f}s)")
        print(json.dumps(r, ensure_ascii=False, indent=1))
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM chat_logs WHERE session_id = %s", (sid,))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fallback"
    asyncio.run(fallback() if cmd == "fallback" else guide(sys.argv[2]))
