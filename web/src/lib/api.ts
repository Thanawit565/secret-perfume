// จุดเดียวที่หน้าบ้านคุยกับหลังบ้าน — ย้าย backend = แก้ไฟล์นี้ไฟล์เดียว
// หน้า static ดึงข้อมูลตอน build: ถ้า API ไม่ตอบหรือได้ผลว่าง ให้ build ล้ม (ห้ามปล่อยหน้าว่างออกไป)

export const API_BASE: string = import.meta.env.PUBLIC_API_BASE ?? 'http://localhost:7860';

export type Tier = 'top' | 'heart' | 'base';

export interface Pair {
  slug: string;
  name_th: string;
  relation: 'good' | 'clash';
  note_th: string | null;
}

export interface Ingredient {
  slug: string;
  name_th: string;
  name_en: string;
  note_tier: Tier;
  family: string;
  tone: number;
  tone_label: 'cool' | 'neutral' | 'warm';
  intensity: number;
  longevity: number;
  description_th: string;
  plant_info_th: string | null;
  safety_flags: string[];
  max_pct: number | null;
  safety_verified: boolean;
  source_ref: string | null;
  source_url: string | null;
  verified_at: string | null;
  pairs?: Pair[];
}

async function getJson<T>(path: string): Promise<T> {
  // ตอน build (SSR) backend บนแพลตฟอร์มฟรีอาจหลับอยู่ (ตื่น ~1 นาที) -> ลองซ้ำได้ถึง ~3 นาที · ในเบราว์เซอร์ไม่ลองซ้ำ
  const attempts = import.meta.env.SSR ? 12 : 1;
  let lastError: unknown;
  for (let i = 0; i < attempts; i++) {
    try {
      const res = await fetch(`${API_BASE}${path}`);
      if (res.ok) return (await res.json()) as T;
      lastError = new Error(`API ${path} ตอบ ${res.status}`);
      if (res.status < 500) break;  // 4xx = ผิดจริง ไม่ต้องรอ
    } catch (e) {
      lastError = e;
    }
    if (i < attempts - 1) await new Promise((r) => setTimeout(r, 15000));
  }
  throw new Error(`${String(lastError)} — เปิด backend ก่อน build (${API_BASE})`);
}

export async function listIngredients(): Promise<Ingredient[]> {
  const body = await getJson<{ items: Ingredient[]; count: number }>('/api/ingredients');
  if (body.count === 0) throw new Error('API ตอบรายการวัตถุดิบว่าง — โหลด seed ก่อน build');
  return body.items;
}

export function getIngredient(slug: string): Promise<Ingredient> {
  return getJson<Ingredient>(`/api/ingredients/${encodeURIComponent(slug)}`);
}

// ---- Rule engine (F2/F3) ----
export type Selection = Record<Tier, string[]>;
export type SizeKey = 'trial' | 'full';

export interface BlendConfig {
  slots: Record<Tier, { min: number; max: number }>;
  sizes_ml: Record<SizeKey, number>;
  price_thb: Record<SizeKey, number>;
}

// ---- สั่งซื้อ (F6) ----
export interface PlacedOrder {
  order_id: string;
  token: string;
  order_url: string;
  jobs_queued: boolean;
  payment_mode: string;
}

export type OrderStatus = 'new' | 'slip_submitted' | 'paid' | 'mixing' | 'shipped' | 'delivered';

export interface OrderView {
  id: string;
  status: OrderStatus;
  payment_mode: string;
  size_ml: number;
  amount_thb: number;
  created_at: string;
  paid_at: string | null;
  slip_reject_reason: string | null;
  shipping: { carrier: string | null; carrier_name: string | null; tracking_no: string | null; tracking_url: string | null;
    shipped_at: string | null; delivered_at: string | null; postcode: string | null };
  customer_name: string;
  contact_hint: string;
  blend: {
    selection: Selection;
    ratios: { ingredients: { slug: string; name_th: string; tier: Tier; pct: number }[]; alcohol_pct: number; safety_flags: string[] };
    metrics: BlendResult['metrics'];
  };
  mood_card: { perfume_name: string; mood_text_th: string } | null;
  items: OrderItemView[];
  bottles: number;
}

