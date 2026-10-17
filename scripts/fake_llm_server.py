"""เปิด API จริงแต่สลับ LLM เป็นตัวปลอมที่ตอบตามบท — ใช้กับ e2e ของหน้าแชทเท่านั้น (ไม่ใช่โค้ดของแอป)

    .venv\\Scripts\\python -X utf8 scripts\\fake_llm_server.py      # ฟังที่ :7860 เหมือน API ปกติ
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402

from app.ai import guide  # noqa: E402
from app.ai.llm import LlmReply  # noqa: E402

SCRIPT = {
    "สดชื่น": {"answer_type": "answered", "reply_th": "ลองมะนาวเป็นกลิ่นต้น และวานิลลาเป็นกลิ่นฐานดูครับ มะลิที่เลือกไว้ก็เข้ากันดี",
               "citations": [{"slug": "lime", "field": "description_th"}, {"slug": "vanilla", "field": "description_th"},
                             {"slug": "jasmine", "field": "description_th"}],
               "suggestions": [{"slug": "lime", "tier": "top", "reason_th": "เปรี้ยวสดจี๊ด"},
                               {"slug": "vanilla", "tier": "base", "reason_th": "หวานอุ่น"},
                               {"slug": "jasmine", "tier": "heart", "reason_th": "ดอกไม้ขาว"}]},
    "เผ็ด": {"answer_type": "answered", "reply_th": "ขิงให้ความเผ็ดอุ่นสดครับ",
             "citations": [{"slug": "ginger", "field": "description_th"}],
             "suggestions": [{"slug": "ginger", "tier": "top", "reason_th": "เผ็ดอุ่น"}]},
}


async def fake_complete_json(messages, **kw):
    q = messages[-1]["content"]
    for key, reply in SCRIPT.items():
        if key in q:
            return LlmReply(text=json.dumps(reply, ensure_ascii=False), model="fake-e2e")
    return LlmReply(text=json.dumps({"answer_type": "dont_know", "reply_th": "ยังไม่มีข้อมูลครับ", "citations": [], "suggestions": []},
                                    ensure_ascii=False), model="fake-e2e")


guide.complete_json = fake_complete_json

if __name__ == "__main__":
    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=7860, log_level="warning")
