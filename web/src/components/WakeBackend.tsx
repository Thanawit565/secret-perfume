import { useEffect, useState } from 'react';

// เปิดหน้าเว็บ -> ยิง GET /health ปลุก backend ทันที (HF Space หลับหลังว่าง 48 ชม., PRD §9, §16 cold start)
const API = import.meta.env.PUBLIC_API_BASE ?? 'http://localhost:7860';

export default function WakeBackend() {
  const [state, setState] = useState<'checking' | 'ok' | 'down'>('checking');

  useEffect(() => {
    fetch(`${API}/health`)
      .then((r) => setState(r.ok ? 'ok' : 'down'))
      .catch(() => setState('down'));
  }, []);

  const label = { checking: 'กำลังปลุกระบบ…', ok: 'ระบบพร้อมใช้งาน', down: 'ระบบหลังบ้านยังไม่ตอบ' }[state];
  return (
    <p data-testid="backend-status" data-state={state} className="text-sm text-stone-500">
      {label}
    </p>
  );
}
