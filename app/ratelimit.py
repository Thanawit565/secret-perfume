"""Rate limit ด้วย Redis counter (PRD §11: /api/chat 10 ครั้ง/นาที/IP, IP เก็บใน Redis TTL 1 นาที §20.2)

Redis ใช้ไม่ได้: dev -> ปล่อยผ่าน (log เตือน) · prod -> ปฏิเสธ เพื่อไม่ให้โควตา Gemini หมดเพราะไม่มีตัวกัน
"""
import asyncio
import logging
import time

import redis.asyncio as aioredis

from app.config import get_settings

log = logging.getLogger("ratelimit")
# client ผูกกับ event loop ที่สร้าง — ใช้ข้าม loop แล้วโยน RuntimeError (เจอ 2026-10-17) ซึ่งใน prod = ปฏิเสธทุก request
# จึงเก็บแยกตาม loop
_clients: dict[int, aioredis.Redis] = {}


def _redis() -> aioredis.Redis:
    loop_id = id(asyncio.get_running_loop())
    client = _clients.get(loop_id)
    if client is None:
        client = _clients[loop_id] = aioredis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
    return client


async def allow(bucket: str, ip: str, limit: int, window_s: int = 60) -> bool:
    key = f"rl:{bucket}:{ip}:{int(time.time() // window_s)}"
    try:
        r = _redis()
        n = await r.incr(key)
        if n == 1:
            await r.expire(key, window_s)
        return n <= limit
    except Exception as e:  # noqa: BLE001
        dev = get_settings().is_dev
        log.warning("rate limit store unavailable (%s) -> %s", type(e).__name__, "allow (dev)" if dev else "deny (prod)")
        return dev
