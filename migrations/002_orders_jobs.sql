-- 002: ติดตามสถานะ job ของออเดอร์ (M4) — ให้ job idempotent และ worker ตามเก็บงานที่ค้างได้ถ้า Redis เคยล่ม
ALTER TABLE orders ADD COLUMN admin_notified_at TIMESTAMPTZ;   -- notify_admin สำเร็จแล้ว (หรือข้ามเพราะยังไม่ตั้งค่า)
ALTER TABLE orders ADD COLUMN paid_at TIMESTAMPTZ;
ALTER TABLE orders ALTER COLUMN blend_id SET NOT NULL;
ALTER TABLE blends ADD COLUMN mood_source TEXT CHECK (mood_source IS NULL OR mood_source IN ('ai', 'template'));

CREATE INDEX orders_pending_notify_idx ON orders (created_at) WHERE admin_notified_at IS NULL;
CREATE INDEX blends_pending_mood_idx ON blends (created_at) WHERE mood_text_th IS NULL;
