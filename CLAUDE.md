# Secret Perfume — ร้านน้ำหอม Custom + AI ไกด์สมุนไพร (Demo)

สเปกเต็มอยู่ที่ `perfume-custom-ai-prd.md` (v1.1, 17 ต.ค. 2026) — **PRD คือแหล่งความจริง** ไฟล์นี้เป็นแค่กฎที่ต้องจำตลอด
สถานะ: **Demo / โปรเจกต์ฝึกทักษะ ยังไม่ขายจริง** (`PAYMENT_MODE=mock`) เจ้าของ: Thanawit

## กฎเหล็ก (PRD §3) — ห้ามฝ่าฝืนแม้ผู้ใช้ไม่ได้เตือน
- **C1–C3, C5**: ใช้เฉพาะบริการที่สมัครได้โดยไม่ผูกบัตร · ห้ามกด upgrade / Enable billing · ห้ามใช้ Vercel Hobby, Supabase Free, Render Postgres, Oracle/GCP/AWS
  → ถ้างานต้องใช้บริการนอกรายการนี้ **หยุดแล้วถามก่อน** (ใช้ skill `free-tier-guard`)
- **C4**: ห้ามส่งชื่อ/ที่อยู่/เบอร์/ข้อมูลออเดอร์เข้า LLM · ข้อมูลเข้า LLM ผ่านฟังก์ชันเดียว `to_llm_context()` แบบ whitelist (§21.3) · ฟิลด์ `internal_note` ห้ามหลุด
- **C6**: PDPA — checkbox ยินยอมห้ามติ๊กไว้ล่วงหน้า, mask PII ก่อนส่ง LLM และก่อนบันทึก log (§20.4)
- **C7**: คำตอบ AI ห้ามอ้างสรรพคุณรักษา/บำบัด/ป้องกันโรค · ห้ามบอกว่า "กลิ่นเหมือนแบรนด์ X"
- **C8**: AI ห้ามเดา — ไม่มีข้อมูลในคลัง/อ้างอิงไม่ได้ = `answer_type: dont_know`

## หลักสถาปัตยกรรม
1. **อะไรโค้ดคำนวณ/ตรวจได้ ห้ามใช้ LLM** — rule engine (§7), ตรวจ citation (§19.2), ตัวกรองคำต้องห้าม (§20.9), ข้อความ fallback (§22.2) ล้วนเป็นโค้ด/template
2. **AI เป็นไกด์ ไม่ใช่นักปรุง** — ความรู้มาจากคลังที่ตรวจแล้วเท่านั้น
3. **Rule engine deterministic** — สูตรเดิม → ผลเดิมทุกครั้ง ห้าม random/เวลา/LLM ในเส้นทางคำนวณ
4. **ข้อความ fallback และข้อความอาการผิดปกติ (§22.4) เป็น template ในโค้ด** ไม่ให้ LLM แต่ง
5. ค่าคงที่ (สัดส่วน 25/45/30, ความเข้มข้น 15%, ไซส์, ราคา) อยู่ใน config ไม่ฝังโค้ด
6. คลังวัตถุดิบ ≤ 40 ตัว → ใส่ทั้งก้อนใน system prompt ผ่าน interface `KnowledgeProvider` (สลับเป็น pgvector top-k ได้ภายหลัง §8.2)

## Stack (PRD §9)
Astro + React islands + Tailwind (Cloudflare Pages) · FastAPI + arq worker container เดียวบน HF Spaces (port 7860) · LiteLLM Router (Gemini Flash-Lite → Gemma → Ollama เฉพาะ dev) · Neon Postgres + pgvector · Upstash Redis (`poll_delay=20`)
- **ชื่อรุ่นโมเดลใน PRD (เช่น `gemma-4-31b-it`, `gemma4:e4b`) ยังไม่ได้ยืนยัน** → เปิดดู Google AI Studio / `ollama list` ก่อนตั้ง config ห้ามเชื่อจากความจำ
- **Node:** Node ของระบบคือ 20.16 (`D:\nodejs`, อยู่ใน Machine PATH) แต่ Astro 7 (รุ่นเดียวที่ไม่มีช่องโหว่) ต้อง ≥ 22.22 → โปรเจกต์ใช้ **Node 22.23.3 ที่ `C:\Users\DELL\tools\node-v22.23.3`** ผ่าน `. .\scripts\node22.ps1` (PowerShell) — คำสั่ง `npm`/`npx` ในโฟลเดอร์ `web/` ต้องรันหลัง dot-source สคริปต์นี้เสมอ ถ้าลืมจะติดตั้งด้วย Node 20 แล้วได้แพ็กเกจเก่าที่มีช่องโหว่เงียบๆ · ยังเช็ก `engines`/`npm audit` ทุกครั้งที่เพิ่มแพ็กเกจ
  - สลับ Node ทั้งเครื่องภายหลัง (ทำเอง ตอนปิด Claude Code/MCP ที่ใช้ node แล้ว): เปลี่ยนชื่อ `D:\nodejs` เป็น `D:\nodejs-20.16.0` แล้วคัดลอกโฟลเดอร์ Node 22 ไปเป็น `D:\nodejs` (rollback = สลับชื่อกลับ)
  - Cloudflare Pages ตอน M6: ตั้ง env `NODE_VERSION=22`
