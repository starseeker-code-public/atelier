# Atelier

> A multi-tenant SaaS for independent artisans — potters, woodworkers, jewelers, illustrators — to sell their work online.

Each tenant gets a subdomain (`<tenant>.atelier.<domain>`), a branded storefront, Stripe-Connect-powered marketplace payments (artisan paid directly; Atelier takes a 5% application fee), inventory and variant management built for one-of-a-kind and made-to-order goods, and optional Claude-generated marketing copy.

**Opinionated for low-volume, made-to-order artisan commerce — not a Shopify clone.** Simplifying assumptions: one currency per tenant, one shipping option per tenant initially, no enterprise plans, no thousand-SKU inventories.

This is also the author's deep backend learning project. It deliberately exercises idempotency, audit logs, signed webhooks, retries, refunds, multi-tenant Row Level Security, OWASP defense in depth, and Stripe Connect's marketplace model.

> **Coding agents**: read [AGENT.md](AGENT.md) — it tells you how to work in this repo. This README tells you what we're building.

---

## Table of contents

1. [Quick start](#quick-start)
2. [Status & phase plan](#status--phase-plan)
3. [Phase details](#phase-details)
4. [Stack](#stack)
5. [Repository layout](#repository-layout)
6. [Operating principles](#operating-principles)
7. [Cross-cutting concerns](#cross-cutting-concerns)
8. [Anti-goals](#anti-goals)
9. [Definition of done](#definition-of-done)
10. [Deferred & manual work](#deferred--manual-work)
11. [Open decisions](#open-decisions)
12. [License](#license)
13. [Provenance & references](#provenance--references)

---

## Quick start

```bash
# 1. Boot infrastructure (Postgres 16, Redis 7, RabbitMQ 3.13)
#    Atelier uses default+4 on every service, so the stack coexists with the
#    other projects on this machine. See "Local dev ports" below.
just dev-up

# 2. Install backend deps and apply migrations
cd apps/api
uv venv && uv sync
uv run alembic upgrade head

# 3. Run the API + background workers
just api-dev            # uvicorn atelier.main:app --reload
just worker             # celery worker (email/ai/stripe queues)
just beat               # celery beat (scheduled jobs)

# 4. Run the frontends (npm workspaces from the repo root)
npm install
npm run dev -w @atelier/storefront   # http://<tenant>.atelier.localhost:5177
npm run dev -w @atelier/dashboard    # http://atelier.localhost:5178
npm run e2e                          # full-stack Playwright suite
```

### Local dev ports — every service is default +4

The author runs several projects in parallel; Atelier uses default +4 on every
service so it's obvious in `docker ps` which port belongs to which app.

| Service        | Default | This project uses | URL                                    |
|----------------|---------|-------------------|----------------------------------------|
| Postgres       | 5432    | **5436**          | `postgresql://…@localhost:5436/atelier` |
| Redis          | 6379    | **6383**          | `redis://localhost:6383/0`             |
| RabbitMQ       | 5672    | **5676**          | `amqp://…@localhost:5676//`            |
| RabbitMQ admin | 15672   | **15676**         | <http://localhost:15676>               |
| API            | 8000    | **8004**          | <http://localhost:8004>                |
| Storefront     | 5173    | **5177**          | `http://<tenant>.atelier.localhost:5177` |
| Dashboard      | 5174    | **5178**          | <http://atelier.localhost:5178>        |

Container-internal ports are untouched: the prod stack and the Caddy edge talk
to `postgres:5432`, `redis:6379` and `atelier-prod-api:8000` over the compose
network, where nothing can clash. CI publishes the same offsets as local so
`TEST_PG_HOST` and friends need no per-environment overrides.

Never publish on a service default. Docker Desktop does not fail loudly on a
conflict: `docker compose up` errors only the first time, and a subsequent
`docker start` brings the container up **with the port publish silently
skipped**. The stack then looks healthy while `localhost` routes at whatever
other project owns the default port — including, for Postgres, migrations
running against the wrong database.

Copy [`apps/api/.env.example`](apps/api/.env.example) to `apps/api/.env` and fill in Stripe test keys, Anthropic key, Postmark token, and a 32-byte `SECRET_KEY`. **Never commit live Stripe keys** — the pre-commit hook blocks `sk_live_*`.

---

## Status & phase plan

> **V1 + V2 complete.** All 12 phases are implemented, tested (79 backend tests, 18
> frontend tests, 3 Playwright e2e specs), reviewed, and committed. Remaining before
> real traffic: supply Stripe test keys, run the deploy (Phase 12 artifacts are ready),
> and the operational follow-ups listed in docs/owasp.md. V3 stretch items
> (Elasticsearch search, analytics, abandoned-cart emails) are not started.

| # | Phase | Goal | Effort | Status |
|---|---|---|---|---|
| 1 | Domain modeling | Entity model + state machines + invariants doc + Alembic skeleton | 1 weekend | ✅ Done |
| 2 | Multi-tenancy | Subdomain routing + Postgres RLS + `tenant_id` on every model | 1 weekend |  ✅ Done |
| 3 | Auth | Argon2id, email verification, sessions (storefront) + JWT (dashboard) | 1 weekend |  ✅ Done |
| 4 | Stripe Connect | Express onboarding + first artisan flow | 1–2 weekends |  ✅ Done |
| 5 | Cart & checkout | Idempotent endpoints + Payment Intents + webhooks | 1–2 weekends |  ✅ Done |
| 6 | Inventory | Variants, stock, oversell prevention | 1 weekend |  ✅ Done |
| 7 | AI marketing copy | Claude Haiku integration (3 variants + 3 SEO + 3 social) | 1 weekend |  ✅ Done |
| 8 | Audit logs | Append-only DB-enforced log for every money-touching and admin action | 1 weekend |  ✅ Done |
| 9 | Email pipeline | Postmark + Celery + RabbitMQ with retries | 1 weekend |  ✅ Done |
| 10 | Frontend | Storefront + dashboard + Stripe Elements + shared shadcn UI | 2 weekends |  ✅ Done |
| 11 | Hardening | Rate limit, CSRF, CSP/HSTS, secrets management | 1 weekend |  ✅ Done |
| 12 | Deploy | Hearth (primary) / Render (fallback) with backups + restore drill | 1 weekend |  ✅ Done |

**Stretch (V3)**: abandoned-cart recovery emails (AI subject lines), per-tenant analytics with materialized views, made-to-order workflow with explicit ship-date, Stripe Issuing for cash payouts.

---

## Phase details

### Phase 1 — domain modeling + state machines

Outcome: [`docs/domain.md`](docs/domain.md), [`docs/invariants.md`](docs/invariants.md), [`docs/state-machines.md`](docs/state-machines.md), and a SQLAlchemy mapper skeleton at [`apps/api/atelier/models/`](apps/api/atelier/models/). No business code beyond the mapper.

**Entities** (11): `Tenant`, `User`, `Product`, `Variant`, `Inventory`, `Order`, `OrderItem`, `Payment`, `ShippingLabel`, `AuditLog`, `StripeAccount`.

**Order state machine** (terminal states are `cancelled` and `refunded`):

```text
pending → paying → paid → fulfilling → shipped → refunded
            ↓        └→ refunded (pre-fulfillment)
        cancelled
```

Implemented in [`apps/api/atelier/models/order_state.py`](apps/api/atelier/models/order_state.py) as a Python `Enum` plus an `ALLOWED_TRANSITIONS` map and a `transition()` guard. Every state change writes a row to `audit_logs`.

**Seven invariants** (`docs/invariants.md`):

1. **Tenant isolation** — every business row carries `tenant_id`; Postgres RLS makes cross-tenant reads return zero rows by construction.
2. **Order totals immutable post-paid** — once `state = paid`, line items, prices, taxes, totals cannot be edited. Refunds are separate `Payment` rows.
3. **Inventory decrements on `paid`, not on cart** — V1 has no soft-hold; oversell is prevented by optimistic concurrency on `inventory.version`.
4. **Audit log append-only** — `UPDATE`/`DELETE` revoked at DB level.
5. **Idempotency** — every money-touching POST requires `Idempotency-Key` and dedupes via Redis (TTL 24 h).
6. **Webhook signature + replay protection** — Stripe webhooks signature-verified first, then deduplicated via Redis SET on `event.id` (TTL 7 days).
7. **Single currency per tenant** — V1 only; multi-currency requires explicit user approval.

**Definition of done** — see [Definition of done](#definition-of-done) below.

### Phase 2 — multi-tenancy + Postgres RLS

A middleware extracts the tenant from the subdomain; on every request, the DB session sets `app.tenant_id` as a Postgres session variable; row-level security policies on every business table filter on `current_setting('app.tenant_id')`. SQL injection of `tenant_id` is structurally impossible.

```python
@app.middleware("http")
async def tenant_middleware(request, call_next):
    host = request.headers.get("host", "")
    sub = host.split(".")[0]
    if sub in {"www", "atelier", "api"}:
        request.state.tenant = None        # platform itself
    else:
        async with db.session() as s:
            tenant = await s.scalar(select(Tenant).where(Tenant.slug == sub))
        if tenant is None:
            return JSONResponse({"error": "tenant_not_found"}, status_code=404)
        request.state.tenant = tenant
    return await call_next(request)
```

Policy template:

```sql
ALTER TABLE products ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON products
    USING (tenant_id::text = current_setting('app.tenant_id', true));
```

A separate `BYPASSRLS` Postgres role exists for migrations only — the application role never has it. Tests assert cross-tenant fuzz-style isolation. Doc: `docs/multi-tenancy.md`.

### Phase 3 — auth

Two surfaces, two auth shapes (chosen deliberately to learn both):

- **Storefront (customer)** — signed cookie, httpOnly + Secure + SameSite=Lax. Server-side session in Redis (`session:<token> → user_id`, TTL sliding).
- **Dashboard (artisan owner)** — JWT bearer: 15-min access + 30-day refresh (httpOnly cookie). Stateless verify.

Endpoints:

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/owner/signup` | Tenant signup; creates `Tenant` + owner `User`; sends verification email |
| POST | `/auth/owner/login` | Returns access + refresh tokens |
| POST | `/auth/owner/refresh` | Exchanges refresh for new access |
| POST | `/auth/customer/register` | Customer sign-up scoped to current tenant |
| POST | `/auth/customer/login` | Sets session cookie |
| POST | `/auth/verify` | Confirms email via token |
| POST | `/auth/password-reset/request` | Sends email |
| POST | `/auth/password-reset/confirm` | Sets new password |

Specifics: Argon2id (`time_cost=3, memory_cost=64MiB, parallelism=4`); JWT HS256 with `SECRET_KEY` (rotate via `kid` header + key map); email verification token = 32-byte URL-safe, Redis TTL 24 h; password reset = same shape, TTL 30 min. Rate limit: 5/15 min per (IP, email) on login; 10/hour per IP on signup. Tests assert no password material leaks into logs.

### Phase 4 — Stripe Connect (Express)

1. Owner clicks **Connect Stripe** in dashboard.
2. Backend: `stripe.Account.create(type="express", country=…, email=owner.email, capabilities={…})`; persists `stripe_account_id` on tenant.
3. Backend: `stripe.AccountLink.create(account=…, refresh_url=…, return_url=…, type="account_onboarding")`; returns URL.
4. Frontend redirects to the Stripe-hosted KYC.
5. After return: `GET /stripe/account/status` → backend retrieves account and reports `details_submitted`, `charges_enabled`, `payouts_enabled`.

Webhook handler at `POST /stripe/webhook`:
- Signature-verify with `stripe.Webhook.construct_event` (forged payloads → 400).
- Dedupe via Redis SET on `event.id` (TTL 7 days).
- Switch on event type: `account.updated`, `payment_intent.*`, `charge.refunded`.

`stripe.test_helpers` drives the flow in pytest fixtures.

### Phase 5 — cart, checkout, payment intents

| Method | Path | Idempotent? | Purpose |
|---|---|---|---|
| POST | `/cart` | yes | Create cart |
| POST | `/cart/items` | yes | Add item |
| DELETE | `/cart/items/{id}` | yes | Remove |
| POST | `/checkout` | yes | Convert cart → order, create Payment Intent; returns client secret |
| GET | `/orders/{id}` | n/a | Read order state |
| POST | `/orders/{id}/cancel` | yes | Customer cancels pre-payment |

Idempotency mechanism (every money-touching POST):

```text
Header: Idempotency-Key: <client-generated-uuid>
Server: redis.SET idem:<route>:<key> <sha256-of-body> NX EX 86400
  → key exists, hash matches  →  return cached response
  → key exists, hash differs  →  409
  → key absent                →  process and cache
```

Stripe direct charges with application fee:

```python
intent = stripe.PaymentIntent.create(
    amount=order.total_minor,
    currency=order.currency.lower(),
    application_fee_amount=int(order.total_minor * Decimal("0.05")),  # 5%
    transfer_data={"destination": tenant.stripe_account_id},
    metadata={"order_id": str(order.id), "tenant_id": str(tenant.id)},
    idempotency_key=f"pi:{order.id}",
)
```

`payment_intent.succeeded` webhook → lookup order via metadata, idempotently set `paid`, decrement inventory, append audit log, enqueue confirmation email. `payment_intent.payment_failed` → `pending` (retriable) or `cancelled` (final).

### Phase 6 — inventory + variants + oversell prevention

Variant attributes are `JSONB` (`{"size": "M", "color": "blue"}`); SKU unique per tenant. Inventory uses optimistic concurrency:

```sql
UPDATE inventory
SET stock_count = stock_count - :qty, version = version + 1
WHERE variant_id = :vid
  AND stock_count >= :qty
  AND version = :expected_version
RETURNING version;
```

Zero rows affected → 409 "out of stock or stale view". Client retries with a fresh read.

Tested via 10 simultaneous checkouts on a stock-1 variant: exactly one succeeds.

### Phase 7 — AI marketing copy (Claude Haiku)

Endpoint: `POST /products/{id}/marketing-copy`. Synchronous (the artisan is waiting). Model `claude-haiku-4-5-20251001`, multimodal (description + photo). Target cost ~$0.005 per call. Result cached in Redis 24 h keyed by product version. Cost is logged to an `ai_calls` table.

Output schema:

```json
{
  "marketing_variants": ["...", "...", "..."],
  "seo_titles": ["...", "...", "..."],
  "social_posts": ["...", "...", "..."]
}
```

Prompt constraints: variants 50–80 words, no superlatives, no inventing attributes or certifications. AI-generated copy is **never** auto-published — artisan reviews/edits/discards before publishing.

If `AI_ENABLED=false`, the dashboard button is hidden.

### Phase 8 — audit logs

`AuditLog` columns: `id, tenant_id, actor_user_id, action, target_type, target_id, before (JSONB), after (JSONB), ip, user_agent, request_id, created_at`.

DB-level enforcement: `REVOKE UPDATE, DELETE ON audit_logs FROM <app_role>`. Only `INSERT` and `SELECT`. Verified by a pytest fixture that attempts an UPDATE and asserts `ProgrammingError`.

Logged: every order state transition, every payment/refund/payout, every dashboard write, every Stripe webhook processed, every admin password reset, every Stripe Connect onboarding step.

Dashboard `/audit` view exposes filtering by date, actor, and action.

### Phase 9 — email pipeline (RabbitMQ + Celery + Postmark)

```python
celery_app = Celery(
    "atelier",
    broker="amqp://atelier:atelier@rabbitmq:5672//",
    backend="redis://redis:6379/1",
)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "atelier.email.*":  {"queue": "email"},
        "atelier.ai.*":     {"queue": "ai"},
        "atelier.stripe.*": {"queue": "stripe"},
    },
)
```

Tasks: `send_welcome`, `send_order_confirmation`, `send_shipping_update`, `send_refund`, `retry_webhook_processing`. Scheduled (Celery Beat): `expire_pending_orders` (every 15 min, marks `pending` orders > 24 h old as `cancelled`); `reconcile_inventory` (daily).

Postmark templates live in Postmark itself, identified by stream — Python code passes only template variables, never raw HTML. Retries: up to 5 with exponential backoff.

### Phase 10 — storefronts + dashboard frontend

Two React apps:

**Storefront** (`<tenant>.atelier.<domain>`): product browse with Elasticsearch-backed search (Phase 10 falls back to `tsvector`), product detail, cart drawer, checkout with `<PaymentElement />`, customer account (orders, addresses, password reset), per-tenant theme tokens via CSS variables driven from `Tenant.branding`.

**Dashboard** (`dashboard.atelier.<domain>`): onboarding (Stripe Connect status), product CRUD with AI copy button, order management list + detail, inventory management, audit log view, tenant settings (branding, currency, shipping).

Shared `apps/packages/ui/` exposes shadcn-customized components in Storybook 8; both apps import from it.

### Phase 11 — hardening

- Tighter rate limits on `/auth/*`, signup, password reset.
- CSRF: SameSite=Lax + `X-CSRF-Token` double-submit on state-changing dashboard POSTs.
- CSP: strict, no `unsafe-inline`, `js.stripe.com` allow-listed. Roll out report-only first, then enforce after a clean week.
- HSTS: 1 year + preload.
- Headers: `X-Frame-Options DENY`, `X-Content-Type-Options nosniff`, `Referrer-Policy strict-origin-when-cross-origin`, minimal `Permissions-Policy`.
- Secrets: env-only; pre-commit `gitleaks`; custom regex blocks `sk_live_*`; `git secrets --scan` in CI.
- OWASP Top 10 audit in `docs/owasp.md` — each item explicitly addressed or risk-accepted.

### Phase 12 — deploy

Compose stack: api, dashboard (static), storefront (static or SSR), postgres, redis, rabbitmq, celery worker, celery beat, elasticsearch. Caddy reverse proxy with a `*.atelier.<domain>` wildcard cert via Cloudflare DNS-01.

Backups: nightly `pg_dump` into restic-backed storage; restore drill verified. Health endpoint reports each dependency (db, redis, rabbitmq, stripe, postmark, anthropic). Stripe stays in **test mode** until the user explicitly flips `STRIPE_MODE=live` and signs the audit-log-clean acceptance form.

---

## Stack

### Backend
Python 3.12+, **FastAPI 0.115+**, **SQLAlchemy 2.0 async** (2.0 typed mapper style), **Alembic 1.13+**, **PostgreSQL 16+**, **Redis 7.x** (rate limit, cache, idempotency), **RabbitMQ 3.13+** (durable broker), **Celery 5.4+ with Beat** (transactional email, AI generation, webhook retries, scheduled sweeps), **Elasticsearch 8.x** (full-text + faceted browse), **Stripe Python SDK ≥10**, **Anthropic Python SDK** (Haiku for marketing copy), **postmarker** (or `httpx` direct) for Postmark, **argon2-cffi**, **pyjwt**, **pydantic v2** + **pydantic-settings**, **structlog**, **opentelemetry-instrumentation-fastapi**, **httpx** with retry + timeout for outbound (Stripe, Anthropic, Postmark).

### Frontend
**React 19**, **TypeScript 5.5+ strict**, **Vite 6**, **Tailwind CSS v4** + **shadcn/ui**, **TanStack Router / Query / Table**, **react-hook-form + zod**, **Stripe Elements** + `@stripe/stripe-js`, **Recharts** (per-tenant analytics), **Storybook 8+**.

### Tooling
**uv** (Python deps), **ruff + mypy --strict + black**, **eslint 9 (flat) + prettier 3**, **pytest + pytest-asyncio + pytest-postgresql**, **vitest** + **playwright 1.45+** (full-stack e2e through Stripe test mode), **just** (cross-stack tasks).

### Infra
**Docker + Compose v2**, **Caddy** (TLS + reverse proxy), **Hearth (P1)** primary deploy target, **Render** fallback.

---

## Repository layout

```text
atelier/
├── README.md                       ← human-facing: what we're building
├── AGENT.md                        ← agent-facing: how to work on it
├── LICENSE                         ← AGPLv3
├── justfile                        ← cross-stack task runner
├── .pre-commit-config.yaml
├── apps/
│   ├── api/
│   │   ├── pyproject.toml
│   │   ├── alembic.ini
│   │   ├── migrations/
│   │   │   └── versions/eff57e6c7696_initial_schema.py
│   │   ├── atelier/
│   │   │   ├── main.py             (Phase 2+)
│   │   │   ├── settings.py
│   │   │   ├── deps.py             (Phase 2+)
│   │   │   ├── models/             ← Phase 1 mappers
│   │   │   ├── auth/               (Phase 3)
│   │   │   ├── tenants/            (Phase 2)
│   │   │   ├── products/           (Phase 6)
│   │   │   ├── orders/             (Phase 5)
│   │   │   ├── payments/           (Phase 5)
│   │   │   ├── audit/              (Phase 8)
│   │   │   ├── ai/                 (Phase 7)
│   │   │   ├── email/              (Phase 9)
│   │   │   ├── stripe/             (Phase 4)
│   │   │   ├── search/             (Phase 10+)
│   │   │   ├── celery_app.py       (Phase 9)
│   │   │   └── tests/
│   │   └── .env.example
│   ├── web/
│   │   ├── dashboard/              (Phase 10)
│   │   └── storefront/             (Phase 10)
│   └── packages/
│       ├── ui/                     ← shared shadcn-customized components
│       └── api-types/              ← generated from OpenAPI
├── infra/
│   ├── compose/
│   │   ├── docker-compose.dev.yml
│   │   └── docker-compose.prod.yml (Phase 12)
│   ├── seed/
│   └── runbooks/
├── docs/
│   ├── domain.md
│   ├── invariants.md
│   ├── state-machines.md
│   ├── multi-tenancy.md            (Phase 2)
│   ├── security.md                 (Phase 11)
│   ├── owasp.md                    (Phase 11)
│   └── ai-prompts.md               (Phase 7)
└── .github/workflows/
```

---

## Operating principles

These rules govern any agent or contributor working in this repo.

### Decide alone, no ask

- Internal Python module split within `apps/api/`.
- SQLAlchemy mapper styles (Core vs Mapped — agent's call within 2.0 idioms).
- Alembic migration message wording.
- Internal React component organization within `dashboard` and `storefront`.
- TanStack Query cache keys, stale times, prefetch strategies.
- Test fixtures and factory shapes.
- Commit messages within Conventional Commits.

### Ask first

- **Stripe account & keys** — user supplies test-mode keys; agent never creates the account; agent never commits a live key.
- Anything that moves money (test or real).
- License changes.
- Choice between Postmark (current), SendGrid, or Resend.
- Multi-currency support — out of V1 scope.
- KYC flow: Stripe Express (default) vs Standard.
- Long-term direction changes: hosting provider, payment provider, expensive-to-migrate schema choices.
- New top-level services.

### Confirm destructive actions before executing

- Schema migrations that drop or rename columns when production data exists.
- Manual writes to the audit log, payment ledger, or order state.
- Force-pushing or rewriting commits on `main`.
- Any Stripe API call that would charge, capture, refund, or transfer — **even in test mode**.

---

## Cross-cutting concerns

### Testing
Backend: pytest + pytest-asyncio + factory-boy + pytest-postgresql. Stripe mocked via `respx` for unit tests; end-to-end uses Stripe test mode. Celery tasks tested with `CELERY_TASK_ALWAYS_EAGER` for unit; real broker for e2e. Frontend: vitest + MSW. E2E: Playwright + Stripe test mode + Mailpit-style local SMTP. Property tests for idempotency-key behavior, RLS isolation, and state-machine transitions. **Coverage gate ≥ 80%** on `auth/`, `payments/`, `orders/`, `audit/`.

### Observability
`structlog` JSON logs with `request_id`, `tenant_id`, `user_id`. OpenTelemetry instrumentation on FastAPI + SQLAlchemy + Celery; OTLP HTTP export to Hearth's Lighthouse stack. Health endpoint reports each dependency.

### Performance budgets
- Product detail p95 < 200 ms.
- Checkout POST p95 < 500 ms (includes Stripe round-trip).
- Webhook processing p95 < 200 ms.
- Storefront cold TTI < 2 s on mid-tier mobile + 4G.

### Cost targets
- AI per-product call ~$0.005.
- Postmark email per send ~$0.001.
- Stripe Connect application fee = 5% of order (configurable per tenant; rationale documented in `docs/pricing.md` when introduced).

### Security
All passwords Argon2id. All sessions httpOnly + Secure + SameSite. All money-moving endpoints require `Idempotency-Key`. All Stripe webhooks signature-verified + dedup'd. All audit-log writes insert-only at DB level. Dependabot weekly + `pip-audit` and `npm audit` in CI. Pre-commit `gitleaks` + custom regex blocks `sk_live_*`.

---

## Anti-goals

- **Don't try to clone Shopify.** One product type, one currency, one shipping option per tenant initially.
- **Don't optimize for scale.** Correctness > throughput. Two-figure RPS is fine.
- **No microservices.** One backend, two frontends (dashboard + storefront), one Postgres.
- **Don't bypass RLS in queries.** If you find yourself wanting to, fix the query, not the policy.
- **Don't process Stripe webhooks synchronously** beyond signature-verify + enqueue. Heavy processing belongs in Celery.
- **Don't trust client-supplied prices.** Server recomputes every total at every step.
- **Don't add a microservice for AI just because.** AI is one Celery task.
- **Don't write a multi-currency system in V1.** Tenant has one currency.
- **Don't flip Stripe live mode without an explicit user-signed acceptance.** Live keys never in CI fixtures.
- **Don't put PII in logs.** Customer email, address, payment-method last4 are redacted.
- **Don't generate boilerplate the user did not ask for.**
- **Don't auto-publish AI-generated marketing copy.** Always artisan-mediated.

---

## Definition of done

Verified by 79 backend tests, 18 frontend tests, and 3 Playwright e2e specs;
ruff / black / mypy --strict clean.

### V1 (phases 1–9) — ✅ done
- [x] An artisan can sign up, connect Stripe (test), create products, generate AI copy, manage inventory.
- [x] A customer can register, browse, checkout via Stripe Elements (test), receive emails.
- [x] All money-touching + admin actions captured in the append-only audit log.
- [x] All tests pass; OWASP checklist green ([docs/owasp.md](docs/owasp.md)).

### V2 (phases 10–12) — ✅ built; deploy is operator-run
- [x] Storefront + dashboard on the shared shadcn UI kit; Stripe Elements wired.
- [x] Hardening complete (headers, CSRF, CSP, rate limits, secrets scanning).
- [x] Deploy artifacts ready (images, prod compose, Caddy edge, CI, nightly backups).
- [ ] Actually deployed on Hearth/Render + restore drill run — **operator step** (see below).

### V3 (stretch) — not started
- Abandoned-cart flow · per-tenant analytics (materialized views) · made-to-order ship-date workflow.

---

## Deferred & manual work

Everything in V1 + V2 is built, tested, and committed. What is **not** in the
codebase, and what a human must still do, lives here so it isn't lost.

### Deferred features (not built)

| Item | Why deferred | Where it'd hook in |
|---|---|---|
| Elasticsearch full-text search | V1 ships a Postgres `tsvector` fallback (`GET /storefront/products?q=`) | `apps/api/atelier/search/` (indexer), swap the query in `products/router.py` |
| Abandoned-cart recovery emails (AI subject lines) | V3 stretch | new Celery beat job + `email/` task; carts already expire via the reaper |
| Per-tenant analytics (materialized views) | V3 stretch | new views + a dashboard analytics route (Recharts already in deps) |
| Made-to-order ship-date workflow | V3 stretch | extend the order state machine + `ShippingLabel` |
| Stripe Issuing (cash payouts) | V3 stretch | new Stripe integration |
| Storefront SSR | V1 is an SPA | Vite SSR / a meta-framework |
| Partial refunds | V1 is full-refund-only (reverses the transfer + fee) | add an `amount` param to `refund_order` + the refund seam |

Two product decisions are still genuinely open (see [Open decisions](#open-decisions) #5, #10):
which stretch item to build first, and whether analytics is exposed to platform admins.

### Manual / operational work (before real traffic)

The agent never creates accounts or moves real money. A human must:

1. **Supply secrets** in `apps/api/.env` (dev) and `infra/compose/.env.prod` (prod):
   Stripe **test** keys (`STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`,
   `STRIPE_WEBHOOK_SIGNING_SECRET`), `ANTHROPIC_API_KEY`, `POSTMARK_SERVER_TOKEN`,
   and a 32-byte `SECRET_KEY`. Never commit live keys — pre-commit blocks `sk_live_*`.
2. **Set the app-role DB password** after first migrate: `ALTER ROLE atelier_app PASSWORD '…'`
   (migration `8e41b7c9d2a0` creates it with a dev password).
3. **Own a wildcard-cert domain** + a Cloudflare API token (DNS-01) for the Caddy edge.
4. **Verify Postmark** sender domain and create the transactional templates.
5. **Deploy**: `docker compose -f infra/compose/docker-compose.prod.yml --env-file .env.prod up -d`
   on Hearth (primary) or Render (fallback).
6. **Run the restore drill** in [docs/runbooks/backup-restore.md](docs/runbooks/backup-restore.md)
   — required before the first live-mode order.
7. **Security go-live**: run CSP report-only for a week then enforce; check
   `securityheaders.com` (A+) on a tenant subdomain; run a ZAP baseline scan;
   set the reverse-proxy trusted-IP config so rate-limit/audit client IPs are real.
8. **CI secrets** (optional but expected): `GITLEAKS_LICENSE` (org repos),
   `HEARTH_SSH_KEY` / `RENDER_API_KEY` (enables the deploy job), and flip
   `pip-audit` to hard-fail post-launch.
9. **Stripe live mode**: flip `STRIPE_MODE` only after an explicit,
   signed audit-log-clean acceptance ([docs/security.md](docs/security.md)).

---

## Open decisions

Decisions the user must make before the relevant phase begins. Defaults shown in parentheses.

1. ~~License~~ — **AGPLv3** ([LICENSE](LICENSE)).
2. Default Atelier application fee — **5%** (configurable per tenant later).
3. Email provider — **Postmark** (vs SendGrid / Resend).
4. Storefront SSR or SPA — **SPA in V1**; SSR is V3 stretch.
5. Stretch order — analytics, abandoned cart, or made-to-order first?
6. Tenant signup gating — **invite-only** (vs open).
7. Domain — user must own a wildcard-cert-friendly domain before Phase 12.
8. Stripe Connect mode — **Express** (vs Standard).
9. Refund policy — **full refunds only in V1** (implemented; reverses the
   Connect transfer + application fee). Partial refunds are post-V1.
10. Tenant-level analytics — exposed to tenant only, or also to platform admin?
    (still open — analytics is V3 stretch, not yet built.)

---

## License

[GNU AGPLv3](LICENSE). The network-use clause requires source disclosure to users who interact with Atelier over a network — relevant because it is offered as a hosted SaaS.

---

## Provenance & references

**Origin.** This repo was bootstrapped from a single drop-in brief,
`p03-atelier.md` (the "P3 Atelier" spec). That file has since been folded into
this README, [AGENT.md](AGENT.md), and the [docs/](docs/) set and removed — this
README is now the single source of truth for *what* we're building, AGENT.md for
*how*, and docs/ for the detailed invariants, state machines, and runbooks.

The brief was itself derived from the author's private learning library; the
original internal source pointers (kept here so the provenance isn't lost):
`projects.md §P3` (the source), `tools/system-design-leadership.md` Part A,
`tools/api-design.md`, `tools/auth.md`, `tools/postgres.md §37` (RLS),
`tools/rabbitmq.md`, `tools/celery.md`, `tools/elasticsearch.md`,
`tools/playwright.md`, `tools/storybook.md`, `tools/css.md`, `tools/react.md`,
`tools/frontend-ecosystem.md`, `python/07_web/clase 2.md`.

**External docs.**

- Stripe Connect: <https://stripe.com/docs/connect>
- Stripe webhooks: <https://stripe.com/docs/webhooks>
- OWASP Top 10: <https://owasp.org/www-project-top-ten/>
- Postgres RLS: <https://www.postgresql.org/docs/current/ddl-rowsecurity.html>
- SQLAlchemy 2.0 ORM mapping: <https://docs.sqlalchemy.org/en/20/orm/quickstart.html>
