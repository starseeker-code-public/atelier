import asyncio

import kombu
from fastapi import FastAPI, Response
from sqlalchemy import text

from .ai.router import router as ai_router
from .audit.router import router as audit_router
from .auth.csrf import csrf_middleware
from .auth.router import router as auth_router
from .db import engine
from .headers import security_headers_middleware
from .logging import setup_logging
from .orders.router import router as orders_router
from .products.dashboard_router import router as dashboard_catalog_router
from .products.router import router as products_router
from .redis import redis
from .settings import settings
from .stripe.router import router as stripe_router
from .tenants.middleware import tenant_middleware
from .tenants.router import router as tenants_router


def _validate_production_config() -> None:
    """Fail at BOOT, not on the first request, when production is misconfigured."""
    if settings.environment != "production":
        return
    if settings.secret_key in ("", "change-me-in-production"):
        raise RuntimeError("SECRET_KEY must be set to a real secret in production")
    if settings.stripe_fake:
        raise RuntimeError("STRIPE_FAKE must never be enabled in production")


def create_app() -> FastAPI:
    setup_logging()
    _validate_production_config()
    app = FastAPI(title="Atelier API", version="0.1.0")
    # middleware runs in reverse registration order: headers wrap everything,
    # then tenant resolution, then CSRF (which needs nothing from the others)
    app.middleware("http")(csrf_middleware)
    app.middleware("http")(tenant_middleware)
    app.middleware("http")(security_headers_middleware)
    app.include_router(auth_router)
    app.include_router(tenants_router)
    app.include_router(products_router)
    app.include_router(dashboard_catalog_router)
    app.include_router(ai_router)
    app.include_router(audit_router)
    app.include_router(orders_router)
    app.include_router(stripe_router)

    @app.get("/healthz")
    async def healthz(response: Response) -> dict[str, str]:
        """Comprehensive dependency report (brief §17 DoD). Infrastructure is
        probed live; external providers report configuration presence only —
        a health probe must never spend money or burn rate limits."""
        checks: dict[str, str] = {}
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:  # noqa: BLE001
            checks["database"] = "error"
        try:
            await redis.ping()
            checks["redis"] = "ok"
        except Exception:  # noqa: BLE001
            checks["redis"] = "error"
        try:

            def _rabbit_ping() -> None:
                connection = kombu.Connection(settings.rabbitmq_url, connect_timeout=2)
                try:
                    connection.connect()
                finally:
                    connection.release()

            await asyncio.to_thread(_rabbit_ping)
            checks["rabbitmq"] = "ok"
        except Exception:  # noqa: BLE001
            checks["rabbitmq"] = "error"
        checks["stripe"] = "configured" if settings.stripe_secret_key else "unconfigured"
        checks["postmark"] = (
            "configured"
            if (settings.email_backend == "console" or settings.postmark_server_token)
            else "unconfigured"
        )
        checks["anthropic"] = (
            "configured"
            if (not settings.ai_enabled or settings.anthropic_api_key)
            else "unconfigured"
        )

        healthy = all(value != "error" for value in checks.values())
        response.status_code = 200 if healthy else 503
        return {"status": "ok" if healthy else "degraded", **checks}

    return app


app = create_app()
