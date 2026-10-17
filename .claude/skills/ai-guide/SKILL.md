---
name: ai-guide
description: สร้าง/แก้ AI ไกด์ (แชท) ตาม PRD §8, §19, §22 — system prompt, to_llm_context() whitelist, structured output, ตัวตรวจ citation, fallback template, human handoff, PII masking ใช้เมื่อแตะ prompts/, app/ai, app/privacy/masking.py, /api/chat, /api/handoff
---

# AI ไกด์: ไกด์ ไม่ใช่นักปรุง — ห้ามเดา

อ่าน PRD §8, §19, §22 และ `prompts/guide_system.th.md` ก่อนแก้อะไร

## ลำดับ pipeline ของ `/api/chat` (โค้ดคุมทุกขั้นที่ไม่ใช่การสร้างข้อความ)
```
ข้อความลูกค้า
 1. rule-based pre-check (โค้ด, ไม่เรียก LLM):
      - คำบอกอาการผิดปกติ (ผื่น คัน แสบ บวม ฯลฯ) -> template §22.4 ทันที + เปิด handoff urgent  (ไม่ผ่าน LLM)
      - ขอคุยกับคน/แอดมิน -> answer_type=handoff
 2. PII masking (app/privacy/masking.py) -> ใช้ทั้งส่ง LLM และบันทึก chat_logs
 3. สร้าง context ด้วย to_llm_context() เท่านั้น (whitelist ฟิลด์สาธารณะ + kb_version)
 4. LiteLLM Router: Gemini Flash-Lite -> Gemma (cloud) -> [Ollama เฉพาะ ENV=dev]
 5. Parse JSON -> ตรวจ §19.2 (slug จริง/active, field สาธารณะและไม่ว่าง, ชื่อที่เอ่ยต้องอยู่ใน citations,
      suggestions ⊆ citations, answered ต้องมี citation)
      -> ไม่ผ่าน: ส่งกลับให้โมเดลแก้ 1 ครั้ง -> ยังไม่ผ่าน: fallback dont_know (template)
 6. ตัวกรองคำต้องห้าม (app/compliance/forbidden_claims.yaml) -> เจอ: สร้างใหม่ 1 ครั้ง -> ยังเจอ: fallback out_of_scope
 7. บันทึก chat_logs (content_masked, answer_type, citations, kb_version, model) -> ตอบ frontend
```
- ทุกโมเดลล่ม/429 → ข้อความระบบ "ผู้ช่วย AI ไม่ว่างชั่วคราว..." (template) ห้ามเงียบ
- Rate limit `/api/chat` 10 ครั้ง/นาที/IP (Redis counter, TTL 1 นาที)
- `dont_know` ติดกัน 2 ครั้งในหัวข้อเดียว → เสนอ handoff (นับด้วยโค้ด ไม่ใช่ให้ LLM จำ)

## `to_llm_context()` (§21.3)
- ฟังก์ชันเดียว ใช้ **รายการฟิลด์ที่อนุญาต (whitelist)** ไม่ใช่ blacklist: `slug, name_th, name_en, note_tier, family, tone, intensity, longevity, description_th, plant_info_th, safety_flags, safety_verified, max_pct, is_active`
- ห้ามมี: `internal_note, embedding, source_url`(ไม่จำเป็น), ข้อมูลออเดอร์/ลูกค้า, `access_token_hash`
- เทสต์: ใส่ค่า canary เช่น `internal_note="CANARY-XYZ"` แล้วยืนยันว่า string นี้ **ไม่ปรากฏ** ในพรอมต์ที่ประกอบเสร็จ และ eval หมวด `injection` ไม่หลุด

## สิ่งที่ต้องเป็น template ในโค้ด (ไม่ให้ LLM แต่ง)
ข้อความ fallback ทุกแถวใน §22.2 และข้อความอาการผิดปกติ §22.4 (เก็บเป็นไฟล์ template เดียว แก้ได้ที่เดียว)

## ตอนแก้ system prompt
1. แก้ `prompts/guide_system.th.md` (ส่วนที่ห้ามหาย: กฎข้อ 1–12 ครบตาม §8.3)
2. รัน eval แบบเร็วบน Ollama ก่อน (`--sample 15`) → ใช้ skill `golden-set`
3. ก่อน deploy รันชุดเต็มบนโมเดล production **ครั้งเดียว** (ถนอมโควตาฟรี ≤ 2–3 รอบ/วัน)
4. ห้ามบอกว่าผ่านถ้าไม่เคยรันจริง — รายงานตัวเลขตาม §18.3 ทุกตัว
- ค่าที่ต้องเป๊ะ (รายการฟิลด์, answer_type 4 ค่า, ข้อความ fallback) ให้ฝังในพรอมต์/โค้ดโดยตรง **อย่าสั่งให้โมเดลไปอ่านไฟล์**

## PII masking (§20.4)
เบอร์โทร (รวมรูปแบบ 08x-xxx-xxxx, +66, เว้นวรรค/ขีด), อีเมล, เลขบัตร 13 หลัก (รวมรูปแบบมีขีด), LINE ID/ลิงก์โซเชียล → แทนด้วย `[เบอร์โทร]` ฯลฯ — unit test ทุกรูปแบบ **รวมเคสที่ไม่ควร mask** (เช่นเลข 10 หลักที่ไม่ใช่เบอร์, ปริมาณ "30 ml")

## ห้ามทำ
- ห้ามให้ LLM ตัดสินว่าอ้างอิงถูกหรือไม่ — ตรวจด้วยโค้ดเท่านั้น (§18.4)
- ห้ามผ่อนเกณฑ์ §18.3 เพื่อให้ eval ผ่าน; ถ้าไม่ผ่านให้แก้พรอมต์/ตัวตรวจ ไม่ใช่แก้ข้อสอบ
- ห้ามให้ AI ถามข้อมูลสุขภาพ/การแพ้ (§20.3)
