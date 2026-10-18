import { useEffect, useMemo, useRef, useState } from 'react';
import { sendChat, type ChatMessage, type ChatReply, type HandoffReason, type Selection, type Tier } from '../lib/api';
import { TIER_TH } from '../lib/labels';
import HandoffForm from './HandoffForm';

// F4 AI ไกด์ — ข้อความ/การตรวจทั้งหมดทำที่ backend · หน้านี้แค่แสดงผลและส่งคำแนะนำเข้าสูตร

interface Turn {
  role: 'user' | 'assistant';
  text: string;
  reply?: ChatReply;
}

interface Props {
  selection: Selection;
  addStatus: (slug: string, tier: Tier) => 'ok' | 'swap' | 'in' | 'full' | 'invalid';
  onAdd: (slug: string, tier: Tier) => void;
  nameOf: (slug: string) => string;
}

const EXAMPLES = ['อยากได้กลิ่นเย็นๆ เหมือนป่าหลังฝน', 'ตะไคร้กับขิงเข้ากันไหม', 'มะลิเหมาะเป็นกลิ่นชั้นไหน'];

export default function ChatPanel({ selection, addStatus, onAdd, nameOf }: Props) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const sessionId = useMemo(() => crypto.randomUUID(), []); // อยู่ในหน่วยความจำเท่านั้น ไม่เก็บลงเครื่อง
  const bottom = useRef<HTMLDivElement>(null);

  async function send(q: string) {
    const question = q.trim();
    if (!question || busy) return;
    const next: Turn[] = [...turns, { role: 'user', text: question }];
    setTurns(next);
    setText('');
    setBusy(true);
    const history: ChatMessage[] = next.slice(-8).map((t) => ({ role: t.role, content: t.text }));
    try {
      const reply = await sendChat(sessionId, history, selection);
      setTurns([...next, { role: 'assistant', text: reply.reply_th, reply }]);
    } catch {
      setTurns([...next, { role: 'assistant', text: 'ติดต่อไกด์ไม่ได้ตอนนี้ ลองใหม่อีกครั้งนะครับ', reply: { answer_type: 'system_error', reply_th: '', citations: [], suggestions: [] } }]);
    } finally {
      setBusy(false);
    }
  }

  // เลื่อนไปข้อความล่าสุดหลัง render เสร็จ (เลื่อนเฉพาะกล่องแชท ไม่ดึงทั้งหน้า)
  useEffect(() => {
    const box = bottom.current?.parentElement;
    if (box && turns.length) box.scrollTop = box.scrollHeight;
  }, [turns, busy]);

  return (
    <section className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm" data-testid="chat">
      <h2 className="text-lg font-semibold">💬 ถามไกด์กลิ่น <span className="text-sm font-normal text-stone-500">ไม่แน่ใจว่าจะเลือกอะไร ถามได้เลย</span></h2>
      <p className="mt-1 text-xs text-stone-500">
        ตอบจากคลังวัตถุดิบของร้านเท่านั้น ไม่รู้จะบอกว่าไม่รู้ · กรุณาอย่าพิมพ์ข้อมูลส่วนตัว (ข้อความถูกเก็บแบบปิดข้อมูลส่วนตัว 30 วัน)
      </p>

      <div className="mt-3 max-h-[28rem] space-y-3 overflow-y-auto">
        {turns.length === 0 && (
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.map((e) => (
              <button key={e} type="button" onClick={() => send(e)} className="rounded-full border border-stone-300 px-3 py-1 text-sm transition hover:-translate-y-0.5 hover:border-herb-600">
                {e}
              </button>
            ))}
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className={t.role === 'user' ? 'flex justify-end' : ''}>
            {t.role === 'user' ? (
              <p className="anim-fade-up max-w-[85%] rounded-2xl rounded-br-sm bg-herb-800 px-3 py-2 text-sm text-white">{t.text}</p>
            ) : (
              <Assistant t={t} addStatus={addStatus} onAdd={onAdd} nameOf={nameOf} sessionId={sessionId} />
            )}
          </div>
        ))}
        {busy && <p className="text-sm text-stone-500" data-testid="chat-busy">ไกด์กำลังคิด…</p>}
        <div ref={bottom} />
      </div>

      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={1000}
          placeholder="เช่น อยากได้กลิ่นสดชื่นตอนเช้า"
          aria-label="ข้อความถึงไกด์"
          className="min-w-0 flex-1 rounded-full border border-stone-300 px-4 py-2 text-sm focus:border-herb-600 focus:outline-none"
        />
        <button type="submit" disabled={busy || !text.trim()} className="rounded-full bg-herb-800 px-5 py-2 text-sm text-white disabled:bg-stone-300">
          ส่ง
        </button>
      </form>
    </section>
  );
}

