-- 006 หน้าติดต่อทีมงาน (ผู้ใช้ตัดสิน 2026-10-18): ลูกค้าส่งข้อความได้โดยไม่ต้องผ่านแชท
-- ใช้คิว handoff_requests เดิม · ข้อความ mask ก่อนเก็บ และถูกลบพร้อมช่องทางติดต่อตามระยะเดิม
-- เรื่องข้อมูลส่วนตัวจากหน้าติดต่อยังลง privacy_requests (ต้องยืนยันตัวตนก่อนลบ)
ALTER TABLE handoff_requests ADD COLUMN message TEXT;
ALTER TABLE handoff_requests ADD COLUMN source TEXT NOT NULL DEFAULT 'chat' CHECK (source IN ('chat', 'contact'));
ALTER TABLE handoff_requests DROP CONSTRAINT handoff_requests_reason_check;
ALTER TABLE handoff_requests ADD CONSTRAINT handoff_requests_reason_check
  CHECK (reason IN ('user_request', 'repeated_unknown', 'complaint', 'adverse_reaction', 'privacy', 'general'));
