# AGENT.md — operating manual for coding agents

This file is for AI coding agents (and humans pretending to be one) working on Atelier. It tells you **how to work** in this repo. For **what we're building**, read [README.md](README.md) first.

---

## Read order on first contact

1. [README.md](README.md) — mission, phase plan, stack, anti-goals. **Required.**
2. [docs/invariants.md](docs/invariants.md) — the 7 rules that must always hold. **Required.**
3. [docs/state-machines.md](docs/state-machines.md) — order state machine and allowed transitions. **Required.**
4. [docs/domain.md](docs/domain.md) — every entity, every column. Skim once; refer back when modifying models.
5. The phase you're currently on (README §Phase details).

Do not start coding until you have read 1–3. They are not long.

---

## Operating mode — short version

Long version in README §Operating principles. The condensed rules:

| Category | Rule |
|---|---|
| **Decide alone** | Internal module split, mapper style, migration message, React component layout, query keys, test fixtures, commit messages within Conventional Commits. |
| **Ask first** | Stripe account/keys, anything that moves money (even test mode), license, email provider, multi-currency, KYC mode, hosting/payment provider, new top-level services. |
| **Confirm before executing** | Schema drops/renames in prod, manual writes to audit log / payment ledger / order state, force-push or rewriting `main`, **any Stripe charge/capture/refund/transfer in any mode**. |

When uncertain about money, audit log, or multi-tenancy: **stop and ask**.

---

## Workspace setup

```bash
# Backend
cd apps/api
uv venv && uv sync                        # creates .venv, installs deps from pyproject.toml + uv.lock

# Infra
just dev-up                                # Postgres 16 + Redis 7 + RabbitMQ 3.13
just api-migrate                           # apply Alembic migrations

# Run
just api-dev                               # uvicorn --reload on :8004

# Quality gates (run before every commit)
just api-lint                              # ruff + black --check
just api-typecheck                         # mypy --strict
just api-test                              # pytest
```

The active Python is **3.12** (`apps/api/.venv/Scripts/python.exe` on Windows). The `VIRTUAL_ENV` env var may reference a system Python — `uv run` ignores it and uses the project venv. The warning is benign.

---

## Where things live

```
apps/api/atelier/
├── models/         # SQLAlchemy 2.0 typed mappers (Phase 1, stable)
├── settings.py     # pydantic-settings; one Settings() instance, imported as `from .settings import settings`
├── main.py         # FastAPI app (Phase 2+); middleware mounted here
├── deps.py         # FastAPI dependency factories (db session, current user, tenant) — Phase 2+
├── auth/           # Phase 3 — Argon2id, JWT, sessions
├── tenants/        # Phase 2 — middleware, RLS helpers
├── products/       # Phase 6
├── orders/         # Phase 5 — state transitions, idempotency
├── payments/       # Phase 5 — Stripe Payment Intents, refunds
├── stripe/         # Phase 4 — Connect onboarding, webhook handler
├── ai/             # Phase 7 — Claude Haiku
├── email/          # Phase 9 — Postmark via Celery
├── search/         # Phase 10+ — Elasticsearch indexer
├── audit/          # Phase 8 — append-only logger
├── celery_app.py   # Phase 9
└── tests/
```

Each subpackage owns:
- `router.py` — FastAPI router (mounted in `main.py`)
- `service.py` — business logic; service-layer functions take an `AsyncSession`
- `schemas.py` — Pydantic v2 request/response models
- `tests/` — co-located with the package

**Do not** put business logic in routers — routers parse and delegate. **Do not** import from `service.py` into models.

---

## Daily workflows

### Adding a new SQLAlchemy model

