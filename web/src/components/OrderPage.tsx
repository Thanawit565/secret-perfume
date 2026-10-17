import { useEffect, useState } from 'react';
import { getBlendConfig, getOrder, payMock, type BlendConfig, type OrderView } from '../lib/api';
import { TIER_TH } from '../lib/labels';
import OrderForm from './OrderForm';

// หน้าออเดอร์ของลูกค้า (/order?id=&t=) — เปิดได้ด้วย token เท่านั้น (§21.4)
// mood card เขียนโดย job ใน queue หลังสั่ง -> หน้านี้ถามซ้ำจนกว่าจะได้ (ไม่เกิน ~2 นาที)

const STATUS_TH = { new: 'รอชำระเงิน', paid: 'ชำระแล้ว', mixing: 'กำลังผสม', shipped: 'จัดส่งแล้ว' } as const;
const TONE_TH = { cool: 'โทนเย็น', neutral: 'โทนกลาง', warm: 'โทนอุ่น' } as const;

type State = { kind: 'loading' } | { kind: 'missing' } | { kind: 'error' } | { kind: 'ok'; order: OrderView };

export default function OrderPage() {
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [cred, setCred] = useState<{ id: string; t: string } | null>(null);
  const [config, setConfig] = useState<BlendConfig | null>(null);
  const [paying, setPaying] = useState(false);
  const [copied, setCopied] = useState(false);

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
          setState({ kind: 'ok', order: o });
          if (!o.mood_card && tries++ < 24) timer = setTimeout(load, 5000);
        })
        .catch(() => setState({ kind: 'error' }));
    load();
    return () => clearTimeout(timer);
  }, []);

  if (state.kind === 'loading') return <p className="text-stone-500">กำลังโหลดออเดอร์…</p>;
  if (state.kind === 'missing') return <p data-testid="order-missing">ไม่พบออเดอร์นี้ ลิงก์อาจไม่ถูกต้องหรือไม่ครบ</p>;
  if (state.kind === 'error') return <p className="text-red-700">โหลดออเดอร์ไม่สำเร็จ ลองรีเฟรชอีกครั้ง</p>;

  const o = state.order;
  const m = o.blend.metrics;

  async function pay() {
    if (!cred) return;
    setPaying(true);
    const r = await payMock(cred.id, cred.t).catch(() => null);
    if (r?.ok) setState({ kind: 'ok', order: r.data });
    setPaying(false);
  }

  async function copy() {
    await navigator.clipboard.writeText(location.href).catch(() => {});
    setCopied(true);
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_22rem]" data-testid="order" data-status={o.status} data-has-mood={o.mood_card ? 'yes' : 'no'}>
      <div className="space-y-6">
        <section className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          บันทึกลิงก์หน้านี้ไว้ — เป็นทางเดียวที่จะกลับมาดูออเดอร์และสั่งสูตรเดิมซ้ำ
          <button type="button" onClick={copy} className="ml-2 rounded border border-amber-400 px-2 py-0.5 text-xs">{copied ? 'คัดลอกแล้ว' : 'คัดลอกลิงก์'}</button>
        </section>

        <section className="rounded border border-stone-200 bg-white p-5" data-testid="mood-card">
          {o.mood_card ? (
            <>
              <p className="text-xs uppercase tracking-wide text-stone-500">น้ำหอมของคุณ</p>
              <h2 className="mt-1 text-2xl font-semibold">{o.mood_card.perfume_name}</h2>
              <p className="mt-3 leading-relaxed text-stone-700">{o.mood_card.mood_text_th}</p>
            </>
          ) : (
            <p className="text-stone-500">กำลังเขียนการ์ดอารมณ์และตั้งชื่อน้ำหอมให้สูตรของคุณ…</p>
          )}
          <p className="mt-4 text-sm text-stone-600">
            {TONE_TH[m.tone_label]} · ความแรง {m.intensity}/5 · ความติดทน {m.longevity}/5 ·{' '}
            <span className="text-amber-600">{'★'.repeat(m.harmony_stars)}{'☆'.repeat(5 - m.harmony_stars)}</span>
          </p>
        </section>

        <section>
          <h2 className="font-semibold">สูตร</h2>
          <table className="mt-2 w-full max-w-md text-left text-sm">
            <tbody>
              {o.blend.ratios.ingredients.map((i) => (
                <tr key={i.slug}><td className="text-stone-500">{TIER_TH[i.tier]}</td><td>{i.name_th}</td><td className="text-right tabular-nums">{i.pct}%</td></tr>
              ))}
              <tr className="text-stone-500"><td /><td>แอลกอฮอล์</td><td className="text-right tabular-nums">{o.blend.ratios.alcohol_pct}%</td></tr>
            </tbody>
          </table>
        </section>
      </div>

      <aside className="h-fit space-y-4 rounded border border-stone-200 bg-white p-4 text-sm">
        <div>
          <p className="text-xs text-stone-500">ออเดอร์ #{o.id.slice(0, 8)}</p>
          <p className="mt-1 text-lg font-semibold" data-testid="order-status">{STATUS_TH[o.status]}</p>
          <p className="text-stone-600">{o.size_ml} ml · {o.amount_thb.toLocaleString('th-TH')} บาท (ราคาตัวอย่าง)</p>
          <p className="text-stone-600">ติดต่อ: {o.customer_name} · {o.contact_hint}</p>
        </div>

        {o.status === 'new' && o.payment_mode === 'mock' && (
          <button type="button" onClick={pay} disabled={paying} className="w-full rounded bg-stone-900 px-3 py-2 text-white disabled:bg-stone-300" data-testid="pay-mock">
            {paying ? 'กำลังจำลอง…' : 'จำลองการชำระเงิน (ไม่มีการเก็บเงินจริง)'}
          </button>
        )}

        {o.size_ml !== config?.sizes_ml.full && config && cred && (
          <div className="border-t border-stone-200 pt-4" data-testid="reorder">
            <p className="mb-2 font-semibold">ชอบไหม? สั่งขวดเต็มสูตรเดิม</p>
            <OrderForm size="full" sizeMl={config.sizes_ml.full} priceThb={config.price_thb.full}
              source={{ reorder: { order_id: cred.id, token: cred.t } }} />
          </div>
        )}
      </aside>
    </div>
  );
}