- Python 3.11.0 (venv ที่ `.venv`, ใช้ `.venv\Scripts\python`) · ใช้ `pytest` · เขียนไฟล์ภาษาไทยด้วยเครื่องมือ Write (UTF-8) ไม่ใช้ `Add-Content`/redirect ของ PowerShell 5.1
- **ไฟล์ที่เครื่องมือ Windows อ่านด้วย codepage ระบบ ต้องเป็น ASCII ล้วน:** `requirements.txt` (pip) และสคริปต์ `.ps1` (PowerShell 5.1) — คอมเมนต์ภาษาไทยทำให้ pip พัง / สคริปต์พาร์สไม่ผ่าน (เจอแล้วทั้งคู่ 2026-10-17)
- **Redis (dev):** Redis 7.0.15 ใน WSL2 Ubuntu (systemd) — **WSL ปิด distro เองเมื่อไม่มีโปรเซสค้าง ทำให้ Redis หายเงียบๆ** (เจอแล้ว 2026-10-17) → เปิดด้วย `.\scripts\redis-dev.ps1` (มี keep-alive) ปิดด้วย `.\scripts\redis-dev.ps1 -Stop` · ถ้า arq ขึ้น `Timeout connecting to server` ให้เช็ก `wsl -l -v` ก่อนอย่างแรก
- Ollama (dev): เครื่อง RAM 7.7 GB / VRAM 2 GB → รุ่นใหญ่กว่า ~5 GB ใช้ไม่ไหวเมื่อ `num_ctx` ≥ 16384 · `gemma4:e2b` ตอบ ~60–200 วินาที/ครั้ง
- **ห้ามถือ connection ฐานข้อมูลข้ามการรอ LLM** (เจอ 2026-10-17): Neon ตัดทั้ง connection ที่ค้าง transaction และที่ว่างนาน → `app/ai/guide.py` เปิด connection สั้นๆ ก่อน/หลังเรียกโมเดล มีเทสต์ `test_no_db_connection_held_while_waiting_for_llm` · เทสต์ด้วย LLM ปลอมที่ตอบทันทีจับบั๊กนี้ไม่ได้ ต้องลองกับโมเดลจริงเสมอ
- LiteLLM: ตั้ง `LITELLM_LOCAL_MODEL_COST_MAP=True` และ `telemetry=False` ใน `app/ai/llm.py` (ไม่ให้ดึงข้อมูลจากอินเทอร์เน็ตตอน import)
- e2e หน้าที่มี JS: `scripts/e2e_chat.mjs` คุม Edge ผ่าน DevTools Protocol ด้วย WebSocket ในตัวของ Node 22 (ไม่ต้องติดตั้ง playwright) คู่กับ `scripts/fake_llm_server.py` (API จริง + LLM ปลอม)
- M4 queue: ต้อง `conn.commit()` **ก่อน** enqueue (ไม่งั้น worker หาออเดอร์ไม่เจอ) · enqueue ล้มได้ (Redis ดับ) -> ออเดอร์ยังสำเร็จ แล้ว `WorkerSettings.on_startup` ตามเก็บงานค้าง · เปิด worker: `.venv\Scripts\python -m arq app.worker.WorkerSettings` (ต้องเปิด Redis ก่อน) · ตรวจครบวงจร: `scripts/verify_m4_queue.py`, `scripts/e2e_order.mjs`
- **M5 แอดมิน:** สร้างบัญชีด้วย `.venv\Scripts\python -m app.scripts.create_admin --email ... --role admin` (ผู้ใช้รันเอง รหัสผ่านพิมพ์แบบซ่อน ห้ามให้ผ่านแชท) · หน้า `/admin` เก็บ token ใน sessionStorage (รอดรีเฟรช, หายเมื่อปิดแท็บ/ออกจากระบบ — ผู้ใช้เลือก 2026-10-18)
  - **เมื่อแอดมินเริ่มแก้วัตถุดิบผ่านหน้าเว็บแล้ว ห้ามรัน `load_seed` ทับโดยไม่เช็ก** — มันจะเขียนค่าจาก `seed/*.json` ทับของที่แก้ในฐานข้อมูล ใช้ `python -m app.eval.check_stale --since-seed` ดูความต่างก่อน
  - embedding: `gemini-embedding-2` ขอ `dimensions=768` (ค่าเริ่มต้น 3072) · LiteLLM ไม่ส่ง `task_type` จริง · re-embed: `python -m app.scripts.reembed_all`
