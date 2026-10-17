"""Re-embed ทั้งคลัง (PRD §8.6) — ใช้เมื่อเปลี่ยนรุ่น embedding หรือสูตร doc_text

    .venv\\Scripts\\python -m app.scripts.reembed_all            # ทุกตัว
    .venv\\Scripts\\python -m app.scripts.reembed_all --missing  # เฉพาะตัวที่ยังไม่มีเวกเตอร์
"""
import argparse
import asyncio

from app.ai.embed import doc_text, embed, to_pg
from app.db import connect

BATCH = 20


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--missing", action="store_true")
    args = ap.parse_args()
    with connect() as conn:
        rows = conn.execute("SELECT id, slug, name_th, family, description_th FROM ingredients"
                            + (" WHERE embedding IS NULL" if args.missing else "") + " ORDER BY id").fetchall()
    done = 0
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        vectors = await embed([doc_text(r) for r in chunk])
        with connect() as conn:
            for r, v in zip(chunk, vectors):
                done += conn.execute(
                    "UPDATE ingredients SET embedding = %s::vector WHERE id = %s AND name_th = %s AND family = %s AND description_th = %s",
                    (to_pg(v), r["id"], r["name_th"], r["family"], r["description_th"])).rowcount
    print(f"embedded {done}/{len(rows)} ingredients")


if __name__ == "__main__":
    asyncio.run(main())
