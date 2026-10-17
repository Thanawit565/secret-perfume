"""ค่า production ที่ผิดต้องทำให้เซิร์ฟเวอร์ไม่ยอมเปิด (M6)"""
from app.config import Settings

GOOD = dict(ENV="prod", DATABASE_URL="postgresql://x", GEMINI_API_KEY="k", JWT_SECRET="s" * 40,
            ALLOWED_ORIGIN="https://secret-perfume.pages.dev", REDIS_URL="rediss://default:x@y.upstash.io:6379",
            LLM_MODEL_PRIMARY="m", EMBEDDING_MODEL="e", MIGRATOR_DATABASE_URL="")


def s(**over):
    return Settings(_env_file=None, **{**GOOD, **over})


def test_good_prod_config_has_no_problems():
    assert s().prod_problems() == []


def test_bad_prod_configs_are_caught():
    assert any("MIGRATOR" in p for p in s(MIGRATOR_DATABASE_URL="postgresql://owner").prod_problems())
    assert any("JWT_SECRET" in p for p in s(JWT_SECRET="short").prod_problems())
    assert any("ALLOWED_ORIGIN" in p for p in s(ALLOWED_ORIGIN="http://localhost:4321").prod_problems())
    assert any("REDIS_URL" in p for p in s(REDIS_URL="redis://localhost:6379").prod_problems())
    assert any("REDIS_URL" in p for p in s(REDIS_URL="redis://default:x@y.upstash.io:6379").prod_problems())  # ตัด --tls ทิ้ง
    assert any("REDIS_URL" in p for p in s(REDIS_URL="https://y.upstash.io").prod_problems())
    assert any("GEMINI_API_KEY" in p for p in s(GEMINI_API_KEY="").prod_problems())


def test_pasted_whitespace_is_stripped_and_inner_control_chars_caught():
    assert s(GEMINI_API_KEY="AQ.key123\n").GEMINI_API_KEY == "AQ.key123"
    assert s(GEMINI_API_KEY="  AQ.key123\t\r\n").prod_problems() == []
    assert any("GEMINI_API_KEY" in p for p in s(GEMINI_API_KEY="AQ.key\n123").prod_problems())


def test_worker_runs_in_api_process_on_prod_by_default():
    assert s().worker_in_api is True  # Render RAM 512 MB: process เดียว
    assert s(ENV="dev").worker_in_api is False  # dev รัน arq แยกเหมือนเดิม
    assert s(WORKER_IN_API=False).worker_in_api is False


def test_password_hasher_uses_low_memory_params_and_rehashes_old():
    from argon2 import PasswordHasher

    from app.auth import _hasher, hash_password
    assert _hasher.memory_cost <= 19456
    old = PasswordHasher().hash("x" * 20)  # ค่าเริ่มต้นเดิม 64 MiB
    assert _hasher.check_needs_rehash(old) and not _hasher.check_needs_rehash(hash_password("x" * 20))
    _hasher.verify(old, "x" * 20)  # hash เดิมยังล็อกอินได้


def test_dev_is_not_checked():
    assert s(ENV="dev", JWT_SECRET="").prod_problems() == []
