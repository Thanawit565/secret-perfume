// e2e หน้า /builder + แชท (M3) ด้วย Edge headless ผ่าน DevTools Protocol
// ต้องเปิดไว้ก่อน: scripts/fake_llm_server.py (:7860) และ `astro preview` (:4321)
// รัน: . .\scripts\node22.ps1; node scripts/e2e_chat.mjs   แล้ว   python scripts/e2e_cleanup_chat.py <MARKER ที่พิมพ์ตอนจบ>
import { randomBytes } from 'node:crypto';
import { checker, launch } from './cdp.mjs';

const MARKER = `e2echat${randomBytes(4).toString('hex')}`;  // ติดในทุกข้อความ เพื่อลบ chat_logs ที่สร้างหลังจบ

const WEB = process.env.E2E_WEB ?? 'http://localhost:4321';  // เว็บจริง: E2E_WEB=https://secret-perfume.pages.dev
const SHOTS = new URL('../eval_results/m3_screens/', import.meta.url);
const { check, done } = checker();
const b = await launch();

// builder แบบทีละขั้นเห็นชั้นเดียวต่อครั้ง -> อ่านสูตรปัจจุบันจากแผงขวด (2026-10-18)
const pressed = (tier) => b.js(`(document.querySelector('[data-testid="bottle-panel"]')?.dataset['${tier}'] ?? '').split(',').filter(Boolean).sort().join(',')`);
const suggest = (slug) => b.js(`(() => { const x = [...document.querySelectorAll('[data-suggest="${slug}"]')].pop(); return x ? x.dataset.status + '|' + x.disabled : null })()`);
async function ask(text) {
  const before = await b.js(`document.querySelectorAll('[data-answer-type]').length`);
  await b.type('input[aria-label="ข้อความถึงไกด์"]', `${text} (${MARKER})`);
  await b.click('[data-testid="chat"] button[type="submit"]');
  return b.waitFor(`document.querySelectorAll('[data-answer-type]').length > ${before}`);
}

try {
  await b.goto(`${WEB}/builder?top=lemongrass&heart=jasmine&base=sandalwood`);
  check(await b.waitFor(`document.querySelector('[data-testid="result"]')?.dataset.status === 'ok'`), 'เปิดหน้าพร้อมสูตรจาก URL แล้วคำนวณเสร็จ');

  check(await ask('อยากได้กลิ่นสดชื่น'), 'ส่งข้อความแล้วได้คำตอบจากไกด์');
  check((await suggest('lime')) === 'ok|false', `มะนาว (กลิ่นต้นยังว่าง 1 ช่อง) -> ปุ่มเพิ่มได้: ${await suggest('lime')}`);
  check((await suggest('vanilla')) === 'swap|false', `วานิลลา (กลิ่นฐานเต็ม 1/1) -> ปุ่มสลับแทน: ${await suggest('vanilla')}`);
  check((await suggest('jasmine')) === 'in|true', `มะลิ (อยู่ในสูตรแล้ว) -> ปุ่มปิด: ${await suggest('jasmine')}`);
  check(await b.js(`!!document.querySelector('a[href="/ingredients/lime"]') && document.body.innerText.includes('คลังข้อมูล kb-')`), 'มีชิปอ้างอิงลิงก์ไปหน้าวัตถุดิบ + kb_version');

  await b.js(`[...document.querySelectorAll('[data-suggest="lime"]')].pop().click()`);
  check(await b.waitFor(`location.search.includes('lime')`), 'กดเพิ่มมะนาว -> URL อัปเดต');
  check((await pressed('top')) === 'lemongrass,lime', `กลิ่นต้นเลือกอยู่: ${await pressed('top')}`);
  check((await suggest('lime')) === 'in|true', 'ปุ่มมะนาวเปลี่ยนเป็น "อยู่ในสูตรแล้ว"');

  await b.js(`[...document.querySelectorAll('[data-suggest="vanilla"]')].pop().click()`);
  check(await b.waitFor(`location.search.includes('base=vanilla')`), 'กดวานิลลา -> กลิ่นฐานสลับเป็นวานิลลา');
  check((await pressed('base')) === 'vanilla', `กลิ่นฐานเลือกอยู่: ${await pressed('base')}`);
  check(await b.waitFor(`document.querySelector('[data-testid="result"]')?.dataset.status === 'ok' && document.body.innerText.includes('วานิลลา')`), 'ผลคำนวณสูตรอัปเดตหลังเพิ่มจากไกด์');

  check(await ask('อยากได้กลิ่นเผ็ดๆ'), 'ถามรอบสอง');
  check((await suggest('ginger')) === 'full|true', `ขิง (กลิ่นต้นเต็ม 2/2) -> ปุ่มปิดพร้อมบอกว่าเต็ม: ${await suggest('ginger')}`);

  check(await ask('ใช้แล้วผื่นขึ้นที่คอ'), 'แจ้งอาการผิดปกติ');
  check(await b.js(`(() => { const a = [...document.querySelectorAll('[data-answer-type]')].pop(); return a.dataset.answerType === 'handoff' && a.className.includes('red') && a.innerText.includes('1669') })()`),
    'อาการผิดปกติ -> ข้อความ template สีเตือน + เบอร์ 1669');
  check(await b.waitFor(`(() => { const a = [...document.querySelectorAll('[data-answer-type]')].pop(); const box = a.parentElement.parentElement.getBoundingClientRect(); const r = a.getBoundingClientRect(); return r.bottom <= box.bottom + 1 })()`, 3000),
    'ข้อความล่าสุดเห็นครบในกล่องแชท (เลื่อนลงอัตโนมัติ)');
  await b.shot(SHOTS, 'builder-chat-desktop');
} finally {
  b.close();
  console.log(`MARKER=${MARKER}`);
}
done();
