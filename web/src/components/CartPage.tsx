import { useEffect, useState } from 'react';
import type { BlendConfig } from '../lib/api';
import { MAX_BOTTLES, MAX_QTY, bottleCount, clearCart, getCart, onCartChange, setCart, type CartItem } from '../lib/cart';
import Bottle from './Bottle';
import OrderForm from './OrderForm';

// ตะกร้า (/cart) — อยู่ในเบราว์เซอร์เครื่องนี้ · ราคาที่แสดงมาจาก config ของ backend (ตอน build) และ server คิดซ้ำเองตอนสั่ง

const TONE_LABEL_TH = { cool: 'โทนเย็น', neutral: 'โทนกลาง', warm: 'โทนอุ่น' } as const;

export default function CartPage({ config }: { config: BlendConfig }) {
  const [items, setItems] = useState<CartItem[] | null>(null);

  useEffect(() => {
    const load = () => setItems(getCart());
    load();
    return onCartChange(load);
  }, []);

  if (items === null) return <p className="text-stone-500">กำลังเปิดตะกร้า…</p>;

  const update = (id: string, qty: number) => {
    const next = items.map((i) => (i.id === id ? { ...i, qty } : i)).filter((i) => i.qty > 0);
    setCart(next);
  };
  const bottles = bottleCount(items);
  const total = items.reduce((n, i) => n + config.price_thb[i.size] * i.qty, 0);

  if (items.length === 0) {
    return (
      <div className="anim-fade-up rounded-2xl border border-dashed border-stone-300 bg-white p-10 text-center" data-testid="cart-empty">
        <Bottle layers={[]} className="anim-float" />
        <p className="mt-4 text-lg font-semibold">ตะกร้ายังว่าง</p>
        <p className="mt-1 text-sm text-stone-600">ลองปรุงน้ำหอมสักขวด แล้วกด "ใส่ตะกร้า"</p>
        <a href="/builder" className="mt-5 inline-block rounded-full bg-herb-800 px-5 py-2.5 text-white shadow hover:bg-herb-900">เริ่มปรุงน้ำหอม</a>
      </div>
    );
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_22rem]" data-testid="cart" data-count={items.length}>
      <ul className="space-y-3">
        {items.map((i, n) => (
          <li key={i.id} className="anim-fade-up flex gap-4 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm" style={{ animationDelay: `${n * 60}ms` }}
            data-testid="cart-item">
            {/* ขวดเล็ก: ย่อขวดขนาดปกติ (w-32 × 13.5rem) ลงครึ่งหนึ่งในกล่องที่จองที่ไว้พอดี */}
            <div className="h-[6.75rem] w-16 shrink-0">
              <div className="w-32 origin-top-left scale-50">
                <Bottle layers={[...(i.label.colors ?? [])].reverse().map((c, k) => ({ key: String(k), colors: [c], share: 1 }))} />
              </div>
            </div>
            <div className="min-w-0 flex-1">
              <p className="font-semibold">
                {i.label.perfume_name ?? `สูตรที่ ${n + 1}`}
                {i.reorder && <span className="ml-2 rounded-full bg-herb-100 px-2 py-0.5 text-xs font-normal text-herb-900">สูตรเดิม</span>}
              </p>
              <p className="mt-0.5 text-sm text-stone-600">{i.label.names.join(' · ')}</p>
              <p className="mt-0.5 text-xs text-stone-500">
                {i.size === 'trial' ? 'ไซส์ทดลอง' : 'ขวดเต็ม'} {config.sizes_ml[i.size]} ml
                {i.label.tone_label && ` · ${TONE_LABEL_TH[i.label.tone_label]}`}
                {i.label.stars != null && <span className="ml-1 text-amber-500">{'★'.repeat(i.label.stars)}</span>}
                {i.accept_clash && <span className="ml-1 text-red-700">· มีคู่ที่อาจไม่เข้ากัน (ยืนยันแล้ว)</span>}
              </p>
              <div className="mt-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-1" aria-label="จำนวน">
                  <button type="button" onClick={() => update(i.id, i.qty - 1)} aria-label="ลดจำนวน"
                    className="h-8 w-8 rounded-full border border-stone-300 hover:bg-stone-100">−</button>
                  <span className="w-8 text-center tabular-nums" data-testid="qty">{i.qty}</span>
                  <button type="button" onClick={() => update(i.id, i.qty + 1)} aria-label="เพิ่มจำนวน"
                    disabled={i.qty >= MAX_QTY || bottles >= MAX_BOTTLES}
                    className="h-8 w-8 rounded-full border border-stone-300 hover:bg-stone-100 disabled:opacity-40">+</button>
                </div>
                <span className="font-medium tabular-nums">{(config.price_thb[i.size] * i.qty).toLocaleString('th-TH')} บาท</span>
              </div>
              <button type="button" onClick={() => update(i.id, 0)} className="mt-1 text-xs text-stone-500 underline" data-testid="remove">เอาออก</button>
            </div>
          </li>
        ))}
        <li className="flex flex-wrap gap-3 pt-2">
          <a href="/builder" className="rounded-full border border-herb-800 px-4 py-2 text-sm text-herb-800 hover:bg-herb-50" data-testid="add-more">+ ผสมเพิ่มอีกสูตร</a>
          <button type="button" onClick={() => clearCart()} className="text-sm text-stone-500 underline">ล้างตะกร้า</button>
        </li>
      </ul>

      <aside className="h-fit rounded-2xl border border-stone-200 bg-white p-5 shadow-sm lg:sticky lg:top-4">
        <h2 className="mb-3 font-semibold">สั่งซื้อทั้งหมด</h2>
        <OrderForm bottles={bottles} totalThb={total} onPlaced={clearCart}
          items={items.map(({ size, qty, accept_clash, selection, reorder }) => ({ size, qty, accept_clash, selection, reorder }))} />
      </aside>
    </div>
  );
}
