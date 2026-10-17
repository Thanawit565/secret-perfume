// e2e M5b: แชทแจ้งอาการ -> ฟอร์มติดต่อกลับ · /privacy -> คำขอลบ · แอดมิน: คิวด่วน + บทสนทนา + ค้น/ลบข้อมูล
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

  // 2) /privacy: ส่งคำขอลบข้อมูล
  await b.goto(`${WEB}/privacy`);
  await b.waitFor(`!!document.querySelector('[data-testid="privacy-form"]')`);
  check(await b.js(`document.body.innerText.includes('สิงคโปร์') && document.body.innerText.includes('72 ชั่วโมง') && !!document.querySelector('[data-testid="notice-version"]')`),
    'หน้า /privacy มีที่ตั้งข้อมูล, การแจ้งเหตุรั่ว 72 ชม., เวอร์ชันประกาศ');
  await b.click('[data-testid="privacy-form"] input[value="delete"]');
  await typeUntilReady('input[aria-label="ช่องทางติดต่อที่เคยให้ไว้"]', CONTACT, '[data-testid="privacy-form"] button[type="submit"]');
  await b.click('[data-testid="privacy-form"] input[value="delete"]');  // เลือกซ้ำหลัง hydrate
  await b.click('[data-testid="privacy-form"] button[type="submit"]');
  check(await b.waitFor(`document.querySelector('[data-testid="privacy-done"]')?.innerText.includes('7 วัน')`), 'ส่งคำขอลบแล้วบอกกรอบเวลา 7 วัน');

  // 3) แอดมิน: คิวส่งต่อทีมงาน
  await b.goto(`${WEB}/admin?handoff=1`);
  await b.waitFor(`!!document.querySelector('[data-testid="admin-login"]')`);
  await b.type('input[aria-label="อีเมล"]', S.admin.email);
  await b.type('input[aria-label="รหัสผ่าน"]', S.admin.password);
  await b.click('[data-testid="admin-login"] button[type="submit"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="admin-handoff"]')`), 'ลิงก์ ?handoff= เปิดแท็บส่งต่อทีมงานทันที');
  const mine = `[...document.querySelectorAll('[data-handoff]')].find(e => e.innerText.includes('e2e${S.run}'))`;
  check(await b.waitFor(`!!${mine} && ${mine}.innerText.includes('ด่วน')`), 'เคสแจ้งอาการขึ้นเป็น "ด่วน"');
  await b.js(`[...${mine}.querySelectorAll('button')].find(x => x.innerText.startsWith('บทสนทนา')).click()`);
  check(await b.waitFor(`${mine}.innerText.includes('ผื่นขึ้นที่คอ') && ${mine}.innerText.includes('ไกด์:')`), 'เปิดดูบทสนทนาที่บันทึกไว้ได้');
  await b.shot(SHOTS, 'admin-handoff');

  // 4) แอดมิน: คำขอ PDPA -> ค้น -> ลบ
  await b.click('[data-tab="privacy"]');
  // หลังลบ ช่องทางติดต่อของคำขอถูกล้าง -> จำ id ไว้ตั้งแต่ตอนเจอครั้งแรก
  const findReq = `[...document.querySelectorAll('[data-privacy]')].find(e => e.innerText.includes('e2e${S.run}'))`;
  await b.waitFor(`!!${findReq}`);
  const reqId = await b.js(`${findReq}?.dataset.privacy`);
  const req = `document.querySelector('[data-privacy="${reqId}"]')`;
  check(await b.waitFor(`!!${req}`), 'เห็นคำขอลบในคิว PDPA พร้อมวันครบกำหนด');
  await b.js(`${req}.querySelector('[data-lookup]').click()`);
  check(await b.waitFor(`${req}.innerText.includes('ขอติดต่อกลับ 1')`), 'ค้นข้อมูลของผู้ขอเจอ (คำขอติดต่อกลับ 1 รายการ)');
  check(await b.js(`${req}.querySelector('[data-delete]').disabled`), 'ยังไม่ยืนยันตัวตน -> ปุ่มลบกดไม่ได้');
  await b.js(`window.confirm = () => true; ${req}.querySelector('[data-verify]').click()`);
  check(await b.waitFor(`!!${req}?.querySelector('[data-verified]') && !${req}.querySelector('[data-delete]').disabled`), 'ยืนยันตัวตนแล้ว -> ปุ่มลบใช้ได้');
  await b.js(`window.confirm = () => true; ${req}.querySelector('[data-delete]').click()`);  // ยืนยันกล่อง "ย้อนกลับไม่ได้"
  check(await b.waitFor(`${req}?.dataset.status === 'resolved'`), 'กดลบ -> คำขอเปลี่ยนเป็น resolved');
  check(await b.waitFor(`${req}.innerText.includes('handoff_requests 1')`), 'ผลการลบระบุจำนวนที่ลบจริง');
  await b.click('[data-tab="handoff"]');
  check(await b.waitFor(`!!document.querySelector('[data-testid="admin-handoff"]') && !${mine}`, 5000), 'เคสติดต่อกลับของผู้ขอหายจากคิวแล้ว');
  await b.shot(SHOTS, 'admin-privacy');
} finally {
  b.close();
}
done();
