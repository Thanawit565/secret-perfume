// ตะกร้า + "ออเดอร์ของฉัน" เก็บในเบราว์เซอร์เครื่องนี้เท่านั้น (ตัดสิน 2026-10-18)
// - ตะกร้าเก็บแค่สูตร/ไซส์/จำนวน ไม่มีชื่อหรือช่องทางติดต่อ
// - ออเดอร์ของฉันเก็บลิงก์ (id + token) ที่สั่งจากเครื่องนี้ -> แจ้งในหน้า /privacy และมีปุ่มลบออกจากเครื่อง
// - storage อาจใช้ไม่ได้ (โหมดส่วนตัว/บล็อก) -> ห่อ try/catch ทุกครั้ง หน้าเว็บยังใช้ได้แค่จำไม่ได้
import type { Selection, SizeKey } from './api';

export interface CartItem {
  id: string;
  size: SizeKey;
  qty: number;
  accept_clash: boolean;
  selection?: Selection;
  reorder?: { order_id: string; token: string; position: number };
  // ไว้แสดงผลในตะกร้าเท่านั้น — server คำนวณสูตรและราคาใหม่เองตอนสั่ง
  label: { names: string[]; tone_label?: 'cool' | 'neutral' | 'warm'; stars?: number; perfume_name?: string | null; colors?: string[] };
}

export interface SavedOrder {
  id: string;
  t: string;
  at: string;
}

const CART_KEY = 'sp.cart.v1';
const ORDERS_KEY = 'sp.orders.v1';
export const MAX_ITEMS = 5;
export const MAX_QTY = 5;
export const MAX_BOTTLES = 10;
const EVENT = 'sp-cart-change';

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* จำไม่ได้ แต่ยังใช้งานหน้าเดิมต่อได้ */
  }
  window.dispatchEvent(new Event(EVENT));
}

export const getCart = (): CartItem[] => {
  const items = read<CartItem[]>(CART_KEY, []);
  return Array.isArray(items) ? items.slice(0, MAX_ITEMS) : [];
};
export const setCart = (items: CartItem[]) => write(CART_KEY, items.slice(0, MAX_ITEMS));
export const clearCart = () => write(CART_KEY, []);
export const bottleCount = (items: CartItem[]) => items.reduce((n, i) => n + i.qty, 0);

const sameRecipe = (a: CartItem, b: Omit<CartItem, 'id' | 'qty'>) =>
  a.size === b.size && JSON.stringify(a.selection ?? null) === JSON.stringify(b.selection ?? null) &&
  JSON.stringify(a.reorder ?? null) === JSON.stringify(b.reorder ?? null);

/** ใส่ตะกร้า: สูตรเดียวกันไซส์เดียวกัน = เพิ่มจำนวน · คืนเหตุผลถ้าใส่ไม่ได้ */
export function addToCart(item: Omit<CartItem, 'id' | 'qty'>): { ok: true } | { ok: false; reason: string } {
  const items = getCart();
  if (bottleCount(items) >= MAX_BOTTLES) return { ok: false, reason: `ตะกร้าใส่ได้ไม่เกิน ${MAX_BOTTLES} ขวด` };
  const same = items.find((i) => sameRecipe(i, item));
  if (same) {
    if (same.qty >= MAX_QTY) return { ok: false, reason: `สูตรเดียวกันสั่งได้ไม่เกิน ${MAX_QTY} ขวด` };
    same.qty += 1;
  } else {
    if (items.length >= MAX_ITEMS) return { ok: false, reason: `ตะกร้าใส่ได้ไม่เกิน ${MAX_ITEMS} สูตร` };
    items.push({ ...item, id: crypto.randomUUID?.() ?? String(Date.now()), qty: 1 });
  }
  setCart(items);
  return { ok: true };
}

export function onCartChange(fn: () => void): () => void {
  const handler = () => fn();
  window.addEventListener(EVENT, handler);
  window.addEventListener('storage', handler); // แท็บอื่นแก้ตะกร้า
  return () => {
    window.removeEventListener(EVENT, handler);
    window.removeEventListener('storage', handler);
  };
}

export const getSavedOrders = (): SavedOrder[] => {
  const v = read<SavedOrder[]>(ORDERS_KEY, []);
  return Array.isArray(v) ? v : [];
};

export function saveOrder(id: string, t: string) {
  const list = getSavedOrders().filter((o) => o.id !== id);
  list.unshift({ id, t, at: new Date().toISOString() });
  write(ORDERS_KEY, list.slice(0, 30));
}

export const forgetOrder = (id: string) => write(ORDERS_KEY, getSavedOrders().filter((o) => o.id !== id));
export const forgetAllOrders = () => write(ORDERS_KEY, []);
