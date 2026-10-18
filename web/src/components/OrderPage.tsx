import { useEffect, useState } from 'react';
import { getBlendConfig, getOrder, markReceived, payMock, type BlendConfig, type OrderItemView, type OrderView } from '../lib/api';
import { addToCart, saveOrder } from '../lib/cart';
import { ORDER_STATUS_TH as STATUS_TH, ORDER_STEPS, TIER_TH } from '../lib/labels';
import Bottle from './Bottle';
import PaymentPanel from './PaymentPanel';

// หน้าออเดอร์ของลูกค้า (/order?id=&t=) — เปิดได้ด้วย token เท่านั้น (§21.4)
// mood card เขียนโดย job ใน queue หลังสั่ง (1 ใบต่อสูตร) -> หน้านี้ถามซ้ำจนกว่าจะได้ครบ (ไม่เกิน ~2 นาที)

const TONE_TH = { cool: 'โทนเย็น', neutral: 'โทนกลาง', warm: 'โทนอุ่น' } as const;
const TIER_COLOR = { top: '#f2c94c', heart: '#e8a0b8', base: '#a0714f' } as const;

type State = { kind: 'loading' } | { kind: 'missing' } | { kind: 'error' } | { kind: 'ok'; order: OrderView };

export default function OrderPage() {
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [cred, setCred] = useState<{ id: string; t: string } | null>(null);
  const [config, setConfig] = useState<BlendConfig | null>(null);
  const [paying, setPaying] = useState(false);
  const [copied, setCopied] = useState(false);
  const [copiedTrack, setCopiedTrack] = useState(false);
  const [receiving, setReceiving] = useState(false);
  const [carted, setCarted] = useState<Record<number, string>>({});

  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const id = q.get('id') ?? '';
    const t = q.get('t') ?? '';
    if (!id || !t) return setState({ kind: 'missing' });
    setCred({ id, t });
    getBlendConfig().then(setConfig).catch(() => {});
    let tries = 0;
    let timer: ReturnType<typeof setTimeout>;
    const load = () =>
      getOrder(id, t)
        .then((o) => {
          if (!o) return setState({ kind: 'missing' });
          saveOrder(id, t); // เก็บไว้ใน "ออเดอร์ของฉัน" ของเครื่องนี้
          setState({ kind: 'ok', order: o });
          if (o.items.some((i) => !i.mood_card) && tries++ < 24) timer = setTimeout(load, 5000);
        })
        .catch(() => setState({ kind: 'error' }));
    load();
    return () => clearTimeout(timer);
  }, []);

  if (state.kind === 'loading') return <p className="text-stone-500">กำลังโหลดออเดอร์…</p>;
  if (state.kind === 'missing') return <p data-testid="order-missing">ไม่พบออเดอร์นี้ ลิงก์อาจไม่ถูกต้องหรือไม่ครบ</p>;
  if (state.kind === 'error') return <p className="text-red-700">โหลดออเดอร์ไม่สำเร็จ ลองรีเฟรชอีกครั้ง</p>;

  const o = state.order;
  const allMood = o.items.every((i) => i.mood_card);

  async function pay() {
    if (!cred) return;
    setPaying(true);
    const r = await payMock(cred.id, cred.t).catch(() => null);
    if (r?.ok) setState({ kind: 'ok', order: r.data });
    setPaying(false);
  }

  async function received() {
    if (!cred || !confirm('ได้รับพัสดุเรียบร้อยแล้วใช่ไหม?')) return;
    setReceiving(true);
    const r = await markReceived(cred.id, cred.t).catch(() => null);
    if (r?.ok) setState({ kind: 'ok', order: r.data });
    setReceiving(false);
  }

  async function copyTracking(no: string) {
    await navigator.clipboard.writeText(no).catch(() => {});
    setCopiedTrack(true);
  }

  async function copy() {
    await navigator.clipboard.writeText(location.href).catch(() => {});
    setCopied(true);
  }

  function reorderFull(item: OrderItemView) {
    if (!cred) return;
    const r = addToCart({
      size: 'full', accept_clash: item.blend.metrics.clash_pairs.length > 0,
      reorder: { order_id: cred.id, token: cred.t, position: item.position },
      label: { names: item.blend.ratios.ingredients.map((i) => i.name_th), tone_label: item.blend.metrics.tone_label,
        stars: item.blend.metrics.harmony_stars, perfume_name: item.mood_card?.perfume_name ?? null,
        colors: item.blend.ratios.ingredients.map((i) => TIER_COLOR[i.tier]) },
    });
    setCarted((c) => ({ ...c, [item.position]: r.ok ? 'ok' : r.reason }));
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_20rem]" data-testid="order" data-status={o.status} data-has-mood={allMood ? 'yes' : 'no'}>
      <div className="space-y-6">
        <section className="flex flex-wrap items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <span>เก็บลิงก์หน้านี้ไว้ — ใช้กลับมาดูออเดอร์ (เครื่องนี้จำไว้ใน "ออเดอร์ของฉัน" ให้ด้วย)</span>
          <button type="button" onClick={copy} className="rounded-full border border-amber-400 px-3 py-0.5 text-xs">{copied ? 'คัดลอกแล้ว' : 'คัดลอกลิงก์'}</button>
        </section>

        {o.items.map((item, n) => (
          <ItemCard key={item.position} item={item} n={n} total={o.items.length}
            canReorderFull={!!config && item.size_ml !== config.sizes_ml.full} carted={carted[item.position]} onReorder={() => reorderFull(item)} />
        ))}
      </div>

      {/* มือถือ: ยังไม่ชำระ/ส่งของแล้ว -> แสดงกล่องนี้ (QR, เลขพัสดุ) ก่อนการ์ดน้ำหอม */}
      <aside className={'h-fit space-y-4 rounded-2xl border border-stone-200 bg-white p-5 text-sm shadow-sm lg:sticky lg:top-4 '
        + (o.status === 'new' || o.status === 'shipped' ? 'order-first lg:order-none' : '')}>
        <div>
          <p className="text-xs text-stone-500">ออเดอร์ #{o.id.slice(0, 8)}</p>
          <p className="mt-1 text-lg font-semibold" data-testid="order-status">{STATUS_TH[o.status]}</p>
          <ol className="mt-2 flex gap-1">
            {ORDER_STEPS.map((s, step) => (
              <li key={s} title={STATUS_TH[s]} className={'h-1.5 flex-1 rounded-full transition-colors duration-500 ' + (step <= ORDER_STEPS.indexOf(o.status) ? 'bg-herb-600' : 'bg-stone-200')} />
            ))}
          </ol>
          <ul className="mt-3 space-y-1 text-stone-600">
            {o.items.map((i, n) => (
              <li key={i.position} className="flex justify-between gap-2">
                <span>{i.mood_card?.perfume_name ?? `สูตรที่ ${n + 1}`} · {i.size_ml} ml ×{i.qty}</span>
                <span className="tabular-nums">{(i.unit_price_thb * i.qty).toLocaleString('th-TH')}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 flex justify-between border-t border-stone-200 pt-2 font-semibold">
            <span>รวม {o.bottles} ขวด</span><span className="tabular-nums">{o.amount_thb.toLocaleString('th-TH')} บาท</span>
          </p>
          <p className="text-xs text-stone-500">ผู้รับ: {o.customer_name} · {o.contact_hint}{o.shipping.postcode ? ` · ${o.shipping.postcode}` : ''}</p>
        </div>

        {o.status === 'new' && o.payment_mode === 'mock' && (
          <button type="button" onClick={pay} disabled={paying} data-testid="pay-mock"
            className="w-full rounded-full bg-herb-800 px-4 py-3 font-medium text-white shadow-md hover:bg-herb-900 disabled:bg-stone-300">
            {paying ? 'กำลังจำลอง…' : 'จำลองการชำระเงิน (โหมดทดสอบ)'}
          </button>
        )}
        {o.status === 'new' && o.payment_mode === 'promptpay' && cred && (
          <PaymentPanel order={o} cred={cred} onUpdated={(order) => setState({ kind: 'ok', order })} />
        )}
        {o.status === 'slip_submitted' && (
          <p className="anim-fade-up rounded-xl bg-amber-50 p-3 text-amber-900" data-testid="slip-waiting">ได้รับสลิปแล้ว ทีมงานกำลังตรวจการชำระเงิน — กลับมาดูสถานะที่หน้านี้หรือ "ออเดอร์ของฉัน" ได้เลย</p>
        )}
        {(o.status === 'paid' || o.status === 'mixing') && (
          <p className="anim-fade-up rounded-xl bg-herb-50 p-3 text-herb-900">ชำระเงินเรียบร้อย ขอบคุณที่สั่ง! เราจะแจ้งเลขพัสดุที่หน้านี้เมื่อจัดส่ง</p>
        )}
        {o.shipping.tracking_no && (
          <section className="space-y-2 rounded-xl border border-herb-200 bg-herb-50 p-3 text-herb-900" data-testid="tracking">
            <p className="font-medium">จัดส่งแล้วทาง {o.shipping.carrier_name}</p>
            <p className="flex flex-wrap items-center gap-2">
              เลขพัสดุ <span className="font-mono text-base" data-testid="tracking-no">{o.shipping.tracking_no}</span>
              <button type="button" onClick={() => copyTracking(o.shipping.tracking_no!)} className="rounded-full border border-herb-600 px-2.5 py-0.5 text-xs">
                {copiedTrack ? 'คัดลอกแล้ว' : 'คัดลอก'}</button>
            </p>
            {o.shipping.tracking_url && (
              <a href={o.shipping.tracking_url} target="_blank" rel="noopener noreferrer" className="inline-block underline" data-testid="tracking-link">
                ติดตามสถานะพัสดุที่เว็บ{o.shipping.carrier_name} ↗</a>
            )}
            {o.status === 'shipped' && (
              <button type="button" onClick={received} disabled={receiving} data-testid="received"
                className="w-full rounded-full bg-herb-800 px-4 py-2.5 font-medium text-white hover:bg-herb-900 disabled:bg-stone-300">
                {receiving ? 'กำลังบันทึก…' : 'ได้รับของแล้ว'}</button>
            )}
            {o.status === 'delivered' && <p data-testid="delivered">ได้รับของแล้ว ขอบคุณที่ใช้บริการ</p>}
          </section>
        )}

        <div className="flex flex-wrap gap-3 border-t border-stone-200 pt-4">
          <a href="/my-orders" className="text-herb-800 underline">ออเดอร์ของฉัน</a>
          <a href="/builder" className="text-herb-800 underline">ปรุงสูตรใหม่</a>
        </div>
      </aside>
    </div>
  );
}

function ItemCard({ item, n, total, canReorderFull, carted, onReorder }: {
  item: OrderItemView; n: number; total: number; canReorderFull: boolean; carted?: string; onReorder: () => void;
}) {
  const m = item.blend.metrics;
  const layers = (['base', 'heart', 'top'] as const)
    .map((t) => ({ key: t, colors: [TIER_COLOR[t]], share: item.blend.ratios.ingredients.filter((i) => i.tier === t).reduce((s, i) => s + i.pct, 0) }))
    .filter((l) => l.share > 0);
  return (
    <section className="anim-fade-up overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-sm" style={{ animationDelay: `${n * 100}ms` }}
      data-testid="mood-card" data-item={item.position}>
      <div className="flex gap-4 bg-gradient-to-br from-herb-50 via-cream to-amber-50 p-5">
        <div className="hidden h-[6.75rem] w-16 shrink-0 sm:block">
          <div className="w-32 origin-top-left scale-50"><Bottle layers={layers} bubbles /></div>
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-xs tracking-wide text-stone-500">
            น้ำหอมของคุณ{total > 1 ? ` · ขวดที่ ${n + 1}` : ''} · {item.size_ml} ml ×{item.qty}
          </p>
          {item.mood_card ? (
            <>
              <h2 className="anim-reveal mt-1 text-2xl font-semibold text-herb-900">{item.mood_card.perfume_name}</h2>
              <p className="anim-fade-up mt-3 leading-relaxed text-stone-700" style={{ animationDelay: '900ms' }}>{item.mood_card.mood_text_th}</p>
            </>
          ) : (
            <div className="mt-2 space-y-2" aria-live="polite">
              <p className="text-stone-500">กำลังตั้งชื่อและเขียนการ์ดอารมณ์ให้สูตรนี้…</p>
              <div className="h-6 w-2/3 overflow-hidden rounded bg-stone-200/70"><div className="shimmer h-full w-full" /></div>
              <div className="h-4 w-full overflow-hidden rounded bg-stone-200/70"><div className="shimmer h-full w-full" /></div>
            </div>
          )}
          <p className="mt-4 text-sm text-stone-600">
            {TONE_TH[m.tone_label]} · ความแรง {m.intensity}/5 · ความติดทน {m.longevity}/5 ·{' '}
            <span className="text-amber-500">{'★'.repeat(m.harmony_stars)}{'☆'.repeat(5 - m.harmony_stars)}</span>
          </p>
        </div>
      </div>
      <details className="border-t border-stone-200 px-5 py-3 text-sm">
        <summary className="cursor-pointer text-stone-700">ดูสูตร</summary>
        <table className="mt-2 w-full max-w-md text-left">
          <tbody>
            {item.blend.ratios.ingredients.map((i) => (
              <tr key={i.slug}><td className="text-stone-500">{TIER_TH[i.tier]}</td><td>{i.name_th}</td><td className="text-right tabular-nums">{i.pct}%</td></tr>
            ))}
            <tr className="text-stone-500"><td /><td>แอลกอฮอล์</td><td className="text-right tabular-nums">{item.blend.ratios.alcohol_pct}%</td></tr>
          </tbody>
        </table>
      </details>
      {canReorderFull && (
        <div className="border-t border-stone-200 px-5 py-3 text-sm" data-testid="reorder">
          {carted === 'ok' ? (
            <p className="anim-fade-up text-herb-800">ใส่ขวดเต็มสูตรนี้ลงตะกร้าแล้ว · <a href="/cart" className="underline" data-testid="go-cart">ไปที่ตะกร้า</a></p>
          ) : (
            <>
              <button type="button" onClick={onReorder} className="rounded-full border border-herb-800 px-4 py-1.5 text-herb-800 hover:bg-herb-50" data-testid="reorder-full">
                ชอบไหม? ใส่ขวดเต็มสูตรนี้ลงตะกร้า
              </button>
              {carted && <span className="ml-2 text-xs text-red-700">{carted}</span>}
            </>
          )}
        </div>
      )}
    </section>
  );
}