export interface OrderItemView {
  position: number;
  size_ml: number;
  qty: number;
  unit_price_thb: number;
  blend: OrderView['blend'];
  mood_card: OrderView['mood_card'];
}

export type ApiErrors = { code: string; message_th: string }[];

async function sendJson<T>(path: string, body?: unknown): Promise<{ ok: true; data: T } | { ok: false; status: number; errors: ApiErrors }> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.ok) return { ok: true, data: data as T };
  const detail = data.detail;
  const errors: ApiErrors = Array.isArray(detail?.errors)
    ? detail.errors
    : [{ code: String(res.status), message_th: typeof detail === 'string' ? detail : 'เกิดข้อผิดพลาด ลองใหม่อีกครั้ง' }];
  return { ok: false, status: res.status, errors };
}

export interface CartItemInput {
  size: SizeKey;
  qty: number;
  accept_clash: boolean;
  selection?: Selection;
  reorder?: { order_id: string; token: string; position: number };
}

export interface OrderInput {
  customer_name: string;
  phone: string;
  ship_address: string;
  ship_postcode: string;
  line_id?: string;
  consent: boolean;
  items: CartItemInput[];
}

export const placeOrder = (input: OrderInput) => sendJson<PlacedOrder>('/api/orders', input);

export async function getOrder(id: string, token: string): Promise<OrderView | null> {
  const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(id)}?t=${encodeURIComponent(token)}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`order ตอบ ${res.status}`);
  return (await res.json()) as OrderView;
}

const orderPath = (id: string, token: string, action: string) =>
  `/api/orders/${encodeURIComponent(id)}/${action}?t=${encodeURIComponent(token)}`;
export const payMock = (id: string, token: string) => sendJson<OrderView>(orderPath(id, token, 'pay-mock'));

// ---- ชำระเงินพร้อมเพย์ + สลิป / ลูกค้ากดได้รับของ ----
export interface PaymentInfo { amount_thb: number; promptpay_hint: string; qr_svg: string; notice_th: string | null }
export async function getPayment(id: string, token: string): Promise<PaymentInfo | null> {
  const res = await fetch(`${API_BASE}${orderPath(id, token, 'payment')}`);
  return res.ok ? ((await res.json()) as PaymentInfo) : null;
}
export const uploadSlip = (id: string, token: string, image_b64: string) =>
  sendJson<OrderView>(orderPath(id, token, 'slip'), { image_b64 });
export const markReceived = (id: string, token: string) => sendJson<OrderView>(orderPath(id, token, 'received'));

export interface BlendWarning {
  code: 'clash' | 'max_pct_capped' | 'safety_unverified' | string;
  message_th: string;
  slugs?: string[];
  slug?: string;
}

export interface BlendResult {
  ingredients: { slug: string; name_th: string; tier: Tier; pct: number; ml?: number }[];
  concentrate_pct: number;
  alcohol_pct: number;
  size_ml?: number;
  alcohol_ml?: number;
  metrics: {
    tone: number;
    tone_label: 'cool' | 'neutral' | 'warm';
    intensity: number;
    longevity: number;
    harmony_stars: number;
    good_pairs: string[][];
    clash_pairs: string[][];
  };
  safety_flags: string[];
  warnings: BlendWarning[];
  has_clash: boolean;
}

export type ValidateOutcome =
  | { ok: true; result: BlendResult }
  | { ok: false; errors: { code: string; message_th: string }[] };

// ---- AI ไกด์ (F4) ----
export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatReply {
  answer_type: 'answered' | 'dont_know' | 'out_of_scope' | 'handoff' | 'system_error';
  reply_th: string;
  citations: { slug: string; field: string; name_th: string }[];
  suggestions: { slug: string; tier: Tier; reason_th: string }[];
  kb_version?: string;
  handoff?: { reason: string; priority: 'normal' | 'urgent' };
  offer_handoff?: boolean;
}

export async function sendChat(sessionId: string, messages: ChatMessage[], currentBlend: Selection): Promise<ChatReply> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, messages, current_blend: currentBlend }),
  });
  if (res.status === 429) {
    const body = await res.json().catch(() => ({}));
    return { answer_type: 'system_error', reply_th: body.detail?.reply_th ?? 'ส่งข้อความถี่เกินไป รอสักครู่', citations: [], suggestions: [] };
  }
  if (!res.ok) throw new Error(`chat ตอบ ${res.status}`);
  return (await res.json()) as ChatReply;
}

