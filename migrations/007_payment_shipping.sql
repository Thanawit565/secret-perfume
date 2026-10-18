-- 007 ชำระเงินด้วย QR พร้อมเพย์ + แนบสลิป + เลขพัสดุ (ผู้ใช้ตัดสิน 2026-10-18 — โหมด promptpay ตาม PRD §F6)
-- ที่อยู่/เบอร์อยู่ในแถว orders -> ลบพร้อมออเดอร์ตาม delete_after (90 วัน) · ห้ามส่งเข้า LLM (C4)
-- orders.contact = เบอร์โทร (ออเดอร์ใหม่) · line_id ไม่บังคับ
ALTER TABLE orders ADD COLUMN line_id TEXT;
ALTER TABLE orders ADD COLUMN ship_address TEXT;
ALTER TABLE orders ADD COLUMN ship_postcode TEXT;
ALTER TABLE orders ADD COLUMN slip_reject_reason TEXT;
ALTER TABLE orders ADD COLUMN carrier TEXT;
ALTER TABLE orders ADD COLUMN tracking_no TEXT;
ALTER TABLE orders ADD COLUMN shipped_at TIMESTAMPTZ;
ALTER TABLE orders ADD COLUMN delivered_at TIMESTAMPTZ;
-- new = รอชำระ · slip_submitted = รอตรวจสลิป · delivered = ลูกค้ากดว่าได้รับแล้ว
ALTER TABLE orders DROP CONSTRAINT orders_status_check;
ALTER TABLE orders ADD CONSTRAINT orders_status_check
  CHECK (status IN ('new', 'slip_submitted', 'paid', 'mixing', 'shipped', 'delivered'));

-- สลิป: เก็บรูปในฐานข้อมูล (ไม่เพิ่มบริการ) · ลบ 30 วันหลังตรวจ (§20.2) · ลบออเดอร์ = สลิปหายตาม
CREATE TABLE payment_slips (
  id          BIGSERIAL PRIMARY KEY,
  order_id    UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  image       BYTEA NOT NULL,
  mime        TEXT NOT NULL CHECK (mime IN ('image/jpeg', 'image/png')),
  sha256      TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
  reviewed_by INT REFERENCES admin_users(id),
  reviewed_at TIMESTAMPTZ,
  notified_at TIMESTAMPTZ,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX payment_slips_order_idx ON payment_slips (order_id);
CREATE INDEX payment_slips_sha_idx ON payment_slips (sha256);
