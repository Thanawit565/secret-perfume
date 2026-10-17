---
name: milestone-dod
description: นิยามว่าเสร็จ (Definition of Done) ที่วัดได้ของ milestone M0–M6 ในแผน PRD §14 ใช้ก่อนเริ่มและก่อนประกาศว่า milestone ใดเสร็จ หรือเมื่อผู้ใช้ถามว่า "ทำถึงไหนแล้ว / เสร็จหรือยัง / ต่อไปทำอะไร"
---

# Milestone Definition of Done (PRD §14)

ทำตามลำดับ M0 → M6 ไม่ข้ามเอง · เริ่มแต่ละ M ด้วยการบอกผู้ใช้ว่าจะทำอะไร/DoD ข้อไหน · จบด้วยตารางหลักฐานด้านล่าง
ก่อนบอก "เสร็จ": ทดสอบปลายทางจริง · สั่งรันทันที (ไม่รอ cron) · ยืนยันว่า "ผลว่าง" ไม่ได้มาจากค้นผิดที่ · มี fallback · อ่านผลลัพธ์เคสขอบด้วยตา (เทสต์เขียวโกหกได้)

| M | DoD (ต้องมีหลักฐานทุกข้อ) |
|---|---|
| **M0** Setup | โครง FastAPI + Astro รันได้ local · `GET /health` ตอบ 200 · Docker Redis ขึ้น · `ollama list` เห็นรุ่นที่ตั้งใน config (ยืนยันชื่อรุ่นจริง) · `.env.example` ครบ §12 (ไม่มีค่าจริง) · `.gitignore` กัน `.env` · `check Node engines` ผ่าน · ไม่มีบัตรผูกกับบัญชีใด (ถามผู้ใช้ยืนยัน) |
| **M1** Data + F1 | migration §6 รันได้ (รวมตารางใหม่ v1.1) · `seed/ingredients.json` ≥ 25 ตัว + คู่ good/clash ≥ 20 · script โหลด seed idempotent · หน้า `/ingredients` และ `/ingredients/{slug}` เป็น HTML ที่ **มีเนื้อหาโดยไม่รัน JS** (curl แล้วเห็นชื่อ/คำบรรยาย) · กรอง tier/family/tone ได้ · หน้าแสดง `source_ref` หรือป้ายร่าง |
| **M2** Rule engine + F2 | skill `rule-engine` ครบ: เทสต์ทุกกฎ §7.3 + determinism ข้ามโปรเซส · Builder UI เลือกเกินช่องไม่ได้ · clash ขึ้นคำเตือนก่อนสั่ง · ผลสูตรตัวอย่างที่ขอบอ่านด้วยตาแล้ว |
| **M3** AI ไกด์ F4 | skill `ai-guide` pipeline ครบ · LiteLLM fallback ทำงาน (จำลอง 429 แล้วสลับโมเดลจริง) · ปุ่ม "เพิ่มเข้าสูตร" ใช้ได้ · `to_llm_context()` canary test ผ่าน · golden set เริ่มมี (ร่าง) + `--sample 15` บน Ollama รันได้ |
| **M4** สั่งซื้อ F6 + F5 | สร้างออเดอร์ได้ ได้ order id + token · `PAYMENT_MODE=mock` มีแบนเนอร์ **DEMO — ไม่มีการเก็บเงินจริง** · job `write_mood_card`/`notify_admin` เข้า queue และ **ทำงานภายใน 1 นาที** · retry เมื่อจำลอง 429 · job idempotent (รันซ้ำไม่เปลี่ยนผล) · สั่งขวดเต็มสูตรเดิมจาก order id ได้ · ข้อความ mood สื่อเป็น "แนวโน้ม" |
| **M5** แอดมิน F7 + F8 | CRUD วัตถุดิบ → enqueue `embed_ingredient` → embedding อัปเดตจริง · เปลี่ยนสถานะ `new→paid→mixing→shipped` · ค้นด้วยความรู้สึก 5 คำค้น ผลเกี่ยวข้อง ≥ 3/5 (คนตัดสิน) · เห็นกราฟคำสั่ง Upstash |
| **M5b** Trust & Safety | skill `pdpa-check` ครบทุกข้อ · PII masking + ตัวตรวจ citation + ตัวกรองคำต้องห้าม + handoff + roles/audit log + `/privacy` · **eval ผ่านเกณฑ์ §18.3 ครบทุกตัว (ชุดเต็ม ≥ 60 ข้อ บนโมเดล production)** · golden set เจ้าของตรวจแล้ว (`status: verified`) |
| **M6** Deploy | Cloudflare Pages + HF Spaces + Neon + Upstash ขึ้นจริง · ทดสอบตามหัวข้อ 16 ครบ (unit, eval, security/PDPA, queue, E2E ด้วยมือ, cold start: HF หลับแล้วเปิดหน้าเว็บ → backend ตื่น) · `git grep` secret ไม่เจอ · skill `free-tier-guard` ตรวจทุกบริการ · ทดสอบ **จากมุมผู้ใช้ปลายทางบนเว็บจริง** (ไม่ใช่แค่ status ok) |

## รูปแบบรายงานจบ milestone
ตาราง ข้อ DoD / ผล / หลักฐาน (คำสั่ง+ผล, ชื่อเทสต์) แยก 3 ป้าย: ✅ ยืนยันด้วยการรันจริง · 🔍 ประเมินจากโค้ด/ไฟล์ · ❓ ต้องถามเจ้าของ (เช่น ความถูกต้องของข้อมูลกลิ่น, ค่า IFRA)
เมื่อ M6 เสร็จจริง → **เสนอ** `/crystallize` (ห้ามบันทึกเองโดยไม่ถาม) · บันทึกการเปลี่ยนใจของผู้ใช้พร้อมวันที่ลง `CLAUDE.md`
