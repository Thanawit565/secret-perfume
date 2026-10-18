// e2e หน้าแอดมิน (M5) + ค้นหาด้วยความรู้สึก — ต้องเปิด Redis, API :7860, arq worker, `astro preview` :4321
// และรัน scripts/e2e_admin_fixture.py setup ก่อน (teardown หลังจบ)
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { checker, launch } from './cdp.mjs';

const WEB = process.env.E2E_WEB ?? 'http://localhost:4321';  // เว็บจริง: E2E_WEB=https://secret-perfume.pages.dev
const SHOTS = new URL('../eval_results/m5_screens/', import.meta.url);
const S = JSON.parse(readFileSync(join(tmpdir(), 'secret-perfume-e2e-admin.json'), 'utf8'));
const { check, done } = checker();
const b = await launch({ height: 1400 });

async function login(who, password = S[who].password) {
  await b.goto(`${WEB}/admin`);
  await b.js(`sessionStorage.clear(); true`);  // session ค้างจากรอบก่อนจะข้ามหน้าล็อกอิน
  await b.goto(`${WEB}/admin`);
  await b.waitFor(`!!document.querySelector('[data-testid="admin-login"]')`);
  await b.type('input[aria-label="อีเมล"]', S[who].email);
  await b.type('input[aria-label="รหัสผ่าน"]', password);
  await b.click('[data-testid="admin-login"] button[type="submit"]');
}

