"""ค่าร่วมของเทสต์

rate limit: เทสต์ทั่วไปยิง API ถี่กว่าคนจริง -> ปิดไว้ (ไม่งั้นได้ 429 สุ่มตามลำดับเทสต์)
เทสต์ที่ต้องการตัวจริงให้ติด @pytest.mark.real_ratelimit (เช่น tests/test_ratelimit.py)
"""
import pytest

ROUTERS_USING_ALLOW = ("app.routers.chat", "app.routers.orders", "app.routers.ingredients", "app.routers.admin",
                       "app.routers.privacy")


def pytest_configure(config):
    config.addinivalue_line("markers", "real_ratelimit: ใช้ rate limit จริง (ต้องเปิด Redis)")


@pytest.fixture(autouse=True)
def _no_rate_limit(request, monkeypatch):
    if request.node.get_closest_marker("real_ratelimit"):
        return

    async def always(*a, **k):
        return True

    import importlib

    for name in ROUTERS_USING_ALLOW:
        monkeypatch.setattr(importlib.import_module(name), "allow", always)
