import { useState } from 'react';
import { requestPrivacy, type PrivacyType } from '../lib/api';

// §20.6 ฟอร์มขอใช้สิทธิ์ — ใช้ช่องทางติดต่อเดียวกับที่ให้ไว้ตอนสั่งซื้อ/ขอติดต่อกลับ เพื่อให้หาข้อมูลเจอ
const TYPES: [PrivacyType, string][] = [
  ['access', 'ขอดูว่าเก็บข้อมูลอะไรของฉันไว้'],
  ['delete', 'ขอลบข้อมูลของฉัน'],
  ['correct', 'ขอแก้ไขข้อมูลให้ถูกต้อง'],
  ['withdraw_consent', 'ถอนความยินยอม (และลบช่องทางติดต่อ)'],
];

export default function PrivacyRequestForm({ responseDays }: { responseDays: number }) {
  const [type, setType] = useState<PrivacyType>('access');
  const [contact, setContact] = useState('');
  const [detail, setDetail] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [error, setError] = useState('');

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    const r = await requestPrivacy({ type, contact, detail: detail || undefined }).catch(() => null);
    setBusy(false);
    if (r?.ok) setDone(r.data.message_th);
    else setError(r && !r.ok ? r.errors.map((x) => x.message_th).join(' ') : 'ส่งคำขอไม่สำเร็จ ลองใหม่อีกครั้ง');
  }

  if (done) return <p className="rounded bg-emerald-50 p-3 text-emerald-900" data-testid="privacy-done">{done}</p>;
  return (
    <form onSubmit={submit} className="space-y-3" data-testid="privacy-form">
      <fieldset className="space-y-1">
        {TYPES.map(([k, label]) => (
          <label key={k} className="flex items-center gap-2">
            <input type="radio" name="type" value={k} checked={type === k} onChange={() => setType(k)} /> {label}
          </label>
        ))}
      </fieldset>
      <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} aria-label="ช่องทางติดต่อที่เคยให้ไว้"
        placeholder="ช่องทางติดต่อที่เคยให้ไว้ตอนสั่งซื้อหรือขอติดต่อกลับ" className="w-full rounded border border-stone-300 px-3 py-2" />
      <textarea value={detail} onChange={(e) => setDetail(e.target.value)} maxLength={500} rows={2} aria-label="รายละเอียดเพิ่มเติม"
        placeholder="รายละเอียดเพิ่มเติม (ไม่บังคับ) — ไม่ต้องใส่ข้อมูลสุขภาพ" className="w-full rounded border border-stone-300 px-3 py-2" />
      {error && <p className="text-red-700">{error}</p>}
      <button type="submit" disabled={busy || contact.trim().length < 3} className="rounded bg-stone-900 px-4 py-2 text-white disabled:bg-stone-300">
        {busy ? 'กำลังส่ง…' : 'ส่งคำขอ'}
      </button>
      <p className="text-xs text-stone-500">ทีมงานจะตอบกลับภายใน {responseDays} วัน และจะยืนยันตัวตนกับคุณก่อนดำเนินการทุกครั้ง</p>
    </form>
  );
}
