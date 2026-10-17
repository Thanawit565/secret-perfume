import { useEffect, useMemo, useRef, useState } from 'react';
import { validateBlend, type BlendConfig, type BlendResult, type Ingredient, type Selection, type SizeKey, type Tier } from '../lib/api';
import { addToCart } from '../lib/cart';
import { SAFETY_FLAG_TH, TIER_STEP_TH, TIER_TH, TONE_TH, familyColor, familyTh } from '../lib/labels';
import Bottle, { type BottleLayer } from './Bottle';
import ChatPanel from './ChatPanel';

// F2 Pyramid Builder แบบพาทำทีละขั้น: กลิ่นต้น -> กลิ่นกลาง -> กลิ่นฐาน -> ผลลัพธ์ -> ใส่ตะกร้า
// สัดส่วน/คำเตือน/metrics มาจาก rule engine ฝั่ง backend เท่านั้น (หน้านี้ไม่คำนวณเอง) · ขวด/สีเป็นการตกแต่ง

const TIERS: Tier[] = ['top', 'heart', 'base'];
const STEPS = [...TIERS, 'result'] as const;
type Step = (typeof STEPS)[number];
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

const EMPTY: Selection = { top: [], heart: [], base: [] };

export default function PyramidBuilder({ ingredients, config }: Props) {
  const [sel, setSel] = useState<Selection>(EMPTY);
  const [size, setSize] = useState<SizeKey>('trial');
  const [step, setStep] = useState<Step>('top');
  const [status, setStatus] = useState<Status>({ kind: 'incomplete', missing: TIERS.map((t) => TIER_TH[t]) });
  const [ackClash, setAckClash] = useState(false);
  const [focus, setFocus] = useState<Ingredient | null>(null);
  const [drop, setDrop] = useState<{ key: number; color: string } | null>(null);
  const [added, setAdded] = useState<{ ok: true } | { ok: false; reason: string } | null>(null);
  const seq = useRef(0);

  const byTier = useMemo(() => {
    const m: Record<Tier, Ingredient[]> = { top: [], heart: [], base: [] };
    for (const i of ingredients) m[i.note_tier].push(i);
    return m;
  }, [ingredients]);
  const bySlug = useMemo(() => new Map(ingredients.map((i) => [i.slug, i])), [ingredients]);
  const nameOf = (slug: string) => bySlug.get(slug)?.name_th ?? slug;
  const tierDone = (t: Tier) => sel[t].length >= config.slots[t].min;
  const allDone = TIERS.every(tierDone);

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
    const adding = !sel[tier].includes(slug);
    setSel((prev) => {
      const cur = prev[tier];
      const { max } = config.slots[tier];
      if (cur.includes(slug)) return { ...prev, [tier]: cur.filter((s) => s !== slug) };
      if (max === 1) return { ...prev, [tier]: [slug] }; // ช่องเดียว: สลับแทน
      if (cur.length >= max) return prev; // เต็มแล้ว (ปุ่มถูกปิดอยู่แล้ว กันไว้อีกชั้น)
      return { ...prev, [tier]: [...cur, slug] };
    });
    const ing = bySlug.get(slug);
    if (adding && ing) {
      setFocus(ing);
      setDrop({ key: Date.now(), color: familyColor(ing.family) });
    }
    setAckClash(false);
    setAdded(null);
  }

  function startOver() {
    setSel(EMPTY);
    setStep('top');
    setFocus(null);
    setAdded(null);
    setAckClash(false);
    window.scrollTo({ top: 0, behavior: 'smooth' });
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
    const firstMissing = TIERS.find((t) => init[t].length < config.slots[t].min);
    if (TIERS.some((t) => init[t].length)) setStep(firstMissing ?? 'result'); // เปิดจากลิงก์สูตร -> ไปขั้นที่ยังขาด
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

  // ชั้นของขวด: ความสูงตามสัดส่วนจริงจาก rule engine เมื่อคำนวณแล้ว ก่อนหน้านั้นแบ่งเท่าๆ กัน
  const layers: BottleLayer[] = (['base', 'heart', 'top'] as Tier[])
    .filter((t) => sel[t].length)
    .map((t) => {
      const share = status.kind === 'ok'
        ? status.result.ingredients.filter((i) => i.tier === t).reduce((n, i) => n + i.pct, 0)
        : 1;
      return { key: t, share: share || 1, colors: sel[t].map((s) => familyColor(bySlug.get(s)?.family ?? '')), label: TIER_TH[t] };
    });
  const filledTiers = TIERS.filter((t) => sel[t].length).length;

  function putInCart() {
    if (status.kind !== 'ok') return;
    const r = status.result;
    const res = addToCart({
      size,
      accept_clash: r.has_clash && ackClash,
      selection: { top: [...sel.top], heart: [...sel.heart], base: [...sel.base] },
      label: { names: r.ingredients.map((i) => i.name_th), tone_label: r.metrics.tone_label, stars: r.metrics.harmony_stars,
        colors: TIERS.flatMap((t) => sel[t].map((s) => familyColor(bySlug.get(s)?.family ?? ''))) },
    });
    setAdded(res);
  }

  const stepIndex = STEPS.indexOf(step);
  const canEnter = (s: Step) => s === 'result' ? allDone : true;

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-6">
        {/* มือถือ: ขวดย่อไว้ด้านบน ให้เห็นขวดเติมระหว่างเลือก (จอใหญ่ใช้แผงขวดด้านขวา) */}
        <div className="flex items-center gap-4 rounded-2xl border border-stone-200 bg-gradient-to-r from-white to-herb-50 p-3 lg:hidden" data-testid="bottle-mini">
          <div className="h-[6.75rem] w-16 shrink-0">
            <div className="w-32 origin-top-left scale-50"><Bottle layers={layers} drop={drop} bubbles={allDone} /></div>
          </div>
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-medium text-stone-700">{filledTiers === 0 ? 'ขวดยังว่าง' : allDone ? 'ครบทั้ง 3 ชั้นแล้ว!' : `เติมแล้ว ${filledTiers} จาก 3 ชั้น`}</p>
            <SelectionList sel={sel} colorOf={(s) => familyColor(bySlug.get(s)?.family ?? '')} nameOf={nameOf} compact />
          </div>
        </div>

        {/* แถบขั้นตอน */}
        <ol className="flex gap-1.5 sm:gap-2" aria-label="ขั้นตอนการปรุง" data-testid="stepper">
          {STEPS.map((s, n) => {
            const done = s === 'result' ? false : tierDone(s);
            const active = s === step;
            return (
              <li key={s} className="flex-1">
                <button type="button" onClick={() => canEnter(s) && setStep(s)} disabled={!canEnter(s)} data-step={s}
                  aria-current={active ? 'step' : undefined}
                  className={'flex w-full flex-col items-center gap-1 rounded-xl px-1 py-2 text-xs transition sm:text-sm ' +
                    (active ? 'bg-herb-800 text-white shadow-md' : done ? 'bg-herb-100 text-herb-900' : 'bg-white text-stone-500') +
                    (canEnter(s) ? ' hover:shadow' : ' cursor-not-allowed opacity-60')}>
                  <span className={'flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold ' +
                    (active ? 'bg-white text-herb-800' : done ? 'bg-herb-600 text-white' : 'bg-stone-200 text-stone-600')}>
                    {done && !active ? '✓' : n + 1}
                  </span>
                  <span className="leading-tight">{s === 'result' ? 'ดูผลลัพธ์' : TIER_TH[s]}</span>
                </button>
              </li>
            );
          })}
        </ol>

        {step !== 'result' ? (
          <TierStep key={step} tier={step} n={stepIndex + 1} items={byTier[step]} sel={sel[step]} slots={config.slots[step]}
            focus={focus?.note_tier === step ? focus : null} onToggle={(slug) => toggle(step, slug)}
            onBack={stepIndex > 0 ? () => setStep(STEPS[stepIndex - 1]) : undefined}
            onNext={() => setStep(STEPS[stepIndex + 1])} nextLabel={step === 'base' ? 'ดูผลลัพธ์ ✨' : 'ถัดไป →'}
            nextDisabled={step === 'base' ? !allDone : !tierDone(step)} />
        ) : (
          <section key="result" className="anim-fade-up rounded-2xl border border-stone-200 bg-white p-5 shadow-sm" data-testid="result"
            data-status={status.kind}>
            <p className="text-xs font-medium uppercase tracking-wider text-herb-600">ขั้นที่ 4</p>
            <h2 className="mt-1 text-xl font-semibold">สูตรของคุณพร้อมแล้ว</h2>
            {status.kind === 'incomplete' && <p className="mt-4 text-sm text-stone-500">เลือกให้ครบก่อน: {status.missing.join(', ')}</p>}
            {status.kind === 'loading' && <p className="mt-4 text-sm text-stone-500">กำลังผสมสูตร…</p>}
            {status.kind === 'down' && <p className="mt-4 text-sm text-red-700">ระบบคำนวณสูตรยังไม่ตอบ (ถ้าเพิ่งเปิดเว็บ อาจต้องรอประมาณ 1 นาที) ลองใหม่อีกครั้ง</p>}
            {status.kind === 'invalid' && <ul className="mt-4 space-y-1 text-sm text-red-700">{status.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
            {status.kind === 'ok' && (
              <>
                <Result r={status.result} ackClash={ackClash} setAckClash={(v) => { setAckClash(v); setAdded(null); }} />
                <SizePicker config={config} size={size} setSize={(k) => { setSize(k); setAdded(null); }} />
                <AddToCart price={config.price_thb[size]} sizeMl={config.sizes_ml[size]} blocked={status.result.has_clash && !ackClash}
                  added={added} onAdd={putInCart} onNew={startOver} />
              </>
            )}
            <button type="button" onClick={() => setStep('base')} className="mt-4 text-sm text-stone-500 underline">← กลับไปแก้สูตร</button>
          </section>
        )}

        <ChatPanel selection={sel} addStatus={addStatus} onAdd={addFromGuide} nameOf={nameOf} />
      </div>

      {/* ขวดและสรุปสูตร */}
      <aside className="hidden h-fit rounded-2xl border border-stone-200 bg-gradient-to-b from-white to-herb-50 p-5 lg:sticky lg:top-4 lg:block" data-testid="bottle-panel"
        data-top={sel.top.join(',')} data-heart={sel.heart.join(',')} data-base={sel.base.join(',')}>
        <Bottle layers={layers} drop={drop} bubbles={allDone} />
        <p className="mt-3 text-center text-sm text-stone-600" aria-live="polite">
          {filledTiers === 0 ? 'ขวดยังว่าง — เริ่มเลือกกลิ่นต้นได้เลย' : allDone ? 'ครบทั้ง 3 ชั้นแล้ว!' : `เติมแล้ว ${filledTiers} จาก 3 ชั้น`}
        </p>
        <div className="mt-4"><SelectionList sel={sel} colorOf={(s) => familyColor(bySlug.get(s)?.family ?? '')} nameOf={nameOf} /></div>
      </aside>
    </div>
  );
}

function SelectionList({ sel, colorOf, nameOf, compact = false }: {
  sel: Selection; colorOf: (slug: string) => string; nameOf: (slug: string) => string; compact?: boolean;
}) {
  return (
    <ul className={compact ? 'mt-1 space-y-0.5 text-xs' : 'space-y-2 text-sm'}>
      {TIERS.map((t) => (
        <li key={t} className="flex items-start justify-between gap-2">
          <span className="shrink-0 text-stone-500">{TIER_TH[t]}</span>
          <span className="text-right">
            {sel[t].length ? sel[t].map((s) => (
              <span key={s} className="ml-1 inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full" style={{ background: colorOf(s) }} />{nameOf(s)}
              </span>
            )) : <span className="text-stone-400">—</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function TierStep({ tier, n, items, sel, slots, focus, onToggle, onBack, onNext, nextLabel, nextDisabled }: {
  tier: Tier; n: number; items: Ingredient[]; sel: string[]; slots: { min: number; max: number }; focus: Ingredient | null;
  onToggle: (slug: string) => void; onBack?: () => void; onNext: () => void; nextLabel: string; nextDisabled: boolean;
}) {
  const full = sel.length >= slots.max;
  const story = TIER_STEP_TH[tier];
  return (
    <section className="anim-fade-up rounded-2xl border border-stone-200 bg-white p-5 shadow-sm" data-testid={`tier-${tier}`}>
      <p className="text-xs font-medium uppercase tracking-wider text-herb-600">ขั้นที่ {n} · {TIER_TH[tier]}</p>
      <h2 className="mt-1 text-xl font-semibold">{story.title}</h2>
      <p className="mt-1 text-sm text-stone-600">{story.story}</p>
      <p className="mt-3 text-sm font-medium">
        เลือก {slots.min === slots.max ? slots.min : `${slots.min}–${slots.max}`} ตัว
        <span className="ml-2 rounded-full bg-stone-100 px-2 py-0.5 text-xs text-stone-600">{sel.length}/{slots.max}</span>
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {items.map((i) => {
          const on = sel.includes(i.slug);
          const disabled = !on && full && slots.max > 1;
          return (
            <button key={i.slug} type="button" data-slug={i.slug} aria-pressed={on} disabled={disabled} onClick={() => onToggle(i.slug)}
              title={`${familyTh(i.family)} · ${TONE_TH[String(i.tone)]}`}
              className={'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm transition duration-200 ' +
                (on ? 'anim-pop border-herb-800 bg-herb-800 text-white shadow'
                  : disabled ? 'cursor-not-allowed border-stone-200 text-stone-300'
                    : 'border-stone-300 bg-white hover:-translate-y-0.5 hover:border-herb-600 hover:shadow')}>
              <span className="h-2.5 w-2.5 rounded-full ring-1 ring-white/60" style={{ background: familyColor(i.family) }} />
              {i.name_th}
            </button>
          );
        })}
      </div>
      {focus && (
        <div key={focus.slug} className="anim-fade-up mt-4 rounded-xl bg-herb-50 p-3 text-sm" data-testid="focus-card">
          <p className="font-semibold">
            <span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: familyColor(focus.family) }} />
            {focus.name_th} <span className="font-normal text-stone-500">· {familyTh(focus.family)} · {TONE_TH[String(focus.tone)]}</span>
          </p>
          <p className="mt-1 text-stone-700">{focus.description_th}</p>
        </div>
      )}
      <div className="mt-5 flex items-center justify-between gap-3">
        {onBack ? <button type="button" onClick={onBack} className="rounded-full px-3 py-2 text-sm text-stone-600 hover:bg-stone-100">← ย้อนกลับ</button> : <span />}
        <button type="button" onClick={onNext} disabled={nextDisabled} data-testid="next-step"
          className="rounded-full bg-herb-800 px-5 py-2 text-sm font-medium text-white shadow transition hover:bg-herb-900 disabled:bg-stone-300 disabled:shadow-none">
          {nextLabel}
        </button>
      </div>
    </section>
  );
}

function SizePicker({ config, size, setSize }: { config: BlendConfig; size: SizeKey; setSize: (k: SizeKey) => void }) {
  return (
    <div className="mt-5 flex gap-2 text-sm" role="radiogroup" aria-label="ไซส์">
      {(Object.keys(config.sizes_ml) as SizeKey[]).map((k) => (
        <button key={k} type="button" role="radio" aria-checked={size === k} onClick={() => setSize(k)}
          className={'flex-1 rounded-xl border px-2 py-2 transition ' + (size === k ? 'border-herb-800 bg-herb-800 text-white shadow' : 'border-stone-300 bg-white hover:border-herb-600')}>
          <span className="block font-medium">{k === 'trial' ? 'ไซส์ทดลอง' : 'ขวดเต็ม'} {config.sizes_ml[k]} ml</span>
          <span className={'block text-xs ' + (size === k ? 'text-herb-100' : 'text-stone-500')}>{config.price_thb[k].toLocaleString('th-TH')} บาท</span>
        </button>
      ))}
    </div>
  );
}

function AddToCart({ price, sizeMl, blocked, added, onAdd, onNew }: {
  price: number; sizeMl: number; blocked: boolean; added: { ok: true } | { ok: false; reason: string } | null; onAdd: () => void; onNew: () => void;
}) {
  if (added?.ok) {
    return (
      <div className="anim-fade-up mt-4 rounded-xl border border-herb-100 bg-herb-50 p-4 text-sm" data-testid="added-to-cart">
        <p className="text-base font-semibold text-herb-900">🎉 ใส่ตะกร้าแล้ว</p>
        <p className="mt-1 text-stone-600">จะผสมอีกสูตรก็ได้ แล้วค่อยสั่งทั้งหมดพร้อมกันที่ตะกร้า</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={onNew} data-testid="new-blend" className="rounded-full border border-herb-800 px-4 py-2 text-herb-800 hover:bg-white">ผสมขวดใหม่</button>
          <a href="/cart" data-testid="go-cart" className="rounded-full bg-herb-800 px-4 py-2 text-white shadow hover:bg-herb-900">ไปที่ตะกร้า →</a>
        </div>
      </div>
    );
  }
  return (
    <div className="mt-4">
      {blocked && <p className="mb-2 text-xs text-red-700">ติ๊ก "เข้าใจแล้ว ยังต้องการสูตรนี้" ในคำเตือนด้านบนก่อน</p>}
      {added && !added.ok && <p className="mb-2 text-xs text-red-700">{added.reason}</p>}
      <button type="button" onClick={onAdd} disabled={blocked} data-testid="add-to-cart"
        className="w-full rounded-full bg-herb-800 px-4 py-3 font-medium text-white shadow-md transition hover:-translate-y-0.5 hover:bg-herb-900 disabled:translate-y-0 disabled:bg-stone-300 disabled:shadow-none">
        ใส่ตะกร้า · {sizeMl} ml · {price.toLocaleString('th-TH')} บาท
      </button>
      <p className="mt-1 text-center text-xs text-amber-800">ราคาตัวอย่าง ไม่มีการเก็บเงินจริง</p>
    </div>
  );
}

function Meter({ label, value, max = 5, delay = 0 }: { label: string; value: number; max?: number; delay?: number }) {
  const [w, setW] = useState(0);
  useEffect(() => {
    const t = setTimeout(() => setW((value / max) * 100), 60 + delay);
    return () => clearTimeout(t);
  }, [value, max, delay]);
  return (
    <div>
      <div className="flex justify-between text-xs text-stone-600"><span>{label}</span><span className="tabular-nums">{value} / {max}</span></div>
      <div className="mt-1 h-2 overflow-hidden rounded-full bg-stone-100">
        <div className="h-full rounded-full bg-gradient-to-r from-herb-600 to-amber-500 transition-[width] duration-700 ease-out" style={{ width: `${w}%` }} />
      </div>
    </div>
  );
}

function ToneMeter({ tone, label }: { tone: number; label: keyof typeof TONE_LABEL_TH }) {
  const [pos, setPos] = useState(50);
  useEffect(() => {
    const t = setTimeout(() => setPos(((Math.max(-2, Math.min(2, tone)) + 2) / 4) * 100), 60);
    return () => clearTimeout(t);
  }, [tone]);
  return (
    <div>
      <div className="flex justify-between text-xs text-stone-600"><span>เย็น</span><span className="font-semibold text-stone-800">{TONE_LABEL_TH[label]}</span><span>อุ่น</span></div>
      <div className="relative mt-1 h-2 rounded-full bg-gradient-to-r from-sky-300 via-stone-200 to-orange-300">
        <span className="absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-stone-800 shadow transition-[left] duration-700 ease-out"
          style={{ left: `${pos}%` }} />
      </div>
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
      <div className="flex items-center gap-3">
        <span aria-label={`ความเข้ากัน ${m.harmony_stars} จาก 5`} className="text-2xl text-amber-500" data-testid="stars">
          {Array.from({ length: 5 }, (_, n) => (
            <span key={n} className="anim-star inline-block" style={{ animationDelay: `${n * 120}ms` }}>{n < m.harmony_stars ? '★' : '☆'}</span>
          ))}
        </span>
        <span className="text-stone-600">ความเข้ากันของกลิ่น</span>
      </div>

      {clash.length > 0 && (
        <div className="anim-shake rounded-xl border border-red-300 bg-red-50 p-3 text-red-900" data-testid="clash-warning">
          <p className="font-semibold">คำเตือนก่อนสั่ง</p>
          <ul className="mt-1 space-y-1">{clash.map((w) => <li key={w.message_th}>{w.message_th}</li>)}</ul>
          <label className="mt-2 flex items-start gap-2">
            <input type="checkbox" checked={ackClash} onChange={(e) => setAckClash(e.target.checked)} className="mt-1" />
            <span>เข้าใจแล้ว ยังต้องการสูตรนี้</span>
          </label>
        </div>
      )}

      <div className="space-y-3 rounded-xl bg-stone-50 p-3">
        <ToneMeter tone={m.tone} label={m.tone_label} />
        <Meter label="ความแรง" value={m.intensity} delay={150} />
        <Meter label="ความติดทน" value={m.longevity} delay={300} />
        <p className="text-xs text-stone-500">เป็นแนวโน้มจากข้อมูลวัตถุดิบ กลิ่นจริงอาจต่างไปบ้าง ต้องลองดมดูถึงจะรู้</p>
      </div>

      <details className="rounded-xl border border-stone-200 p-3">
        <summary className="cursor-pointer text-stone-700">ดูสัดส่วนในขวด</summary>
        <table className="mt-2 w-full text-left">
          <thead className="text-xs text-stone-500"><tr><th className="font-normal">วัตถุดิบ</th><th className="text-right font-normal">ml</th><th className="text-right font-normal">%</th></tr></thead>
          <tbody>
            {r.ingredients.map((i) => (
              <tr key={i.slug}><td>{i.name_th}</td><td className="text-right tabular-nums">{i.ml}</td><td className="text-right tabular-nums">{i.pct}</td></tr>
            ))}
            <tr className="text-stone-500"><td>แอลกอฮอล์</td><td className="text-right tabular-nums">{r.alcohol_ml}</td><td className="text-right tabular-nums">{r.alcohol_pct}</td></tr>
          </tbody>
        </table>
      </details>

      {capped.length > 0 && <ul className="space-y-1 text-amber-800">{capped.map((w) => <li key={w.message_th}>{w.message_th}</li>)}</ul>}

      {(unverified || r.safety_flags.length > 0) && (
        <div className="rounded-xl bg-amber-50 p-3 text-xs text-stone-600">
          {unverified && <p className="text-amber-800">ข้อมูลความปลอดภัยยังไม่ตรวจ (demo)</p>}
          {r.safety_flags.length > 0 && <p className="mt-1">สารที่ควรระวังสำหรับผิวแพ้ง่าย: {r.safety_flags.map((f) => SAFETY_FLAG_TH[f] ?? f).join(', ')}</p>}
        </div>
      )}
    </div>
  );
}
