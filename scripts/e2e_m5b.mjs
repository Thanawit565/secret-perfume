// e2e M5b: แชทแจ้งอาการ -> ฟอร์มติดต่อกลับ · หน้าติดต่อเรา -> ข้อความ + ขอลบข้อมูล · แอดมิน: คิวด่วน + บทสนทนา + ค้น/ลบข้อมูล
// ต้องเปิด API :7860 และ `astro preview` :4321 (ไม่ต้องเปิด worker — กันข้อความทดสอบเด้งเข้า Telegram จริง)
// และรัน scripts/e2e_admin_fixture.py setup ก่อน (teardown หลังจบ)
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { checker, launch } from './cdp.mjs';

const WEB = process.env.E2E_WEB ?? 'http://localhost:4321';  // เว็บจริง: E2E_WEB=https://secret-perfume.pages.dev
const SHOTS = new URL('../eval_results/m5b_screens/', import.meta.url);
const S = JSON.parse(readFileSync(join(tmpdir(), 'secret-perfume-e2e-admin.json'), 'utf8'));
const CONTACT = `line: e2e${S.run}`;
const { check, done } = checker();
const b = await launch({ height: 1500 });
const typeUntilReady = async (sel, text, buttonSel) => {  // input มีก่อน hydrate — พิมพ์ซ้ำ (ล้างก่อน) จนปุ่มตอบสนอง
  for (let i = 0; i < 20; i++) {
    await b.type(sel, '');
    await b.type(sel, text);
    if (!buttonSel || await b.waitFor(`!document.querySelector('${buttonSel}')?.disabled`, 400)) return true;
  }
  return false;
};

