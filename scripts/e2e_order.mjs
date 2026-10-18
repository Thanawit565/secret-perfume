// e2e สั่งซื้อแบบตะกร้า (2026-10-18): builder ทีละขั้น -> ใส่ตะกร้า 2 สูตร -> ตะกร้า (ที่อยู่จัดส่ง) -> สั่ง -> หน้าออเดอร์ (mood card ทุกสูตรจาก worker จริง)
//   -> ชำระเงิน: โหมด promptpay = QR + แนบสลิป -> แอดมินปฏิเสธ/ยืนยัน -> ผสม -> เลขพัสดุ -> ลูกค้ากดได้รับของ · โหมด mock = ปุ่มจำลอง
//   -> ออเดอร์ของฉัน -> ใส่ขวดเต็มสูตรเดิมลงตะกร้า -> สั่งซ้ำ
// ต้องเปิดไว้ก่อน: Redis (scripts/redis-dev.ps1), API :7860, arq worker, `astro preview` :4321
// โหมด promptpay ต้องรัน scripts/e2e_admin_fixture.py setup ก่อน (บัญชีแอดมินชั่วคราว) แล้ว teardown หลังจบ
// รัน: . .\scripts\node22.ps1; node scripts/e2e_order.mjs   (พิมพ์ ORDER_IDS=... ตอนจบ ให้ scripts/e2e_cleanup_orders.py ลบข้อมูลทดสอบ)
import { readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { deflateSync } from 'node:zlib';
import { checker, launch, sleep } from './cdp.mjs';

// รูปสลิปปลอม: PNG 120x80 ที่ถอดรหัสได้จริง (เบราว์เซอร์ต้องย่อรูปได้)
function fakeSlip() {
  const table = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (buf) => { let c = 0xffffffff; for (const x of buf) c = table[(c ^ x) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const c = Buffer.alloc(4); c.writeUInt32BE(crc(td));
    return Buffer.concat([len, td, c]);
  };
  const [w, h] = [120, 80];
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.concat(Array.from({ length: h }, (_, y) => Buffer.concat([Buffer.from([0]), Buffer.alloc(w * 3, y % 2 ? 0x6b : 0x8f)])));
  const file = join(tmpdir(), `e2e-slip-${Date.now()}.png`);
  writeFileSync(file, Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr), chunk('IDAT', deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]));
  return file;
}
async function attachSlip() {
  const { root } = (await b.cdp('DOM.getDocument', {})).result;
  const { nodeId } = (await b.cdp('DOM.querySelector', { nodeId: root.nodeId, selector: '[data-testid="slip-input"]' })).result;
  await b.cdp('DOM.setFileInputFiles', { nodeId, files: [fakeSlip()] });
}
async function fillShipping() {
  await b.type('input[aria-label="ชื่อ"]', 'ทดสอบ อีทูอี');
  await b.type('input[aria-label="เบอร์โทร"]', '0800000000');
  await b.type('textarea[aria-label="ที่อยู่จัดส่ง"]', '1 ถนนทดสอบ แขวงทดสอบ เขตทดสอบ กรุงเทพฯ');
  await b.type('input[aria-label="รหัสไปรษณีย์"]', '10110');
  await b.type('input[aria-label="LINE ID"]', 'e2e_test');
}

const WEB = process.env.E2E_WEB ?? 'http://localhost:4321';  // เว็บจริง: E2E_WEB=https://secret-perfume.pages.dev
const SHOTS = new URL('../eval_results/cart_screens/', import.meta.url);
const { check, done } = checker();
const b = await launch();
// รอ island ของ React hydrate เสร็จก่อนคลิก (คลิกก่อนหน้านั้นหายเงียบ)
const go = async (url) => { await b.goto(url); await sleep(300); await b.waitFor(`document.readyState === 'complete' && !document.querySelector('astro-island[ssr]')`); };
const ids = [];
const idFromUrl = () => b.js(`new URLSearchParams(location.search).get('id')`);
const onOrderPage = `['/order', '/order/'].includes(location.pathname) && new URLSearchParams(location.search).get('t')?.length > 40`;
const count = () => b.js(`Number(document.querySelector('[data-testid="cart-count"]')?.innerText ?? 0)`);
const stepIs = (s) => b.waitFor(`document.querySelector('[data-step="${s}"]')?.getAttribute('aria-current') === 'step'`, 5000);