- **rate limit (เจอ 2026-10-17):** client Redis ผูกกับ event loop — เคยใช้ข้าม loop แล้วโยน RuntimeError จน limit ไม่ทำงานในเทสต์ (และ prod จะปฏิเสธทุก request) → แยก client ตาม loop · เทสต์ทั่วไปปิด rate limit ผ่าน `tests/conftest.py` เทสต์ที่ต้องการตัวจริงติด `@pytest.mark.real_ratelimit` · รัน pytest ด้วย `-rs` เพื่อเห็นข้อที่ถูกข้าม (เคยมีตัวเช็ก Redis ผิดจนเทสต์สำคัญถูกข้ามเงียบๆ)
- **M5b:** หน้า `/privacy` ฉบับเต็มดึงตัวเลขจาก `GET /api/privacy/notice` ตอน build (ห้ามพิมพ์ตัวเลขระยะเวลาซ้ำในหน้า) · `purge_expired_data` cron 03:00 **เวลาไทย** (`WorkerSettings.timezone = +07:00` — arq ใช้ tz เครื่องถ้าไม่กำหนด) · ลบตามคำขอ: `app/privacy/retention.py`
  - **FK `handoff_requests.consent_id -> consents`**: ต้องลบ/ตัดอ้างอิง handoff ก่อนลบ consent เสมอ (เคยทำให้ purge และการลบตามคำขอล้ม — จับได้จากเทสต์)
  - แผนรับมือข้อมูลรั่ว: `docs/incident-runbook.md`
  - **รีวิว compliance (agent, 2026-10-17) แก้แล้ว:** mask `privacy_requests.detail` + ลบตามระยะ, ลบ contact/detail ของคำขอลบทันที, เพดาน 90 วันสำหรับ contact ที่ค้างสถานะ, masking รูปแบบเบอร์เพิ่ม (จุด/วงเล็บ/66/เว้นทุกหลัก), `current_blend` รับเฉพาะ slug ที่มีในคลัง, handoff ที่โมเดลเลือกใช้ template ล้วน, **ต้องยืนยันตัวตนผู้ขอก่อนลบ** (`verify-identity`), `audit_log` เขียนเพิ่มได้อย่างเดียวสำหรับ app (migration 004) และไม่เก็บอีเมลแอดมิน, `--no-access-log` (URL มี token), หน้า /privacy บอกข้อจำกัดของ masking ตามจริง
  - audit_log ลบได้เฉพาะ role migrator → เทสต์/สคริปต์ใช้ `tests/helpers.py` (`delete_admins`)
  - e2e แชทติดรหัสรอบในข้อความ แล้วลบด้วย `scripts/e2e_cleanup_chat.py <marker>` (เคยทิ้ง chat_logs ทดสอบค้าง 28 แถว)
- **ยกไปทำตอน M6 (จากรีวิว):** rate limit ใช้ `request.client.host` → หลัง proxy ของแพลตฟอร์มต้องตั้ง trusted proxy/forwarded header · ตั้ง `ALLOWED_ORIGIN` เป็นโดเมนจริง · `/health` ไม่ควรเปิดเผย `env` · ยืนยันว่าแพลตฟอร์มไม่เก็บ access log ที่มี query string · ยืนยันว่า worker + cron รันจริงบน production ก่อนประกาศหน้า /privacy
  - e2e M5b: `scripts/e2e_m5b.mjs` (ไม่เปิด worker เพื่อไม่ให้ข้อความทดสอบเด้งเข้า Telegram จริง)
- คำสั่ง M3: `python -m app.eval.run --model ollama --sample 15` · `python -m app.eval.check_stale --slug <slug>` / `--since-seed` · `scripts/smoke_llm.py fallback|guide "คำถาม"`

## การทำงาน
- **ทำตามลำดับ milestone M0→M6 ใน PRD §14** ไม่ข้ามไปทำของ M ถัดไปเองแม้ดูมีประโยชน์ ถ้าไม่แน่ใจให้ถาม
- ทุก milestone ต้องมี "นิยามว่าเสร็จ" ที่วัดได้ — ดู `.claude/skills/milestone-dod/SKILL.md` ก่อนบอกว่าเสร็จ
- ไม่เพิ่ม dependency โดยไม่ถาม · ทุกฟีเจอร์มีเทสอย่างน้อย 1 เคส
- ระบุทุกครั้งว่าคำสั่งรันที่ terminal ไหน (PowerShell / Git Bash / WSL2)
- **Golden set (§18)**: Claude ร่างได้ แต่ **คำตอบที่ถูกต้องเจ้าของโปรเจกต์ต้องตรวจยืนยันเอง** — ห้ามติดป้ายว่า "verified" เอง
- ข้อมูลความปลอดภัยวัตถุดิบ: **ห้ามเดาค่า `max_pct` / `safety_verified=true`** ปล่อย NULL / false จนกว่าจะมีแหล่งที่มา (IFRA / SDS) พร้อม `source_ref`
- เทสต์เขียวแต่ผลผิดได้ → ก่อนบอกว่าเสร็จ **อ่านผลลัพธ์จริงของเคสขอบ** (คู่ที่ clash, วัตถุดิบเกิน `max_pct`, ชั้นเดียวหลายตัว) ไม่ใช่ดูแค่ pass/fail
- UI: ก่อนส่งมอบถ่ายหน้าจอทุกสถานะสำคัญ และวัดค่าจริง (`getComputedStyle`) ไม่เชื่อภาพเดียว
  - **Edge headless บนเครื่องนี้กว้างขั้นต่ำ 496px**: `--window-size=390` ได้ภาพหลอกว่าเนื้อหาล้นจอ → หน้า static ถ่ายผ่าน iframe ที่ล็อกความกว้าง (ดู `scripts/verify_m1.py`) (เจอ 2026-10-17)
  - **หน้าที่มี JS (island) ห้ามถ่ายผ่าน iframe**: Edge ถ่ายก่อน JS ใน iframe ทำงานเสร็จเสมอ (ค้าง loading, สีกลาง transition) ไม่ว่าจะตั้ง `--virtual-time-budget` หรือ `--timeout` → ถ่ายตรงที่ 496px และยืนยันสถานะด้วย `--dump-dom` (ดู `scripts/verify_m2.py`) · ยังต้องลองบนมือถือจริง
