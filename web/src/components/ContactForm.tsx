import { useState } from 'react';
import { sendContact, type ContactTopic, type PrivacyType } from '../lib/api';

// หน้าติดต่อทีมงาน (ผู้ใช้ตัดสิน 2026-10-18) — เรื่องข้อมูลส่วนตัวเป็นหัวข้อหนึ่งที่นี่ ไม่มีฟอร์มแยก
// ยินยอมไม่ติ๊กไว้ล่วงหน้า (§20.5) · หัวข้อข้อมูลส่วนตัวไม่ต้องยินยอม (ฐานคือการใช้สิทธิ์ตามกฎหมาย)
const TOPICS: [ContactTopic, string][] = [
  ['general', 'สอบถามทั่วไป'],
  ['order', 'เรื่องออเดอร์ / ร้องเรียน'],
  ['adverse_reaction', 'ใช้แล้วมีอาการผิดปกติ'],
  ['privacy', 'เรื่องข้อมูลส่วนตัวของฉัน'],
];
const PRIVACY: [PrivacyType, string][] = [
  ['access', 'ขอดูว่าเก็บข้อมูลอะไรของฉันไว้'],
  ['delete', 'ขอลบข้อมูลของฉัน'],
  ['correct', 'ขอแก้ไขข้อมูลให้ถูกต้อง'],
  ['withdraw_consent', 'ถอนความยินยอม (และลบช่องทางติดต่อ)'],
];

function initialTopic(): ContactTopic {
  const t = new URLSearchParams(location.search).get('topic');
  return TOPICS.some(([k]) => k === t) ? (t as ContactTopic) : 'general';
}

export default function ContactForm({ sla, adverseText }: { sla: string; adverseText: string }) {
  const [topic, setTopic] = useState<ContactTopic>(initialTopic);
  const [privacyType, setPrivacyType] = useState<PrivacyType>('access');
  const [message, setMessage] = useState('');
  const [contact, setContact] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [error, setError] = useState('');
  const isPrivacy = topic === 'privacy';
  const ready = contact.trim().length >= 3 && (isPrivacy || (consent && message.trim().length > 0));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    const r = await sendContact({ topic, contact, message, consent: isPrivacy ? false : consent,
      ...(isPrivacy ? { privacy_type: privacyType } : {}) }).catch(() => null);
    setBusy(false);
    if (r?.ok) setDone(r.data.message_th);
    else setError(r && !r.ok ? r.errors.map((x) => x.message_th).join(' ') : 'ส่งข้อความไม่สำเร็จ ลองใหม่อีกครั้ง');
  }

  if (done) return <p className="rounded-xl bg-herb-50 p-4 text-herb-900" data-testid="contact-done">{done}</p>;
  return (
    <form onSubmit={submit} className="space-y-4 text-sm" data-testid="contact-form">
      <fieldset className="space-y-1">
        <legend className="mb-1 font-medium">เรื่องที่ต้องการติดต่อ</legend>
        {TOPICS.map(([k, label]) => (
          <label key={k} className="flex items-center gap-2">
            <input type="radio" name="topic" value={k} checked={topic === k} onChange={() => setTopic(k)} /> {label}
          </label>
        ))}
      </fieldset>

      {topic === 'adverse_reaction' && (
        <p className="rounded bg-red-50 p-3 text-red-900" data-testid="adverse-note">{adverseText} · ทีมงานจะติดต่อกลับเป็นเรื่องด่วน</p>
      )}

      {isPrivacy && (
        <fieldset className="space-y-1 rounded border border-stone-200 bg-white p-3">
          <legend className="px-1 text-xs text-stone-500">ต้องการให้ทำอะไรกับข้อมูลของคุณ</legend>
          {PRIVACY.map(([k, label]) => (
            <label key={k} className="flex items-center gap-2">
              <input type="radio" name="privacy_type" value={k} checked={privacyType === k} onChange={() => setPrivacyType(k)} /> {label}
            </label>
          ))}
          <p className="pt-1 text-xs text-stone-500">ใส่ช่องทางติดต่อเดียวกับที่เคยให้ไว้ตอนสั่งซื้อ เพื่อให้หาข้อมูลเจอ · ทีมงานจะติดต่อกลับเพื่อยืนยันตัวตนก่อนดำเนินการ ภายใน 7 วัน</p>
        </fieldset>
      )}

      <textarea value={message} onChange={(e) => setMessage(e.target.value)} maxLength={1000} rows={4} aria-label="ข้อความ"
        placeholder={isPrivacy ? 'รายละเอียดเพิ่มเติม (ไม่บังคับ)' : 'พิมพ์ข้อความถึงทีมงาน'} className="w-full rounded border border-stone-300 px-3 py-2" />
      <input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={200} aria-label="ช่องทางติดต่อกลับ"
        placeholder="ช่องทางติดต่อกลับ เช่น เบอร์โทรหรือไลน์" className="w-full rounded border border-stone-300 px-3 py-2" />

      {!isPrivacy && (
        <label className="flex items-start gap-2">
          <input type="checkbox" name="consent" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
          <span>ยินยอมให้เก็บช่องทางติดต่อและข้อความนี้เพื่อให้ทีมงานติดต่อกลับ ตามระยะเวลาใน <a href="/privacy" target="_blank" className="underline">ประกาศความเป็นส่วนตัว</a></span>
        </label>
      )}
      {error && <p className="text-red-700">{error}</p>}
      <button type="submit" disabled={busy || !ready} className="rounded bg-stone-900 px-4 py-2 text-white disabled:bg-stone-300">
        {busy ? 'กำลังส่ง…' : 'ส่งข้อความ'}
      </button>
      <p className="text-xs text-stone-500">ทีมงานจะติดต่อกลับ{sla} · ไม่ต้องใส่ข้อมูลสุขภาพหรือเลขบัตรประชาชนในข้อความ</p>
    </form>
  );
}