try {
  // 1) แชท: แจ้งอาการผิดปกติ -> template + ฟอร์มติดต่อกลับ (ด่วน)
  await b.goto(`${WEB}/builder`);
  await b.waitFor(`!!document.querySelector('input[aria-label="ข้อความถึงไกด์"]')`);
  await typeUntilReady('input[aria-label="ข้อความถึงไกด์"]', `ใช้แล้วผื่นขึ้นที่คอ (e2e${S.run})`, '[data-testid="chat"] button[type="submit"]');
  await b.click('[data-testid="chat"] button[type="submit"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="handoff-form"]')`), 'แจ้งอาการผิดปกติ -> มีฟอร์มให้ทีมงานติดต่อกลับ');
  check(await b.js(`document.querySelector('[data-testid="handoff-form"] input[name="consent"]').checked === false`), 'ช่องยินยอมในฟอร์มติดต่อกลับไม่ได้ติ๊กไว้ล่วงหน้า');
  await b.type('input[aria-label="ช่องทางติดต่อกลับ"]', CONTACT);
  check(await b.js(`document.querySelector('[data-testid="handoff-form"] button[type="submit"]').disabled`), 'ยังไม่ยินยอม -> ส่งไม่ได้');
  await b.click('[data-testid="handoff-form"] input[name="consent"]');
  await b.waitFor(`!document.querySelector('[data-testid="handoff-form"] button[type="submit"]').disabled`, 3000);
  await b.click('[data-testid="handoff-form"] button[type="submit"]');
  check(await b.waitFor(`document.querySelector('[data-testid="handoff-done"]')?.innerText.includes('ติดต่อกลับ')`), 'ส่งเรื่องแล้วบอกเวลาตอบกลับตามจริง');

  // 2) หน้าติดต่อเรา: ข้อความทั่วไป (ต้องยินยอม) + เรื่องข้อมูลส่วนตัว (ขอลบ)
  await b.goto(`${WEB}/privacy`);
  check(await b.waitFor(`document.body.innerText.includes('สิงคโปร์') && document.body.innerText.includes('72 ชั่วโมง') && !!document.querySelector('[data-testid="notice-version"]')`),
    'หน้า /privacy มีที่ตั้งข้อมูล, การแจ้งเหตุรั่ว 72 ชม., เวอร์ชันประกาศ');
  check(await b.js(`!document.querySelector('[data-testid="privacy-form"]') && document.querySelector('[data-testid="privacy-contact-link"]')?.getAttribute('href') === '/contact?topic=privacy'`),
    'หน้า /privacy ไม่มีฟอร์มแยก ชี้ไปหน้าติดต่อเรา');
  check(await b.js(`[...document.querySelectorAll('header nav a, footer a')].some(a => a.getAttribute('href') === '/contact') && [...document.querySelectorAll('footer a')].some(a => a.getAttribute('href') === '/privacy')`),
    'เมนูมี "ติดต่อเรา" และท้ายเว็บมีลิงก์ประกาศความเป็นส่วนตัว');

  await b.goto(`${WEB}/contact`);
  check(await b.waitFor(`!!document.querySelector('[data-testid="contact-form"]')`), 'เปิดหน้าติดต่อเราได้');
  check(await b.js(`document.querySelector('[data-testid="contact-form"] input[name="consent"]').checked === false`), 'ช่องยินยอมในหน้าติดต่อไม่ได้ติ๊กไว้ล่วงหน้า');
  await b.click('[data-testid="contact-form"] input[value="adverse_reaction"]');
  check(await b.waitFor(`document.querySelector('[data-testid="adverse-note"]')?.innerText.includes('1669')`), 'เลือกอาการผิดปกติ -> แสดงคำแนะนำเดียวกับแชท');
  await b.click('[data-testid="contact-form"] input[value="general"]');
  await b.type('textarea[aria-label="ข้อความ"]', `สอบถามไซส์ขวด (e2e${S.run})`);
  await b.type('input[aria-label="ช่องทางติดต่อกลับ"]', CONTACT);
  check(await b.js(`document.querySelector('[data-testid="contact-form"] button[type="submit"]').disabled`), 'ยังไม่ยินยอม -> ส่งข้อความไม่ได้');
  await b.click('[data-testid="contact-form"] input[name="consent"]');
  await b.waitFor(`!document.querySelector('[data-testid="contact-form"] button[type="submit"]').disabled`, 3000);
  await b.click('[data-testid="contact-form"] button[type="submit"]');
  check(await b.waitFor(`document.querySelector('[data-testid="contact-done"]')?.innerText.includes('ติดต่อกลับ')`), 'ส่งข้อความทั่วไปแล้วบอกเวลาตอบกลับ');

  await b.goto(`${WEB}/contact?topic=privacy`);
  check(await b.waitFor(`document.querySelector('[data-testid="contact-form"] input[value="privacy"]')?.checked === true`), '?topic=privacy เลือกหัวข้อข้อมูลส่วนตัวให้');
  check(await b.js(`!document.querySelector('[data-testid="contact-form"] input[name="consent"]')`), 'หัวข้อข้อมูลส่วนตัวไม่บังคับยินยอม (ใช้สิทธิ์ตามกฎหมาย)');
  await b.click('[data-testid="contact-form"] input[value="delete"]');
  await b.type('input[aria-label="ช่องทางติดต่อกลับ"]', CONTACT);
  await b.waitFor(`!document.querySelector('[data-testid="contact-form"] button[type="submit"]').disabled`, 3000);
  await b.click('[data-testid="contact-form"] button[type="submit"]');
  check(await b.waitFor(`document.querySelector('[data-testid="contact-done"]')?.innerText.includes('7 วัน')`), 'ส่งเรื่องขอลบแล้วบอกกรอบเวลา 7 วัน');

  // 3) แอดมิน: คิวส่งต่อทีมงาน
  await b.goto(`${WEB}/admin?handoff=1`);
  await b.js(`sessionStorage.clear(); true`);
  await b.goto(`${WEB}/admin?handoff=1`);
  await b.waitFor(`!!document.querySelector('[data-testid="admin-login"]')`);
  await b.type('input[aria-label="อีเมล"]', S.admin.email);
  await b.type('input[aria-label="รหัสผ่าน"]', S.admin.password);
  await b.click('[data-testid="admin-login"] button[type="submit"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="admin-handoff"]')`), 'ลิงก์ ?handoff= เปิดแท็บข้อความลูกค้าทันที');
  check(await b.js(`!document.querySelector('[data-tab="privacy"]')`), 'ไม่มีแท็บคำขอ PDPA แยก');
  const mine = `[...document.querySelectorAll('[data-handoff]')].find(e => e.innerText.includes('e2e${S.run}') && e.innerText.includes('แชท'))`;
  const fromPage = `[...document.querySelectorAll('[data-handoff]')].find(e => e.innerText.includes('e2e${S.run}') && e.innerText.includes('หน้าติดต่อ'))`;
  check(await b.waitFor(`!!${fromPage} && ${fromPage}.innerText.includes('สอบถามไซส์ขวด') && ${fromPage}.innerText.includes('สอบถามทั่วไป')`), 'ข้อความจากหน้าติดต่อขึ้นในคิวพร้อมหัวข้อและข้อความ');
  check(await b.waitFor(`!!${mine} && ${mine}.innerText.includes('ด่วน')`), 'เคสแจ้งอาการขึ้นเป็น "ด่วน"');
  await b.js(`[...${mine}.querySelectorAll('button')].find(x => x.innerText.startsWith('บทสนทนา')).click()`);
  check(await b.waitFor(`${mine}.innerText.includes('ผื่นขึ้นที่คอ') && ${mine}.innerText.includes('ไกด์:')`), 'เปิดดูบทสนทนาที่บันทึกไว้ได้');
  await b.shot(SHOTS, 'admin-handoff');

  // 4) แอดมิน: เรื่องข้อมูลส่วนตัว (แท็บเดียวกัน) -> ค้น -> ลบ
  // หลังลบ ช่องทางติดต่อของคำขอถูกล้าง -> จำ id ไว้ตั้งแต่ตอนเจอครั้งแรก
  const findReq = `[...document.querySelectorAll('[data-privacy]')].find(e => e.innerText.includes('e2e${S.run}'))`;
  await b.waitFor(`!!${findReq}`);
  const reqId = await b.js(`${findReq}?.dataset.privacy`);
  const req = `document.querySelector('[data-privacy="${reqId}"]')`;
  check(await b.waitFor(`!!${req}`), 'เห็นเรื่องขอลบในส่วนข้อมูลส่วนตัว พร้อมวันครบกำหนด');
  await b.js(`${req}.querySelector('[data-lookup]').click()`);
  check(await b.waitFor(`${req}.innerText.includes('ขอติดต่อกลับ 2')`), 'ค้นข้อมูลของผู้ขอเจอ (ขอติดต่อกลับ 2 รายการ: แชท + หน้าติดต่อ)');
  check(await b.js(`${req}.querySelector('[data-delete]').disabled`), 'ยังไม่ยืนยันตัวตน -> ปุ่มลบกดไม่ได้');
  await b.js(`window.confirm = () => true; ${req}.querySelector('[data-verify]').click()`);
  check(await b.waitFor(`!!${req}?.querySelector('[data-verified]') && !${req}.querySelector('[data-delete]').disabled`), 'ยืนยันตัวตนแล้ว -> ปุ่มลบใช้ได้');
  await b.js(`window.confirm = () => true; ${req}.querySelector('[data-delete]').click()`);  // ยืนยันกล่อง "ย้อนกลับไม่ได้"
  check(await b.waitFor(`${req}?.dataset.status === 'resolved'`), 'กดลบ -> คำขอเปลี่ยนเป็น resolved');
  check(await b.waitFor(`${req}.innerText.includes('handoff_requests 2')`), 'ผลการลบระบุจำนวนที่ลบจริง');
  await b.click('[data-tab="orders"]');
  await b.click('[data-tab="handoff"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="admin-handoff"]') && !${mine} && !${fromPage}`, 5000), 'เคสติดต่อกลับของผู้ขอหายจากคิวแล้ว');
  await b.shot(SHOTS, 'admin-privacy');
} finally {
  b.close();
}
done();