- ก่อน `git push`: `git grep -nE "(API_KEY|SECRET|postgres://|rediss?://:)"` ต้องไม่เจออะไร (HF Space สาธารณะ = โค้ดเปิดเผย) — hook ตรวจให้อัตโนมัติ แต่ยังต้องรู้
- ห้ามสร้าง/คัดลอก token, key, connection string ลงไฟล์ในโปรเจกต์ (ใช้ `.env` ที่ถูก gitignore และอยู่นอกโฟลเดอร์ OneDrive ถ้าทำได้ — โฟลเดอร์นี้อยู่ใน `C:\Users\DELL\Secret Perfume` ไม่ใช่ OneDrive ตรวจซ้ำหากย้าย)

## เครื่องมือ Claude Code ของโปรเจกต์นี้
| ชนิด | ไฟล์ | ใช้ทำอะไร |
|---|---|---|
| Prompt | `prompts/guide_system.th.md` | system prompt ของ AI ไกด์ (§8.3–8.5) |
| Prompt | `prompts/mood_card.th.md` | prompt job `write_mood_card` (§10, F5) |
| Skill | `rule-engine` | สร้าง/ตรวจ rule engine ตาม §7 |
| Skill | `ai-guide` | แก้ prompt, citation validator, fallback, handoff (§8, §19, §22) |
| Skill | `golden-set` | ร่าง/อัปเดต golden set และรัน eval (§18) |
| Skill | `pdpa-check` | ตรวจ PDPA, masking, retention, access control (§20–21) |
| Skill | `free-tier-guard` | ตรวจว่าบริการ/แผนที่จะใช้ไม่ผิด C1–C5 |
| Skill | `milestone-dod` | นิยามว่าเสร็จของ M0–M6 |
| Agent | `compliance-reviewer` | รีวิวโค้ดด้าน PDPA / พ.ร.บ.เครื่องสำอาง / secrets |
| Agent | `golden-set-drafter` | ร่างข้อสอบจาก seed ให้คนตรวจ |
| Agent | `seed-curator` | ร่าง/ตรวจ `seed/ingredients.json` และคู่ good/clash |
| Hook | `.claude/hooks/check_content.py` | หลังเขียน seed/content: ตรวจคำต้องห้าม + schema + กฎ safety |
| Hook | `.claude/hooks/guard_secrets.py` | ก่อนเขียนไฟล์: กัน secret หลุดลงไฟล์ที่ไม่ใช่ `.env` |
| Hook | `.claude/hooks/guard_bash.py` | ก่อนรัน Bash: กัน C5 (บริการต้องห้าม), commit `.env`, push ที่มี secret |

