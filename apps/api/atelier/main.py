from fastapi import FastAPI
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
from .stripe.router import router as stripe_router
from .tenants.middleware import tenant_middleware
from .tenants.router import router as tenants_router


def create_app() -> FastAPI:
    setup_logging()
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
    async def healthz() -> dict[str, str]:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
