"""F1 คลังวัตถุดิบ — GET /api/ingredients, GET /api/ingredients/{slug} (PRD §11)

ค้นหาด้วยความรู้สึก (/api/ingredients/search) เป็น M5 — ต้องประกาศ route นั้น "ก่อน" /{slug}
"""
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.ai.embed import EmbedFailed, embed, to_pg
from app.db import connect, get_conn
from app.kb import FAMILIES, PUBLIC_COLUMNS_SQL, public
from app.privacy.masking import mask_pii
from app.ratelimit import allow

router = APIRouter(prefix="/api/ingredients", tags=["ingredients"])
SEARCH_TOP_K = 5
SEARCH_LIMIT_PER_MIN = 20

TONE_SQL = {"cool": "tone < 0", "neutral": "tone = 0", "warm": "tone > 0"}


@router.get("")
def list_ingredients(
    tier: Literal["top", "heart", "base"] | None = None,
    family: str | None = Query(None, description="กลุ่มกลิ่น เช่น citrus — ตรงกับส่วนใดส่วนหนึ่งของ family"),
    tone: Literal["cool", "neutral", "warm"] | None = None,
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    if family is not None and family not in FAMILIES:
        raise HTTPException(422, f"family ต้องเป็นหนึ่งใน {list(FAMILIES)}")
    where, params = ["is_active"], []
    if tier:
        where.append("note_tier = %s")
        params.append(tier)
    if family:
        where.append("%s = ANY(string_to_array(family, '/'))")
        params.append(family)
    if tone:
        where.append(TONE_SQL[tone])
    rows = conn.execute(
        f"SELECT {PUBLIC_COLUMNS_SQL} FROM ingredients WHERE {' AND '.join(where)} "
        "ORDER BY array_position(ARRAY['top','heart','base'], note_tier), slug",
        params,
    ).fetchall()
    return {"items": [public(r) for r in rows], "count": len(rows)}


@router.get("/search")
async def search(request: Request, q: str = Query(..., min_length=1, max_length=200)) -> dict:
    """F8 ค้นหาด้วยความรู้สึก (pgvector cosine) — ต้องประกาศก่อน /{slug}"""
    ip = request.client.host if request.client else "unknown"
    if not await allow("search", ip, SEARCH_LIMIT_PER_MIN):
        raise HTTPException(429, detail="ค้นหาถี่เกินไป รอสักครู่")
    try:
        [vector] = await embed([mask_pii(q.strip())])  # C4: ข้อความค้นหาก็ mask ก่อนส่งออกนอกระบบ
    except EmbedFailed:
        raise HTTPException(503, detail="ระบบค้นหาไม่พร้อมชั่วคราว ลองเลือกจากตัวกรองแทน") from None
    with connect() as conn:  # เปิดหลัง embed เสร็จ ไม่ถือ connection ระหว่างรอเครือข่าย
        rows = conn.execute(
            f"SELECT {PUBLIC_COLUMNS_SQL}, 1 - (embedding <=> %(v)s::vector) AS score FROM ingredients "
            "WHERE is_active AND embedding IS NOT NULL ORDER BY embedding <=> %(v)s::vector, slug LIMIT %(k)s",
            {"v": to_pg(vector), "k": SEARCH_TOP_K},
        ).fetchall()
    return {"items": [{**public(r), "score": round(float(r["score"]), 3)} for r in rows], "count": len(rows)}


@router.get("/{slug}")
def get_ingredient(slug: str, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    row = conn.execute(f"SELECT id, {PUBLIC_COLUMNS_SQL} FROM ingredients WHERE slug = %s AND is_active", (slug,)).fetchone()
    if row is None:
        raise HTTPException(404, "ไม่พบวัตถุดิบนี้")
    pairs = conn.execute(
        """
        SELECT o.slug, o.name_th, p.relation, p.note_th
        FROM ingredient_pairs p
        JOIN ingredients o ON o.id = CASE WHEN p.a_id = %(id)s THEN p.b_id ELSE p.a_id END
        WHERE (p.a_id = %(id)s OR p.b_id = %(id)s) AND o.is_active
        ORDER BY p.relation DESC, o.slug
        """,
        {"id": row["id"]},
    ).fetchall()
    item = public(row)
    item["pairs"] = [dict(p) for p in pairs]
    return item
