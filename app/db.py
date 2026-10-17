"""การเชื่อมต่อฐานข้อมูลของแอป (role app_runtime เท่านั้น)

M1: เปิด connection ต่อ request (Neon ตื่นเองเมื่อมีคำขอ) — ถ้าช้าค่อยเปลี่ยนเป็น pool
"""
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


@contextmanager
def connect() -> Iterator[psycopg.Connection]:
    with psycopg.connect(get_settings().DATABASE_URL.strip(), row_factory=dict_row, connect_timeout=15) as conn:
        yield conn


def get_conn() -> Iterator[psycopg.Connection]:
    """FastAPI dependency"""
    with connect() as conn:
        yield conn
