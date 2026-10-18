import { useEffect, useState } from 'react';
import { API_BASE, adminCall, type AdminIngredient, type AdminOrder } from '../lib/api';
import { FAMILY_TH, ORDER_STATUS_TH as STATUS_TH, TIER_TH } from '../lib/labels';

// F7 หน้าแอดมิน — สิทธิ์จริงตรวจที่ backend ทุกครั้ง (§21.1) หน้านี้แค่ซ่อนเมนูที่ role ใช้ไม่ได้
// token เก็บใน sessionStorage (ผู้ใช้เลือก 2026-10-18): รอดการรีเฟรช แต่หายเมื่อปิดแท็บ · ไม่ใช้ localStorage
// เก็บเวลาหมดอายุไว้ด้วย ไม่คืน session ที่หมดแล้ว (JWT 30 นาที backend ตรวจอีกชั้น)

type Session = { token: string; role: 'editor' | 'admin'; email: string; expiresAt: number };
const SESSION_KEY = 'sp-admin-session';

function loadSession(): Session | null {
  try {
    const s = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null') as Session | null;
    if (s && s.token && s.expiresAt > Date.now()) return s;
    sessionStorage.removeItem(SESSION_KEY);
  } catch { /* storage ถูกปิด -> ล็อกอินใหม่ตามเดิม */ }
  return null;
}

function saveSession(s: Session | null) {
  try {
    if (s) sessionStorage.setItem(SESSION_KEY, JSON.stringify(s));
    else sessionStorage.removeItem(SESSION_KEY);
  } catch { /* ไม่มี storage ก็ใช้แค่ในหน่วยความจำ */ }
}

type Tab = 'orders' | 'ingredients' | 'kb' | 'handoff';
// เลื่อนสถานะด้วยปุ่มทั่วไป: new -> paid เฉพาะโหมด mock (พร้อมเพย์ต้องตรวจสลิป) · จัดส่งต้องกรอกเลขพัสดุ
const NEXT = { new: 'paid', paid: 'mixing' } as const;

// ลิงก์จาก Telegram: /admin?id= (ออเดอร์), ?handoff= / ?privacy= -> แท็บข้อความลูกค้า
function startTab(role: Session['role']): Tab {
  if (role !== 'admin') return 'ingredients';
  const q = new URLSearchParams(location.search);
  return q.has('handoff') || q.has('privacy') ? 'handoff' : 'orders';
}

export default function AdminApp() {
  const [session, setSessionState] = useState<Session | null>(loadSession);
  const [notice, setNotice] = useState('');
  const [tab, setTab] = useState<Tab>(() => (session ? startTab(session.role) : 'ingredients'));
  const setSession = (s: Session | null) => { saveSession(s); setSessionState(s); };

  const call = async <T,>(method: string, path: string, body?: unknown) => {
    const r = await adminCall<T>(session?.token ?? null, method, path, body);
    if (!r.ok && r.status === 401) {
      setSession(null);
      setNotice('หมดเวลาหรือสิทธิ์ถูกเปลี่ยน กรุณาเข้าสู่ระบบใหม่');
    }
    return r;
  };

  if (!session) return <Login onDone={(s) => { setSession(s); setNotice(''); setTab(startTab(s.role)); }} notice={notice} />;

  const tabs: [Tab, string][] = session.role === 'admin'
    ? [['orders', 'ออเดอร์'], ['handoff', 'ข้อความลูกค้า'], ['ingredients', 'คลังวัตถุดิบ'], ['kb', 'เผยแพร่คลัง']]
    : [['ingredients', 'คลังวัตถุดิบ']];

  return (
    <div className="space-y-6" data-testid="admin" data-role={session.role}>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <nav className="flex gap-2">
          {tabs.map(([k, label]) => (
            <button key={k} type="button" onClick={() => setTab(k)} data-tab={k}
              className={'rounded px-3 py-1.5 ' + (tab === k ? 'bg-stone-900 text-white' : 'border border-stone-300')}>{label}</button>
          ))}
        </nav>
        <span className="text-stone-500">{session.email} ({session.role}) · <button type="button" className="underline" onClick={() => setSession(null)}>ออกจากระบบ</button></span>
      </div>
      {tab === 'orders' && <Orders call={call} token={session.token} />}
      {tab === 'ingredients' && <Ingredients call={call} />}
      {tab === 'kb' && <Publish call={call} />}
      {tab === 'handoff' && <><HandoffQueue call={call} /><PrivacyQueue call={call} /></>}
    </div>
  );
}

