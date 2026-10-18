import { useEffect, useState } from 'react';
import { getPayment, uploadSlip, type OrderView, type PaymentInfo } from '../lib/api';

// ชำระเงิน: สแกน QR พร้อมเพย์ (ยอดเงินฝังใน QR จาก server) -> แนบสลิป -> แอดมินตรวจ
// ย่อรูปในเบราว์เซอร์ก่อนส่ง: ไฟล์เล็กลง และการวาดใหม่บน canvas ตัดข้อมูลแฝง (EXIF/ตำแหน่ง) ทิ้งไปด้วย

const MAX_SIDE = 1600;
const MAX_BYTES = 1.8 * 1024 * 1024;

async function shrink(file: File): Promise<string> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext('2d')!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  for (const q of [0.85, 0.7, 0.55]) {
    const url = canvas.toDataURL('image/jpeg', q);
    const b64 = url.slice(url.indexOf(',') + 1);
    if (b64.length * 0.75 <= MAX_BYTES) return b64;
  }
  throw new Error('too big');
}

export default function PaymentPanel({ order, cred, onUpdated }: {
  order: OrderView; cred: { id: string; t: string }; onUpdated: (o: OrderView) => void;
}) {
  const [info, setInfo] = useState<PaymentInfo | null | undefined>(undefined);
  const [slip, setSlip] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    getPayment(cred.id, cred.t).then(setInfo).catch(() => setInfo(null));
  }, [cred.id, cred.t]);

  async function pick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    setError('');
    setSlip(null);
    if (!file) return;
    try {
      setSlip(await shrink(file));
    } catch {
      setError('อ่านรูปนี้ไม่ได้ ลองบันทึกสลิปเป็นรูป JPG/PNG แล้วแนบใหม่');
    }
  }

  async function send() {
    if (!slip) return;
    setBusy(true);
    setError('');
    const r = await uploadSlip(cred.id, cred.t, slip).catch(() => null);
    setBusy(false);
    if (r?.ok) onUpdated(r.data);
    else setError(r && !r.ok ? r.errors.map((x) => x.message_th).join(' ') : 'ส่งสลิปไม่สำเร็จ ลองใหม่อีกครั้ง');
  }

  if (info === undefined) return <div className="h-64 rounded-xl bg-stone-100"><div className="shimmer h-full w-full rounded-xl" /></div>;
  if (info === null) return <p className="rounded-xl bg-amber-50 p-3 text-amber-900">ระบบชำระเงินยังไม่พร้อม กรุณาติดต่อทีมงานผ่านหน้า <a href="/contact" className="underline">ติดต่อเรา</a></p>;

  return (
    <section className="space-y-3" data-testid="payment">
      {order.slip_reject_reason && (
        <p className="rounded-xl bg-red-50 p-3 text-red-900" data-testid="slip-rejected">สลิปก่อนหน้าไม่ผ่านการตรวจ: {order.slip_reject_reason} — กรุณาแนบใหม่</p>
      )}
      <div className="rounded-xl border border-stone-200 p-3 text-center">
        <p className="text-xs text-stone-500">สแกนจ่ายด้วยแอปธนาคาร (พร้อมเพย์)</p>
        <img src={info.qr_svg} alt={`QR พร้อมเพย์ ยอด ${info.amount_thb} บาท`} width={220} height={220} className="mx-auto my-2 h-[236px] w-[236px] rounded-lg bg-white p-2" data-testid="promptpay-qr" />
        {/* QR จากเซิร์ฟเวอร์พื้นโปร่งใส — ต้องมีพื้นขาวรอบจุดดำ แอปธนาคารถึงจะสแกนติดบนธีมมืด */}
        <p className="text-xl font-semibold tabular-nums">{info.amount_thb.toLocaleString('th-TH', { minimumFractionDigits: 2 })} บาท</p>
        <p className="text-xs text-stone-500">พร้อมเพย์ {info.promptpay_hint}</p>
      </div>
      {info.notice_th && <p className="text-center text-[11px] text-stone-500" data-testid="payment-notice">{info.notice_th}</p>}

      <div>
        <p className="mb-1 font-medium">แนบสลิปการโอน</p>
        {/* ปุ่มของเบราว์เซอร์แสดงภาษาตามเครื่อง ("Choose File") -> ซ่อนไว้แล้วใช้ปุ่มภาษาไทยแทน */}
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-herb-600 px-4 py-1.5 text-herb-900 hover:bg-herb-50 focus-within:ring-2 focus-within:ring-herb-600">
          <input type="file" accept="image/jpeg,image/png,image/*" onChange={pick} aria-label="แนบสลิป" data-testid="slip-input" className="sr-only" />
          {slip ? 'เปลี่ยนรูปสลิป' : 'เลือกรูปสลิป'}
        </label>
      </div>
      {slip && <img src={`data:image/jpeg;base64,${slip}`} alt="ตัวอย่างสลิปที่แนบ" className="max-h-56 rounded-lg border border-stone-200" />}
      {error && <p className="text-red-700">{error}</p>}
      <button type="button" onClick={send} disabled={!slip || busy} data-testid="slip-send"
        className="w-full rounded-full bg-herb-800 px-4 py-3 font-medium text-white shadow-md hover:bg-herb-850 disabled:bg-stone-300 disabled:shadow-none">
        {busy ? 'กำลังส่ง…' : 'ส่งสลิป'}
      </button>
    </section>
  );
}
