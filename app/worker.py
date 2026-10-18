"""arq worker (PRD §10)

on_startup: ตามเก็บงานที่ค้าง (เผื่อตอนสร้างงาน Redis ล่ม)
cron: purge_expired_data ทุกวัน 03:00 **เวลาไทย** — กำหนด timezone ตรงๆ เพราะเซิร์ฟเวอร์ cloud มักเป็น UTC
(arq ใช้ timezone ของเครื่องถ้าไม่กำหนด -> บนเครื่อง UTC จะกลายเป็น 10:00 เวลาไทย)
"""
from datetime import datetime, timedelta, timezone

from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.db import connect
from app.jobs import (MAX_TRIES, embed_ingredient, notify_admin, notify_handoff, notify_privacy, notify_slip,
                      purge_expired_data, write_mood_card)

settings = get_settings()
THAI_TZ = timezone(timedelta(hours=7), "Asia/Bangkok")  # ไทยไม่มี DST — ไม่ต้องพึ่งฐานข้อมูล tz (Windows ไม่มี)


def purge_is_due(last: datetime | None, now: datetime) -> bool:
    """แพลตฟอร์มฟรีหลับเมื่อไม่มีคนใช้ -> cron 03:00 อาจไม่ได้รัน: ลบครั้งล่าสุดเกิน 24 ชม. = ต้องตามลบทันทีที่ตื่น"""
    return last is None or now - last > timedelta(hours=24)


async def requeue_pending(ctx: dict) -> None:
    with connect() as conn:
        row = conn.execute("SELECT max(created_at) AS last, now() AS now FROM audit_log WHERE action = 'data.purge'").fetchone()
        purge_due = purge_is_due(row["last"], row["now"])
        blends = [r["id"] for r in conn.execute(
            "SELECT DISTINCT b.id FROM blends b JOIN orders o ON o.blend_id = b.id "
            "OR EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id AND i.blend_id = b.id) "
            "WHERE b.mood_text_th IS NULL AND o.created_at > now() - interval '7 days'")]
        orders = [r["id"] for r in conn.execute(
            "SELECT id FROM orders WHERE admin_notified_at IS NULL AND created_at > now() - interval '7 days'")]
        unembedded = [r["id"] for r in conn.execute("SELECT id FROM ingredients WHERE is_active AND embedding IS NULL")]
        handoffs = [r["id"] for r in conn.execute(
            "SELECT id FROM handoff_requests WHERE notified_at IS NULL AND created_at > now() - interval '7 days'")]
        privacy = [r["id"] for r in conn.execute(
            "SELECT id FROM privacy_requests WHERE notified_at IS NULL AND created_at > now() - interval '7 days'")]
        slips = [r["id"] for r in conn.execute(
            "SELECT id FROM payment_slips WHERE notified_at IS NULL AND created_at > now() - interval '7 days'")]
    if purge_due:
        await ctx["redis"].enqueue_job("purge_expired_data", _job_id=f"purge-catchup:{datetime.now(THAI_TZ):%Y%m%d}")
    for i in unembedded:
        await ctx["redis"].enqueue_job("embed_ingredient", i, _job_id=f"embed:{i}")
    for b in blends:
        await ctx["redis"].enqueue_job("write_mood_card", str(b), _job_id=f"mood:{b}")
    for o in orders:
        await ctx["redis"].enqueue_job("notify_admin", str(o), _job_id=f"notify:{o}")
    for h in handoffs:
        await ctx["redis"].enqueue_job("notify_handoff", str(h), _job_id=f"handoff:{h}")
    for p in privacy:
        await ctx["redis"].enqueue_job("notify_privacy", str(p), _job_id=f"privacy:{p}")
    for s in slips:
        await ctx["redis"].enqueue_job("notify_slip", s, _job_id=f"slip:{s}")


class WorkerSettings:
    functions = [write_mood_card, notify_admin, embed_ingredient, notify_handoff, notify_privacy, notify_slip, purge_expired_data]
    cron_jobs = [cron(purge_expired_data, hour=3, minute=0)]
    timezone = THAI_TZ
    on_startup = requeue_pending
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    poll_delay = 20  # ประหยัดโควตา Upstash Free (500K คำสั่ง/เดือน) — งานจึงเริ่มภายใน ~20 วินาที
    max_tries = MAX_TRIES  # retry เมื่อ AI/Telegram ตอบ 429 — job ต้อง idempotent
