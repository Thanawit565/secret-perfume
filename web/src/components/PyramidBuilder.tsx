import { useEffect, useMemo, useRef, useState } from 'react';
import { validateBlend, type BlendConfig, type BlendResult, type Ingredient, type Selection, type SizeKey, type Tier } from '../lib/api';
import { SAFETY_FLAG_TH, TIER_HINT_TH, TIER_TH, TONE_TH, familyTh } from '../lib/labels';
import ChatPanel from './ChatPanel';
import OrderForm from './OrderForm';

// F2 Pyramid Builder — สัดส่วน/คำเตือน/metrics มาจาก rule engine ฝั่ง backend เท่านั้น (หน้านี้ไม่คำนวณเอง)

const TIERS: Tier[] = ['top', 'heart', 'base'];
const TONE_LABEL_TH = { cool: 'โทนเย็น', neutral: 'โทนกลาง', warm: 'โทนอุ่น' } as const;

interface Props {
  ingredients: Ingredient[];
  config: BlendConfig;
}

type Status =
  | { kind: 'incomplete'; missing: string[] }
  | { kind: 'loading' }
  | { kind: 'ok'; result: BlendResult }
  | { kind: 'invalid'; errors: string[] }
  | { kind: 'down' };

export default function PyramidBuilder({ ingredients, config }: Props) {
  const [sel, setSel] = useState<Selection>({ top: [], heart: [], base: [] });
  const [size, setSize] = useState<SizeKey>('trial');
  const [status, setStatus] = useState<Status>({ kind: 'incomplete', missing: TIERS.map((t) => TIER_TH[t]) });
  const [ackClash, setAckClash] = useState(false);
  const seq = useRef(0);

  const byTier = useMemo(() => {
    const m: Record<Tier, Ingredient[]> = { top: [], heart: [], base: [] };
    for (const i of ingredients) m[i.note_tier].push(i);
    return m;
  }, [ingredients]);

  const nameOf = (slug: string) => ingredients.find((i) => i.slug === slug)?.name_th ?? slug;

  // ปุ่ม "เพิ่มเข้าสูตร" จากไกด์ ใช้กฎจำนวนช่องเดียวกับการคลิกเลือกเอง
  function addStatus(slug: string, tier: Tier): 'ok' | 'swap' | 'in' | 'full' | 'invalid' {
    if (!byTier[tier]?.some((i) => i.slug === slug)) return 'invalid';
    if (sel[tier].includes(slug)) return 'in';
    const { max } = config.slots[tier];
    if (sel[tier].length < max) return 'ok';
    return max === 1 ? 'swap' : 'full';
  }

  function addFromGuide(slug: string, tier: Tier) {
    const st = addStatus(slug, tier);
    if (st === 'ok' || st === 'swap') toggle(tier, slug);
  }

  function toggle(tier: Tier, slug: string) {
    setSel((prev) => {
      const cur = prev[tier];
      const { max } = config.slots[tier];
      if (cur.includes(slug)) return { ...prev, [tier]: cur.filter((s) => s !== slug) };
      if (max === 1) return { ...prev, [tier]: [slug] }; // ช่องเดียว: สลับแทน
      if (cur.length >= max) return prev; // เต็มแล้ว (ปุ่มถูกปิดอยู่แล้ว กันไว้อีกชั้น)
      return { ...prev, [tier]: [...cur, slug] };
    });
    setAckClash(false);
  }

  // สูตรอยู่ใน URL (?top=a,b&heart=c&base=d&size=full) -> แชร์ได้ / เปิดต่อได้ · อ่านหลัง mount กัน hydration ไม่ตรง
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const init: Selection = { top: [], heart: [], base: [] };
    for (const t of TIERS) {
      const valid = new Set(byTier[t].map((i) => i.slug));
      init[t] = [...new Set((q.get(t) ?? '').split(',').filter((s) => valid.has(s)))].slice(0, config.slots[t].max);
    }
    setSel(init);
    if (q.get('size') === 'full' || q.get('size') === 'trial') setSize(q.get('size') as SizeKey);
    setReady(true);
  }, [byTier, config]);

  useEffect(() => {
    if (!ready) return;
    const q = new URLSearchParams();
    for (const t of TIERS) if (sel[t].length) q.set(t, sel[t].join(','));
    if (size !== 'trial') q.set('size', size);
    history.replaceState(null, '', q.size ? `?${q}` : location.pathname);
  }, [sel, size, ready]);

  useEffect(() => {
    if (!ready) return;
    const missing = TIERS.filter((t) => sel[t].length < config.slots[t].min).map((t) => TIER_TH[t]);
    if (missing.length) {
      setStatus({ kind: 'incomplete', missing });
      return;
    }
    const id = ++seq.current;
    setStatus({ kind: 'loading' });
    const timer = setTimeout(() => {
      validateBlend(sel, size)
        .then((out) => {
          if (id !== seq.current) return; // ทิ้งคำตอบเก่าที่มาช้า
          setStatus(out.ok ? { kind: 'ok', result: out.result } : { kind: 'invalid', errors: out.errors.map((e) => e.message_th) });
        })
        .catch(() => id === seq.current && setStatus({ kind: 'down' }));
    }, 200);
    return () => clearTimeout(timer);
  }, [sel, size, config, ready]);

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_22rem]">
      <div className="space-y-8">
        {TIERS.map((tier) => {
          const { min, max } = config.slots[tier];
          const full = sel[tier].length >= max;
          return (
            <section key={tier} data-testid={`tier-${tier}`}>
              <h2 className="text-lg font-semibold">
                {TIER_TH[tier]}{' '}
                <span className="text-sm font-normal text-stone-500">
                  — {TIER_HINT_TH[tier]} · เลือก {min === max ? min : `${min}–${max}`} ตัว ({sel[tier].length}/{max})
                </span>
              </h2>
              <div className="mt-3 flex flex-wrap gap-2">
                {byTier[tier].map((i) => {
                  const on = sel[tier].includes(i.slug);
                  const disabled = !on && full && max > 1;
                  return (
                    <button
                      key={i.slug}
                      type="button"
                      data-slug={i.slug}
                      aria-pressed={on}
                      disabled={disabled}
                      onClick={() => toggle(tier, i.slug)}
                      title={`${familyTh(i.family)} · ${TONE_TH[String(i.tone)]}`}
                      className={
                        'rounded-full border px-3 py-1.5 text-sm transition ' +
                        (on
                          ? 'border-stone-900 bg-stone-900 text-white'
                          : disabled
                            ? 'cursor-not-allowed border-stone-200 text-stone-300'
                            : 'border-stone-300 bg-white hover:border-stone-500')
                      }
                    >
                      {i.name_th}
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
        <ChatPanel selection={sel} addStatus={addStatus} onAdd={addFromGuide} nameOf={nameOf} />
      </div>

      <aside className="h-fit rounded border border-stone-200 bg-white p-4 lg:sticky lg:top-4" data-testid="result" data-status={status.kind}>
        <div className="flex gap-2 text-sm" role="radiogroup" aria-label="ไซส์">
          {(Object.keys(config.sizes_ml) as SizeKey[]).map((k) => (
            <button
              key={k}
              type="button"
              role="radio"
              aria-checked={size === k}
              onClick={() => setSize(k)}
              className={'flex-1 rounded border px-2 py-1 ' + (size === k ? 'border-stone-900 bg-stone-900 text-white' : 'border-stone-300')}
            >
              {k === 'trial' ? 'ไซส์ทดลอง' : 'ขวดเต็ม'} {config.sizes_ml[k]} ml
            </button>
          ))}
        </div>

        {status.kind === 'incomplete' && <p className="mt-4 text-sm text-stone-500">เลือกให้ครบก่อน: {status.missing.join(', ')}</p>}
        {status.kind === 'loading' && <p className="mt-4 text-sm text-stone-500">กำลังคำนวณสูตร…</p>}
        {status.kind === 'down' && <p className="mt-4 text-sm text-red-700">ระบบคำนวณสูตรยังไม่ตอบ ลองใหม่อีกครั้ง</p>}
        {status.kind === 'invalid' && (
          <ul className="mt-4 space-y-1 text-sm text-red-700">{status.errors.map((e) => <li key={e}>{e}</li>)}</ul>
        )}
        {status.kind === 'ok' && (
          <>
            <Result r={status.result} ackClash={ackClash} setAckClash={setAckClash} />
            <div className="mt-4 border-t border-stone-200 pt-4">
              <OrderForm size={size} sizeMl={config.sizes_ml[size]} priceThb={config.price_thb[size]} source={{ selection: sel }}
                hasClash={status.result.has_clash} clashAccepted={ackClash} />
            </div>
          </>
        )}
      </aside>
    </div>
  );
}

function Result({ r, ackClash, setAckClash }: { r: BlendResult; ackClash: boolean; setAckClash: (v: boolean) => void }) {
  const clash = r.warnings.filter((w) => w.code === 'clash');
  const capped = r.warnings.filter((w) => w.code === 'max_pct_capped');
  const unverified = r.warnings.some((w) => w.code === 'safety_unverified');
  const m = r.metrics;
  return (
    <div className="mt-4 space-y-4 text-sm">
      {clash.length > 0 && (
        <div className="rounded border border-red-300 bg-red-50 p-3 text-red-900" data-testid="clash-warning">
          <p className="font-semibold">คำเตือนก่อนสั่ง</p>
          <ul className="mt-1 space-y-1">{clash.map((w) => <li key={w.message_th}>{w.message_th}</li>)}</ul>
          <label className="mt-2 flex items-start gap-2">
            <input type="checkbox" checked={ackClash} onChange={(e) => setAckClash(e.target.checked)} className="mt-1" />
            <span>เข้าใจแล้ว ยังต้องการสูตรนี้</span>
          </label>
        </div>
      )}

      <div>
        <p className="font-semibold">
          {TONE_LABEL_TH[m.tone_label]} <span aria-label={`ความเข้ากัน ${m.harmony_stars} จาก 5`} className="ml-2 text-amber-600">{'★'.repeat(m.harmony_stars)}{'☆'.repeat(5 - m.harmony_stars)}</span>
        </p>
        <p className="text-stone-600">ความแรง {m.intensity} / 5 · ความติดทน {m.longevity} / 5</p>
        <p className="mt-1 text-xs text-stone-500">เป็นแนวโน้มจากข้อมูลวัตถุดิบ กลิ่นจริงอาจต่างไปบ้าง — ลุ้นได้เลย</p>
      </div>

      <table className="w-full text-left">
        <thead className="text-xs text-stone-500"><tr><th className="font-normal">วัตถุดิบ</th><th className="text-right font-normal">ml</th><th className="text-right font-normal">%</th></tr></thead>
        <tbody>
          {r.ingredients.map((i) => (
            <tr key={i.slug}><td>{i.name_th}</td><td className="text-right tabular-nums">{i.ml}</td><td className="text-right tabular-nums">{i.pct}</td></tr>
          ))}
          <tr className="text-stone-500"><td>แอลกอฮอล์</td><td className="text-right tabular-nums">{r.alcohol_ml}</td><td className="text-right tabular-nums">{r.alcohol_pct}</td></tr>
        </tbody>
      </table>

      {capped.length > 0 && <ul className="space-y-1 text-amber-800">{capped.map((w) => <li key={w.message_th}>{w.message_th}</li>)}</ul>}

      <div className="rounded bg-stone-50 p-3 text-xs text-stone-600">
        {unverified && <p className="text-amber-800">ข้อมูลความปลอดภัยยังไม่ตรวจ (demo)</p>}
        {r.safety_flags.length > 0 && <p className="mt-1">สารที่ควรระวังสำหรับผิวแพ้ง่าย: {r.safety_flags.map((f) => SAFETY_FLAG_TH[f] ?? f).join(', ')}</p>}
      </div>
    </div>
  );
}
