"""โหลด seed/ingredients.json + seed/pairs.json เข้าฐานข้อมูล (รันซ้ำได้ ผลเท่าเดิม)

    .venv\\Scripts\\python -m app.scripts.load_seed

- วัตถุดิบ: upsert ตาม slug · ถ้าข้อความที่ใช้ embed (name_th/family/description_th) เปลี่ยน -> ล้าง embedding (§8.6)
- คู่กลิ่น: เก็บ a_id < b_id · ไฟล์ seed คือแหล่งความจริงช่วงแรก -> คู่ที่ไม่อยู่ในไฟล์ถูกลบ
- วัตถุดิบที่ไม่อยู่ในไฟล์ ไม่ลบ (อาจมีออเดอร์อ้างอยู่) แค่รายงาน
- ใช้ role app_runtime (ข้อมูลอย่างเดียว)
"""
import json
import sys
from pathlib import Path

import psycopg

from app.config import get_settings

ROOT = Path(__file__).resolve().parents[2]
SEED_KB_VERSION = "kb-2026.10.0-draft"

COLUMNS = [
    "slug", "name_th", "name_en", "note_tier", "family", "tone", "intensity", "longevity",
    "description_th", "plant_info_th", "safety_flags", "max_pct", "safety_verified", "is_active",
    "source_ref", "source_url", "internal_note",
]

UPSERT = f"""
INSERT INTO ingredients ({", ".join(COLUMNS)})
VALUES ({", ".join("%(" + c + ")s" for c in COLUMNS)})
ON CONFLICT (slug) DO UPDATE SET
  {", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS if c != "slug")},
  embedding = CASE
    WHEN (ingredients.name_th, ingredients.family, ingredients.description_th)
         IS DISTINCT FROM (EXCLUDED.name_th, EXCLUDED.family, EXCLUDED.description_th)
    THEN NULL ELSE ingredients.embedding END,
  updated_at = now()
WHERE ({", ".join("ingredients." + c for c in COLUMNS if c != "slug")})
      IS DISTINCT FROM ({", ".join("EXCLUDED." + c for c in COLUMNS if c != "slug")})
RETURNING (xmax = 0) AS inserted
"""


def load_json(name: str) -> list[dict]:
    return json.loads((ROOT / "seed" / name).read_text(encoding="utf-8"))


def main() -> None:
    ingredients = load_json("ingredients.json")
    pairs = load_json("pairs.json")
    slugs = [i["slug"] for i in ingredients]
    if len(slugs) != len(set(slugs)):
        sys.exit("slug ซ้ำใน seed/ingredients.json")
    missing = sorted({p[k] for p in pairs for k in ("a", "b")} - set(slugs))
    if missing:
        sys.exit(f"pairs.json อ้าง slug ที่ไม่มี: {missing}")

    inserted = updated = 0
    with psycopg.connect(get_settings().DATABASE_URL.strip()) as conn:
        with conn.transaction():
            for item in ingredients:
                row = {c: item.get(c) for c in COLUMNS}
                row["safety_flags"] = row["safety_flags"] or []
                r = conn.execute(UPSERT, row).fetchone()
                if r is not None:
                    inserted += r[0]
                    updated += not r[0]

            ids = dict(conn.execute("SELECT slug, id FROM ingredients").fetchall())
            wanted = {}
            for p in pairs:
                a, b = sorted((ids[p["a"]], ids[p["b"]]))
                if (a, b) in wanted:
                    sys.exit(f"คู่ซ้ำ: {p['a']} / {p['b']}")
                wanted[(a, b)] = (p["relation"], p.get("note_th"))
            existing = {(a, b) for a, b in conn.execute("SELECT a_id, b_id FROM ingredient_pairs")}
            for (a, b) in existing - wanted.keys():
                conn.execute("DELETE FROM ingredient_pairs WHERE a_id = %s AND b_id = %s", (a, b))
            for (a, b), (rel, note) in wanted.items():
                conn.execute(
                    "INSERT INTO ingredient_pairs (a_id, b_id, relation, note_th) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (a_id, b_id) DO UPDATE SET relation = EXCLUDED.relation, note_th = EXCLUDED.note_th "
                    "WHERE (ingredient_pairs.relation, ingredient_pairs.note_th) IS DISTINCT FROM (EXCLUDED.relation, EXCLUDED.note_th)",
                    (a, b, rel, note),
                )
            conn.execute(
                "INSERT INTO kb_versions (version, note) VALUES (%s, %s) ON CONFLICT (version) DO NOTHING",
                (SEED_KB_VERSION, "seed ร่างโดย Claude รอนักปรุงตรวจ"),
            )
            extra = sorted(set(ids) - set(slugs))
            removed_pairs = len(existing - wanted.keys())

    print(f"ingredients: {len(slugs)} in file · inserted {inserted} · updated {updated} · unchanged {len(slugs) - inserted - updated}")
    print(f"pairs: {len(wanted)} in file · removed {removed_pairs} not in file")
    if extra:
        print(f"note: ingredients in DB but not in file (kept): {extra}")


if __name__ == "__main__":
    main()
