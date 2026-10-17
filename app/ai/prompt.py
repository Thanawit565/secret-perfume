"""ประกอบ system prompt ของ AI ไกด์จาก prompts/guide_system.th.md"""
import json
import re
from functools import lru_cache
from pathlib import Path

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


@lru_cache
def _template(name: str) -> str:
    raw = (PROMPTS / name).read_text(encoding="utf-8")
    return re.sub(r"<!--.*?-->", "", raw, flags=re.S).strip()  # คอมเมนต์สำหรับคนเท่านั้น ไม่ส่งให้โมเดล


def build_system_prompt(kb_items: list[dict], kb_version: str, current_blend: dict[str, list[str]] | None) -> str:
    blend = "ยังไม่ได้เลือก"
    if current_blend and any(current_blend.values()):
        blend = json.dumps({t: current_blend.get(t, []) for t in ("top", "heart", "base")}, ensure_ascii=False)
    text = (
        _template("guide_system.th.md")
        .replace("{{kb_version}}", kb_version)
        .replace("{{kb_json}}", json.dumps(kb_items, ensure_ascii=False, separators=(",", ":")))
        .replace("{{current_blend}}", blend)
    )
    if "{{" in text:
        raise RuntimeError("system prompt ยังมี placeholder ที่ไม่ถูกแทน")
    return text
