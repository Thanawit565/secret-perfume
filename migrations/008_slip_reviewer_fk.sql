-- 008 ลบบัญชีแอดมินที่เคยตรวจสลิปได้ (เจอจาก e2e 2026-10-18: FK กันการลบ) -> ช่องผู้ตรวจว่างลง สลิปยังอยู่ตามระยะเก็บเดิม
ALTER TABLE payment_slips DROP CONSTRAINT payment_slips_reviewed_by_fkey;
ALTER TABLE payment_slips ADD CONSTRAINT payment_slips_reviewed_by_fkey
  FOREIGN KEY (reviewed_by) REFERENCES admin_users(id) ON DELETE SET NULL;
