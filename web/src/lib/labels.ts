// ป้ายภาษาไทยสำหรับแสดงผล (ข้อความ UI อยู่ที่เดียว)

export const TIER_TH: Record<string, string> = { top: 'กลิ่นต้น', heart: 'กลิ่นกลาง', base: 'กลิ่นฐาน' };

export const TIER_HINT_TH: Record<string, string> = {
  top: 'ได้กลิ่นก่อน จางเร็ว',
  heart: 'หัวใจของกลิ่น อยู่ช่วงกลาง',
  base: 'ติดทนที่สุด อยู่ท้ายสุด',
};

export const FAMILY_TH: Record<string, string> = {
  citrus: 'ซิตรัส',
  floral: 'ดอกไม้',
  green: 'ใบไม้เขียว',
  herbal: 'สมุนไพร',
  spicy: 'เครื่องเทศ',
  woody: 'ไม้',
  resin: 'เรซิน',
  sweet: 'หวาน',
  earthy: 'ดิน',
};

export const TONE_TH: Record<string, string> = { '-2': 'เย็นมาก', '-1': 'เย็น', '0': 'กลาง', '1': 'อุ่น', '2': 'อุ่นมาก' };

export const TONE_FILTER_TH: Record<string, string> = { cool: 'โทนเย็น', neutral: 'โทนกลาง', warm: 'โทนอุ่น' };

// PRD §7.3 ข้อ 6: แสดงเป็น "สารที่ควรระวังสำหรับผิวแพ้ง่าย" — ทุกค่ายังรอตรวจกับ IFRA
export const SAFETY_FLAG_TH: Record<string, string> = {
  citral: 'ซิทรัล (citral)',
  phototoxic: 'อาจไวต่อแสงแดด (รอตรวจ)',
  allergens: 'อาจมีสารก่อภูมิแพ้ (รอตรวจ)',
  eugenol: 'ยูจีนอล (eugenol)',
};

// สีของกลุ่มกลิ่น — ใช้ตกแต่ง (ขวด/จุดสี) เท่านั้น ไม่ได้บอกคุณสมบัติจริงของวัตถุดิบ
export const FAMILY_COLOR: Record<string, string> = {
  citrus: '#f2c94c',
  floral: '#e8a0b8',
  green: '#7dba7a',
  herbal: '#8eae86',
  spicy: '#de8550',
  woody: '#a0714f',
  resin: '#cf8e3c',
  sweet: '#efbd92',
  earthy: '#857a52',
};
export const familyColor = (family: string) => FAMILY_COLOR[family.split('/')[0]] ?? '#a8a29e';

export const TIER_STEP_TH: Record<string, { title: string; story: string }> = {
  top: { title: 'กลิ่นแรกที่ได้สัมผัส', story: 'กลิ่นต้นคือสิ่งแรกที่จมูกได้กลิ่นตอนฉีด สดชื่นและจางไวในไม่กี่นาที' },
  heart: { title: 'หัวใจของน้ำหอม', story: 'กลิ่นกลางจะค่อยๆ ชัดขึ้นเมื่อกลิ่นต้นจางลง และเป็นตัวกำหนดบุคลิกของขวด' },
  base: { title: 'กลิ่นที่ติดผิวนานที่สุด', story: 'กลิ่นฐานอยู่กับผิวได้นานที่สุด และช่วยให้กลิ่นทั้งขวดติดทนขึ้น' },
};

export const familyTh =(family: string) => family.split('/').map((f) => FAMILY_TH[f] ?? f).join(' · ');

// สถานะออเดอร์ (ลูกค้าเห็น) — ลำดับ = ขั้นในแถบความคืบหน้า
export const ORDER_STATUS_TH = {
  new: 'รอชำระเงิน', slip_submitted: 'รอตรวจสลิป', paid: 'ชำระแล้ว', mixing: 'กำลังผสม', shipped: 'จัดส่งแล้ว', delivered: 'ได้รับแล้ว',
} as const;
export const ORDER_STEPS = Object.keys(ORDER_STATUS_TH) as (keyof typeof ORDER_STATUS_TH)[];