try {
  // 1) รหัสผิด
  await login('admin', 'wrong-password-123');
  check(await b.waitFor(`document.body.innerText.includes('อีเมลหรือรหัสผ่านไม่ถูกต้อง')`), 'รหัสผิด -> แจ้งข้อความกลางๆ');
  check(await b.js(`document.querySelector('input[aria-label="รหัสผ่าน"]').value === ''`), 'ช่องรหัสผ่านถูกล้างหลังลองผิด');

  // 2) editor: เห็นเฉพาะคลังวัตถุดิบ
  await login('editor');
  check(await b.waitFor(`document.querySelector('[data-testid="admin"]')?.dataset.role === 'editor'`), 'editor เข้าสู่ระบบได้');
  check(await b.js(`!document.querySelector('[data-tab="orders"]') && !document.querySelector('[data-tab="kb"]')`), 'editor ไม่เห็นเมนูออเดอร์/เผยแพร่คลัง');

  // 3) editor เพิ่มวัตถุดิบ -> worker สร้าง embedding
  await b.waitFor(`document.querySelectorAll('[data-ingredient]').length >= 27`);
  await b.click('[data-testid="add-ingredient"]');
  const field = (label) => `[...document.querySelectorAll('[data-testid="ingredient-form"] label')].find(l => l.innerText.startsWith(${JSON.stringify(label)})).querySelector('input,textarea,select')`;
  const setField = async (label, value) => b.js(`(() => { const el = ${field(label)};
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(value)});
    el.dispatchEvent(new Event('input', { bubbles: true })); return true })()`);
  await setField('slug', S.slug);
  await setField('ชื่อไทย', 'สมุนไพรอีทูอี');
  await setField('ชื่ออังกฤษ', 'E2E Herb');
  await setField('คำบรรยาย', 'ช่วยรักษาอาการเครียดได้');  // ต้องถูกปฏิเสธ
  await b.click('[data-testid="save-ingredient"]');
  check(await b.waitFor(`document.querySelector('[data-testid="admin-msg"]')?.innerText.includes('ข้อความต้องห้าม')`), 'คำบรรยายอ้างสรรพคุณ -> ถูกปฏิเสธพร้อมเหตุผล');
  await setField('คำบรรยาย', 'กลิ่นใบไม้เขียวสดหลังฝนตก เย็นสบาย');
  await b.click('[data-testid="save-ingredient"]');
  check(await b.waitFor(`document.querySelector('[data-testid="admin-msg"]')?.innerText.includes('embedding')`), 'บันทึกแล้วบอกว่ากำลังสร้าง embedding');
  const t0 = Date.now();
  let embedded = false;
  while (Date.now() - t0 < 60000 && !embedded) {
    await b.click('[data-testid="reload-ingredients"]');  // ไม่ล็อกอินซ้ำ — จะชนเพดาน 10 ครั้ง/นาทีที่กันการเดารหัส
    await b.waitFor(`!!document.querySelector('[data-ingredient="${S.slug}"]')`);
    embedded = await b.js(`document.querySelector('[data-ingredient="${S.slug}"]').children[4].innerText === '✓'`);
    if (!embedded) await new Promise((r) => setTimeout(r, 3000));
  }
  check(embedded, `worker สร้าง embedding ให้วัตถุดิบใหม่ภายใน ${Math.round((Date.now() - t0) / 1000)}s`);

  // 4) admin: เลื่อนสถานะออเดอร์ + เผยแพร่คลัง
  await login('admin');
  const adminIn = await b.waitFor(`document.querySelector('[data-testid="admin"]')?.dataset.role === 'admin'`);
  check(adminIn, 'admin เข้าสู่ระบบได้' + (adminIn ? '' : ` — หน้าแสดง: "${await b.js(`document.querySelector('main')?.innerText.slice(0, 200)`)}"`));
  await b.goto(`${WEB}/admin`);  // รีเฟรช -> ต้องยังอยู่ในระบบ (sessionStorage)
  check(await b.waitFor(`document.querySelector('[data-testid="admin"]')?.dataset.role === 'admin'`), 'รีเฟรชแล้วยังอยู่ในระบบ');
  check(await b.waitFor(`!!document.querySelector('[data-order="${S.order_id}"]')`), 'เห็นออเดอร์ทดสอบในรายการ');
  await b.click(`[data-advance="${S.order_id}"]`);
  check(await b.waitFor(`document.querySelector('[data-order="${S.order_id}"] [data-status]')?.dataset.status === 'paid'`), 'กดเลื่อนสถานะ new -> paid');
  await b.click(`[data-advance="${S.order_id}"]`);
  check(await b.waitFor(`document.querySelector('[data-order="${S.order_id}"] [data-status]')?.dataset.status === 'mixing'`), 'paid -> mixing');
  await b.shot(SHOTS, 'admin-orders');
  await b.click('[data-tab="kb"]');
  await b.type('[data-testid="admin-kb"] input', `e2e ${S.run}`);
  await b.click('[data-testid="admin-kb"] button');
  check(await b.waitFor(`document.querySelector('[data-testid="admin-kb"]').innerText.includes('ออกเวอร์ชัน kb-')`), 'เผยแพร่คลังได้เวอร์ชันใหม่');
  await b.js(`[...document.querySelectorAll('button')].find(x => x.innerText === 'ออกจากระบบ').click(); true`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="admin-login"]') && !sessionStorage.getItem('sp-admin-session')`), 'ออกจากระบบ -> ล้าง session');
  await b.goto(`${WEB}/admin`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="admin-login"]')`), 'ออกจากระบบแล้วรีเฟรช -> ต้องล็อกอินใหม่');

  // 5) ค้นหาด้วยความรู้สึก (Gemini จริง)
  await b.goto(`${WEB}/ingredients`);
  await b.waitFor(`!!document.querySelector('[data-testid="mood-search"] input')`);
  // input มีใน HTML ก่อน React hydrate เสร็จ — พิมพ์ซ้ำจนปุ่มเปิด (แปลว่า React รับค่าแล้ว)
  // ต้องล้างค่าก่อนทุกรอบ: ตั้งค่าเดิมซ้ำ React จะถือว่าไม่เปลี่ยนและไม่เรียก onChange
  let ready = false;
  for (let i = 0; i < 20 && !ready; i++) {
    await b.type('[data-testid="mood-search"] input', '');
    await b.type('[data-testid="mood-search"] input', 'กลิ่นหวานอบอุ่นแบบขนม');
    ready = await b.waitFor(`!document.querySelector('[data-testid="mood-search"] button').disabled`, 500);
  }
  check(ready, 'ช่องค้นหาพร้อมรับข้อความหลังโหลดหน้า');
  await b.click('[data-testid="mood-search"] button');
  const gotResults = await b.waitFor(`document.querySelectorAll('[data-testid="mood-results"] li').length === 5`, 20000);
  check(gotResults, 'ค้นหาได้ผล 5 อันดับ' + (gotResults ? '' : ` — หน้าแสดง: "${await b.js(`document.querySelector('[data-testid="mood-search"]')?.innerText.slice(0, 200)`)}"`));
  const top = await b.js(`[...document.querySelectorAll('[data-testid="mood-results"] li')].map(l => l.dataset.slug)`);
  check(['vanilla', 'pandan', 'benzoin', 'chaluud'].some((s) => top.slice(0, 3).includes(s)), `"หวานอบอุ่นแบบขนม" -> 3 อันดับแรก: ${top.slice(0, 3).join(', ')}`);
  await b.shot(SHOTS, 'mood-search');
} finally {
  b.close();
}
done();
