-- 003 (M5b): handoff + คำขอใช้สิทธิ์ PDPA + การลบตามระยะเวลา
-- job แจ้งเตือนต้อง idempotent -> เก็บเวลาที่แจ้งแล้ว
ALTER TABLE handoff_requests ADD COLUMN notified_at TIMESTAMPTZ;
ALTER TABLE privacy_requests ADD COLUMN notified_at TIMESTAMPTZ;

-- ช่องทางติดต่อในคำขอ PDPA ถูกลบหลังดำเนินการเสร็จ 30 วัน (ตัดสิน 2026-10-17: PRD ไม่ได้กำหนด)
-- เก็บประเภท/สถานะ/วันที่ไว้เป็นหลักฐานว่าดำเนินการตามสิทธิ์แล้ว
ALTER TABLE privacy_requests ALTER COLUMN contact DROP NOT NULL;
ALTER TABLE privacy_requests ADD CONSTRAINT privacy_status_check CHECK (status IN ('open', 'in_progress', 'resolved', 'rejected'));
ALTER TABLE privacy_requests ADD COLUMN resolution_note TEXT;   -- สิ่งที่ทำ (ห้ามใส่ข้อมูลส่วนบุคคล)

CREATE INDEX chat_logs_created_idx_purge ON chat_logs (created_at);
CREATE INDEX handoff_closed_idx ON handoff_requests (closed_at) WHERE contact IS NOT NULL;
