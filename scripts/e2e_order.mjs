// e2e สั่งซื้อ (M4): builder -> ฟอร์ม -> หน้าออเดอร์ -> mood card จาก worker จริง -> จ่ายจำลอง -> สั่งขวดเต็มสูตรเดิม
// ต้องเปิดไว้ก่อน: Redis (scripts/redis-dev.ps1), API :7860, arq worker, `astro preview` :4321
// รัน: . .\scripts\node22.ps1; node scripts/e2e_order.mjs   (พิมพ์ ORDER_IDS=... ตอนจบ ให้สคริปต์ลบข้อมูลทดสอบ)
import { checker, launch } from './cdp.mjs';

const WEB = process.env.E2E_WEB ?? 'http://localhost:4321';  // เว็บจริง: E2E_WEB=https://secret-perfume.pages.dev
const SHOTS = new URL('../eval_results/m4_screens/', import.meta.url);
const { check, done } = checker();
const b = await launch();
const ids = [];
const idFromUrl = () => b.js(`new URLSearchParams(location.search).get('id')`);

try {
  // 1) สูตรที่มีคู่ตีกัน: ต้องยินยอม + ยืนยันคู่ตีกันก่อนถึงจะกดสั่งได้
  await b.goto(`${WEB}/builder?top=lemongrass&heart=citronella&base=vetiver`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="order-form"]')`), 'ฟอร์มสั่งซื้อขึ้นเมื่อสูตรคำนวณเสร็จ');
  check(await b.js(`document.querySelector('[data-testid="order-form"] input[name="consent"]').checked === false`), 'checkbox ยินยอมไม่ได้ติ๊กไว้ล่วงหน้า (PDPA §20.5)');
  await b.type('input[aria-label="ชื่อ"]', 'ทดสอบ อีทูอี');
  await b.type('input[aria-label="ช่องทางติดต่อ"]', 'line: e2e_test');
  const submitDisabled = () => b.js(`document.querySelector('[data-testid="order-form"] button[type="submit"]').disabled`);
  check(await submitDisabled(), 'ยังไม่ยินยอม -> กดสั่งไม่ได้');
  await b.click('[data-testid="order-form"] input[name="consent"]');
  check(await b.waitFor(`document.querySelector('[data-testid="order-form"] button[type="submit"]').disabled`, 1000), 'ยินยอมแล้วแต่ยังไม่ยืนยันคู่ตีกัน -> ยังกดไม่ได้');
  await b.click('[data-testid="clash-warning"] input[type="checkbox"]');
  check(await b.waitFor(`!document.querySelector('[data-testid="order-form"] button[type="submit"]').disabled`, 3000), 'ยืนยันคู่ตีกันแล้ว -> กดสั่งได้');
  await b.click('[data-testid="order-form"] button[type="submit"]');
  check(await b.waitFor(`['/order', '/order/'].includes(location.pathname) && new URLSearchParams(location.search).get('t')?.length > 40`), 'สั่งแล้วไปหน้าออเดอร์พร้อม token');
  ids.push(await idFromUrl());
  check(await b.js(`document.querySelector('meta[name="robots"]')?.content.includes('noindex') && document.querySelector('meta[name="referrer"]')?.content === 'no-referrer'`), 'หน้าออเดอร์ตั้ง noindex + no-referrer (กัน token หลุด)');
  check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'รอชำระเงิน'`), 'สถานะเริ่มต้น: รอชำระเงิน');

  // 2) mood card มาจาก worker จริง ภายใน 60 วินาที
  const t0 = Date.now();
  const gotMood = await b.waitFor(`document.querySelector('[data-testid="order"]')?.dataset.hasMood === 'yes'`, 70000);
  check(gotMood && Date.now() - t0 <= 60000, `mood card ขึ้นในหน้าภายใน ${Math.round((Date.now() - t0) / 1000)}s (≤ 60s)`);

  // 3) จำลองจ่ายเงิน
  await b.click('[data-testid="pay-mock"]');
  check(await b.waitFor(`document.querySelector('[data-testid="order-status"]')?.innerText === 'ชำระแล้ว'`), 'กดจำลองการชำระเงิน -> ชำระแล้ว');
  check(await b.js(`!document.querySelector('[data-testid="pay-mock"]')`), 'ปุ่มจ่ายหายไปหลังจ่ายแล้ว');
  await b.shot(SHOTS, 'order-paid-desktop');

  // 4) สั่งขวดเต็มสูตรเดิม
  check(await b.waitFor(`!!document.querySelector('[data-testid="reorder"] [data-testid="order-form"]')`), 'มีฟอร์มสั่งขวดเต็มสูตรเดิม');
  await b.type('[data-testid="reorder"] input[aria-label="ชื่อ"]', 'ทดสอบ อีทูอี');
  await b.type('[data-testid="reorder"] input[aria-label="ช่องทางติดต่อ"]', 'line: e2e_test');
  await b.click('[data-testid="reorder"] input[name="consent"]');
  const firstId = ids[0];
  await b.click('[data-testid="reorder"] button[type="submit"]');
  check(await b.waitFor(`new URLSearchParams(location.search).get('id') && new URLSearchParams(location.search).get('id') !== '${firstId}'`), 'สั่งซ้ำแล้วไปหน้าออเดอร์ใหม่');
  ids.push(await idFromUrl());
  check(await b.waitFor(`document.body.innerText.includes('30 ml')`), 'ออเดอร์ใหม่เป็นขวดเต็ม 30 ml');
  check(await b.waitFor(`document.querySelector('[data-testid="order"]')?.dataset.hasMood === 'yes'`, 10000), 'สูตรเดิม -> mood card เดิมขึ้นทันที (ไม่ต้องรอ job ใหม่)');
  check(await b.js(`!document.querySelector('[data-testid="reorder"]')`), 'ขวดเต็มแล้วไม่มีปุ่มสั่งขวดเต็มซ้ำอีก');

  // 5) token ผิด = ไม่พบ
  await b.goto(`${WEB}/order?id=${firstId}&t=${'x'.repeat(43)}`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="order-missing"]')`), 'token ผิด -> "ไม่พบออเดอร์นี้"');

  // 6) หน้า privacy มีจริง (ลิงก์จากฟอร์มไม่ตาย)
  await b.goto(`${WEB}/privacy`);
  check(await b.waitFor(`document.body.innerText.includes('90 วัน') && document.body.innerText.includes('สิงคโปร์')`), 'หน้า /privacy มีระยะเก็บข้อมูลและที่ตั้งข้อมูล');
} finally {
  b.close();
  console.log(`ORDER_IDS=${ids.filter(Boolean).join(',')}`);
}
done();