async function pick(tier, slug) {
  check(await b.waitFor(`!!document.querySelector('[data-testid="tier-${tier}"] [data-slug="${slug}"]')`, 5000), `ขั้น ${tier}: เห็นปุ่ม ${slug}`);
  await b.click(`[data-testid="tier-${tier}"] [data-slug="${slug}"]`);
  await b.waitFor(`document.querySelector('[data-slug="${slug}"]')?.getAttribute('aria-pressed') === 'true'`, 3000);
  await b.click('[data-testid="next-step"]');
}

try {
  // 0) เริ่มจากตะกร้าว่าง
  await go(`${WEB}/cart`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="cart-empty"]')`), 'ตะกร้าเริ่มต้นว่าง');

  // 1) builder ทีละขั้น: ยังไม่เลือก = กดถัดไปไม่ได้ / ขั้นผลลัพธ์ยังเข้าไม่ได้
  await go(`${WEB}/builder`);
  check(await stepIs('top'), 'เปิด builder แล้วเริ่มที่ขั้นที่ 1 กลิ่นต้น');
  check(await b.js(`document.querySelector('[data-testid="next-step"]').disabled && document.querySelector('[data-step="result"]').disabled`),
    'ยังไม่เลือก -> ปุ่มถัดไปและขั้นผลลัพธ์ถูกปิด');
  await b.click('[data-testid="tier-top"] [data-slug="lemongrass"]');
  check(await b.waitFor(`document.querySelector('[data-testid="focus-card"]')?.innerText.includes('ตะไคร้')`, 3000), 'เลือกแล้วขึ้นการ์ดอธิบายวัตถุดิบ');
  check(await b.waitFor(`document.querySelectorAll('[data-testid="bottle-panel"] [data-layer]').length === 1`, 3000), 'ขวดเติมชั้นแรก');
  await b.shot(SHOTS, '1-builder-top-desktop');
  await b.click('[data-testid="next-step"]');
  check(await stepIs('heart'), 'กดถัดไป -> ขั้นที่ 2 กลิ่นกลาง');
  await pick('heart', 'citronella');
  check(await stepIs('base'), 'ขั้นที่ 3 กลิ่นฐาน');
  await pick('base', 'vetiver');
  check(await stepIs('result'), 'ครบ 3 ชั้น -> ขั้นผลลัพธ์');
  check(await b.waitFor(`document.querySelector('[data-testid="result"]')?.dataset.status === 'ok'`), 'คำนวณสูตรเสร็จ');
  check(await b.js(`document.querySelectorAll('[data-testid="bottle-panel"] [data-layer]').length === 3`), 'ขวดครบ 3 ชั้น');

  // 2) สูตรที่มีคู่ตีกัน: ต้องยืนยันก่อนใส่ตะกร้า
  check(await b.js(`!!document.querySelector('[data-testid="clash-warning"]') && document.querySelector('[data-testid="add-to-cart"]').disabled`),
    'มีคู่ตีกัน -> ใส่ตะกร้าไม่ได้จนกว่าจะยืนยัน');
  await sleep(1200); // ให้ดาว/แถบวิ่งเสร็จก่อนถ่าย
  await b.shot(SHOTS, '2-result-clash-desktop');
  await b.click('[data-testid="clash-warning"] input[type="checkbox"]');
  check(await b.waitFor(`!document.querySelector('[data-testid="add-to-cart"]').disabled`, 3000), 'ยืนยันแล้ว -> กดใส่ตะกร้าได้');
  await b.click('[data-testid="add-to-cart"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="added-to-cart"]')`, 3000), 'ขึ้นข้อความใส่ตะกร้าแล้ว');
  check(await b.waitFor(`document.querySelector('[data-testid="cart-count"]')?.innerText === '1'`, 3000), 'ตัวเลขตะกร้าบนหัวเว็บ = 1');

  // 3) ผสมขวดใหม่ (ขวดเต็ม)
  await b.click('[data-testid="new-blend"]');
  check(await stepIs('top'), 'ผสมขวดใหม่ -> กลับไปขั้นที่ 1 และล้างสูตร');
  check(await b.js(`document.querySelectorAll('[data-testid="bottle-panel"] [data-layer]').length === 0`), 'ขวดใหม่ว่าง');
  // กลิ่นต้นเลือกได้สูงสุด 2: ครบแล้วตัวอื่นถูกปิด · เอาออกแล้วเปิดกลับ
  await b.click('[data-testid="tier-top"] [data-slug="ginger"]');
  await b.click('[data-testid="tier-top"] [data-slug="peppermint"]');
  check(await b.waitFor(`[...document.querySelectorAll('[data-testid="tier-top"] [data-slug]')].filter(x => x.disabled).length ===
    document.querySelectorAll('[data-testid="tier-top"] [data-slug]').length - 2`, 3000), 'กลิ่นต้นครบ 2 ตัว -> ตัวที่เหลือถูกปิด');
  await b.click('[data-testid="tier-top"] [data-slug="ginger"]');
  await b.click('[data-testid="tier-top"] [data-slug="peppermint"]');
  check(await b.waitFor(`![...document.querySelectorAll('[data-testid="tier-top"] [data-slug]')].some(x => x.disabled)`, 3000), 'เอาออกแล้วเลือกตัวอื่นได้อีก');
  await pick('top', 'lime');
  await pick('heart', 'rose');
  await pick('base', 'vanilla');
  check(await b.waitFor(`document.querySelector('[data-testid="result"]')?.dataset.status === 'ok'`), 'สูตรที่ 2 คำนวณเสร็จ');
  await b.click('[role="radio"]:not([aria-checked="true"])'); // ขวดเต็ม
  check(await b.waitFor(`document.querySelector('[data-testid="add-to-cart"]')?.innerText.includes('30 ml')`, 5000), 'เลือกขวดเต็ม 30 ml');
  await b.click('[data-testid="add-to-cart"]');
  check(await b.waitFor(`document.querySelector('[data-testid="cart-count"]')?.innerText === '2'`, 3000), 'ตะกร้า = 2 ขวด');

  // 4) ตะกร้า: 2 สูตร เพิ่มจำนวนได้ ยินยอมไม่ติ๊กไว้ก่อน
  await go(`${WEB}/cart`);
  check(await b.waitFor(`document.querySelectorAll('[data-testid="cart-item"]').length === 2`), 'ตะกร้ามี 2 สูตร');
  await b.click('[data-testid="cart-item"] button[aria-label="เพิ่มจำนวน"]');
  check(await b.waitFor(`document.querySelector('[data-testid="cart-item"] [data-testid="qty"]')?.innerText === '2'`, 3000), 'เพิ่มจำนวนสูตรแรกเป็น 2');
  check(await b.waitFor(`document.querySelector('[data-testid="order-form"]')?.innerText.includes('3 ขวด') && document.querySelector('[data-testid="order-form"]').innerText.includes('1,870')`, 3000),
    'ยอดรวม 3 ขวด 1,870 บาท (290×2 + 1,290)');
  check(await b.js(`document.querySelector('[data-testid="order-form"] input[name="consent"]').checked === false`), 'checkbox ยินยอมไม่ได้ติ๊กไว้ล่วงหน้า (PDPA §20.5)');
  await b.type('input[aria-label="เบอร์โทร"]', '12345');
  check(await b.waitFor(`document.querySelector('[data-testid="order-form"]').innerText.includes('เบอร์โทรต้องเป็นตัวเลข')`, 3000), 'เบอร์ผิดรูปแบบ -> แจ้งทันที');
  await fillShipping();
  check(await b.js(`document.querySelector('[data-testid="order-form"] button[type="submit"]').disabled`), 'ยังไม่ยินยอม -> กดสั่งไม่ได้');
  await b.click('[data-testid="order-form"] input[name="consent"]');
  check(await b.waitFor(`!document.querySelector('[data-testid="order-form"] button[type="submit"]').disabled`, 3000), 'ยินยอมแล้ว -> กดสั่งได้');
  await b.shot(SHOTS, '3-cart-desktop');
  await b.click('[data-testid="order-form"] button[type="submit"]');
  check(await b.waitFor(onOrderPage), 'สั่งแล้วไปหน้าออเดอร์พร้อม token');
  ids.push(await idFromUrl());
  check(await b.js(`document.querySelector('meta[name="robots"]')?.content.includes('noindex') && document.querySelector('meta[name="referrer"]')?.content === 'no-referrer'`), 'หน้าออเดอร์ตั้ง noindex + no-referrer');
  check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'รอชำระเงิน'`), 'สถานะเริ่มต้น: รอชำระเงิน');
  check(await b.waitFor(`document.querySelectorAll('[data-testid="mood-card"]').length === 2`), 'หน้าออเดอร์มี 2 สูตร');
  check((await count()) === 0, 'สั่งแล้วตะกร้าว่าง');

  // 5) mood card ครบทุกสูตรจาก worker จริง ภายใน 60 วินาที
  const t0 = Date.now();
  const gotMood = await b.waitFor(`document.querySelector('[data-testid="order"]')?.dataset.hasMood === 'yes'`, 70000);
  check(gotMood && Date.now() - t0 <= 60000, `mood card ครบ 2 สูตรภายใน ${Math.round((Date.now() - t0) / 1000)}s (≤ 60s)`);

  // 6) ชำระเงิน
  const mode = await b.js(`document.querySelector('[data-testid="pay-mock"]') ? 'mock' : document.querySelector('[data-testid="payment"]') ? 'promptpay' : 'unknown'`);
  let finalStatus = 'paid';
  check(mode !== 'unknown', `โหมดชำระเงิน: ${mode}`);
  if (mode === 'mock') {
    await b.click('[data-testid="pay-mock"]');
    check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'ชำระแล้ว'`), 'จำลองการชำระเงิน -> ชำระแล้ว');
  } else {
    check(await b.waitFor(`document.querySelector('[data-testid="promptpay-qr"]')?.complete && document.querySelector('[data-testid="promptpay-qr"]').naturalWidth > 100`, 10000),
      'หน้าชำระเงินแสดงรูป QR พร้อมเพย์');
    check(await b.js(`getComputedStyle(document.querySelector('[data-testid="promptpay-qr"]')).backgroundColor === 'rgb(255, 255, 255)'`), 'QR มีพื้นขาว (สแกนติดบนธีมมืด)');
  check(await b.js(`document.querySelector('[data-testid="payment"]').innerText.includes('1,870.00') && document.querySelector('[data-testid="payment"]').innerText.includes('xxx')`),
      'แสดงยอด 1,870.00 บาท และเลขพร้อมเพย์แบบปิดบางส่วน');
    check(await b.js(`!!document.querySelector('[data-testid="payment-notice"]')`), 'มีข้อความเล็กว่าร้านยังไม่เปิดขายจริง');
    check(await b.js(`document.querySelector('[data-testid="slip-send"]').disabled`), 'ยังไม่แนบสลิป -> ส่งไม่ได้');
    await b.shot(SHOTS, '4a-payment-desktop');
    await attachSlip();
    check(await b.waitFor(`!document.querySelector('[data-testid="slip-send"]').disabled`, 5000), 'แนบรูปแล้ว (ย่อในเบราว์เซอร์) -> กดส่งได้');
    await b.click('[data-testid="slip-send"]');
    check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'รอตรวจสลิป' && !!document.querySelector('[data-testid="slip-waiting"]')`),
      'ส่งสลิปแล้ว -> รอตรวจสลิป');
    const orderUrl = await b.js('location.href');

    // แอดมิน: ปฏิเสธก่อน 1 ครั้ง -> ลูกค้าเห็นเหตุผลและแนบใหม่ -> ยืนยัน -> ผสม -> จัดส่ง
    const S = JSON.parse(readFileSync(join(tmpdir(), 'secret-perfume-e2e-admin.json'), 'utf8'));
    const oid = ids[0];
    const card = `document.querySelector('[data-order="${oid}"]')`;
    await go(`${WEB}/admin?id=${oid}`);
    await b.js(`sessionStorage.clear(); true`);
    await go(`${WEB}/admin?id=${oid}`);
    await b.waitFor(`!!document.querySelector('[data-testid="admin-login"]')`);
    await b.type('input[aria-label="อีเมล"]', S.admin.email);
    await b.type('input[aria-label="รหัสผ่าน"]', S.admin.password);
    await b.click('[data-testid="admin-login"] button[type="submit"]');
    check(await b.waitFor(`${card}?.querySelector('[data-status]')?.dataset.status === 'slip_submitted'`), 'แอดมินเห็นออเดอร์รอตรวจสลิป');
    check(await b.js(`${card}.querySelector('[data-testid="ship-to"]').innerText.includes('10110') && ${card}.innerText.includes('0800000000')`), 'แอดมินเห็นที่อยู่จัดส่งและเบอร์โทร');
    check(await b.js(`!${card}.querySelector('[data-advance]')`), 'ออเดอร์พร้อมเพย์ไม่มีปุ่มข้ามไป "ชำระแล้ว"');
    await b.js(`${card}.querySelector('[data-show-slip]').click(); true`);
    check(await b.waitFor(`${card}.querySelector('[data-slip-img]')?.complete && ${card}.querySelector('[data-slip-img]').naturalWidth === 120`, 10000),
      'เปิดดูรูปสลิปได้ (รูปที่ย่อแล้วจากเบราว์เซอร์ลูกค้า)');
    await b.shot(SHOTS, '4b-admin-slip-desktop');
    await b.js(`window.prompt = () => 'ยอดเงินไม่ตรงกับคำสั่งซื้อ'; ${card}.querySelector('[data-reject]').click(); true`);
    check(await b.waitFor(`${card}?.querySelector('[data-status]')?.dataset.status === 'new'`), 'ปฏิเสธสลิป -> กลับเป็นรอชำระเงิน');

    await go(orderUrl);
    check(await b.waitFor(`document.querySelector('[data-testid="slip-rejected"]')?.innerText.includes('ยอดเงินไม่ตรง')`), 'ลูกค้าเห็นเหตุผลที่สลิปไม่ผ่าน');
    await attachSlip();
    await b.waitFor(`!document.querySelector('[data-testid="slip-send"]').disabled`, 5000);
    await b.click('[data-testid="slip-send"]');
    check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'รอตรวจสลิป'`), 'แนบสลิปใหม่ได้');

    await go(`${WEB}/admin?id=${oid}`);
    await b.waitFor(`!!${card}?.querySelector('[data-approve]')`);
    await b.js(`window.confirm = () => true; ${card}.querySelector('[data-approve]').click(); true`);
    check(await b.waitFor(`${card}?.querySelector('[data-status]')?.dataset.status === 'paid'`), 'ยืนยันการชำระ -> ชำระแล้ว');
    await b.js(`${card}.querySelector('[data-advance]').click(); true`);
    check(await b.waitFor(`${card}?.querySelector('[data-status]')?.dataset.status === 'mixing'`), 'เลื่อนเป็นกำลังผสม');
    check(await b.waitFor(`!!${card}?.querySelector('[data-ship-form]')`), 'กำลังผสม -> มีช่องกรอกขนส่งและเลขพัสดุ');
    await b.type(`[data-order="${oid}"] input[aria-label="เลขพัสดุ"]`, 'ef123456789th');
    await b.js(`${card}.querySelector('[data-ship-form] button[type="submit"]').click(); true`);
    check(await b.waitFor(`${card}?.querySelector('[data-status]')?.dataset.status === 'shipped' && ${card}.innerText.includes('EF123456789TH')`),
      'บันทึกเลขพัสดุ -> จัดส่งแล้ว (แปลงเป็นตัวพิมพ์ใหญ่)');
    await b.shot(SHOTS, '4c-admin-shipped-desktop');

    await go(orderUrl);
    check(await b.waitFor(`document.querySelector('[data-testid="tracking-no"]')?.innerText === 'EF123456789TH'`), 'ลูกค้าเห็นเลขพัสดุ');
    check(await b.js(`document.querySelector('[data-testid="tracking-link"]')?.href.startsWith('https://track.thailandpost.co.th/') && document.querySelector('[data-testid="tracking-link"]').rel.includes('noopener')`),
      'มีลิงก์ติดตามที่เว็บไปรษณีย์ไทย (เปิดแท็บใหม่แบบปลอดภัย)');
    await b.js(`window.confirm = () => true; document.querySelector('[data-testid="received"]').click(); true`);
    check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'ได้รับแล้ว' && !!document.querySelector('[data-testid="delivered"]')`),
      'ลูกค้ากด "ได้รับของแล้ว" -> ได้รับแล้ว');
    finalStatus = 'delivered';
  }
  await sleep(1500);
  await b.shot(SHOTS, '4-order-paid-desktop');

  // 7) ออเดอร์ของฉัน
  await go(`${WEB}/my-orders`);
  check(await b.waitFor(`document.querySelector('[data-testid="my-order"]')?.dataset.status === '${finalStatus}'`), `ออเดอร์ของฉันเห็นออเดอร์ล่าสุด สถานะ ${finalStatus}`);
  if (finalStatus === 'delivered') check(await b.js(`document.querySelector('[data-testid="my-order-tracking"]')?.innerText.includes('EF123456789TH')`), 'ออเดอร์ของฉันแสดงเลขพัสดุ');
  check(await b.js(`document.querySelector('[data-testid="my-order"]').innerText.includes('3 ขวด')`), 'ออเดอร์ของฉันแสดง 3 ขวด');
  await b.shot(SHOTS, '5-my-orders-desktop');

  // 8) ใส่ขวดเต็มสูตรเดิม (สูตรไซส์ทดลอง) ลงตะกร้า แล้วสั่ง -> mood card เดิมขึ้นทันที
  await b.click('[data-testid="my-order"] a[href^="/order"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="reorder-full"]')`), 'สูตรไซส์ทดลองมีปุ่มใส่ขวดเต็มลงตะกร้า');
  check(await b.js(`document.querySelectorAll('[data-testid="reorder-full"]').length === 1`), 'สูตรที่เป็นขวดเต็มอยู่แล้วไม่มีปุ่มนี้');
  const firstId = ids[0];
  await b.click('[data-testid="reorder-full"]');
  check(await b.waitFor(`document.querySelector('[data-testid="cart-count"]')?.innerText === '1'`, 3000), 'ใส่ขวดเต็มสูตรเดิมแล้ว ตะกร้า = 1');
  await go(`${WEB}/cart`);
  check(await b.waitFor(`document.querySelector('[data-testid="cart-item"]')?.innerText.includes('สูตรเดิม')`), 'ตะกร้าติดป้ายสูตรเดิม');
  await fillShipping();
  await b.click('[data-testid="order-form"] input[name="consent"]');
  await b.waitFor(`!document.querySelector('[data-testid="order-form"] button[type="submit"]').disabled`, 3000);
  await b.click('[data-testid="order-form"] button[type="submit"]');
  check(await b.waitFor(`${onOrderPage} && new URLSearchParams(location.search).get('id') !== '${firstId}'`), 'สั่งซ้ำแล้วไปหน้าออเดอร์ใหม่');
  ids.push(await idFromUrl());
  check(await b.waitFor(`document.body.innerText.includes('30 ml ×1')`), 'ออเดอร์ใหม่เป็นขวดเต็ม 30 ml');
  check(await b.waitFor(`document.querySelector('[data-testid="order"]')?.dataset.hasMood === 'yes'`, 10000), 'สูตรเดิม -> mood card เดิมขึ้นทันที');

  // 9) token ผิด = ไม่พบ · หน้า privacy บอกเรื่องข้อมูลในเบราว์เซอร์
  await go(`${WEB}/order?id=${firstId}&t=${'x'.repeat(43)}`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="order-missing"]')`), 'token ผิด -> "ไม่พบออเดอร์นี้"');
  await go(`${WEB}/privacy`);
  check(await b.waitFor(`document.body.innerText.includes('90 วัน') && document.body.innerText.includes('ลบออกจากเครื่องนี้')`), 'หน้า /privacy มีระยะเก็บข้อมูลและเรื่องตะกร้าในเบราว์เซอร์');

  // 10) ลบออกจากเครื่องนี้
  await go(`${WEB}/my-orders`);
  await b.waitFor(`document.querySelectorAll('[data-testid="my-order"]').length === 2`);
  await b.click('[data-testid="forget"]');
  check(await b.waitFor(`document.querySelectorAll('[data-testid="my-order"]').length === 1`, 3000), 'ลบออกจากเครื่องนี้ได้');
} finally {
  b.close();
  console.log(`ORDER_IDS=${ids.filter(Boolean).join(',')}`);
}
done();