function handoffReason(r: ChatReply): HandoffReason {
  const reason = r.handoff?.reason;
  if (reason === 'adverse_reaction' || reason === 'complaint' || reason === 'user_request') return reason;
  return r.answer_type === 'dont_know' ? 'repeated_unknown' : 'user_request';
}

function Assistant({ t, addStatus, onAdd, nameOf, sessionId }: { t: Turn; sessionId: string } & Omit<Props, 'selection'>) {
  const r = t.reply;
  const urgent = r?.handoff?.priority === 'urgent';
  return (
    <div className={'max-w-[95%] rounded-lg px-3 py-2 text-sm ' + (urgent ? 'border border-red-300 bg-red-50 text-red-900' : 'bg-stone-100')} data-answer-type={r?.answer_type}>
      <p className="whitespace-pre-line">{t.text}</p>

      {r && r.suggestions.length > 0 && (
        <ul className="mt-2 space-y-1">
          {r.suggestions.map((s) => {
            const st = addStatus(s.slug, s.tier);
            if (st === 'invalid') return null; // backend ตรวจแล้ว แต่กันอีกชั้น
            const label = {
              ok: `+ เพิ่ม${nameOf(s.slug)}เข้าสูตร`,
              swap: `↺ ใช้${nameOf(s.slug)}เป็น${TIER_TH[s.tier]}แทน`,
              in: '✓ อยู่ในสูตรแล้ว',
              full: `${TIER_TH[s.tier]}เต็มแล้ว (เอาตัวเดิมออกก่อน)`,
            }[st];
            return (
              <li key={s.slug} className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  data-suggest={s.slug}
                  data-status={st}
                  disabled={st === 'in' || st === 'full'}
                  onClick={() => onAdd(s.slug, s.tier)}
                  className="rounded-full border border-stone-900 px-2.5 py-0.5 text-xs disabled:border-stone-300 disabled:text-stone-400"
                >
                  {label}
                </button>
                {s.reason_th && <span className="text-xs text-stone-600">{s.reason_th}</span>}
              </li>
            );
          })}
        </ul>
      )}

      {r && r.citations.length > 0 && (
        <p className="mt-2 text-xs text-stone-500">
          อ้างอิง:{' '}
          {[...new Map(r.citations.map((c) => [c.slug, c])).values()].map((c, i) => (
            <span key={c.slug}>
              {i > 0 && ' · '}
              <a className="underline" href={`/ingredients/${c.slug}`}>{c.name_th}</a>
            </span>
          ))}
          {r.kb_version && <> · คลังข้อมูล {r.kb_version}</>}
        </p>
      )}

      {r?.handoff?.reason === 'privacy' ? (
        <a href="/contact?topic=privacy" className="mt-2 inline-block rounded border border-stone-400 bg-white px-2 py-1 text-xs underline">ติดต่อทีมงานเรื่องข้อมูลส่วนตัว</a>
      ) : (r?.answer_type === 'handoff' || r?.offer_handoff) && (
        <HandoffForm sessionId={sessionId} reason={handoffReason(r)} />
      )}
    </div>
  );
}
