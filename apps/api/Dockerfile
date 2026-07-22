# atelier-api — FastAPI + Celery (same image, different commands)
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

COPY alembic.ini ./
COPY migrations ./migrations
COPY atelier ./atelier
RUN uv sync --frozen --no-dev

RUN useradd --system --no-create-home atelier
USER atelier

EXPOSE 8000
ENV PATH="/app/.venv/bin:${PATH}"
# venv binaries directly (uv would want a cache dir the runtime user lacks).
# --proxy-headers + forwarded-allow-ips: real client IPs from the atelier-edge
# proxy (rate limits + audit rows key on them)
CMD ["uvicorn", "atelier.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