export interface PrivacyNotice {
  version: string;
  retention_days: { order_contact: number; chat: number; blend: number; handoff_contact_after_close: number;
    privacy_contact_after_resolve: number; contact_max: number; slip_after_review: number };
  handoff_sla: string;
  privacy_response_days: number;
  adverse_reaction_th: string;
}
export const getPrivacyNotice = () => getJson<PrivacyNotice>('/api/privacy/notice');

// ---- ส่งต่อทีมงานจากแชท (§22.5) / หน้าติดต่อ (รวมเรื่องข้อมูลส่วนตัว §20.6) ----
export type HandoffReason = 'user_request' | 'repeated_unknown' | 'complaint' | 'adverse_reaction';
export const requestHandoff = (input: { session_id: string; reason: HandoffReason; contact: string; consent: boolean }) =>
  sendJson<{ id: string; priority: string; message_th: string }>('/api/handoff', input);
export type PrivacyType = 'access' | 'delete' | 'correct' | 'withdraw_consent';
export type ContactTopic = 'general' | 'order' | 'adverse_reaction' | 'privacy';
export const sendContact = (input: { topic: ContactTopic; privacy_type?: PrivacyType; message: string; contact: string; consent: boolean }) =>
  sendJson<{ id: string; message_th: string }>('/api/contact', input);

// ---- ค้นหาด้วยความรู้สึก (F8) ----
export async function searchByMood(q: string): Promise<{ ok: true; items: (Ingredient & { score: number })[] } | { ok: false; message: string }> {
  const res = await fetch(`${API_BASE}/api/ingredients/search?q=${encodeURIComponent(q)}`);
  const body = await res.json().catch(() => ({}));
  if (res.ok) return { ok: true, items: body.items };
  return { ok: false, message: typeof body.detail === 'string' ? body.detail : 'ค้นหาไม่สำเร็จ' };
}

// ---- แอดมิน (F7) — token อยู่ในหน่วยความจำของหน้าเท่านั้น ----
export interface AdminIngredient extends Omit<Ingredient, 'tone_label' | 'pairs'> {
  id: number;
  is_active: boolean;
  verified_by: string | null;
  internal_note: string | null;
  has_embedding: boolean;
  updated_at: string;
}

export interface AdminOrder {
  id: string;
  status: OrderStatus;
  line_id: string | null;
  ship_address: string | null;
  ship_postcode: string | null;
  slip_reject_reason: string | null;
  carrier: string | null;
  tracking_no: string | null;
  shipped_at: string | null;
  delivered_at: string | null;
  slip: { id: number; status: 'pending' | 'approved' | 'rejected'; created_at: string; reused: boolean } | null;
  size_ml: number;
  amount_thb: number;
  payment_mode: string;
  customer_name: string;
  contact: string;
  created_at: string;
  paid_at: string | null;
  delete_after: string;
  selection: Selection;
  perfume_name: string | null;
  items: { size_ml: number; qty: number; selection: Selection; perfume_name: string | null }[];
}

export async function adminCall<T>(token: string | null, method: string, path: string, body?: unknown):
  Promise<{ ok: true; data: T } | { ok: false; status: number; message: string }> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.ok) return { ok: true, data: data as T };
  const d = data.detail;
  const message = typeof d === 'string' ? d : Array.isArray(d) ? d.map((e: { msg?: string }) => e.msg ?? '').join('; ') : 'เกิดข้อผิดพลาด';
  return { ok: false, status: res.status, message };
}

export function getBlendConfig(): Promise<BlendConfig> {
  return getJson<BlendConfig>('/api/blend/config');
}

export async function validateBlend(selection: Selection, size: SizeKey): Promise<ValidateOutcome> {
  const res = await fetch(`${API_BASE}/api/blend/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ selection, size }),
  });
  if (res.status === 422) {
    const body = await res.json();
    return { ok: false, errors: body.detail?.errors ?? [{ code: 'invalid', message_th: 'สูตรนี้ยังใช้ไม่ได้' }] };
  }
  if (!res.ok) throw new Error(`validate ตอบ ${res.status}`);
  return { ok: true, result: (await res.json()) as BlendResult };
}