## บันทึกคำตัดสิน (ใส่วันที่ทุกครั้งที่ผู้ใช้เปลี่ยนใจ — บทเรียนจาก NUMEN)
- 2026-10-18: **เหตุการณ์ worker บน Render หยุดเงียบ:** งานเข้าคิวได้ (`jobs_queued=true`) แต่ไม่มีใครทำ (mood card/แจ้งเตือนค้าง) ขณะ `/health` ยังตอบ ok · ไม่ทราบสาเหตุ (ไม่ได้ดู log ของ Render) · แก้: `run_worker_forever` ใน `app/main.py` เปิด worker ใหม่เองเมื่อล้ม/หลุด และ `/health` บอก `worker` + `worker_restarts` · **ถ้า mood card ไม่ขึ้นอีก: เปิด /health ดูก่อน** ถ้า worker=running แต่งานยังค้าง = worker ค้าง (ไม่ใช่ล้ม) ให้ดู log ใน Render · Gemma สำรองบนบัญชีนี้ตอบช้าจนหมดเวลา 60 วินาที (ทดสอบ 2026-10-18)
- 2026-10-18: **ธีมตามโลโก้ทั้งระบบ (ลูกค้า + แอดมิน):** พื้นกลางคืนน้ำเงินม่วง + นีออนม่วง/ชมพู/ฟ้า · ทำที่ `web/src/styles/global.css` ไฟล์เดียวโดย "กลับด้านความสว่าง" ของ stone/herb/amber/red (เลขน้อย = พื้นเข้ม, เลขมาก = ตัวอักษรสว่าง) + `bg-card` แทน `bg-white` · ปุ่มหลัก `bg-herb-800` hover `bg-herb-850` ลิงก์ `text-herb-300` · **ห้ามใช้ `bg-white`/`bg-stone-900`/`text-herb-100` กับของใหม่** (จะจมหาย) · รูปโลโก้ตัดจากไฟล์ต้นฉบับไว้ใน `web/public/` (logo.jpg, logo-mark.png, favicon.png) — ไฟล์ต้นฉบับ 2 MB ที่รากโปรเจกต์ไม่ได้ commit
- 2026-10-18: **ระบบชำระเงิน + จัดส่ง (โหมด `promptpay` ตาม PRD §F6) และเอาแถบ DEMO ออก**
  - สั่งซื้อ: ชื่อผู้รับ, เบอร์ (`orders.contact`), ที่อยู่ + รหัสไปรษณีย์, LINE ไม่บังคับ (migration 007) · ที่อยู่ไม่กลับไปหน้าเว็บลูกค้า ไม่เข้า LLM (C4) ลบพร้อมออเดอร์ 90 วัน
  - ชำระ: QR พร้อมเพย์ (EMVCo ใน `app/payment.py` + ไลบรารี `segno` ผู้ใช้อนุญาตแล้ว) ยอดจาก server · `PROMPTPAY_ID` = เบอร์ของผู้ใช้เอง (ผู้ใช้ยืนยันว่ารับได้ที่ QR โอนได้จริง) · ข้อความเล็ก `PAYMENT_NOTICE_TH` ที่หน้าชำระเงิน ("ร้านยังไม่เปิดขายจริง กรุณาอย่าโอนเงิน") — ว่าง = ไม่แสดงตอนเปิดขายจริง
  - สลิป: ย่อในเบราว์เซอร์ (ตัด EXIF) → `payment_slips` (BYTEA ใน Neon, ไม่เพิ่มบริการ) ตรวจ magic bytes ≤ 2 MB · แอดมินตรวจด้วยตา (ไม่มีบริการตรวจสลิปฟรี) ยืนยัน/ปฏิเสธพร้อมเหตุผล · เตือนสลิปซ้ำ (sha256) · ลบ 30 วันหลังตรวจ
  - สถานะ: new → slip_submitted → paid → mixing → shipped (ต้องกรอกขนส่ง+เลขพัสดุ) → delivered (**ลูกค้ากดเอง**) · ไม่มีสถานะพัสดุสด/ไม่มี SMS (ติด C1) → ลิงก์หน้าติดตามของขนส่ง + ปุ่มคัดลอก
  - เอาแถบ DEMO และคำว่า "ราคาตัวอย่าง/จำลอง" ออก · **คงไว้:** ป้าย "ข้อมูลความปลอดภัยยังไม่ตรวจ (demo)" ของวัตถุดิบ และประโยคในหน้า /privacy ว่าเป็นเว็บสาธิตยังไม่ขายจริง (ข้อเท็จจริงทางกฎหมาย/ความปลอดภัย)
  - e2e: `scripts/e2e_order.mjs` ตรวจครบเส้นทั้งโหมด mock และ promptpay (โหมด promptpay ต้อง setup `e2e_admin_fixture.py` ก่อน)
- 2026-10-18: **หน้าติดต่อเรา + PDPA เป็นหลักการ ไม่ใช่ฟีเจอร์** — ผู้ใช้: "อยากให้ทั้งระบบคำนึงไว้ว่าอย่าทำอะไรที่ผิดกฎ ไม่ได้จะเอา PDPA มาเป็นฟังก์ชันคำขอ"
  - หน้า `/contact` (เมนู "ติดต่อเรา" + ลิงก์ท้ายเว็บ) → `POST /api/contact` หัวข้อ general/order/adverse_reaction → คิว `handoff_requests` (`source='contact'`, `message` mask แล้ว, migration 006) · หัวข้อ privacy → `privacy_requests` เดิม (ไม่ต้องยินยอม, ยังต้องยืนยันตัวตนก่อนลบ)
  - ลบฟอร์มคำขอใน /privacy และ `POST /api/privacy/requests` · แอดมินเหลือแท็บเดียว "ข้อความลูกค้า" (ขอติดต่อกลับ + เรื่องข้อมูลส่วนตัว) · ข้อความลูกค้าไม่ส่งเข้า Telegram
  - กฎ C4/C6 ยังใช้ทุกจุดเหมือนเดิม — **อย่าเสนอเมนู/ฟีเจอร์ PDPA แยกให้ผู้ใช้เห็นอีก**
