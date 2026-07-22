"""Test bootstrap.

Environment overrides MUST happen before any ``atelier.*`` import — settings
are read at import time. Tests run against a dedicated ``atelier_test``
database (created fresh per session, migrated with the real Alembic chain, so
RLS policies and grants are exactly production-shaped).
"""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parents[2]
# Override to run concurrent suites (e.g. review tooling) without clobbering
# each other's database: ATELIER_TEST_DB=atelier_review uv run pytest
TEST_DB = os.environ.get("ATELIER_TEST_DB", "atelier_test")
PG_HOST = os.environ.get("TEST_PG_HOST", "localhost:5432")
APP_URL = f"postgresql+asyncpg://atelier_app:atelier_app@{PG_HOST}/{TEST_DB}"
ADMIN_URL = f"postgresql+asyncpg://atelier:atelier@{PG_HOST}/{TEST_DB}"

os.environ["DATABASE_URL"] = APP_URL
os.environ["DATABASE_ADMIN_URL"] = ADMIN_URL
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["ENVIRONMENT"] = "test"
# Isolated test Redis DB, flushed at session start. Override the DB index to
# run concurrent suites: ATELIER_TEST_REDIS_DB=8 uv run pytest
os.environ["REDIS_URL"] = (
    f"redis://localhost:6379/{os.environ.get('ATELIER_TEST_REDIS_DB', '9')}"
)
# Every HTTP test shares one client IP; keep signup buckets out of the way.
# Rate-limit tests tighten these via monkeypatch.
os.environ["SIGNUP_RATE_CAPACITY"] = "10000"
# Webhook signature tests compute real HMACs with this secret. NOT a live secret.
os.environ["STRIPE_WEBHOOK_SIGNING_SECRET"] = "whsec_test_secret_for_unit_tests"


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    """Create a fresh test DB and run the full migration chain against it."""

    async def prep() -> None:
        import asyncpg

        conn = await asyncpg.connect(f"postgresql://atelier:atelier@{PG_HOST}/postgres")
        try:
            await conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
            await conn.execute(f"CREATE DATABASE {TEST_DB}")
        finally:
            await conn.close()

    asyncio.run(prep())
    result = subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"],
        cwd=API_DIR,
        env={**os.environ, "DATABASE_URL": ADMIN_URL},
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"alembic upgrade failed:\n{result.stdout}\n{result.stderr}")


@pytest.fixture(scope="session", autouse=True)
async def _flush_test_redis(_database: None) -> None:
    from atelier.redis import redis

    await redis.flushdb()


@pytest.fixture(autouse=True)
def _clear_email_outbox() -> None:
    from atelier.email.backend import ConsoleEmailBackend

    ConsoleEmailBackend.outbox.clear()


@pytest.fixture
def fake_payments(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Replace the Stripe payment seams; count calls."""
    import uuid as _uuid

    from atelier.stripe import service as stripe_service
    from atelier.stripe.service import PaymentIntentRef

    calls = {"create_pi": 0, "cancel_pi": 0, "refund": 0}

    def fake_create_pi(
        *,
        amount_minor: int,
        currency: str,
        application_fee_minor: int,
        destination_account_id: str,
        order_id: str,
        tenant_id: str,
    ) -> PaymentIntentRef:
        calls["create_pi"] += 1
        return PaymentIntentRef(
            payment_intent_id=f"pi_{order_id.replace('-', '')[:20]}",
            client_secret=f"cs_test_{_uuid.uuid4().hex}",
        )

    def fake_cancel_pi(payment_intent_id: str) -> None:
        calls["cancel_pi"] += 1

    def fake_refund(*, payment_intent_id: str, order_id: str) -> str:
        calls["refund"] += 1
        return f"re_{_uuid.uuid4().hex[:16]}"

    monkeypatch.setattr(stripe_service, "_create_payment_intent_sync", fake_create_pi)
    monkeypatch.setattr(stripe_service, "_cancel_payment_intent_sync", fake_cancel_pi)
    monkeypatch.setattr(stripe_service, "_create_refund_sync", fake_refund)
    return calls


@pytest.fixture(autouse=True)
async def _reset_rate_limit_buckets() -> None:
    """Every HTTP test shares one client IP, so token buckets leak between
    tests (a drained signup bucket refills at capacity/period — a timing
    race for every later signup). Fresh buckets per test keep it deterministic."""
    from atelier.redis import redis

    keys = [key async for key in redis.scan_iter("rl:*")]
    if keys:
        await redis.delete(*keys)
