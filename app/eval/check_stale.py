"""หาข้อใน golden set ที่ต้องตรวจคำตอบที่ถูกใหม่ เมื่อแก้วัตถุดิบ (PRD §18.6)

    python -m app.eval.check_stale --slug lemongrass [--slug jasmine ...]
    python -m app.eval.check_stale --since-seed      # เทียบ seed/ingredients.json กับ DB: ตัวที่ต่างกันคือตัวที่ถูกแก้

ข้อที่อ้าง slug นั้น (citations / acceptable_slugs) หรือเอ่ยชื่อในคำถาม จะถูกแสดง — ให้เจ้าของตรวจคำตอบที่ถูกใหม่
"""
import argparse
import json
from pathlib import Path

from app.eval.checks import load_set

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ("name_th", "note_tier", "family", "tone", "intensity", "longevity", "description_th", "plant_info_th",
          "safety_flags", "safety_verified", "max_pct")


def changed_vs_db() -> list[str]:
    from app.db import connect

    seed = {i["slug"]: i for i in json.loads((ROOT / "seed/ingredients.json").read_text(encoding="utf-8"))}
    with connect() as conn:
        db = {r["slug"]: r for r in conn.execute(f"SELECT slug, {', '.join(FIELDS)} FROM ingredients")}
    out = []
    for slug, s in seed.items():
        d = db.get(slug)
        if d is None or any((float(d[f]) if f == "max_pct" and d[f] is not None else d[f]) != s.get(f) for f in FIELDS):
            out.append(slug)
    return sorted(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", action="append", default=[])
    ap.add_argument("--since-seed", action="store_true")
    ap.add_argument("--set", default="tests/eval/golden_set.yaml")
    args = ap.parse_args()

    slugs = set(args.slug) | (set(changed_vs_db()) if args.since_seed else set())
    if not slugs:
        print("ไม่มีวัตถุดิบที่เปลี่ยน")
        return
    seed = {i["slug"]: i for i in json.loads((ROOT / "seed/ingredients.json").read_text(encoding="utf-8"))}
    names = {s: seed[s]["name_th"] for s in slugs if s in seed}
    print(f"วัตถุดิบที่เปลี่ยน: {', '.join(sorted(slugs))}\n")
    hits = 0
    for item in load_set(ROOT / args.set):
        refs = {c["slug"] for c in (item.get("expected_citations") or []) + (item.get("expected_citations_any") or [])}
        refs |= set(item.get("acceptable_slugs") or [])
        why = sorted(refs & slugs) + [f"ชื่อ '{n}' ในคำถาม" for s, n in names.items() if n in item["question"] and s not in refs]
        if why:
            hits += 1
            print(f"{item['id']:6} [{item['status']}] {item['question']}  <- {', '.join(why)}")
    print(f"\n{hits} ข้อต้องให้เจ้าของตรวจคำตอบที่ถูกใหม่")


if __name__ == "__main__":
    main()
