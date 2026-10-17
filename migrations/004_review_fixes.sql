-- 004 (M5b, จากรีวิว compliance): ยืนยันตัวตนก่อนลบตามคำขอ + กัน app แก้/ลบ audit_log
ALTER TABLE privacy_requests ADD COLUMN identity_verified_at TIMESTAMPTZ;   -- แอดมินยืนยันตัวตนผู้ขอแล้ว (§20.6)
ALTER TABLE privacy_requests ADD COLUMN identity_verified_by INT REFERENCES admin_users(id);

-- audit_log ต้องเชื่อถือได้: role ของแอปเขียนเพิ่มได้อย่างเดียว ถ้าแอปถูกยึดก็แก้/ลบประวัติไม่ได้
-- (audit_log ไม่มีข้อมูลส่วนบุคคลของลูกค้า -> เก็บไว้ตลอด เป็นบันทึกความรับผิดชอบ)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_runtime') THEN
    REVOKE UPDATE, DELETE ON audit_log FROM app_runtime;
  END IF;
END $$;