- 2026-10-18: **บัญชีแอดมินเปลี่ยนตามที่ผู้ใช้สั่ง:** บัญชีใหม่ (id 80) ใช้อีเมลที่ผู้ใช้ระบุ · รหัสผ่านผู้ใช้ตั้งเองและส่งผ่านแชท (ข้อยกเว้นของกฎ "ห้ามส่งรหัสผ่านผ่านแชท" ผู้ใช้ยืนยันเอง; Claude ปฏิเสธรหัส 9 ตัวที่ขอครั้งแรก) · บัญชีเดิม (id 41) ปิด `is_active=false` ไว้ ไม่ได้ลบ · ลบไฟล์รหัสเดิมแล้ว · ก่อนใช้งานจริงควรเปลี่ยนรหัสผ่านใหม่ด้วย `create_admin`
- 2026-10-18: **หลังผู้ใช้ลอง demo (นำเสนอวันจันทร์ 19 ต.ค.)** ผู้ใช้เลือก:
  1. **ตะกร้าหลายขวด (ทางเลือก A) — เปลี่ยนขอบเขตจาก PRD §2.2** ที่ไม่ทำตะกร้า · ตาราง `order_items` (migration 005) · `orders.blend_id/size_ml` = ขวดแรก, `amount_thb` = ยอดรวม · API รับ `items` (≤5 สูตร, qty 1–5, รวม ≤10 ขวด) และยังรับรูปแบบเดิม 1 ขวด · ราคาคิดฝั่ง server · consent 1 ครั้งต่อออเดอร์ · mood card 1 งานต่อสูตร · ขวดเต็มสูตรเดิม = ใส่ตะกร้าแบบ `reorder {order_id, token, position}`
  2. **ไม่มีระบบสมาชิก:** ตะกร้า + "ออเดอร์ของฉัน" อยู่ใน localStorage ของเครื่อง (ตะกร้าไม่มี PII; ออเดอร์ของฉันเก็บ id+token) · แจ้งในหน้า /privacy + ปุ่ม "ลบออกจากเครื่องนี้"
  3. **UI แบบพาทำทีละขั้น** (กลิ่นต้น → กลาง → ฐาน → ผลลัพธ์) + ขวดเติมสีตามกลุ่มกลิ่น (ตกแต่งเท่านั้น) + การเคลื่อนไหวด้วย CSS ล้วน (ไม่เพิ่มไลบรารี, ปิดเองเมื่อผู้ใช้ตั้ง reduce motion)
  4. **AI ช่วยแอดมิน: ยังไม่ทำ** ผู้ใช้จะลองเว็บที่ตกแต่งแล้วก่อน · กรอบที่คุยไว้ถ้าทำ: AI แค่ร่าง แอดมินกดบันทึก, ห้ามกรอก max_pct/safety_verified, ไม่เห็นข้อมูลลูกค้า (C4), ผ่านตัวกรองคำต้องห้าม
  - e2e ตะกร้า: `scripts/e2e_order.mjs` (รอ island hydrate ก่อนคลิก — คลิกก่อนหน้านั้นหายเงียบ) · แผงขวดมี `data-top/heart/base` ให้สคริปต์อ่านสูตร (builder เห็นทีละชั้น)
  - เทสต์ purge เคยพังหลังเที่ยงคืนไทย: วันที่เครื่อง (ไทย) นำ `current_date` ของ DB (UTC) 1 วัน → เทสต์ใช้ -2 วัน
- 2026-10-17: **M5b ปิดแล้ว** — eval ชุดเต็ม 64 ข้อบน Gemini ผ่าน 8/8 (`eval_results/2026-10-17_2007_chat.json`, citation ตรง 22/23 = 96%) หลังเพิ่มตัวดักคำขอเลียนแบบแบรนด์ด้วยโค้ด (`asks_brand_imitation`)
- 2026-10-17: **M6 = ขึ้นเว็บจริง (ผู้ใช้เลือกแบบ B)** · backend = **Render web service ฟรี** (`render.yaml`, Docker, Singapore) · frontend = Cloudflare Pages · Redis = Upstash · โค้ดอยู่ GitHub private `Thanawit565/secret-perfume` (commit ด้วยบัญชีนี้ ตั้งเฉพาะ repo)
  - Render ฟรีหลับหลังว่าง 15 นาที → cron 03:00 อาจไม่รัน → worker ตามลบตอนตื่น (`purge_is_due`) · **ห้ามใส่บัตรใน Render** (มีบัตร = เกินแล้วเก็บเงิน)
  - `ENV=prod` ตั้งค่าผิด (มี MIGRATOR, JWT สั้น, origin ไม่ใช่ https, Redis localhost) → เซิร์ฟเวอร์ไม่ยอมเปิด (`Settings.prod_problems`)
  - rate limit อ่าน IP จาก `--proxy-headers` — ยังไม่ได้ยืนยันว่า proxy ของ Render ตัด X-Forwarded-For ที่ลูกค้าปลอมมาหรือไม่ (demo รับได้: ผลเสียคือเลี่ยง rate limit)
  - hook `guard_bash` เลิกบล็อกคำว่า render ทั่วไป บล็อกเฉพาะ render + postgres/db
  - **ขึ้นจริงแล้ว 2026-10-17:** เว็บ `https://secret-perfume.pages.dev` · API `https://secret-perfume-api.onrender.com` · e2e บนเว็บจริงผ่าน: สั่งซื้อ, แอดมิน, handoff/PDPA (`E2E_WEB=https://secret-perfume.pages.dev node scripts/e2e_*.mjs` แล้วลบข้อมูลด้วย `scripts/e2e_cleanup_orders.py` / `e2e_cleanup_chat.py`) · `e2e_chat.mjs` ออกแบบมาคู่ LLM ปลอม — บน Gemini จริงข้อที่ตรวจปุ่มแนะนำวัตถุดิบเฉพาะเจาะจงจะตก (ไม่ใช่บั๊ก)
  - **บทเรียนตอน deploy:** (1) Upstash แสดง `redis-cli --tls -u redis://...` ตัด `--tls` แล้วได้ `redis://` = ถูกตัดสาย → prod บังคับ `rediss://` (2) วางค่าในหน้าเว็บแพลตฟอร์มติดขึ้นบรรทัดมา → header พัง → `Settings` strip ทุกค่า (3) **RAM 512 MB:** API+litellm ~200 MB, worker แยกโหลดซ้ำอีก ~200 MB, argon2 ค่าเริ่มต้น 64 MiB/ครั้ง → ล่มตอนล็อกอิน → worker รันใน process เดียวกับ API (`worker_in_api`, เปิดเองเมื่อ ENV=prod) + argon2 m=19 MiB (hash เดิม rehash ตอนล็อกอิน) (4) Cloudflare Pages ใช้ Node 22.16 ถ้าตั้ง `NODE_VERSION=22` → ต้องระบุ `22.23.3` (มี `web/.node-version` ด้วย) (5) Cloudflare เติม `/` ท้าย path (`/order` → `/order/` 308 คง query ไว้)
  - ยังไม่ได้ทดสอบ: cold start (ทิ้งให้ Render หลับ >15 นาทีแล้วเปิดหน้าเว็บ), กราฟคำสั่ง Upstash 2–3 วันแรก, มือถือจริง
