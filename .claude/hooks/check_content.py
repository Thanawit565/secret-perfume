"""PostToolUse (Write|Edit|MultiEdit): ตรวจไฟล์เนื้อหาหลังเขียน

ขอบเขต: seed/**, content/**, src/content/** (เนื้อหาที่ลูกค้าเห็น) — ไม่ตรวจ prompts/ เพราะ prompt ต้องเอ่ยคำต้องห้ามเพื่อสั่งห้าม
ตรวจ 1) คำต้องห้ามตาม app/compliance/forbidden_claims.yaml (PRD §20.9)
     2) seed/ingredients.json ตาม schema และกฎ safety (PRD §6, §13, §19.4)
พบปัญหา -> exit 2 พร้อมรายการ เพื่อให้ Claude แก้ทันที
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import block, read_event  # noqa: E402

event = read_event()
path = ((event.get("tool_input", {}) or {}).get("file_path", "") or "").replace("\\", "/")
root = (event.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).replace("\\", "/")

if not re.search(r"/(seed|content|src/content)/", path + "/") and "/seed/" not in path:
    sys.exit(0)
if not os.path.isfile(path) or not path.endswith((".json", ".md", ".mdx", ".yaml", ".yml", ".txt")):
    sys.exit(0)

with open(path, encoding="utf-8") as f:
    text = f.read()

problems: list[str] = []

# --- 1) คำต้องห้าม ------------------------------------------------------------------
yaml_path = os.path.join(root, "app", "compliance", "forbidden_claims.yaml")
forbidden: list[re.Pattern] = []
negations: list[re.Pattern] = []
if os.path.isfile(yaml_path):
    section = None
    with open(yaml_path, encoding="utf-8") as f:
        for line in f:
            sec = re.match(r"^([a-z_]+):\s*$", line)
            if sec:
                section = sec.group(1)
                continue
            item = re.match(r"^\s+-\s+'(.*)'\s*$", line)
            if item and section:
                try:
                    rx = re.compile(item.group(1), re.IGNORECASE)
                except re.error as e:
                    problems.append(f"forbidden_claims.yaml: regex ผิดรูปแบบ ({e}): {item.group(1)}")
                    continue
                (negations if section == "allow_negations" else forbidden).append(rx)
else:
    problems.append("ไม่พบ app/compliance/forbidden_claims.yaml — ตรวจคำต้องห้ามไม่ได้")

for rx in forbidden:
    for m in rx.finditer(text):
        # ผ่านถ้าอยู่ในประโยคปฏิเสธที่อนุญาต เช่น "ไม่ได้ช่วยรักษา"
        window_start = max(0, m.start() - 12)
        if any(n.search(text[window_start : m.end() + 2]) for n in negations):
            continue
        ctx = text[max(0, m.start() - 15) : m.end() + 15].replace("\n", " ")
        problems.append(f"คำต้องห้าม (§20.9) '{m.group(0)}' ใกล้ \"…{ctx}…\"")

# --- 2) seed/ingredients.json -----------------------------------------------------
if os.path.basename(path) == "ingredients.json" and "/seed/" in path:
    try:
        data = json.loads(text)
        items = data["ingredients"] if isinstance(data, dict) else data
        assert isinstance(items, list)
    except Exception as e:
        block(f"seed/ingredients.json อ่านเป็น JSON ไม่ได้ ({e})")

    required = ["slug", "name_th", "name_en", "note_tier", "family", "tone", "intensity", "longevity", "description_th"]
    families = {"citrus", "floral", "green", "herbal", "spicy", "woody", "resin", "sweet", "earthy"}
    seen: set[str] = set()
    for i, it in enumerate(items):
        tag = f"[{i}] {it.get('slug', '?')}"
        for k in required:
            if it.get(k) in (None, ""):
                problems.append(f"{tag}: ขาดฟิลด์ {k}")
        slug = it.get("slug")
        if slug in seen:
            problems.append(f"{tag}: slug ซ้ำ")
        seen.add(slug)
        if it.get("note_tier") not in ("top", "heart", "base"):
            problems.append(f"{tag}: note_tier ต้องเป็น top/heart/base")
        if not (isinstance(it.get("tone"), int) and -2 <= it["tone"] <= 2):
            problems.append(f"{tag}: tone ต้องเป็นจำนวนเต็ม -2..2")
        for k in ("intensity", "longevity"):
            if not (isinstance(it.get(k), int) and 1 <= it[k] <= 5):
                problems.append(f"{tag}: {k} ต้องเป็นจำนวนเต็ม 1..5")
        for fam in str(it.get("family", "")).split("/"):
            if fam and fam not in families:
                problems.append(f"{tag}: family '{fam}' ไม่อยู่ในรายการ {sorted(families)}")
        # กฎ safety: ห้ามติดว่าตรวจแล้วโดยไม่มีหลักฐาน (PRD §13, §19.4)
        if it.get("safety_verified") is True:
            for k in ("max_pct", "source_ref", "verified_by", "verified_at"):
                if it.get(k) in (None, ""):
                    problems.append(f"{tag}: safety_verified=true แต่ไม่มี {k} (ห้ามเดาค่า — ปล่อย false/NULL จนกว่าจะมีแหล่งที่มา)")
        if it.get("max_pct") is not None and it.get("safety_verified") is not True:
            problems.append(f"{tag}: มี max_pct แต่ safety_verified ไม่ใช่ true — ตรวจแหล่งที่มา (IFRA/SDS) ก่อนใส่ค่า")

    if len(items) < 25:
        print(f"หมายเหตุ: seed มี {len(items)} ตัว (เป้าหมาย F1 ≥ 25) — ยังไม่ครบ", file=sys.stderr)

if problems:
    block("check_content: พบปัญหาใน " + os.path.relpath(path, root).replace("\\", "/") + "\n- " + "\n- ".join(problems[:30]))
