# Atelier — cross-stack task runner (requires: https://github.com/casey/just)

default:
    just --list

# ── Backend ───────────────────────────────────────────────────────────────────

api-install:
    cd apps/api && uv sync --all-extras   # dev tooling is an extra; matches CI

api-dev:
    cd apps/api && uv run uvicorn atelier.main:app --reload --host 0.0.0.0 --port 8004

api-test:
    cd apps/api && uv run pytest -v

api-lint:
    cd apps/api && uv run ruff check atelier/ && uv run black --check atelier/

api-typecheck:
    cd apps/api && uv run mypy --strict atelier/

api-migrate:
    cd apps/api && uv run alembic upgrade head

api-migration name:
    cd apps/api && uv run alembic revision --autogenerate -m "{{name}}"

worker:
    cd apps/api && uv run celery -A atelier.celery_app worker -Q default,email,ai,stripe --loglevel INFO

beat:
    cd apps/api && uv run celery -A atelier.celery_app beat --loglevel INFO

# ── Infra ─────────────────────────────────────────────────────────────────────

dev-up:
    docker compose -f infra/compose/docker-compose.dev.yml up -d

dev-down:
    docker compose -f infra/compose/docker-compose.dev.yml down

dev-logs:
    docker compose -f infra/compose/docker-compose.dev.yml logs -f

# ── Full stack ────────────────────────────────────────────────────────────────

dev: dev-up api-dev
