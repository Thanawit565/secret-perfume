-- 005 ตะกร้า: 1 ออเดอร์มีได้หลายขวด (ผู้ใช้ตัดสิน 2026-10-18 — เปลี่ยนจาก PRD §2.2 ที่ไม่ทำตะกร้าหลายชิ้น)
-- orders.blend_id / size_ml คงไว้ = ขวดแรก (โค้ดเดิมและ job เดิมยังใช้ได้) · orders.amount_thb = ยอดรวมทั้งออเดอร์
-- ลบออเดอร์ = รายการหายตาม (CASCADE) · สูตร (blends) ไม่ผูกตัวตน ลบตามอายุเมื่อไม่มีออเดอร์/รายการอ้างถึง
CREATE TABLE order_items (
  order_id       UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  position       SMALLINT NOT NULL CHECK (position BETWEEN 0 AND 9),
  blend_id       UUID NOT NULL REFERENCES blends(id),
  size_ml        SMALLINT NOT NULL,
  qty            SMALLINT NOT NULL DEFAULT 1 CHECK (qty BETWEEN 1 AND 5),
  unit_price_thb NUMERIC NOT NULL,
  PRIMARY KEY (order_id, position)
);
CREATE INDEX order_items_blend_idx ON order_items (blend_id);

-- ออเดอร์เดิม = 1 รายการ
INSERT INTO order_items (order_id, position, blend_id, size_ml, qty, unit_price_thb)
SELECT id, 0, blend_id, size_ml, 1, amount_thb FROM orders;