1. New file in `apps/api/atelier/models/<entity>.py`. Follow [`tenant.py`](apps/api/atelier/models/tenant.py) as the canonical example: `Mapped[...]` annotations, `mapped_column(...)`, explicit FK constraints, indices in `__table_args__`.
2. Add **`tenant_id`** column unless the entity is platform-scoped (only `audit_logs` may have `tenant_id` nullable — for platform events).
3. Export from `apps/api/atelier/models/__init__.py`.
4. Generate migration: `just api-migration "add <entity>"` (autogenerate; review the diff before committing).
5. Phase 2+: add the RLS policy in the same migration (`ALTER TABLE ... ENABLE ROW LEVEL SECURITY; CREATE POLICY ...`).

### Adding a migration

```bash
just api-migration "short description"   # alembic revision --autogenerate
```

Review the generated file in `apps/api/migrations/versions/`. Check:
- `tenant_id` columns are non-null on business tables.
- Indices are present on FKs and on any column you'll query by.
- No accidental drops or renames.
- Downgrade is sensible.

If autogenerate misses something (RLS, check constraints, triggers, `REVOKE`), edit the file manually.

### Adding a money-touching endpoint

Mandatory checklist (read [docs/invariants.md](docs/invariants.md) §5 first):

- [ ] Route declared in `IDEMPOTENT_ROUTES` set; middleware enforces `Idempotency-Key` header.
- [ ] Idempotency dedup via Redis `SET idem:<route>:<key> <body-hash> NX EX 86400`.
- [ ] Server recomputes totals from the DB — never trusts client-supplied prices.
- [ ] State transitions go through `transition()` from `models/order_state.py`.
- [ ] Every state change writes an `AuditLog` row in the same DB transaction.
- [ ] Tests: happy path, idempotent replay (key reused with same body → same response), conflict (key reused with different body → 409), missing key → 422.

### Adding a Stripe webhook handler

- Signature verify with `stripe.Webhook.construct_event(payload, sig, signing_secret)` **first**. Forged → 400, no further processing.
- Dedupe `event.id` via Redis SET (TTL 7 days) **before** any business logic.
- Heavy logic goes to Celery — the HTTP handler only verifies + enqueues.
- Tests: forged-signature → 400; replay → no double state change; unknown event type → 200 logged-and-ignored.

### Adding a Celery task

```python
# apps/api/atelier/<package>/tasks.py
from atelier.celery_app import celery_app

@celery_app.task(
    name="atelier.<package>.<verb>",
    bind=True,
    autoretry_for=(httpx.HTTPError, ConnectionError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def <verb>(self, *args) -> None:
    ...
```

Route the task to the right queue in `celery_app.py`'s `task_routes`. Tests use `CELERY_TASK_ALWAYS_EAGER=True`.

### Adding an endpoint that reads tenant-scoped data

**Never** filter by `tenant_id` in WHERE clauses — RLS does that. Just write the query as if the tenant didn't exist:

```python
# WRONG — defeats the purpose of RLS
products = await session.scalars(select(Product).where(Product.tenant_id == tenant.id))

# RIGHT — RLS filters via app.tenant_id session variable
products = await session.scalars(select(Product))
```

If you find yourself wanting to filter manually, you are using the wrong DB session (probably the migrations session). Fix the session, not the query.

---

## Standing rules — local dev port allocation

The author runs several projects in parallel and the framework defaults collide.
**Atelier uses default +4 on every service.** Don't reset these to the framework
defaults, and give any newly added service a +4 port too.

| Service        | Default | Atelier uses |
|----------------|---------|--------------|
| Postgres       | 5432    | **5436**     |
| Redis          | 6379    | **6383**     |
| RabbitMQ       | 5672    | **5676**     |
| RabbitMQ admin | 15672   | **15676**    |
| API (uvicorn)  | 8000    | **8004**     |
| Storefront     | 5173    | **5177**     |
| Dashboard      | 5174    | **5178**     |

Everywhere these appear must agree: `infra/compose/docker-compose.dev.yml`,
`apps/api/.env.example`, `apps/api/atelier/settings.py` defaults,
`apps/api/alembic.ini`, `apps/api/atelier/tests/conftest.py`, `justfile`,
both `apps/web/*/package.json` dev scripts, both `apps/web/*/vite.config.ts`
proxy targets, `apps/web/e2e/playwright.config.ts`,
`apps/web/e2e/tests/purchase-flow.spec.ts`, `.github/workflows/ci.yml`, and the
README ports table.

