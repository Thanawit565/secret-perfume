import { useState } from 'react';
import { placeOrder, type CartItemInput } from '../lib/api';
import { saveOrder } from '../lib/cart';

// F6 ฟอร์มสั่งซื้อ (demo) — สั่งทั้งตะกร้าในครั้งเดียว: ชื่อ/ช่องทางติดต่อ/ความยินยอม 1 ครั้งต่อออเดอร์
// PDPA §20.5: checkbox ยินยอมไม่ติ๊กไว้ล่วงหน้า + ลิงก์ /privacy · เซิร์ฟเวอร์ตรวจซ้ำอีกชั้น และคำนวณราคาเอง

interface Props {
  items: CartItemInput[];
  totalThb: number;
  bottles: number;
  onPlaced?: () => void;
}

export default function OrderForm({ items, totalThb, bottles, onPlaced }: Props) {
  const [name, setName] = useState('');
  const [contact, setContact] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  const canSubmit = !busy && items.length > 0 && consent && name.trim() !== '' && contact.trim().length >= 3;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setErrors([]);
    try {
      const r = await placeOrder({ customer_name: name, contact, consent, items });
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
        {bottles} ขวด · {totalThb.toLocaleString('th-TH')} บาท{' '}
        <span className="text-xs font-normal text-amber-800">(ราคาตัวอย่าง ไม่มีการเก็บเงินจริง)</span>
      </p>
      <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} placeholder="ชื่อเรียก" aria-label="ชื่อ"
        className="w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
      <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} placeholder="ช่องทางติดต่อ เช่น เบอร์โทรหรือไลน์" aria-label="ช่องทางติดต่อ"
        className="w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-herb-600 focus:outline-none" />
      <label className="flex items-start gap-2 text-xs text-stone-700">
        <input type="checkbox" name="consent" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
        <span>
          ยินยอมให้เก็บชื่อและช่องทางติดต่อเพื่อติดต่อเรื่องคำสั่งซื้อนี้ ตามระยะเวลาใน{' '}
          <a href="/privacy" target="_blank" className="underline">ประกาศความเป็นส่วนตัว</a>
        </span>
      </label>
      {errors.length > 0 && <ul className="text-xs text-red-700">{errors.map((x) => <li key={x}>{x}</li>)}</ul>}
      <button type="submit" disabled={!canSubmit}
        className="w-full rounded-full bg-herb-800 px-4 py-3 font-medium text-white shadow-md transition hover:bg-herb-900 disabled:bg-stone-300 disabled:shadow-none">
        {busy ? 'กำลังสั่ง…' : 'ยืนยันสั่งซื้อ (จำลอง)'}
      </button>
    </form>
  );
}