type Call = <T>(method: string, path: string, body?: unknown) => ReturnType<typeof adminCall<T>>;

function Login({ onDone, notice }: { onDone: (s: Session) => void; notice: string }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const r = await adminCall<{ access_token: string; role: Session['role']; expires_in: number }>(null, 'POST', '/api/auth/login', { email, password });
    setBusy(false);
    setPassword('');
    if (r.ok) onDone({ token: r.data.access_token, role: r.data.role, email, expiresAt: Date.now() + r.data.expires_in * 1000 });
    else setError(r.message);
  }
  return (
    <form onSubmit={submit} className="max-w-sm space-y-3 text-sm" data-testid="admin-login">
      {notice && <p className="text-amber-800">{notice}</p>}
      <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" autoComplete="username" placeholder="อีเมล" aria-label="อีเมล" className="w-full rounded border border-stone-300 px-3 py-2" />
      <input value={password} onChange={(e) => setPassword(e.target.value)} type="password" autoComplete="current-password" placeholder="รหัสผ่าน" aria-label="รหัสผ่าน" className="w-full rounded border border-stone-300 px-3 py-2" />
      {error && <p className="text-red-700">{error}</p>}
      <button type="submit" disabled={busy || !email || !password} className="w-full rounded bg-stone-900 px-3 py-2 text-white disabled:bg-stone-300">{busy ? 'กำลังเข้าสู่ระบบ…' : 'เข้าสู่ระบบ'}</button>
    </form>
  );
}