Container-internal ports stay at their defaults — the prod stack and the Caddy
edge reach `postgres:5432`, `redis:6379` and `atelier-prod-api:8000` over the
compose network, where nothing can clash. Never publish a dev service on its
default port: `docker start` skips a conflicting publish instead of failing, so
the stack reports healthy while `localhost` routes at another project's database.

## Conventions

### Commit messages

Conventional Commits, lowercase scope:

```text
feat(auth): add password reset token endpoint
fix(payments): idempotency key collision returns 409 not 500
chore(deps): bump stripe 14 → 15
docs(invariants): clarify rule 3 around soft-holds
test(orders): add concurrent-checkout property test
refactor(tenants): extract subdomain parse into helper
```

The first commit (root) is `First commit`. After that, Conventional Commits.

### Code style

- **Python**: ruff + black + mypy --strict. The pre-commit hook gates every commit.
- **Type annotations are required.** `Any` requires a `# type: ignore[...]` with a real reason.
- **No comments** explaining what the code does — explain *why* only when non-obvious.
- **No docstrings on trivial functions.** Public service-layer functions get a one-liner.
- **Error handling**: raise specific exceptions; let FastAPI exception handlers translate to HTTP. Don't swallow.
- **Logging**: `structlog`; include `request_id`, `tenant_id`, `user_id` as bound context.

### Naming

- Money columns: `<name>_minor` (integers in the currency's minor unit; cents for USD/EUR).
- Timestamps: `_at` suffix and `DateTime(timezone=True)`.
- Foreign keys: `<entity>_id`.
- Booleans: `is_*` or `has_*` or `<verb>_enabled`.

---

## Stripe safety rules (non-negotiable)

1. **Never commit live keys.** Pre-commit blocks `sk_live_*`. The repo's `.env` is gitignored.
2. **Test mode only**, until the user signs the acceptance form for `STRIPE_MODE=live`.
3. **Always ask** before triggering any Stripe call that moves money — even in test mode the user wants to be in control of test-data state.
4. Stripe webhook signing secrets live in env. Never log them.
5. PII redaction: customer email, address, payment-method last4 must never appear in logs.
6. Application fee is computed server-side from `order.total_minor`. Never trust a client-supplied fee.

---

## Pre-flight checklist before any commit

```bash
just api-lint && just api-typecheck && just api-test
```

If any of these fail, **do not commit**. Fix the underlying problem; do not bypass hooks (`--no-verify` is forbidden unless the user explicitly asks).

Additionally, before committing money-touching code:
- [ ] Idempotency-Key tested.
- [ ] Audit log entry written.
- [ ] No Stripe live key, no real card number, no real email anywhere in the diff.

Before committing schema changes:
- [ ] Migration is reversible (`downgrade()` works).
- [ ] No data loss on existing tables.
- [ ] RLS policies updated for new tables.

---

## Forbidden actions

- Bypassing pre-commit hooks (`--no-verify`).
- Force-pushing or rewriting commits on `main` without explicit user instruction.
- Committing secrets, real customer data, or live Stripe keys.
- Manual `UPDATE`/`DELETE` against `audit_logs` (DB will block it anyway).
- Adding `tenant_id` filters manually in service code — that's RLS's job (see Phase 2 doc).
- Auto-publishing AI-generated marketing copy without artisan review.
- Trusting client-supplied prices, totals, or application fees.
- Synchronous heavy work inside a webhook HTTP handler.
- Logging PII or secrets.

---

## When in doubt — ask

Especially when the question concerns:

- Money movement (test or real).
- Multi-tenancy boundary breaches.
- Schema changes that require data migration.
- Anything that changes the audit-log shape.
- Adding a new payment provider, email provider, or AI provider.
- Going from test mode to live mode.

Otherwise, decide alone (see [README §Operating principles](README.md#operating-principles)) and proceed.
