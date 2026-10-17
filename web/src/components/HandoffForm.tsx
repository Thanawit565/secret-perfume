import { useState } from 'react';
import { requestHandoff, type HandoffReason } from '../lib/api';

// §22.5 ขอให้ทีมงานติดต่อกลับ — ช่องทางติดต่อ + ยินยอม (ไม่ติ๊กไว้ล่วงหน้า §20.5)
export default function HandoffForm({ sessionId, reason }: { sessionId: string; reason: HandoffReason }) {
  const [contact, setContact] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [error, setError] = useState('');

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    const r = await requestHandoff({ session_id: sessionId, reason, contact, consent }).catch(() => null);
    setBusy(false);
    if (r?.ok) setDone(r.data.message_th);
    else setError(r && !r.ok ? r.errors.map((x) => x.message_th).join(' ') : 'ส่งเรื่องไม่สำเร็จ ลองใหม่อีกครั้ง');
  }

  if (done) return <p className="mt-2 rounded bg-white px-2 py-1 text-xs text-stone-700" data-testid="handoff-done">{done}</p>;
  return (
    <form onSubmit={submit} className="mt-2 space-y-1.5 rounded border border-stone-300 bg-white p-2 text-xs" data-testid="handoff-form">
      <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} aria-label="ช่องทางติดต่อกลับ"
        placeholder="ช่องทางติดต่อกลับ เช่น เบอร์โทรหรือไลน์" className="w-full rounded border border-stone-300 px-2 py-1" />
      <label className="flex items-start gap-1.5">
        <input type="checkbox" name="consent" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
        <span>ยินยอมให้เก็บช่องทางติดต่อเพื่อให้ทีมงานติดต่อกลับ ตามระยะเวลาใน <a href="/privacy" target="_blank" className="underline">ประกาศความเป็นส่วนตัว</a></span>
      </label>
      {error && <p className="text-red-700">{error}</p>}
      <button type="submit" disabled={busy || !consent || contact.trim().length < 3} className="rounded bg-stone-900 px-3 py-1 text-white disabled:bg-stone-300">
        {busy ? 'กำลังส่ง…' : 'ให้ทีมงานติดต่อกลับ'}
      </button>
    </form>
  );
}