function Orders({ call, token }: { call: Call; token: string }) {
  const [items, setItems] = useState<AdminOrder[]>([]);
  const [carriers, setCarriers] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState('');
  const [msg, setMsg] = useState('');
  const [slipUrl, setSlipUrl] = useState<Record<string, string>>({});
  const focus = typeof location !== 'undefined' ? new URLSearchParams(location.search).get('id') : null; // ลิงก์จากแจ้งเตือน
  const load = async () => {
    const r = await call<{ items: AdminOrder[]; carriers: Record<string, string> }>('GET', `/api/admin/orders${filter ? `?status=${filter}` : ''}`);
    if (r.ok) { setItems(r.data.items); setCarriers(r.data.carriers); }
  };
  useEffect(() => { load(); }, [filter]);
  useEffect(() => () => Object.values(slipUrl).forEach((u) => URL.revokeObjectURL(u)), []);

  const done = (o: AdminOrder, r: { ok: boolean; message?: string }, text: string) => {
    setMsg(r.ok ? `#${o.id.slice(0, 8)} ${text}` : (r as { message: string }).message);
    load();
  };
  async function advance(o: AdminOrder) {
    const next = NEXT[o.status as keyof typeof NEXT];
    done(o, await call('PATCH', `/api/admin/orders/${o.id}`, { status: next }), `-> ${STATUS_TH[next]}`);
  }
  async function showSlip(o: AdminOrder) {
    // รูปสลิปต้องแนบ token -> ดึงเป็น blob แล้วแสดงในหน้า (ไม่มีลิงก์สาธารณะ)
    const res = await fetch(`${API_BASE}/api/admin/orders/${o.id}/slip/${o.slip!.id}`, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) return setMsg('เปิดสลิปไม่ได้ (อาจถูกลบตามระยะเวลาแล้ว)');
    const url = URL.createObjectURL(await res.blob());
    setSlipUrl((m) => ({ ...m, [o.id]: url }));
  }
  async function review(o: AdminOrder, decision: 'approve' | 'reject') {
    let reason = '';
    if (decision === 'reject') {
      reason = prompt('เหตุผลที่ปฏิเสธ (ลูกค้าจะเห็นข้อความนี้ ห้ามใส่ข้อมูลส่วนบุคคล)', 'ยอดเงินไม่ตรงกับคำสั่งซื้อ') ?? '';
      if (!reason.trim()) return;
    } else if (!confirm(`ยืนยันว่าได้รับเงิน ${o.amount_thb.toLocaleString('th-TH')} บาท ตรงกับสลิปแล้ว?`)) return;
    done(o, await call('POST', `/api/admin/orders/${o.id}/payment`, { decision, reason }), decision === 'approve' ? 'ยืนยันการชำระแล้ว' : 'ปฏิเสธสลิปแล้ว');
  }
  async function ship(o: AdminOrder, carrier: string, tracking_no: string) {
    done(o, await call('POST', `/api/admin/orders/${o.id}/ship`, { carrier, tracking_no }), `จัดส่งแล้ว (${tracking_no.toUpperCase()})`);
  }

  return (
    <section data-testid="admin-orders" className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="กรองสถานะ" className="rounded border border-stone-300 px-2 py-1">
          <option value="">ทุกสถานะ</option>
          {Object.entries(STATUS_TH).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <span className="text-stone-500">{items.length} รายการ · ชื่อ ที่อยู่ เบอร์ และสลิปเป็นข้อมูลส่วนบุคคล การเปิดดูถูกบันทึก</span>
        {msg && <span className="text-stone-800" data-testid="orders-msg">{msg}</span>}
      </div>
      {items.map((o) => (
        <article key={o.id} data-order={o.id}
          className={'rounded-lg border p-3 ' + (o.status === 'slip_submitted' ? 'border-amber-300 bg-amber-50' : focus === o.id ? 'border-stone-300 bg-amber-50' : 'border-stone-200 bg-white')}>
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="font-mono text-xs">#{o.id.slice(0, 8)}</span>
            <span data-status={o.status} className="rounded bg-stone-900 px-1.5 text-xs text-white">{STATUS_TH[o.status]}</span>
            <span className="font-semibold tabular-nums">{o.amount_thb.toLocaleString('th-TH')} บาท</span>
            <span className="text-xs text-stone-500">{o.payment_mode === 'mock' ? 'ทดสอบ (mock)' : 'พร้อมเพย์'} · {new Date(o.created_at).toLocaleString('th-TH')} · ลบอัตโนมัติ {o.delete_after}</span>
          </div>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <div className="text-xs">
              {(o.items?.length ? o.items : [{ size_ml: o.size_ml, qty: 1, perfume_name: o.perfume_name }]).map((i, n) => (
                <div key={n}>{i.perfume_name ?? '…'} · {i.size_ml} ml ×{i.qty}</div>
              ))}
            </div>
            <div className="text-xs" data-testid="ship-to">
              <div className="font-medium">{o.customer_name} · {o.contact}{o.line_id ? ` · LINE ${o.line_id}` : ''}</div>
              {o.ship_address && <div className="whitespace-pre-line text-stone-700">{o.ship_address} {o.ship_postcode}</div>}
            </div>
          </div>

          {o.slip && (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span>สลิปล่าสุด: {{ pending: 'รอตรวจ', approved: 'ผ่าน', rejected: 'ไม่ผ่าน' }[o.slip.status]}</span>
              {o.slip.reused && <span className="rounded bg-red-600 px-1.5 text-white" data-testid="slip-reused">รูปนี้เคยถูกส่งกับออเดอร์อื่น — ตรวจให้ดี</span>}
              {!slipUrl[o.id] && <button type="button" onClick={() => showSlip(o)} className="rounded border border-stone-400 px-2 py-0.5" data-show-slip={o.id}>ดูสลิป</button>}
            </div>
          )}
          {slipUrl[o.id] && <img src={slipUrl[o.id]} alt="สลิปการโอน" className="mt-2 max-h-96 rounded border border-stone-200" data-slip-img={o.id} />}
          {o.slip_reject_reason && o.status === 'new' && <p className="mt-1 text-xs text-red-700">ปฏิเสธไปแล้ว: {o.slip_reject_reason} (รอลูกค้าแนบใหม่)</p>}

          <div className="mt-2 flex flex-wrap items-center gap-2">
            {o.status === 'slip_submitted' && (
              <>
                <button type="button" onClick={() => review(o, 'approve')} className="rounded bg-herb-800 px-3 py-1 text-xs text-white" data-approve={o.id}>ยืนยันการชำระ</button>
                <button type="button" onClick={() => review(o, 'reject')} className="rounded border border-red-400 px-3 py-1 text-xs text-red-700" data-reject={o.id}>ปฏิเสธสลิป</button>
              </>
            )}
            {o.status in NEXT && (o.status !== 'new' || o.payment_mode === 'mock') && (
              <button type="button" onClick={() => advance(o)} className="rounded border border-stone-400 px-2 py-0.5 text-xs" data-advance={o.id}>
                → {STATUS_TH[NEXT[o.status as keyof typeof NEXT]]}</button>
            )}
            {(o.status === 'mixing' || o.status === 'shipped') && <ShipForm o={o} carriers={carriers} onShip={ship} />}
            {(o.status === 'shipped' || o.status === 'delivered') && o.tracking_no && (
              <span className="text-xs text-stone-600">{carriers[o.carrier ?? ''] ?? o.carrier} · <span className="font-mono">{o.tracking_no}</span>
                {o.delivered_at && ` · ลูกค้ากดรับของ ${new Date(o.delivered_at).toLocaleString('th-TH')}`}</span>
            )}
          </div>
        </article>
      ))}
    </section>
  );
}

function ShipForm({ o, carriers, onShip }: { o: AdminOrder; carriers: Record<string, string>; onShip: (o: AdminOrder, c: string, t: string) => void }) {
  const [carrier, setCarrier] = useState(o.carrier ?? 'thaipost');
  const [no, setNo] = useState(o.tracking_no ?? '');
  const [open, setOpen] = useState(o.status === 'mixing');
  if (!open) return <button type="button" onClick={() => setOpen(true)} className="text-xs underline">แก้เลขพัสดุ</button>;
  return (
    <form onSubmit={(e) => { e.preventDefault(); onShip(o, carrier, no); }} className="flex flex-wrap items-center gap-2 text-xs" data-ship-form={o.id}>
      <select value={carrier} onChange={(e) => setCarrier(e.target.value)} aria-label="ขนส่ง" className="rounded border border-stone-300 px-2 py-1">
        {Object.entries(carriers).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <input value={no} onChange={(e) => setNo(e.target.value)} placeholder="เลขพัสดุ" aria-label="เลขพัสดุ" maxLength={40}
        className="w-44 rounded border border-stone-300 px-2 py-1 font-mono" />
      <button type="submit" disabled={no.trim().length < 6} className="rounded bg-stone-900 px-3 py-1 text-white disabled:bg-stone-300">
        {o.status === 'mixing' ? 'จัดส่งแล้ว + บันทึกเลขพัสดุ' : 'บันทึก'}</button>
    </form>
  );
}

const EMPTY: Partial<AdminIngredient> = { slug: '', name_th: '', name_en: '', note_tier: 'top', family: 'herbal', tone: 0, intensity: 3, longevity: 3,
  description_th: '', plant_info_th: null, safety_flags: [], max_pct: null, safety_verified: false, is_active: true,
  source_ref: null, source_url: null, verified_by: null, verified_at: null, internal_note: null };

function Ingredients({ call }: { call: Call }) {
  const [items, setItems] = useState<AdminIngredient[]>([]);
  const [edit, setEdit] = useState<{ isNew: boolean; data: Partial<AdminIngredient> } | null>(null);
  const [msg, setMsg] = useState('');
  const load = async () => {
    const r = await call<{ items: AdminIngredient[] }>('GET', '/api/admin/ingredients');
    if (r.ok) setItems(r.data.items);
  };
  useEffect(() => { load(); }, []);

  async function save() {
    if (!edit) return;
    const d = edit.data;
    const body = { ...EMPTY, ...d, verified_at: d.verified_at || null, max_pct: d.max_pct === null || d.max_pct === undefined || (d.max_pct as unknown) === '' ? null : Number(d.max_pct) };
    for (const k of ['id', 'has_embedding', 'updated_at'] as const) delete (body as Record<string, unknown>)[k];
    const r = edit.isNew ? await call<{ needs_embedding: boolean }>('POST', '/api/admin/ingredients', body)
      : await call<{ needs_embedding: boolean }>('PUT', `/api/admin/ingredients/${d.slug}`, body);
    if (r.ok) {
      setMsg(`บันทึก ${d.name_th} แล้ว${r.data.needs_embedding ? ' · กำลังสร้าง embedding ใหม่ในคิว' : ''}`);
      setEdit(null);
      load();
    } else setMsg(r.message);
  }

  const set = (k: keyof AdminIngredient, v: unknown) => setEdit((e) => e && { ...e, data: { ...e.data, [k]: v } });
  const d = edit?.data;

  return (
    <section data-testid="admin-ingredients" className="text-sm">
      <div className="flex items-center gap-3">
        <button type="button" onClick={() => setEdit({ isNew: true, data: { ...EMPTY } })} className="rounded bg-stone-900 px-3 py-1.5 text-white" data-testid="add-ingredient">+ เพิ่มวัตถุดิบ</button>
        <button type="button" onClick={load} className="rounded border border-stone-300 px-3 py-1.5" data-testid="reload-ingredients">รีเฟรช</button>
        {msg && <span data-testid="admin-msg">{msg}</span>}
      </div>
      {d && (
        <div className="mt-4 grid gap-2 rounded border border-stone-300 bg-white p-4 sm:grid-cols-2" data-testid="ingredient-form">
          <Field label="slug"><input value={d.slug ?? ''} disabled={!edit!.isNew} onChange={(e) => set('slug', e.target.value)} className="inp" /></Field>
          <Field label="ชื่อไทย"><input value={d.name_th ?? ''} onChange={(e) => set('name_th', e.target.value)} className="inp" /></Field>
          <Field label="ชื่ออังกฤษ"><input value={d.name_en ?? ''} onChange={(e) => set('name_en', e.target.value)} className="inp" /></Field>
          <Field label="ชั้นโน้ต"><select value={d.note_tier} onChange={(e) => set('note_tier', e.target.value)} className="inp">{Object.entries(TIER_TH).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field label={`กลุ่มกลิ่น (${Object.keys(FAMILY_TH).join('/')})`}><input value={d.family ?? ''} onChange={(e) => set('family', e.target.value)} className="inp" /></Field>
          <Field label="โทน (-2 เย็นมาก … +2 อุ่นมาก)"><input type="number" min={-2} max={2} value={d.tone ?? 0} onChange={(e) => set('tone', Number(e.target.value))} className="inp" /></Field>
          <Field label="ความแรง 1–5"><input type="number" min={1} max={5} value={d.intensity ?? 3} onChange={(e) => set('intensity', Number(e.target.value))} className="inp" /></Field>
          <Field label="ความติดทน 1–5"><input type="number" min={1} max={5} value={d.longevity ?? 3} onChange={(e) => set('longevity', Number(e.target.value))} className="inp" /></Field>
          <Field label="คำบรรยาย (ลูกค้าเห็น — ห้ามอ้างสรรพคุณ)" wide><textarea value={d.description_th ?? ''} onChange={(e) => set('description_th', e.target.value)} rows={2} className="inp" /></Field>
          <Field label="ข้อมูลพืช" wide><input value={d.plant_info_th ?? ''} onChange={(e) => set('plant_info_th', e.target.value || null)} className="inp" /></Field>
          <Field label="safety_flags (คั่นด้วย ,)"><input value={(d.safety_flags ?? []).join(',')} onChange={(e) => set('safety_flags', e.target.value.split(',').map((x) => x.trim()).filter(Boolean))} className="inp" /></Field>
          <Field label="เพดาน % ในขวด (ต้องตรวจแล้วเท่านั้น)"><input type="number" step="0.001" value={d.max_pct ?? ''} onChange={(e) => set('max_pct', e.target.value === '' ? null : e.target.value)} className="inp" /></Field>
          <Field label="แหล่งที่มา (IFRA/SDS)"><input value={d.source_ref ?? ''} onChange={(e) => set('source_ref', e.target.value || null)} className="inp" /></Field>
          <Field label="ลิงก์แหล่งที่มา"><input value={d.source_url ?? ''} onChange={(e) => set('source_url', e.target.value || null)} className="inp" /></Field>
          <Field label="ตรวจโดย"><input value={d.verified_by ?? ''} onChange={(e) => set('verified_by', e.target.value || null)} className="inp" /></Field>
          <Field label="วันที่ตรวจ"><input type="date" value={(d.verified_at ?? '').slice(0, 10)} onChange={(e) => set('verified_at', e.target.value || null)} className="inp" /></Field>
          <label className="flex items-center gap-2"><input type="checkbox" checked={!!d.safety_verified} onChange={(e) => set('safety_verified', e.target.checked)} /> ตรวจความปลอดภัยแล้ว</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={d.is_active !== false} onChange={(e) => set('is_active', e.target.checked)} /> เปิดให้เลือก</label>
          <Field label="บันทึกภายใน (ต้นทุน/ซัพพลายเออร์ — ไม่ส่งให้ AI/ลูกค้า)" wide><textarea value={d.internal_note ?? ''} onChange={(e) => set('internal_note', e.target.value || null)} rows={2} className="inp" /></Field>
          <div className="flex gap-2 sm:col-span-2">
            <button type="button" onClick={save} className="rounded bg-stone-900 px-3 py-1.5 text-white" data-testid="save-ingredient">บันทึก</button>
            <button type="button" onClick={() => setEdit(null)} className="rounded border border-stone-300 px-3 py-1.5">ยกเลิก</button>
          </div>
        </div>
      )}
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[640px] text-left">
          <thead className="text-xs text-stone-500"><tr><th>วัตถุดิบ</th><th>ชั้น</th><th>เปิด</th><th>ความปลอดภัย</th><th>embedding</th><th /></tr></thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.slug} className="border-t border-stone-200" data-ingredient={i.slug}>
                <td className="py-1.5">{i.name_th} <span className="text-stone-400">{i.slug}</span></td>
                <td>{TIER_TH[i.note_tier]}</td>
                <td>{i.is_active ? '✓' : '—'}</td>
                <td>{i.safety_verified ? 'ตรวจแล้ว' : <span className="text-amber-700">ยังไม่ตรวจ</span>}</td>
                <td>{i.has_embedding ? '✓' : <span className="text-amber-700">รอ</span>}</td>
                <td><button type="button" onClick={() => setEdit({ isNew: false, data: { ...i } })} className="underline" data-edit={i.slug}>แก้ไข</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Field({ label, wide, children }: { label: string; wide?: boolean; children: React.ReactNode }) {
  return <label className={'flex flex-col gap-1 ' + (wide ? 'sm:col-span-2' : '')}><span className="text-xs text-stone-500">{label}</span>{children}</label>;
}

type HandoffItem = { id: string; reason: string; priority: 'normal' | 'urgent'; contact: string | null; status: string; created_at: string;
  message: string | null; source: 'chat' | 'contact';
  transcript: { role: string; text: string; answer_type: string | null }[] };
const REASON_TH: Record<string, string> = { user_request: 'ขอคุยกับทีมงาน', repeated_unknown: 'ไกด์ตอบไม่ได้ซ้ำ', complaint: 'ร้องเรียน/ปัญหาออเดอร์',
  adverse_reaction: 'แจ้งอาการผิดปกติ', privacy: 'ข้อมูลส่วนบุคคล', general: 'สอบถามทั่วไป' };

function HandoffQueue({ call }: { call: Call }) {
  const [items, setItems] = useState<HandoffItem[]>([]);
  const [open, setOpen] = useState<string | null>(new URLSearchParams(location.search).get('handoff'));
  const load = async () => { const r = await call<{ items: HandoffItem[] }>('GET', '/api/admin/handoff'); if (r.ok) setItems(r.data.items); };
  useEffect(() => { load(); }, []);
  const setStatus = async (id: string, status: string) => { await call('PATCH', `/api/admin/handoff/${id}`, { status }); load(); };
  return (
    <section className="space-y-2 text-sm" data-testid="admin-handoff">
      <h2 className="font-semibold">ขอให้ติดต่อกลับ</h2>
      <p className="text-stone-500">จากแชท AI ไกด์และหน้าติดต่อเรา · เคสด่วน (แจ้งอาการผิดปกติ) ขึ้นก่อน · ช่องทางติดต่อและข้อความถูกลบอัตโนมัติ 30 วันหลังปิดเรื่อง</p>
      {items.map((h) => (
        <div key={h.id} data-handoff={h.id} data-status={h.status}
          className={'rounded border p-3 ' + (h.priority === 'urgent' ? 'border-red-300 bg-red-50' : 'border-stone-200 bg-white')}>
          <div className="flex flex-wrap items-center gap-2">
            {h.priority === 'urgent' && <span className="rounded bg-red-600 px-1.5 text-xs text-white">ด่วน</span>}
            <span className="font-medium">{REASON_TH[h.reason] ?? h.reason}</span>
            <span className="rounded bg-stone-100 px-1.5 text-xs text-stone-600">{h.source === 'contact' ? 'หน้าติดต่อ' : 'แชท'}</span>
            <span className="text-stone-500">{new Date(h.created_at).toLocaleString('th-TH')} · ติดต่อ: {h.contact ?? '(ลบแล้ว)'} · {h.status}</span>
            {h.source === 'chat' && <button type="button" className="underline" onClick={() => setOpen(open === h.id ? null : h.id)}>บทสนทนา ({h.transcript.length})</button>}
            {h.status === 'open' && <button type="button" onClick={() => setStatus(h.id, 'in_progress')} className="rounded border border-stone-400 px-2 text-xs">รับเรื่อง</button>}
            {h.status !== 'closed' && <button type="button" onClick={() => setStatus(h.id, 'closed')} className="rounded border border-stone-400 px-2 text-xs" data-close={h.id}>ปิดเรื่อง</button>}
          </div>
          {h.message && <p className="mt-1 whitespace-pre-line text-stone-700" data-message={h.id}>{h.message}</p>}
          {open === h.id && (
            <ol className="mt-2 space-y-1 border-l-2 border-stone-200 pl-3 text-xs">
              {h.transcript.map((t, i) => <li key={i}><b>{t.role === 'user' ? 'ลูกค้า' : 'ไกด์'}:</b> {t.text}</li>)}
              {h.transcript.length === 0 && <li className="text-stone-500">ไม่มีบทสนทนา (หรือถูกลบตามระยะเวลาแล้ว)</li>}
            </ol>
          )}
        </div>
      ))}
      {items.length === 0 && <p>ยังไม่มีข้อความ</p>}
    </section>
  );
}

type PrivacyItem = { id: string; type: string; contact: string | null; detail: string | null; status: string; resolution_note: string | null;
  created_at: string; due_date: string; identity_verified: boolean };
const PTYPE_TH: Record<string, string> = { access: 'ขอดูข้อมูล', delete: 'ขอลบ', correct: 'ขอแก้ไข', withdraw_consent: 'ถอนความยินยอม' };

function PrivacyQueue({ call }: { call: Call }) {
  const [items, setItems] = useState<PrivacyItem[]>([]);
  const [found, setFound] = useState<Record<string, string>>({});
  const load = async () => { const r = await call<{ items: PrivacyItem[] }>('GET', '/api/admin/privacy-requests'); if (r.ok) setItems(r.data.items); };
  useEffect(() => { load(); }, []);
  async function lookup(id: string) {
    const r = await call<{ orders: string[]; handoffs: string[]; chat_logs: number }>('GET', `/api/admin/privacy-requests/${id}/subject`);
    setFound((f) => ({ ...f, [id]: r.ok ? `พบ: ออเดอร์ ${r.data.orders.length} · ขอติดต่อกลับ ${r.data.handoffs.length} · ข้อความแชท ${r.data.chat_logs}` : r.message }));
  }
  async function verify(id: string) {
    if (!confirm('ยืนยันแล้วว่าผู้ขอคือเจ้าของข้อมูลจริง (เช่น ติดต่อกลับทางช่องทางนั้นแล้วได้รับการยืนยัน)?')) return;
    const r = await call('POST', `/api/admin/privacy-requests/${id}/verify-identity`);
    setFound((f) => ({ ...f, [id]: r.ok ? 'บันทึกการยืนยันตัวตนแล้ว' : r.message }));
    load();
  }
  async function del(id: string) {
    if (!confirm('ลบข้อมูลทั้งหมดของผู้ขอรายนี้? ย้อนกลับไม่ได้')) return;
    const r = await call<{ deleted: Record<string, number> }>('POST', `/api/admin/privacy-requests/${id}/delete-data`);
    setFound((f) => ({ ...f, [id]: r.ok ? 'ลบแล้ว: ' + Object.entries(r.data.deleted).map(([k, v]) => `${k} ${v}`).join(', ') : r.message }));
    load();
  }
  async function resolve(id: string, status: 'resolved' | 'rejected') {
    const note = prompt('บันทึกสิ่งที่ทำ (ห้ามใส่ข้อมูลส่วนบุคคล)') ?? '';
    await call('PATCH', `/api/admin/privacy-requests/${id}`, { status, resolution_note: note });
    load();
  }
  return (
    <section className="mt-8 space-y-2 text-sm" data-testid="admin-privacy">
      <h2 className="font-semibold">เรื่องข้อมูลส่วนตัว</h2>
      <p className="text-stone-500">ลูกค้าเลือกหัวข้อนี้ในหน้าติดต่อเรา · ตอบภายใน 7 วัน · <b>ยืนยันตัวตนผู้ขอก่อนเสมอ</b> (ติดต่อกลับทางช่องทางที่ให้ไว้) · การลบจะลบออเดอร์ ความยินยอม คำขอติดต่อกลับ และแชทที่ผูกกัน และบันทึกใน audit log</p>
      {items.map((p) => (
        <div key={p.id} data-privacy={p.id} data-status={p.status} className="rounded border border-stone-200 bg-white p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{PTYPE_TH[p.type]}</span>
            <span className="text-stone-500">ติดต่อ: {p.contact ?? '(ลบแล้ว)'} · ครบกำหนด {p.due_date} · {p.status}</span>
            {p.status !== 'resolved' && p.status !== 'rejected' && p.contact && (
              <>
                <button type="button" onClick={() => lookup(p.id)} className="rounded border border-stone-400 px-2 text-xs" data-lookup={p.id}>ค้นข้อมูล</button>
                {p.identity_verified
                  ? <span className="text-xs text-emerald-700" data-verified={p.id}>✓ ยืนยันตัวตนแล้ว</span>
                  : <button type="button" onClick={() => verify(p.id)} className="rounded border border-stone-400 px-2 text-xs" data-verify={p.id}>ยืนยันตัวตนแล้ว</button>}
                {(p.type === 'delete' || p.type === 'withdraw_consent') && (
                  <button type="button" onClick={() => del(p.id)} disabled={!p.identity_verified} title={p.identity_verified ? '' : 'ต้องยืนยันตัวตนผู้ขอก่อน'}
                    className="rounded border border-red-400 px-2 text-xs text-red-700 disabled:border-stone-200 disabled:text-stone-300" data-delete={p.id}>ลบข้อมูล</button>
                )}
                <button type="button" onClick={() => resolve(p.id, 'resolved')} className="rounded border border-stone-400 px-2 text-xs">เสร็จแล้ว</button>
                <button type="button" onClick={() => resolve(p.id, 'rejected')} className="rounded border border-stone-400 px-2 text-xs">ปฏิเสธ</button>
              </>
            )}
          </div>
          {p.detail && <p className="mt-1 text-stone-600">{p.detail}</p>}
          {(found[p.id] || p.resolution_note) && <p className="mt-1 text-xs" data-result={p.id}>{found[p.id] ?? p.resolution_note}</p>}
        </div>
      ))}
      {items.length === 0 && <p>ยังไม่มีเรื่องข้อมูลส่วนตัว</p>}
    </section>
  );
}

function Publish({ call }: { call: Call }) {
  const [note, setNote] = useState('');
  const [msg, setMsg] = useState('');
  async function publish() {
    const r = await call<{ version: string }>('POST', '/api/admin/kb/publish', { note });
    setMsg(r.ok ? `ออกเวอร์ชัน ${r.data.version} แล้ว — คำตอบแชทหลังจากนี้จะอ้างเวอร์ชันนี้` : r.message);
  }
  return (
    <section className="max-w-md space-y-2 text-sm" data-testid="admin-kb">
      <p>เผยแพร่คลังข้อมูลเวอร์ชันใหม่หลังแก้วัตถุดิบ (PRD §19.5) · อย่าลืมรัน eval ก่อนเผยแพร่จริง</p>
      <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="บันทึกการเปลี่ยนแปลง" className="w-full rounded border border-stone-300 px-3 py-2" />
      <button type="button" onClick={publish} className="rounded bg-stone-900 px-3 py-1.5 text-white">เผยแพร่</button>
      {msg && <p>{msg}</p>}
    </section>
  );
}
