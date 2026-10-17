"""โหลดข้อมูลที่ rule engine ต้องใช้จากฐานข้อมูล (แยกจาก rules.py ที่เป็นฟังก์ชันล้วน)"""
import psycopg

from app.engine.rules import Ingredient, Pair, PairKey, pair_key


def load_for(conn: psycopg.Connection, slugs: list[str]) -> tuple[dict[str, Ingredient], dict[PairKey, Pair]]:
    slugs = sorted(set(slugs))
    if not slugs:
        return {}, {}
    rows = conn.execute(
        "SELECT id, slug, name_th, note_tier, tone, intensity, longevity, safety_flags, max_pct, safety_verified, is_active "
        "FROM ingredients WHERE slug = ANY(%s)",
        (slugs,),
    ).fetchall()
    kb = {
        r["slug"]: Ingredient(
            slug=r["slug"], name_th=r["name_th"], note_tier=r["note_tier"], tone=r["tone"], intensity=r["intensity"],
            longevity=r["longevity"], safety_flags=tuple(r["safety_flags"] or ()), max_pct=r["max_pct"],
            safety_verified=r["safety_verified"], is_active=r["is_active"],
        )
        for r in rows
    }
    ids = {r["id"]: r["slug"] for r in rows}
    pairs = {}
    if len(ids) >= 2:
        for p in conn.execute(
            "SELECT a_id, b_id, relation, note_th FROM ingredient_pairs WHERE a_id = ANY(%(ids)s) AND b_id = ANY(%(ids)s)",
            {"ids": list(ids)},
        ):
            pairs[pair_key(ids[p["a_id"]], ids[p["b_id"]])] = Pair(relation=p["relation"], note_th=p["note_th"])
    return kb, pairs
