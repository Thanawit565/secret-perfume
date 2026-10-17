#!/usr/bin/env bash
# worker เป็น background, API เป็น foreground (container ตายเมื่อ API ตาย -> แพลตฟอร์ม restart)
# --no-access-log: URL มี token ออเดอร์ (?t=) และข้อความค้นหา (?q=) — ห้ามลง log ของแพลตฟอร์ม (รีวิว 2026-10-17)
# PORT: Render กำหนดให้ (ค่าเริ่มต้น 7860 ตาม PRD) · --proxy-headers: อ่าน IP จริงจาก proxy ของแพลตฟอร์ม
#   ไม่งั้นทุกคนเป็น IP เดียวกันแล้ว rate limit กินกันหมด (ปลอดภัยเพราะเข้าถึงได้ผ่าน proxy ของแพลตฟอร์มเท่านั้น)
set -e
arq app.worker.WorkerSettings &
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}" --no-access-log --proxy-headers --forwarded-allow-ips="*"
