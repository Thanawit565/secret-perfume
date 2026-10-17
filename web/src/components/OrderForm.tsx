import { useState } from 'react';
import { placeOrder, type OrderInput, type Selection, type SizeKey } from '../lib/api';

// F6 ฟอร์มสั่งซื้อ (demo) — ใช้ทั้งสั่งสูตรใหม่และสั่งขวดเต็มสูตรเดิม
// PDPA §20.5: checkbox ยินยอมไม่ติ๊กไว้ล่วงหน้า + ลิงก์ /privacy · เซิร์ฟเวอร์ตรวจซ้ำอีกชั้น

interface Props {
  size: SizeKey;
  sizeMl: number;
  priceThb: number;
  source: { selection: Selection } | { reorder: { order_id: string; token: string } };
  hasClash?: boolean;
  clashAccepted?: boolean;
}

export default function OrderForm({ size, sizeMl, priceThb, source, hasClash = false, clashAccepted = false }: Props) {
  const [name, setName] = useState('');
  const [contact, setContact] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  const blockedByClash = hasClash && !clashAccepted;
  const canSubmit = !busy && !blockedByClash && consent && name.trim() !== '' && contact.trim().length >= 3;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setErrors([]);
    const input: OrderInput = { size, customer_name: name, contact, consent, accept_clash: clashAccepted, ...source };
    try {
      const r = await placeOrder(input);
      if (r.ok) {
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
    <form onSubmit={submit} className="space-y-2 text-sm" data-testid="order-form">
      <p className="font-semibold">
        สั่ง{size === 'trial' ? 'ไซส์ทดลอง' : 'ขวดเต็ม'} {sizeMl} ml · {priceThb.toLocaleString('th-TH')} บาท{' '}
        <span className="font-normal text-amber-800">(ราคาตัวอย่าง ไม่มีการเก็บเงินจริง)</span>
      </p>
      <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} placeholder="ชื่อเรียก" aria-label="ชื่อ"
        className="w-full rounded border border-stone-300 px-2 py-1.5" />
      <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} placeholder="ช่องทางติดต่อ เช่น เบอร์โทรหรือไลน์" aria-label="ช่องทางติดต่อ"
        className="w-full rounded border border-stone-300 px-2 py-1.5" />
      <label className="flex items-start gap-2 text-xs text-stone-700">
        <input type="checkbox" name="consent" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
        <span>
          ยินยอมให้เก็บชื่อและช่องทางติดต่อเพื่อติดต่อเรื่องคำสั่งซื้อนี้ ตามระยะเวลาใน{' '}
          <a href="/privacy" target="_blank" className="underline">ประกาศความเป็นส่วนตัว</a>
        </span>
      </label>
      {blockedByClash && <p className="text-xs text-red-700">ติ๊ก "เข้าใจแล้ว ยังต้องการสูตรนี้" ในคำเตือนด้านบนก่อนสั่ง</p>}
      {errors.length > 0 && <ul className="text-xs text-red-700">{errors.map((x) => <li key={x}>{x}</li>)}</ul>}
      <button type="submit" disabled={!canSubmit} className="w-full rounded bg-stone-900 px-3 py-2 text-white disabled:bg-stone-300">
        {busy ? 'กำลังสั่ง…' : 'สั่งซื้อ (จำลอง)'}
      </button>
    </form>
  );
}
