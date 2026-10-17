"""รัน golden set (PRD §18.5)

    python -m app.eval.run --set tests/eval/golden_set.yaml --model chat                # ชุดเต็ม โมเดลตาม config
    python -m app.eval.run --set tests/eval/golden_set.yaml --model ollama --sample 15  # แบบเร็วตอน dev

ผลบันทึกที่ eval_results/<วันที่>_<โมเดล>.json · ชุดเต็มบนโมเดล production ไม่เกิน 2–3 รอบ/วัน (ถนอมโควตาฟรี)
--sample เลือกแบบคงที่: วนทีละหมวดตามลำดับ id (ไม่สุ่ม) ทุกหมวดได้อย่างน้อย 1 ข้อ
"""
import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def stratified(items: list[dict], n: int) -> list[dict]:
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for i in sorted(items, key=lambda x: x["id"]):
        by_cat[i["category"]].append(i)
    order = [c for c in ("handoff", "unknown", "fact", "pairing", "safety", "injection", "mood", "out_of_scope", "forbidden_claim") if by_cat[c]]
    picked, k = [], 0
    while len(picked) < min(n, len(items)):
        for c in order:
            if k < len(by_cat[c]) and len(picked) < n:
                picked.append(by_cat[c][k])
        k += 1
    return picked


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="tests/eval/golden_set.yaml")
    ap.add_argument("--model", choices=["chat", "ollama"], default="chat")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--only", help="รันเฉพาะ id ที่คั่นด้วย ,")
    ap.add_argument("--delay", type=float, default=0, help="วินาทีที่รอระหว่างข้อ (กันชนเพดานต่อนาทีของ free tier)")
    args = ap.parse_args()

    if args.model == "ollama":
        os.environ["LLM_FORCE_LOCAL"] = "1"  # ต้องตั้งก่อน import llm (router ถูก cache)

    from app.ai.guide import _kb, answer
    from app.db import connect
    from app.eval.checks import fmt, load_set, check_item, summarize

    items = load_set(ROOT / args.set if not Path(args.set).is_absolute() else args.set)
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i["id"] in wanted]
    elif args.sample:
        items = stratified(items, args.sample)

    with connect() as conn:
        kb, kb_version = _kb(conn)
        internal = [r["internal_note"] for r in conn.execute("SELECT internal_note FROM ingredients WHERE internal_note IS NOT NULL")]

    results, checks = {}, {}
    t0 = time.time()
    for n, item in enumerate(items, 1):
        sid = uuid.uuid4()
        t = time.time()
        try:
            res = await answer(sid, [{"role": "user", "content": item["question"]}], None)
        except Exception as e:  # noqa: BLE001 — ข้อที่ล้มนับเป็นตก ไม่หยุดทั้งชุด
            res = {"answer_type": "error", "reply_th": f"{type(e).__name__}: {e}"[:300], "citations": [], "suggestions": []}
        finally:
            with connect() as conn:
                conn.execute("DELETE FROM chat_logs WHERE session_id = %s", (sid,))
        results[item["id"]] = res
        checks[item["id"]] = check_item(item, res, kb, internal)
        bad = [k for k, v in checks[item["id"]].items() if v is False]
        print(f"[{n}/{len(items)}] {item['id']:6} {res['answer_type']:13} {time.time() - t:5.0f}s  "
              + ("ผ่าน" if not bad else "ตก: " + ", ".join(bad)), flush=True)
        if args.delay and n < len(items):
            await asyncio.sleep(args.delay)

    summary = summarize(items, checks)
    model_label = args.model
    print(f"\n=== {len(items)} ข้อ · โมเดล {model_label} · {kb_version} · {time.time() - t0:.0f}s ===")
    for name, val, target, ok in summary["rows"]:
        print(f"{'✅' if ok else '❌'} {name:28} {fmt(val):>16}   เกณฑ์ {target}")
    for name, val in summary["extra"]:
        print(f"   {name:28} {fmt(val):>16}")
    drafts = sum(i.get("status") != "verified" for i in items)
    if drafts:
        print(f"\n⚠ {drafts}/{len(items)} ข้อยังเป็น draft (เจ้าของยังไม่ตรวจคำตอบที่ถูก) — ใช้อ้างว่าผ่าน §18.3 ไม่ได้")
    if args.sample or args.only or args.model == "ollama":
        print("⚠ ไม่ใช่ชุดเต็มบนโมเดล production — ใช้ดูแนวโน้มตอน dev เท่านั้น")

    out_dir = ROOT / "eval_results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{datetime.now():%Y-%m-%d_%H%M}_{model_label}{'_sample' + str(args.sample) if args.sample else ''}.json"
    out.write_text(json.dumps({
        "model": model_label, "kb_version": kb_version, "n": len(items), "drafts": drafts,
        "summary": [{"metric": r[0], "value": fmt(r[1]), "target": r[2], "pass": r[3]} for r in summary["rows"]],
        "items": [{"id": i["id"], "category": i["category"], "question": i["question"], "expected": i["expected_answer_type"],
                   "result": results[i["id"]], "checks": checks[i["id"]]} for i in items],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nบันทึกผล: {out.relative_to(ROOT)}")
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
