---
name: pdpa-check
description: ตรวจ/ออกแบบส่วน PDPA, ความเป็นส่วนตัว, access control, retention และ audit log ตาม PRD §20–21 — consent, PII masking, purge_expired_data, สิทธิ์เจ้าของข้อมูล, JWT แอดมิน, token ออเดอร์ ใช้เมื่อแตะ orders, consents, handoff, privacy_requests, admin auth, หน้า /privacy หรือก่อนปิด M5b
---

# PDPA & Access control checklist (PRD §20–21)

> สรุปเพื่อการออกแบบ ไม่ใช่คำแนะนำทางกฎหมาย — ก่อนขายจริงต้องตรวจกับผู้เชี่ยวชาญ (บอกผู้ใช้เมื่อสรุปผล)

ตรวจแต่ละข้อด้วย **หลักฐานจริง** (เทสต์ที่รันได้ / ผลลัพธ์ API / SQL) ไม่ใช่แค่ grep ข้อความ

## A. ข้อมูลที่เก็บและระยะเก็บ (§20.2)
- [ ] ทุกคอลัมน์ที่เป็นข้อมูลส่วนบุคคลอยู่ในตารางบัญชีข้อมูล และมีวันลบ: orders.delete_after (90 วัน), chat_logs (30 วัน), handoff contact (30 วันหลังปิดเคส), สลิป (30 วัน)
- [ ] `purge_expired_data()` ลบครบทุกตาราง + บันทึกจำนวนลง `audit_log` + **idempotent** + มีเทสต์ใส่ข้อมูลหมดอายุแล้วรัน → หายจริง ข้อมูลยังไม่หมดอายุ → ยังอยู่
- [ ] ค่า retention มาจาก env (`RETENTION_DAYS_CHAT/ORDER`) ไม่ฝังโค้ด

## B. ไม่ส่งข้อมูลส่วนตัวเข้า LLM (C4, §8.5)
- [ ] เทสต์ canary: ชื่อ/เบอร์/ที่อยู่/`internal_note` ปลอม **ไม่ปรากฏ** ใน context ที่ส่งเข้า LLM (ทั้งแชทและ job `write_mood_card`)
- [ ] `to_llm_context()` เป็น whitelist และเป็นทางเดียวที่ประกอบ context
- [ ] Telegram (`notify_admin`, `notify_handoff` — แทน Discord ตั้งแต่ 2026-10-17) ส่งแค่เลขออเดอร์/handoff + ลิงก์ ไม่มีชื่อหรือช่องทางติดต่อ

## C. PII masking (§20.4)
- [ ] mask ก่อนส่ง LLM **และ** ก่อนบันทึก `chat_logs` (ตารางมีแต่ `content_masked`)
- [ ] unit test: เบอร์ทุกรูปแบบ, อีเมล, เลขบัตร 13 หลัก, LINE ID/ลิงก์โซเชียล, และเคสที่ไม่ควร mask

## D. ความยินยอมและประกาศ (§20.5)
- [ ] checkbox ยินยอมในฟอร์มออเดอร์และ handoff **ไม่ติ๊กไว้ล่วงหน้า** (ตรวจใน DOM จริง) และส่งไม่ได้ถ้าไม่ติ๊ก (ทั้งหน้าบ้านและ API ตอบ 422)
- [ ] บันทึก `consents` พร้อม `notice_version` + เวลา ทุกครั้ง
- [ ] หน้า `/privacy` ภาษาไทยมี: เก็บอะไร/เพื่ออะไร/นานเท่าไร/ข้อมูลอยู่ที่ไหน (**Neon Singapore = นอกประเทศไทย**, §20.7)/ใช้สิทธิ์อย่างไร/ติดต่อใคร

## E. สิทธิ์เจ้าของข้อมูล (§20.6)
- [ ] ฟอร์ม access/delete/correct/withdraw_consent → `POST /api/privacy/requests`
- [ ] การลบ cascade ครบ orders, consents, handoff_requests, chat_logs ที่ผูก session + บันทึก `audit_log`
- [ ] ข้อมูลสุขภาพ (§20.3): ไม่มีฟอร์ม/ฟิลด์เก็บการแพ้หรือโรค AI ไม่ถาม

## F. Access control (§21)
- [ ] เมทริกซ์ §21.1 มีเทสต์ครบ: ทุก endpoint `/api/admin/*` ตอบ **401 ไม่มี token / 403 role ไม่พอ** (editor ห้าม publish kb, ห้ามดูออเดอร์/handoff/privacy)
- [ ] ออเดอร์: ไม่มี token หรือ token ผิด → **404** (ไม่บอกว่ามีอยู่) เก็บเฉพาะ hash, token 32 bytes สุ่ม, แสดงครั้งเดียว
- [ ] ล็อกอินผิด 5 ครั้ง/15 นาที → ล็อก 15 นาที (Redis) · JWT 30 นาที · รหัสผ่าน argon2
- [ ] DB role `app_runtime` ห้าม DROP/ALTER; `migrator` ไม่อยู่ใน HF Secrets
- [ ] `audit_log` บันทึก: แก้วัตถุดิบ, ดูข้อมูลลูกค้า, ลบข้อมูล, publish kb

## G. Secrets & รั่วไหล (§20.8, §21.7)
- [ ] ไม่มี secret จริงใน git / ไม่มี `.env` ใน repo / `.env` ไม่อยู่โฟลเดอร์ที่ซิงก์ OneDrive
- [ ] runbook ข้อมูลรั่ว 5 ขั้น (§20.8) อยู่ในเอกสาร และรู้ว่า **72 ชั่วโมง** แจ้ง สคส.
- [ ] CORS จำกัดเฉพาะ `ALLOWED_ORIGIN`

## รูปแบบรายงาน
ตาราง ข้อ / ผล (✅ มีหลักฐาน · ⚠️ ยังไม่ได้ทดสอบ · ❌ ไม่ผ่าน) / หลักฐาน (ชื่อเทสต์หรือคำสั่ง) — แยกชัด "ยืนยันจากเทสต์ที่รัน" กับ "ประเมินจากโค้ด" ถ้าใช้ agent `compliance-reviewer` ให้สั่งตรวจเฉพาะส่วนที่แก้
