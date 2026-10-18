// ตัวช่วยคุม Edge headless ผ่าน Chrome DevTools Protocol (WebSocket ในตัวของ Node 22 — ไม่ต้องติดตั้งอะไร)
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function launch({ port = 9333, width = 1280, height = 1600 } = {}) {
  const exe = ['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find(existsSync);
  const proc = spawn(exe, ['--headless=new', '--disable-gpu', `--remote-debugging-port=${port}`,
    `--user-data-dir=${mkdtempSync(join(tmpdir(), 'e2e-edge-'))}`, `--window-size=${width},${height}`, 'about:blank'], { stdio: 'ignore' });
  let target;
  for (let i = 0; i < 40 && !target; i++) {
    try { target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === 'page'); } catch { await sleep(250); }
  }
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener('open', r, { once: true }));
  let seq = 0;
  const pending = new Map();
  ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
  const cdp = (method, params = {}) => new Promise((r) => { const id = ++seq; pending.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
  await cdp('Page.enable');
  await cdp('Runtime.enable');

  const js = async (expr) => (await cdp('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
  const waitFor = async (expr, ms = 15000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(expr)) return true; await sleep(200); } return false; };
  const goto = (url) => cdp('Page.navigate', { url });
  // ตั้งค่า input แบบที่ React รับรู้ (ผ่าน native setter + event)
  const type = (selector, text) => js(`(() => { const i = document.querySelector(${JSON.stringify(selector)});
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(i), 'value').set.call(i, ${JSON.stringify(text)});  // input หรือ textarea
    i.dispatchEvent(new Event('input', { bubbles: true })); return true })()`);
  const click = (selector) => js(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.click(); return true })()`);
  const shot = async (dirUrl, name) => {
    mkdirSync(dirUrl, { recursive: true });
    const { result } = await cdp('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true });
    writeFileSync(new URL(`${name}.png`, dirUrl), Buffer.from(result.data, 'base64'));
  };
  const close = () => { ws.close(); proc.kill(); };
  return { cdp, js, waitFor, goto, type, click, shot, close };
}

export function checker() {
  let failures = 0;
  const check = (ok, msg) => { console.log(`${ok ? 'PASS' : 'FAIL'} ${msg}`); if (!ok) failures++; };
  const done = () => { console.log(failures ? `\nไม่ผ่าน ${failures} ข้อ` : '\nผ่านทั้งหมด'); process.exit(failures ? 1 : 0); };
  return { check, done };
}
