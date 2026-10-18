import { useEffect, useState } from 'react';
import { getOrder, type OrderView } from '../lib/api';
import { forgetAllOrders, forgetOrder, getSavedOrders, type SavedOrder } from '../lib/cart';
import { ORDER_STATUS_TH as STATUS_TH, ORDER_STEPS } from '../lib/labels';

// ออเดอร์ของฉัน (/my-orders) — ไม่มีระบบสมาชิก: เบราว์เซอร์เครื่องนี้จำลิงก์ออเดอร์ที่สั่งไว้ แล้วถามสถานะล่าสุดจาก server


type Row = SavedOrder & { order?: OrderView | null; failed?: boolean };

export default function MyOrders() {
  const [rows, setRows] = useState<Row[] | null>(null);

  useEffect(() => {
    const saved = getSavedOrders();
    setRows(saved);
    saved.forEach((s) =>
      getOrder(s.id, s.t)
        .then((order) => setRows((prev) => prev?.map((r) => (r.id === s.id ? { ...r, order } : r)) ?? null))
        .catch(() => setRows((prev) => prev?.map((r) => (r.id === s.id ? { ...r, failed: true } : r)) ?? null)),
    );
  }, []);

  if (rows === null) return <p className="text-stone-500">กำลังโหลด…</p>;

  const forget = (id: string) => {
    forgetOrder(id);
    setRows(rows.filter((r) => r.id !== id));
  };

  return (
    <div className="space-y-4" data-testid="my-orders" data-count={rows.length}>
      <p className="rounded-xl bg-stone-100 p-3 text-xs text-stone-600">
        รายการนี้จำไว้ในเบราว์เซอร์เครื่องนี้เท่านั้น (ไม่มีระบบสมาชิก) ถ้าเปลี่ยนเครื่องหรือล้างข้อมูลเบราว์เซอร์ รายการจะหายไป
        ให้เก็บลิงก์หน้าออเดอร์ไว้ด้วย · ถ้าใช้เครื่องร่วมกับคนอื่น กด "ลบออกจากเครื่องนี้" ได้
      </p>
      {rows.length === 0 && (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-white p-8 text-center">
          <p className="font-semibold">ยังไม่มีออเดอร์จากเครื่องนี้</p>
          <a href="/builder" className="mt-4 inline-block rounded-full bg-herb-800 px-5 py-2 text-white">เริ่มปรุงน้ำหอม</a>
        </div>
      )}
      {rows.map((r, n) => {
        const o = r.order;
        const names = o?.items.map((i) => i.mood_card?.perfume_name ?? 'กำลังตั้งชื่อ…') ?? [];
        return (
          <article key={r.id} className="anim-fade-up rounded-2xl border border-stone-200 bg-white p-4 shadow-sm" style={{ animationDelay: `${n * 60}ms` }}
            data-testid="my-order" data-status={o?.status ?? ''}>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="font-semibold">ออเดอร์ #{r.id.slice(0, 8)}</p>
              <p className="text-xs text-stone-500">{new Date(o?.created_at ?? r.at).toLocaleString('th-TH')}</p>
            </div>
            {o === undefined && !r.failed && <div className="mt-3 h-10 rounded-lg bg-stone-100"><div className="shimmer h-full w-full rounded-lg" /></div>}
            {r.failed && <p className="mt-2 text-sm text-red-700">โหลดสถานะไม่สำเร็จ ลองรีเฟรช</p>}
            {o === null && <p className="mt-2 text-sm text-stone-500">ไม่พบออเดอร์นี้แล้ว (อาจถูกลบตามระยะเวลาเก็บข้อมูล)</p>}
            {o && (
              <>
                <p className="mt-1 text-sm text-stone-600">{o.bottles} ขวด · {o.amount_thb.toLocaleString('th-TH')} บาท · {names.join(', ')}</p>
                <ol className="mt-3 flex gap-1" aria-label={`สถานะ ${STATUS_TH[o.status]}`}>
                  {ORDER_STEPS.map((s, step) => (
                    <li key={s} className="flex-1">
                      <div className={'h-1.5 rounded-full transition-colors duration-500 ' + (step <= ORDER_STEPS.indexOf(o.status) ? 'bg-herb-600' : 'bg-stone-200')} />
                      <p className={'mt-1 text-[11px] ' + (s === o.status ? 'font-semibold text-herb-800' : 'text-stone-400')}>{STATUS_TH[s]}</p>
                    </li>
                  ))}
                </ol>
                {o.shipping.tracking_no && (
                  <p className="mt-2 text-sm" data-testid="my-order-tracking">
                    {o.shipping.carrier_name} · เลขพัสดุ <span className="font-mono">{o.shipping.tracking_no}</span>
                    {o.shipping.tracking_url && <> · <a href={o.shipping.tracking_url} target="_blank" rel="noopener noreferrer" className="text-herb-800 underline">ติดตามพัสดุ</a></>}
                  </p>
                )}
                {o.status === 'new' && o.payment_mode === 'promptpay' && (
                  <p className="mt-2 text-sm text-amber-800">{o.slip_reject_reason ? `สลิปไม่ผ่าน: ${o.slip_reject_reason} — แนบใหม่ในหน้ารายละเอียด` : 'ยังไม่ได้แนบสลิป'}</p>
                )}
              </>
            )}
            <div className="mt-3 flex flex-wrap gap-3 text-sm">
              {o !== null && <a href={`/order?id=${r.id}&t=${encodeURIComponent(r.t)}`} className="rounded-full bg-herb-800 px-4 py-1.5 text-white">ดูรายละเอียด</a>}
              <button type="button" onClick={() => forget(r.id)} className="text-stone-500 underline" data-testid="forget">ลบออกจากเครื่องนี้</button>
            </div>
          </article>
        );
      })}
      {rows.length > 1 && (
        <button type="button" onClick={() => { forgetAllOrders(); setRows([]); }} className="text-sm text-stone-500 underline">ลบทั้งหมดออกจากเครื่องนี้</button>
      )}
    </div>
  );
}
