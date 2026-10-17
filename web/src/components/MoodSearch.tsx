import { useState } from 'react';
import { searchByMood, type Ingredient } from '../lib/api';
import { TIER_TH, familyTh } from '../lib/labels';

// F8 ค้นหาด้วยความรู้สึก — ผลมาจาก pgvector (ความใกล้เคียงของความหมาย ไม่ใช่คำตรงตัว)
export default function MoodSearch() {
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [items, setItems] = useState<(Ingredient & { score: number })[] | null>(null);
  const [error, setError] = useState('');

  async function run(e: React.FormEvent) {
    e.preventDefault();
    if (!q.trim() || busy) return;
    setBusy(true);
    setError('');
    const r = await searchByMood(q.trim()).catch(() => ({ ok: false as const, message: 'ค้นหาไม่สำเร็จ' }));
    if (r.ok) setItems(r.items);
    else { setItems(null); setError(r.message); }
    setBusy(false);
  }

  return (
    <section className="mt-6 rounded border border-stone-200 bg-white p-4" data-testid="mood-search">
      <form onSubmit={run} className="flex gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={200} aria-label="ค้นหาด้วยความรู้สึก"
          placeholder="ค้นด้วยความรู้สึก เช่น กลิ่นสดชื่นตอนเช้า" className="min-w-0 flex-1 rounded border border-stone-300 px-3 py-2 text-sm" />
        <button type="submit" disabled={busy || !q.trim()} className="rounded bg-stone-900 px-4 py-2 text-sm text-white disabled:bg-stone-300">
          {busy ? 'กำลังค้น…' : 'ค้นหา'}
        </button>
      </form>
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
      {items && (
        <ol className="mt-3 space-y-2 text-sm" data-testid="mood-results">
          {items.map((i) => (
            <li key={i.slug} data-slug={i.slug}>
              <a href={`/ingredients/${i.slug}`} className="font-medium underline">{i.name_th}</a>{' '}
              <span className="text-stone-500">{TIER_TH[i.note_tier]} · {familyTh(i.family)}</span>
              <p className="text-stone-600">{i.description_th}</p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