- 2026-10-17: **เป้าหมายตอนนี้ = ทำระบบให้เสร็จเป็น demo เพื่อนำเสนอ** · ผู้ใช้ (ไม่ใช่ผู้เชี่ยวชาญน้ำหอม) **มอบให้ Claude ตรวจแทน**: golden set, ข้อมูลกลิ่นใน seed, ผลค้นหาด้วยความรู้สึก
  - golden set ที่ Claude ตรวจติด `status: verified` + `verified_by: "claude (มอบหมายโดยเจ้าของ 2026-10-17, demo)"` — **ไม่ใช่การตรวจโดยผู้เชี่ยวชาญ** ก่อนขายจริงต้องให้คนที่รู้เรื่องกลิ่นตรวจซ้ำ
  - ข้อมูลความปลอดภัย (`max_pct`, `safety_verified`) **ยังห้ามเดา** แม้ได้รับมอบหมาย — คงป้าย "ยังไม่ตรวจ (demo)"
- 2026-10-17: ตั้งชุดเครื่องมือโปรเจกต์จาก PRD v1.1 (ไฟล์นี้, prompts, skills, agents, hooks, memory)
- 2026-10-17: ผู้ใช้เลือกใช้ **Node 22 LTS + Astro 7** (ไม่อยู่ Astro 5 เพราะมีช่องโหว่ critical ที่แก้เฉพาะ Astro 7) — ติดตั้ง Node 22 แบบข้างๆ ไม่แตะ PATH ระบบ
- 2026-10-17: Redis dev ใช้ **WSL2 Ubuntu** (เครื่องไม่มี Docker) แทน Docker ตาม PRD — `REDIS_URL=redis://localhost:6379` เหมือนเดิม
- 2026-10-17: ผู้ใช้ยังไม่เคยสมัคร Hugging Face, Neon, Upstash → ตอนสมัครต้องใช้ skill `free-tier-guard` และระวังไม่ผูกบัตร (C1)
- 2026-10-17: **บัตร (C1):** Cloudflare / Discord ไม่เคยผูกบัตร (ผู้ใช้ยืนยันเอง ยังไม่ได้ตรวจบัญชี) · บัตรเดบิตกรุงไทย **ผูกกับ Google Cloud และ Oracle Cloud** จากโปรเจกต์บอทเก่า → Gemini key ต้องอยู่ใน GCP project ใหม่ที่ **ไม่ link billing** และตรวจใน AI Studio ว่าเป็น Free tier (C3) ห้ามใช้ key/project เดิม
- 2026-10-17: **Neon เชื่อมต่อแล้ว** — region `ap-southeast-1` (Singapore ตรง §20.7), Postgres 18.6, pgvector 0.8.6 เปิดแล้ว · driver = `psycopg` 3 (อ่าน URL ของ Neon ตรงๆ) · connection string ตอนนี้เป็น role **owner** ของ Neon → ตอน M1 ต้องแยก role `app_runtime` (ห้าม DROP/ALTER) กับ `migrator` ตาม §21.5 · ห้ามพิมพ์ `DATABASE_URL` ออก log/แชท
- 2026-10-17: **Hugging Face Docker Space ต้องจ่าย PRO แล้ว** (ผิด C1) และ outbound ได้แค่พอร์ต 80/443/8080 → แนะนำ Render web service แทน (ผู้ใช้ยังไม่ตัดสิน กระทบ M6) ดู `docs/free-tier-log.md`
- 2026-10-17: **กฎ rule engine (M2) ที่ผู้ใช้เลือก:**
  1. `max_pct` = **% ในขวดสำเร็จ** (ตามหน่วย IFRA) ไม่ใช่ % ในหัวน้ำหอมตามที่ PRD §6 เขียน — สัดส่วนในขวด = สัดส่วนชั้น × ส่วนแบ่งในชั้น × ความเข้มข้น 15%
  2. เกินเพดาน → ลดลงเท่าเพดาน เกลี่ยให้ตัวอื่นใน **ชั้นเดียวกัน** ที่ยังไม่ชนเพดาน ถ้าเกลี่ยไม่ได้ → ส่วนที่เหลือกลายเป็นแอลกอฮอล์ (ความเข้มข้นรวมลดลง) + warning · **ไม่โยกข้ามชั้น**
  3. ป้ายโทนทั้งสูตร: ค่าเฉลี่ยถ่วงน้ำหนัก < -0.5 = เย็น, > +0.5 = อุ่น, นอกนั้น = กลาง
  4. ดาว harmony = 3 + จำนวนคู่ good − จำนวนคู่ clash จำกัด 1–5
  - API ใช้ `slug` ในการเลือกวัตถุดิบ (PRD §6 ตัวอย่าง `blends.selection` ใช้ id) เพื่อให้ตรงกับ suggestions ของ AI
