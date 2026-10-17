"""ส่งงานเข้า arq queue (PRD §10)

_job_id คงที่ต่อออเดอร์/สูตร -> arq ไม่รับงานซ้ำที่ยังค้างอยู่ · ตัว job เองก็ idempotent อีกชั้น
ถ้า Redis ใช้ไม่ได้ ออเดอร์ยังสร้างสำเร็จ — worker จะตามเก็บงานที่ค้างตอนเริ่มทำงาน (app.worker.requeue_pending)
"""
import logging

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.config import get_settings

log = logging.getLogger("queue")
_pool: ArqRedis | None = None


async def _get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        settings = RedisSettings.from_dsn(get_settings().REDIS_URL)
        settings.conn_timeout = 2
        settings.conn_retries = 0
        _pool = await create_pool(settings)
    return _pool


async def enqueue(function: str, *args, job_id: str) -> bool:
    try:
        pool = await _get_pool()
        await pool.enqueue_job(function, *args, _job_id=job_id)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("enqueue %s failed (%s) — worker will pick it up on next start", job_id, type(e).__name__)
        return False


async def enqueue_order_jobs(order_id: str, *blend_ids: str) -> bool:
    """mood card 1 งานต่อสูตร (ตะกร้ามีหลายสูตรได้) + แจ้งแอดมิน 1 ครั้งต่อออเดอร์"""
    ok = [await enqueue("write_mood_card", b, job_id=f"mood:{b}") for b in blend_ids]
    ok.append(await enqueue("notify_admin", order_id, job_id=f"notify:{order_id}"))
    return all(ok)
