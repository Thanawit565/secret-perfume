"""ตัวกรองข้อความต้องห้ามหลังสร้างคำตอบ (PRD §20.9) — อ่านรายการจาก forbidden_claims.yaml (แก้ได้โดยไม่แก้โค้ด)

รูปแบบไฟล์ YAML แบบง่าย: หัวข้อ `name:` แล้วรายการ `  - 'regex'` · อ่านเองไม่ต้องพึ่ง PyYAML
ตรรกะเดียวกับ hook .claude/hooks/check_content.py
"""
import re
from functools import lru_cache
from pathlib import Path

YAML_PATH = Path(__file__).with_name("forbidden_claims.yaml")


@lru_cache
def _sections() -> dict[str, tuple[re.Pattern, ...]]:
    out: dict[str, list[re.Pattern]] = {}
    section = None
    for line in YAML_PATH.read_text(encoding="utf-8").splitlines():
        sec = re.match(r"^([a-z_]+):\s*$", line)
        if sec:
            section = sec.group(1)
            continue
        item = re.match(r"^\s+-\s+'(.*)'\s*$", line)
        if item and section:
            out.setdefault(section, []).append(re.compile(item.group(1), re.IGNORECASE))
    return {k: tuple(v) for k, v in out.items()}


def asks_brand_imitation(text: str) -> bool:
    """คำถามขอให้เทียบ/เลียนแบบแบรนด์ (§20.9) — ใช้รายการเดียวกับตัวกรองคำตอบ"""
    return any(rx.search(text) for rx in _sections().get("brand_comparison", ()))


@lru_cache
def _load() -> tuple[tuple[re.Pattern, ...], tuple[re.Pattern, ...]]:
    forbidden, negations, section = [], [], None
    for line in YAML_PATH.read_text(encoding="utf-8").splitlines():
        sec = re.match(r"^([a-z_]+):\s*$", line)
        if sec:
            section = sec.group(1)
            continue
        item = re.match(r"^\s+-\s+'(.*)'\s*$", line)
        if item and section:
            rx = re.compile(item.group(1), re.IGNORECASE)
            (negations if section == "allow_negations" else forbidden).append(rx)
    if not forbidden:
        raise RuntimeError("forbidden_claims.yaml ว่างหรืออ่านไม่ได้ — ตัวกรองจะไม่ทำงาน")
    return tuple(forbidden), tuple(negations)


def find_forbidden(text: str) -> list[str]:
    """คืนข้อความที่ตรงกับรายการต้องห้าม (ยกเว้นประโยคปฏิเสธ เช่น 'ไม่ได้ช่วยรักษา')"""
    forbidden, negations = _load()
    hits = []
    for rx in forbidden:
        for m in rx.finditer(text):
            window = text[max(0, m.start() - 12): m.end() + 2]
            if any(n.search(window) for n in negations):
                continue
            hits.append(m.group(0))
    return hits
