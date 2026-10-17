"""Embedding (PRD §8.6) — ใช้รุ่นเดียวกันทั้ง dev และ prod (เวกเตอร์ต่างรุ่นเทียบกันไม่ได้)

gemini-embedding-2 ให้ 3072 มิติโดยปริยาย -> ขอ 768 ให้ตรง ingredients.embedding vector(768) (ทดสอบแล้ว 2026-10-17)
หมายเหตุ: LiteLLM ไม่ส่ง task_type ของ Gemini ไปจริง (ผลเหมือนเดิมทุกตำแหน่ง) จึงไม่ใช้
"""
import os

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm  # noqa: E402

from app.config import get_settings  # noqa: E402

EMBED_DIM = 768


class EmbedFailed(Exception):
    pass


def doc_text(row: dict) -> str:
    """ข้อความที่ embed ต่อวัตถุดิบ (§8.6) — เปลี่ยนสูตรนี้ = ต้อง re-embed ทั้งคลัง"""
    return f"{row['name_th']} {row['family']} {row['description_th']}"


async def embed(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    if not (s.GEMINI_API_KEY and s.EMBEDDING_MODEL):
        raise EmbedFailed("ยังไม่ได้ตั้ง GEMINI_API_KEY / EMBEDDING_MODEL")
    try:
        r = await litellm.aembedding(model=f"gemini/{s.EMBEDDING_MODEL}", input=texts, api_key=s.GEMINI_API_KEY,
                                     dimensions=EMBED_DIM, timeout=30)
    except Exception as e:  # noqa: BLE001
        raise EmbedFailed(f"{type(e).__name__}: {str(e)[:200]}") from e
    vectors = [d["embedding"] for d in r.data]
    if len(vectors) != len(texts) or any(len(v) != EMBED_DIM for v in vectors):
        raise EmbedFailed(f"ได้เวกเตอร์ผิดขนาด (คาด {EMBED_DIM})")
    return vectors


def to_pg(vector: list[float]) -> str:
    """รูปแบบข้อความของ pgvector — ใช้คู่กับ ::vector"""
    return "[" + ",".join(f"{x:.7f}" for x in vector) + "]"