- 2026-10-17: **โมเดล LLM (ทดสอบกับบัญชีจริงแล้ว):** หลัก `gemini-3.5-flash-lite` (~1.5–5s) — **`gemini-2.5-flash-lite` ตาม PRD §8.1 ใช้ไม่ได้แล้ว** (404 "no longer available to new users" ทั้งที่ยังอยู่ใน ListModels) · สำรอง `gemma-4-31b-it` ตาม PRD (~32s, เคยตอบ 503 high demand) · embedding `gemini-embedding-2` · timeout รายโมเดลใน `app/ai/llm.py` · fallback ทดสอบล่มจริงแล้วทั้ง cloud และ Ollama
  - **API key ของ AI Studio รุ่นใหม่ขึ้นต้น `AQ.`** ไม่ใช่ `AIza` → hook กันความลับรองรับทั้งสองแบบแล้ว
- 2026-10-17: **ช่องทางติดต่อในคำขอใช้สิทธิ์ PDPA ลบ 30 วันหลังดำเนินการเสร็จ** (Claude ตัดสินเพราะ PRD ไม่ได้กำหนด — ผู้ใช้เปลี่ยนได้ที่ `PRIVACY_CONTACT_DAYS` ใน `app/privacy/retention.py`) เก็บประเภท/สถานะ/วันที่ไว้เป็นหลักฐาน
- 2026-10-17: **Telegram ตั้งค่าเสร็จ:** บอท `@secretperfume_admin_bot` (ปิดการเข้ากลุ่มแล้ว) · chat id ตั้งด้วย `scripts/telegram_setup.py` · ทดสอบครบวงจรจริงแล้ว (`notify_admin ● 'sent'`)
  - **เหตุการณ์:** ผู้ใช้วาง Gemini key ลงช่อง `TELEGRAM_BOT_TOKEN` แล้ว Claude ส่งค่านั้นไป `api.telegram.org` 2 ครั้งก่อนตรวจรูปแบบ → ผู้ใช้เปลี่ยน Gemini key ใหม่แล้ว · ตอนนี้ `app/notify/telegram.py` ตรวจรูปแบบ token ก่อนส่งออกเสมอ — **บทเรียน: ตรวจรูปแบบ credential ในเครื่องก่อนส่งไปบริการภายนอกทุกครั้ง**
  - ยังไม่ทราบสาเหตุ: มีครั้งหนึ่ง Redis ใน WSL หลุดกลางการทดสอบทั้งที่ keep-alive ทำงาน (เฝ้าดูต่อ 60 วินาทีและรันซ้ำแล้วไม่เกิดอีก) — ถ้าเจออีก ให้เก็บ `wsl -l -v` + log worker ทันที
- 2026-10-17: **แจ้งเตือนแอดมินใช้ Telegram แทน Discord** (ผู้ใช้เลือก หลังคุยเรื่องใช้หน้าหลังบ้านอย่างเดียว) — หน้าแอดมิน F7 ยังเป็นที่ทำงานหลัก Telegram เป็นแค่กระดิ่ง · env: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ADMIN_CHAT_ID` · bot ใหม่แยกโปรเจกต์ · กระทบ PRD §9, §10, §12, §17, §22.5–22.6 (คำว่า Discord ใน PRD ให้อ่านเป็น Telegram; ยังไม่ได้แก้ตัว PRD)
- 2026-10-17: Ollama dev ผู้ใช้ยอมใช้รุ่นอื่นได้ถ้าเข้าใจภาษาไทย — `gemma4:e4b` มีจริงแต่ 6.6–9.5 GB ใหญ่เกินเครื่อง (RAM 7.7 GB) จึงเลือก **`gemma4:e2b` (4.6 GB)** เป็น `OLLAMA_MODEL` ของ dev หลังลองเทียบกับ `qwen2.5:3b` ด้วยคำถาม 3 ข้อ (fact/unknown/forbidden): ทั้งคู่ตอบไทย+JSON ได้ แต่ qwen ตอบเนื้อหานอกคลังโดยไม่มี citation และมีคำเพี้ยน; e2b ตอบตามคลังและไทยเป็นธรรมชาติกว่า — **เป็นตัวอย่าง 3 ข้อ ไม่ใช่ eval** ต้องยืนยันซ้ำด้วย golden set ใน M3 · ข้อจำกัด: ช้า (48–119 วินาที/คำตอบ), `num_ctx=16384` รันได้แต่ RAM ว่างเหลือ ~0.8 GB → `--sample 15` ใช้เวลานาน และควรปิดแอปหนักก่อนรัน · พบว่าโมเดลตอบ `dont_know` ในเคสล่อให้อ้างสรรพคุณ ทั้งที่ golden L-001 คาดหวัง `out_of_scope` → ต้องปรับ prompt กฎข้อ 5/9 ตอน M3
