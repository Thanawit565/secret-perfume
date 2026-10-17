# บันทึกตรวจเพดานฟรี (skill free-tier-guard)

ตรวจจากหน้าทางการด้วย WebFetch — ตัวเลขเปลี่ยนได้ ตรวจซ้ำก่อนสมัคร/ก่อน deploy

## 2026-10-17

| บริการ | URL ที่ตรวจ | สิ่งที่เห็น | ผ่าน C1–C5? |
|---|---|---|---|
| Neon Postgres | https://neon.com/pricing | Free "permanent (not a trial); no credit card required" · 1 GB/project (PRD เขียน 0.5 GB — ตอนนี้มากกว่า) · 100 CU-hours/project · เกินแล้ว **suspend ไม่คิดเงิน** "None of these limits delete your data" · suspend หลังว่าง 5 นาที · pgvector มีทุกแผน · หน้าไม่ได้ระบุ region และเรื่องเชิงพาณิชย์ | ✅ |
| Upstash Redis | https://upstash.com/pricing/redis | 500K คำสั่ง/เดือน, 250 MB, 10 GB bandwidth · **"Once you enter your credit card, your database will be upgraded to the pay-as-you-go plan"** · ไม่ได้บอกว่าเกินโควตาฟรีแล้วเกิดอะไร · จำนวน DB ฟรีขัดกันเอง (1 vs 10) | ✅ ถ้า **ไม่ใส่บัตรเด็ดขาด** · ⚠️ พฤติกรรมเมื่อเกินโควตายังไม่ชัด |
| Hugging Face Spaces | https://huggingface.co/docs/hub/spaces-overview | **"Gradio and Docker Spaces run on compute and require a paid plan to create: PRO for personal accounts"** · Static Spaces ฟรี · outbound ได้เฉพาะพอร์ต 80/443/8080 (Postgres 5432 / Redis 6379 ถูกบล็อก) | ❌ **ใช้เป็น backend ตาม PRD ไม่ได้แล้ว** (ต้องจ่าย PRO = ผิด C1) |
| Render (web service) | https://render.com/docs/free | 750 ชม./เดือน · หลับหลังไม่มี traffic 15 นาที ตื่น ~1 นาที · **ไม่มีวิธีชำระเงิน = เกินแล้ว suspend ไม่คิดเงิน** · background worker / cron job ไม่ฟรี (ฟรีเฉพาะ web service, Postgres, Key Value) · outbound บล็อกแค่พอร์ตอีเมล · Docker: หน้า docs ไม่ระบุชัดว่าใช้กับ instance ฟรีได้ → ต้องเช็กตอนสร้าง | ✅ ถ้าไม่ใส่บัตร (C5 ห้ามแค่ Render **Postgres**) |
| Koyeb | https://www.koyeb.com/pricing | ไม่มี compute instance ฟรี (ฟรีแค่ Postgres 5h) | ❌ |
| Gemini API | https://ai.google.dev/gemini-api/docs/pricing | Free tier มี `gemini-2.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, Gemma 4 (ไม่ระบุ model ID), embedding `gemini-embedding-2` · Free: **"Content used to improve our products"** · หน้าไม่ได้พูดถึง Cloud Billing | ✅ (ต้อง mask PII ตาม C4) · บัตรผู้ใช้ผูก GCP อยู่ → ใช้ project ใหม่ที่ไม่ link billing |
| Cloudflare Pages | https://developers.cloudflare.com/pages/platform/limits/ | 500 builds/เดือน, build ทีละ 1, timeout 20 นาที, 100 projects, 20,000 ไฟล์/site · หน้าไม่ได้บอกเรื่องบัตร | ✅ (ผู้ใช้ยืนยันว่าไม่เคยใส่บัตร) |
| Telegram Bot API | — | ไม่ได้ตรวจหน้าราคา (Bot API ฟรี ไม่มีแผนเสียเงินสำหรับการส่งข้อความปกติ — จากความจำ) | ✅ (ความจำ ยังไม่ตรวจ) |

## 2026-10-17 (ตรวจซ้ำก่อน M6)
| บริการ | สิ่งที่เห็นเพิ่ม | ผลต่อการออกแบบ |
|---|---|---|
| Render | เกิน bandwidth/build minutes **ถ้ามีบัตร = เรียกเก็บเงิน** · ไม่มีบัตร = suspend ทุก service ฟรีถึงสิ้นเดือน · filesystem หายทุกครั้งที่หลับ/deploy · เตือน "Do not use them for production" | **ห้ามใส่บัตรใน Render เด็ดขาด** · ไม่เก็บไฟล์ในเครื่อง (ใช้ Neon) · worker รันใน container เดียวกับ API (start.sh) · cron 03:00 อาจไม่รันตอนหลับ -> worker ตามลบตอนตื่น (`purge_is_due`) |
| Upstash | ตัวเลขเดิม (500K/250MB/10GB) · ยังไม่ระบุว่าเกินแล้วเกิดอะไร | `poll_delay=20` + Render หลับเมื่อว่าง -> ใช้คำสั่งเฉพาะช่วงมีคนใช้ · ดูกราฟ Console 2–3 วันแรก |
