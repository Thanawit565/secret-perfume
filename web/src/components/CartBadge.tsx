import { useEffect, useState } from 'react';
import { bottleCount, getCart, onCartChange } from '../lib/cart';

// ไอคอนตะกร้าบนหัวเว็บ — เด้งเมื่อจำนวนเปลี่ยน
export default function CartBadge() {
  const [n, setN] = useState(0);
  const [bump, setBump] = useState(0);
  useEffect(() => {
    setN(bottleCount(getCart()));
    return onCartChange(() => {
      setN(bottleCount(getCart()));
      setBump((b) => b + 1);
    });
  }, []);
  return (
    <a href="/cart" className="relative inline-flex items-center gap-1 rounded-full border border-stone-300 bg-white px-3 py-1.5 text-stone-700 hover:border-herb-600"
      data-testid="cart-badge" aria-label={`ตะกร้า ${n} ขวด`}>
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path d="M6 7h12l-1 13H7L6 7Z" /><path d="M9 7a3 3 0 0 1 6 0" />
      </svg>
      <span className="hidden sm:inline">ตะกร้า</span>
      {n > 0 && (
        <span key={bump} className="anim-badge absolute -right-2 -top-2 flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-500 px-1 text-xs font-semibold text-white"
          data-testid="cart-count">{n}</span>
      )}
    </a>
  );
}
