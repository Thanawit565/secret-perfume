"""ตัวช่วยเทสต์

audit_log ลบไม่ได้ด้วย role ของแอป (migration 004) -> การเก็บกวาดข้อมูลทดสอบใน audit_log/admin_users ใช้ role migrator
"""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


@contextmanager
def migrator():
    url = get_settings().migrator_url
    with psycopg.connect(url, row_factory=dict_row) as conn:
        yield conn


def delete_admins(ids: list[int]) -> None:
    with migrator() as c:
        c.execute("UPDATE handoff_requests SET assigned_to = NULL WHERE assigned_to = ANY(%s)", (ids,))
        c.execute("UPDATE privacy_requests SET identity_verified_by = NULL WHERE identity_verified_by = ANY(%s)", (ids,))
        c.execute("DELETE FROM audit_log WHERE actor_id = ANY(%s)", (ids,))
        c.execute("DELETE FROM admin_users WHERE id = ANY(%s)", (ids,))
