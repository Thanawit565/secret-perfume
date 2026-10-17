"""เรียก LLM ผ่าน LiteLLM Router พร้อม fallback chain (PRD §8.1)

ลำดับ: primary (Gemini Flash-Lite) -> fallback (Gemma cloud) -> local (Ollama, เฉพาะ ENV=dev)
โมเดลที่ไม่ได้ตั้งชื่อ/คีย์ใน config จะถูกข้าม — dev ที่ยังไม่มี Gemini key จึงใช้ Ollama ตัวเดียว
"""
import os
from dataclasses import dataclass
from functools import lru_cache

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # ไม่ดึงตารางราคาจากอินเทอร์เน็ตตอน import

import litellm  # noqa: E402
from litellm import Router  # noqa: E402

from app.config import get_settings  # noqa: E402

litellm.telemetry = False
litellm.suppress_debug_info = True

OLLAMA_NUM_CTX = 16384  # §8.1: ค่าเริ่มต้น 4K ไม่พอสำหรับภาษาไทย + คลังวัตถุดิบ
# timeout รายโมเดล (วัดจริง 2026-10-17: flash-lite ~1.5s, gemma-4-31b ~32s, gemma4:e2b บนเครื่อง 60–200s)
TIMEOUT_S = {"primary": 20, "fallback": 75, "local": 240}


class AllModelsFailed(Exception):
    pass


@dataclass(frozen=True)
class LlmReply:
    text: str
    model: str


@lru_cache
def _router() -> tuple[Router, str]:
    s = get_settings()
    models, chain = [], []
    force_local = os.environ.get("LLM_FORCE_LOCAL") == "1"  # eval --model ollama: ไม่แตะโควตา Gemini
    if s.GEMINI_API_KEY and s.LLM_MODEL_PRIMARY and not force_local:
        models.append({"model_name": "primary", "litellm_params": {
            "model": f"gemini/{s.LLM_MODEL_PRIMARY}", "api_key": s.GEMINI_API_KEY, "timeout": TIMEOUT_S["primary"]}})
        chain.append("primary")
    if s.GEMINI_API_KEY and s.LLM_MODEL_FALLBACK and not force_local:
        models.append({"model_name": "fallback", "litellm_params": {
            "model": f"gemini/{s.LLM_MODEL_FALLBACK}", "api_key": s.GEMINI_API_KEY, "timeout": TIMEOUT_S["fallback"]}})
        chain.append("fallback")
    if s.is_dev and s.OLLAMA_MODEL:
        models.append({"model_name": "local", "litellm_params": {
            "model": f"ollama_chat/{s.OLLAMA_MODEL}", "api_base": s.OLLAMA_BASE_URL, "num_ctx": OLLAMA_NUM_CTX,
            "timeout": TIMEOUT_S["local"], "temperature": 0.2}})  # Gemini 3+ เตือนว่าจะเลิกรับ temperature -> ใส่เฉพาะ local
        chain.append("local")
    if not chain:
        raise AllModelsFailed("ไม่มีโมเดลที่ตั้งค่าไว้ (ตรวจ GEMINI_API_KEY / LLM_MODEL_* / OLLAMA_MODEL)")
    fallbacks = [{name: chain[i + 1:]} for i, name in enumerate(chain[:-1])]
    return Router(model_list=models, fallbacks=fallbacks, num_retries=0), chain[0]


def model_chain() -> list[str]:
    router, _ = _router()
    return [m["model_name"] for m in router.model_list]


async def complete_json(messages: list[dict], **kwargs) -> LlmReply:
    """ขอคำตอบแบบ JSON · kwargs ส่งต่อให้ LiteLLM (เช่น mock_testing_fallbacks=True ตอนทดสอบ)"""
    router, first = _router()
    try:
        resp = await router.acompletion(model=first, messages=messages,
                                        response_format={"type": "json_object"}, **kwargs)
    except Exception as e:  # ทุกโมเดลใน chain ล้ม (429 / ล่ม / timeout)
        raise AllModelsFailed(str(e)[:300]) from e
    text = resp.choices[0].message.content or ""
    used = getattr(resp, "model", None) or first
    return LlmReply(text=text, model=str(used))
