#!/usr/bin/env bash
# API + arq worker ใน process เดียว (WORKER_IN_API=true ใน render.yaml) — Render ฟรี RAM 512 MB
# แยกเป็นสอง process = โหลด litellm สองชุด แล้วล่มตอนล็อกอิน (2026-10-17)
# --no-access-log: URL มี token ออเดอร์ (?t=) และข้อความค้นหา (?q=) — ห้ามลง log ของแพลตฟอร์ม (รีวิว 2026-10-17)
# PORT: Render กำหนดให้ · --proxy-headers: อ่าน IP จริงจาก proxy ของแพลตฟอร์ม (rate limit)
set -e
# ตรงกับ Settings.worker_in_api: ไม่ตั้ง WORKER_IN_API = ใช้ process เดียวเมื่อ ENV=prod
if [ "${WORKER_IN_API:-$([ "${ENV:-dev}" = "dev" ] && echo false || echo true)}" != "true" ]; then
  arq app.worker.WorkerSettings &
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}" --no-access-log --proxy-headers --forwarded-allow-ips="*"
