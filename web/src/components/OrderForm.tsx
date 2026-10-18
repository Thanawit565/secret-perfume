import { useState } from 'react';
import { placeOrder, type CartItemInput } from '../lib/api';
import { saveOrder } from '../lib/cart';

// F6 ฟอร์มสั่งซื้อ — สั่งทั้งตะกร้าในครั้งเดียว: ชื่อผู้รับ/เบอร์/ที่อยู่จัดส่ง/ความยินยอม 1 ครั้งต่อออเดอร์
// PDPA §20.5: checkbox ยินยอมไม่ติ๊กไว้ล่วงหน้า + ลิงก์ /privacy · เซิร์ฟเวอร์ตรวจซ้ำอีกชั้น และคำนวณราคาเอง

interface Props {
  items: CartItemInput[];
  totalThb: number;
  bottles: number;
  onPlaced?: () => void;
}

export default function OrderForm({ items, totalThb, bottles, onPlaced }: Props) {
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [address, setAddress] = useState('');
  const [postcode, setPostcode] = useState('');
  const [lineId, setLineId] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  const phoneOk = /^0\d{8,9}$/.test(phone.replace(/[\s-]/g, ''));
  const canSubmit = !busy && items.length > 0 && consent && name.trim() !== '' && phoneOk
    && address.trim().length >= 10 && /^\d{5}$/.test(postcode);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setErrors([]);
    try {
      const r = await placeOrder({ customer_name: name, phone, ship_address: address, ship_postcode: postcode,
        line_id: lineId.trim() || undefined, consent, items });
      if (r.ok) {
        saveOrder(r.data.order_id, r.data.token); // "ออเดอร์ของฉัน" บนเครื่องนี้
        onPlaced?.();
        location.href = r.data.order_url;
        return;
      }
      setErrors(r.errors.map((x) => x.message_th));
    } catch {
      setErrors(['ส่งคำสั่งซื้อไม่สำเร็จ ลองใหม่อีกครั้ง']);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="space-y-3 text-sm" data-testid="order-form">
      <p className="text-base font-semibold">
        {bottles} ขวด · {totalThb.toLocaleString('th-TH')} บาท
      </p>
      <p className="text-xs text-stone-500">ที่อยู่จัดส่ง (ชำระเงินด้วยการสแกน QR พร้อมเพย์ในขั้นถัดไป)</p>
      <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} placeholder="ชื่อ-นามสกุลผู้รับ" aria-label="ชื่อ"
        autoComplete="name" className="w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
      <input value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} placeholder="เบอร์โทร เช่น 0812345678" aria-label="เบอร์โทร"
        type="tel" inputMode="tel" autoComplete="tel" className="w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
      {phone && !phoneOk && <p className="text-xs text-red-700">เบอร์โทรต้องเป็นตัวเลข 9–10 หลัก ขึ้นต้นด้วย 0</p>}
      <textarea value={address} onChange={(e) => setAddress(e.target.value)} maxLength={300} rows={3} aria-label="ที่อยู่จัดส่ง"
        placeholder="บ้านเลขที่ ถนน ตำบล/แขวง อำเภอ/เขต จังหวัด" autoComplete="street-address" className="w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
      <div className="flex gap-2">
        <input value={postcode} onChange={(e) => setPostcode(e.target.value.replace(/\D/g, '').slice(0, 5))} placeholder="รหัสไปรษณีย์" aria-label="รหัสไปรษณีย์"
          inputMode="numeric" autoComplete="postal-code" className="w-36 rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
        <input value={lineId} onChange={(e) => setLineId(e.target.value)} maxLength={50} placeholder="LINE ID (ไม่บังคับ)" aria-label="LINE ID"
          className="min-w-0 flex-1 rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
      </div>
      <label className="flex items-start gap-2 text-xs text-stone-700">
        <input type="checkbox" name="consent" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
        <span>
          ยินยอมให้เก็บชื่อ เบอร์โทร ที่อยู่ และสลิปการโอน เพื่อจัดส่งและติดต่อเรื่องคำสั่งซื้อนี้ ตามระยะเวลาใน{' '}
          <a href="/privacy" target="_blank" className="underline">ประกาศความเป็นส่วนตัว</a>
        </span>
      </label>
      {errors.length > 0 && <ul className="text-xs text-red-700">{errors.map((x) => <li key={x}>{x}</li>)}</ul>}
      <button type="submit" disabled={!canSubmit}
        className="w-full rounded-full bg-herb-800 px-4 py-3 font-medium text-white shadow-md transition hover:bg-herb-850 disabled:bg-stone-300 disabled:shadow-none">
        {busy ? 'กำลังสั่ง…' : 'ยืนยันสั่งซื้อ ไปหน้าชำระเงิน'}
      </button>
    </form>
  );
}
