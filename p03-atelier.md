# P3 Atelier — indie artisan e-commerce SaaS

> **Drop-in agent brief.** Copy this file into a fresh repository as `AGENT.md`. Open Claude Code there. Prompt: *"Read AGENT.md and execute Phase 1."* This document is the single source of truth for bootstrapping the project.

---

## 1. Mission

A multi-tenant SaaS for independent artisans (potters, woodworkers, jewelers, illustrators) to sell their work online. Each artisan tenant gets:

- A subdomain (`<tenant>.atelier.<domain>`).
- A branded storefront (theme tokens, logo, copy).
- Stripe-Connect-powered marketplace payments (artisan paid directly; Atelier takes an application fee).
- Inventory + variant + stock management for one-of-a-kind, made-to-order goods.
- Optional AI-generated marketing copy (Claude reads the artisan's product text + photo, returns 3 marketing variants, 3 SEO titles, 3 social-post drafts).

The product is opinionated for **made-to-order, low-volume artisan commerce** — NOT a Shopify clone. The simplifying assumptions: one currency per tenant, one shipping option per tenant initially, no enterprise plans, no thousand-SKU inventories.

The brief is also the user's deepest backend learning project: it forces idempotency, audit logs, signed webhooks, retries, refunds, multi-tenancy with row-level security, OWASP defense in depth, and Stripe Connect's marketplace model.

---

## 2. Operating mode

**Decide alone, no ask:**

- Internal Python module split inside `apps/api/`.
- SQLAlchemy mapper styles (Core vs Mapped classes — agent's call within v2 idioms).
- Alembic migration message wording.
- Internal React component organization in storefront and dashboard.
- Choice of TanStack Query cache keys, stale time, and prefetch strategy.
- Test fixtures and factory shapes.
- Commit messages within Conventional Commits.

**Ask first:**

- **Stripe account** — the user must supply test-mode API keys; the agent does not create the account. The agent must never commit a live key.
- Anything that involves moving money (test or real). Always ask before triggering a payment, refund, or payout.
- License (MIT, Apache, AGPL, proprietary).
- Choice between **Postmark** (default) and **SendGrid** / **Resend** for email.
- Multi-currency support — out of V1 scope; ask before introducing.
- The KYC flow (Stripe Express vs Stripe Standard onboarding) — defaults to **Express** but ask once before first artisan signs up.
- Anything that locks in long-term direction: hosting provider, payment provider beyond Stripe, schema design that's expensive to migrate.
- Adding any new top-level service.

**Confirm destructive actions before executing:**

- Schema migrations that drop or rename columns when production data exists.
- Manual writes to the audit log, payment ledger, or order state.
- Force-pushing or rewriting commits on `main`.
- Any Stripe API call that would charge, capture, refund, or transfer (even in test mode — verify the user wants the test data).

---

## 3. Tech stack (exact)

### Backend

- **Python 3.12+**.
- **FastAPI 0.115+**.
- **SQLAlchemy 2.0 async** with the **2.0 typed mapper style**.
- **Alembic 1.13+** for migrations.
- **PostgreSQL 16+**.
- **Redis 7.x** — rate limiting, cache, idempotency keys.
- **RabbitMQ 3.13+** — durable message broker for the order/email/AI fanout (Atelier's exemplar of "real" message broker, distinct from Redis-as-queue).
- **Celery 5.4+ with Celery Beat** — async tasks (transactional email, AI copy generation, Stripe webhook retries) and scheduled jobs (abandoned-cart sweeps, daily inventory reconciliation).
- **Elasticsearch 8.x** — full-text product search + faceted browse.
- **Stripe Python SDK** (`stripe>=10`) — Connect, Payment Intents, Webhooks, Refunds.
- **Anthropic Python SDK** — Claude Haiku for marketing-copy generation.
- **`postmarker`** (or `httpx` directly) for Postmark transactional email.
- **`argon2-cffi`** for password hashing.
- **`pyjwt`** for the artisan dashboard JWT (storefront uses signed cookies).
- **`pydantic v2`** + **`pydantic-settings`**.
- **`structlog`** + **`opentelemetry-instrumentation-fastapi`**.
- **`httpx`** with retry + timeout for outbound (Stripe, Anthropic, Postmark).

### Frontend

- **React 19** + **TypeScript 5.5+ strict**.
- **Vite 6**.
- **Tailwind CSS v4** + **shadcn/ui**.
- **TanStack Router** + **TanStack Query** + **TanStack Table**.
- **react-hook-form + zod**.
- **Stripe Elements** + `@stripe/stripe-js`.
- **Recharts** for the per-tenant analytics dashboard.
- **Storybook 8+** for the shadcn-customized storefront component library.

### Tooling

- **uv** for Python deps.
- **ruff + mypy --strict + black**.
- **eslint 9 (flat) + prettier 3**.
- **pytest + pytest-asyncio + pytest-postgresql** for backend.
- **vitest** + **playwright 1.45+** for frontend (Playwright runs full-stack e2e through Stripe test mode).
- **just** for cross-stack tasks.

### Infra

- **Docker + Compose v2**.
- **Caddy** as TLS terminator + reverse proxy.
- **Hearth (P1)** as the primary deploy target; **Render** as fallback.

---

## 4. Repository scaffolding

```bash
mkdir atelier && cd atelier
git init && git branch -M main

mkdir -p apps/api/atelier apps/web/dashboard apps/web/storefront \
        infra/{compose,seed,migrations} \
        docs/runbooks \
        scripts \
        .github/workflows

cd apps/api
uv venv
uv pip install fastapi uvicorn[standard] sqlalchemy[asyncio] alembic asyncpg \
    redis celery[redis] kombu \
    stripe anthropic httpx \
    postmarker argon2-cffi pyjwt \
    pydantic pydantic-settings python-multipart \
    structlog elasticsearch[async]
uv pip install --dev pytest pytest-asyncio pytest-postgresql ruff black mypy
uv run alembic init migrations
```

(Two front-ends: `dashboard` is the artisan-facing admin; `storefront` is the public site rendered per tenant. They share `packages/ui/` which is created at the monorepo trigger.)

---

## 5. Phase plan summary

| Phase | Goal | Effort |
|---|---|---|
| 1 | Domain modeling + state machines + invariants doc | 1 weekend |
| 2 | Multi-tenancy: subdomain routing + Postgres RLS + tenant_id on every model | 1 weekend |
| 3 | Auth: Argon2id, email verification, sessions + JWT | 1 weekend |
| 4 | Stripe Connect onboarding (Express) + first artisan flow | 1-2 weekends |
| 5 | Cart and checkout: idempotent endpoints + Payment Intents + webhooks | 1-2 weekends |
| 6 | Inventory: variants, stock, oversell prevention | 1 weekend |
| 7 | AI marketing copy: Claude Haiku integration | 1 weekend |
| 8 | Audit logs (every money-touching + admin action) | 1 weekend |
| 9 | Email pipeline via Postmark + Celery + RabbitMQ | 1 weekend |
| 10 | Storefront frontend + Stripe Elements | 2 weekends |
| 11 | Hardening: rate limit, CSRF, CSP/HSTS, secrets mgmt | 1 weekend |
| 12 | Deploy on Hearth or Render with backups | 1 weekend |

**Stretch**: abandoned-cart recovery emails (with AI subject lines), per-tenant analytics with materialized views, made-to-order workflow with explicit ship-date, Stripe Issuing for cash payouts.

---

## 6. Phase 1 in detail — domain modeling + state machines

**Outcome**: A `docs/domain.md` document and a `docs/invariants.md` document. The first defines every entity, every relationship, every state machine. The second enumerates rules that MUST hold true at all times. The agent does NOT write code in Phase 1 beyond the SQLAlchemy mapper skeleton.

### 6.1 Entities

```
Tenant         — the artisan account (subdomain, branding, settings)
User           — humans (tenant_owner, customer)
Product        — sellable item (belongs to tenant)
Variant        — a configurable option (size, color, custom-spec)
Inventory      — stock levels per variant (with optimistic version)
Order          — a customer's intent to buy (state machine)
OrderItem      — line items
Payment        — money movement (charge, capture, refund)
ShippingLabel  — fulfillment artifact (tracking number, carrier, cost)
AuditLog       — append-only event log
StripeAccount  — Stripe Connect Express account per tenant
```

### 6.2 Order state machine

```
              ┌──────────────────────┐
              │       pending        │   (cart created, not paid)
              └──────────┬───────────┘
                         │  payment_intent_created
                         ▼
              ┌──────────────────────┐
              │       paying         │   (intent in progress)
              └─────┬──────────┬─────┘
        succeeded   │          │  failed / cancelled
                    ▼          ▼
        ┌───────────────┐  ┌──────────────────────┐
        │     paid      │  │      cancelled       │
        └───────┬───────┘  └──────────────────────┘
                │  fulfillment_started
                ▼
        ┌───────────────┐
        │  fulfilling   │
        └───────┬───────┘
                │  shipped (label created + carrier accepted)
                ▼
        ┌───────────────┐
        │    shipped    │
        └───────┬───────┘
                │  refunded (full or partial)
                ▼
        ┌───────────────┐
        │    refunded   │
        └───────────────┘
```

Implement as a Python `enum` with explicit allowed transitions. Every state change writes to `audit_logs`.

### 6.3 Invariants (write into `docs/invariants.md`)

1. **Tenant isolation**: every row in every business table has `tenant_id`. Queries without `tenant_id` filter return zero rows (enforced via Postgres RLS).
2. **Order totals are immutable post-paid**: once an order is `paid`, its line items, prices, taxes, and totals cannot be edited. Refunds are separate `Payment` rows.
3. **Inventory is decrement-on-paid, not on-cart**: only `paid` orders decrement stock. `pending`/`paying` reserve stock via a soft hold (with TTL and release on cancel).
4. **Audit log is append-only**: no `UPDATE` or `DELETE` on `audit_logs`.
5. **Idempotency**: every money-touching POST endpoint accepts an `Idempotency-Key` header and dedupes via Redis (TTL 24 h).
6. **Webhook signatures**: Stripe webhooks are verified with the signing secret BEFORE any processing. A second time, BEFORE applying state changes, recheck the event ID against a "processed events" set in Redis.
7. **Currency is per-tenant**: tenants are single-currency in V1. The order's `currency` matches the tenant's `default_currency`.

### 6.4 SQLAlchemy mapper skeleton

`apps/api/atelier/models/`:

```python
from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import String, Numeric, ForeignKey, Index, Enum as SAEnum, DateTime
from sqlalchemy.dialects.postgresql import UUID as PgUUID, JSONB, TSVECTOR
from .base import Base


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True, default=uuid4)
    slug: Mapped[str] = mapped_column(String(63), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    default_currency: Mapped[str] = mapped_column(String(3))         # ISO 4217
    stripe_account_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    branding: Mapped[dict] = mapped_column(JSONB, default=dict)      # logo url, palette, copy
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(PgUUID, primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(PgUUID, ForeignKey("tenants.id"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))                    # owner, customer
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_users_tenant_email", "tenant_id", "email", unique=True),)


# ...Product, Variant, Inventory, Order, OrderItem, Payment, AuditLog
```

Order columns include `state`, `total_minor` (cents), `currency`, `customer_user_id`, `payment_intent_id`, `created_at`.

### 6.5 Definition of done — Phase 1

- [ ] `docs/domain.md` with every entity + relationships diagram.
- [ ] `docs/invariants.md` with the 7 enumerated invariants.
- [ ] `docs/state-machines.md` with the order state diagram + allowed transitions.
- [ ] Mapper skeleton compiles; `alembic revision --autogenerate` produces the initial migration.
- [ ] Initial migration applied to a local Postgres without errors.
- [ ] Pre-commit hooks (ruff, black, mypy --strict) configured and passing.
- [ ] First commit: `chore: phase 1 domain modeling and migration skeleton`.

---

## 7. Phase 2 in detail — multi-tenancy + Postgres RLS

**Outcome**: Every request identifies a tenant from the subdomain and sets the Postgres `app.tenant_id` session variable; row-level security policies on every business table enforce isolation. SQL injection of `tenant_id` is therefore impossible by construction.

### 7.1 Subdomain extraction middleware

```python
@app.middleware("http")
async def tenant_middleware(request, call_next):
    host = request.headers.get("host", "")
    sub = host.split(".")[0]
    if sub in {"www", "atelier", "api"}:
        request.state.tenant = None        # the platform itself
    else:
        async with db.session() as s:
            tenant = await s.scalar(select(Tenant).where(Tenant.slug == sub))
        if tenant is None:
            return JSONResponse({"error": "tenant_not_found"}, status_code=404)
        request.state.tenant = tenant
    return await call_next(request)
```

### 7.2 RLS

Every business table has:

```sql
ALTER TABLE products ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON products
    USING (tenant_id::text = current_setting('app.tenant_id', true));
```

Every DB session opened via the dependency factory:

```python
async def get_session(request: Request) -> AsyncGenerator[AsyncSession]:
    async with engine.connect() as conn:
        if request.state.tenant:
            await conn.execute(text("SET LOCAL app.tenant_id = :tid"), {"tid": str(request.state.tenant.id)})
        async with AsyncSession(bind=conn, expire_on_commit=False) as s:
            yield s
```

Tests assert:

- A query for tenant A's products returns nothing when `app.tenant_id` is tenant B.
- The platform user (no tenant) cannot SELECT business tables (a separate `BYPASSRLS` role is required for migrations and admin tasks).

### 7.3 Definition of done — Phase 2

- [ ] Every business table has RLS enabled + policy.
- [ ] Middleware extracts tenant from subdomain.
- [ ] DB session sets `app.tenant_id` on every request.
- [ ] Cross-tenant query test (fuzz-style) confirms isolation.
- [ ] Documentation: `docs/multi-tenancy.md` explains the model.

---

## 8. Phase 3 in detail — auth

**Outcome**: Tenant owners sign up via the platform (`atelier.<domain>/signup`) and pick a subdomain. They verify email. They log in. Customers register on the storefront (`<tenant>.atelier.<domain>/account/register`) and receive a session cookie. Password reset works.

### 8.1 Two surfaces, two auth shapes

- **Storefront (customer-facing)** — signed cookie with httpOnly, Secure, SameSite=Lax. Server-side session in Redis (`session:<token>` → `user_id`, TTL sliding).
- **Dashboard (artisan-facing)** — JWT bearer (15-minute access + 30-day refresh in httpOnly cookie). Stateless verification on every request.

The two are intentionally different to learn both shapes.

### 8.2 Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/owner/signup` | Tenant owner signup — creates Tenant + User. Sends verification email. |
| POST | `/auth/owner/login` | Returns access + refresh tokens. |
| POST | `/auth/owner/refresh` | Exchanges refresh for new access. |
| POST | `/auth/customer/register` | Customer sign-up scoped to current tenant. |
| POST | `/auth/customer/login` | Sets session cookie. |
| POST | `/auth/verify` | Confirms email via token. |
| POST | `/auth/password-reset/request` | Sends email. |
| POST | `/auth/password-reset/confirm` | Sets new password. |

### 8.3 Specifics

- **Argon2id**: `time_cost=3, memory_cost=64*1024, parallelism=4`.
- **JWT**: HS256 with the `SECRET_KEY`; rotate by adding a `kid` header and a key map.
- **Email verification token**: random 32-byte URL-safe token, stored in Redis with 24 h TTL.
- **Password reset token**: same shape, 30 min TTL.
- **Rate limiting**: 5 attempts / 15 min per (IP, email) on login; 10 / hour per IP on signup; via Redis token bucket.

### 8.4 Definition of done — Phase 3

- [ ] All endpoints implemented and tested.
- [ ] Email verification + password reset round-trip tested with a console-mode email backend.
- [ ] Rate limiter blocks after threshold; tests confirm.
- [ ] No password leak in logs (asserted via test that scans log output).

---

## 9. Phase 4 in detail — Stripe Connect

**Outcome**: An artisan can onboard via Stripe Express Connect. The Stripe-hosted KYC flow runs end-to-end. Once complete, the tenant's `stripe_account_id` is set and the dashboard shows the connection status.

### 9.1 Onboarding flow

1. Owner clicks "Connect Stripe" in dashboard.
2. Backend creates an Express account: `stripe.Account.create(type="express", country=tenant.country, email=owner.email, capabilities={...})`. Stores `stripe_account_id` on the tenant.
3. Backend creates an account link: `stripe.AccountLink.create(account=acct_id, refresh_url=..., return_url=..., type="account_onboarding")`. Returns the URL.
4. Frontend redirects user to the Stripe-hosted page.
5. After Stripe completes, user returns to `return_url`. Frontend calls `GET /stripe/account/status` → backend calls `stripe.Account.retrieve(acct_id)` and reports `details_submitted`, `charges_enabled`, `payouts_enabled`.

### 9.2 Webhook handling

`POST /stripe/webhook`:

- Signature-verify with `stripe.Webhook.construct_event(...)`.
- Dedupe via Redis SET membership on `event.id` (TTL 7 days).
- Switch on event type:
  - `account.updated` — refresh tenant capabilities cache.
  - `payment_intent.succeeded` / `payment_intent.payment_failed` — Phase 5 will wire this.
  - `charge.refunded` — Phase 5.

### 9.3 Definition of done — Phase 4

- [ ] Test-mode artisan can complete Stripe Express onboarding end-to-end.
- [ ] Webhook signature verification rejects forged payloads.
- [ ] Dedupe prevents reprocessing on Stripe retries.
- [ ] `stripe.test_helpers` used in pytest fixtures to drive the flow.

---

## 10. Phase 5 in detail — cart, checkout, payment intents

**Outcome**: A customer can add products to a cart, check out, complete a payment intent (with Stripe Elements on the storefront), and the order transitions to `paid`. Webhooks update state asynchronously and idempotently.

### 10.1 Endpoints

| Method | Path | Idempotent? | Purpose |
|---|---|---|---|
| POST | `/cart` | yes (Idempotency-Key) | Create cart |
| POST | `/cart/items` | yes | Add item |
| DELETE | `/cart/items/{id}` | yes | Remove |
| POST | `/checkout` | yes | Convert cart → order, create Payment Intent. Returns client secret. |
| GET | `/orders/{id}` | n/a | Read order state |
| POST | `/orders/{id}/cancel` | yes | Customer cancels pre-payment |

### 10.2 Idempotency mechanism

- Header: `Idempotency-Key: <client-generated-uuid>`.
- Server: `redis.SET idem:<route>:<key> <hash-of-request-body> NX EX 86400`.
- If key exists with the same hash, return the cached response. If hash differs, return 409.

### 10.3 Stripe Direct Charges with application fee

```python
intent = stripe.PaymentIntent.create(
    amount=order.total_minor,
    currency=order.currency.lower(),
    application_fee_amount=int(order.total_minor * Decimal("0.05")),  # Atelier's 5%
    transfer_data={"destination": tenant.stripe_account_id},
    metadata={"order_id": str(order.id), "tenant_id": str(tenant.id)},
    idempotency_key=f"pi:{order.id}",
)
```

### 10.4 Webhook → state transition

`payment_intent.succeeded`:

- Lookup order via `metadata.order_id`.
- If order is not in `paying`, log and skip (it was already processed).
- Set state to `paid`, append payment row, decrement inventory, append audit log, enqueue order-confirmation email.

`payment_intent.payment_failed`:

- Set state to `pending` (allow retry) OR `cancelled` (final).
- Append audit log.

### 10.5 Definition of done — Phase 5

- [ ] End-to-end test (Playwright): customer browses, carts, checks out, sees payment success.
- [ ] Webhook idempotency: replay a webhook 5 times, only one state change.
- [ ] Refunds: refund a paid order, see state → `refunded`, payment ledger updated.
- [ ] All money-touching POSTs require `Idempotency-Key`.

---

## 11. Phase 6 in detail — inventory + variants + oversell prevention

**Outcome**: Products have variants (size, color, custom spec), each variant has a stock count, and concurrent checkouts cannot oversell.

### 11.1 Schema

```python
class Variant(Base):
    __tablename__ = "variants"
    id, tenant_id, product_id, sku, attributes (JSONB), price_minor, currency, weight_g

class Inventory(Base):
    __tablename__ = "inventory"
    variant_id (PK), stock_count, version (int)   # optimistic concurrency
```

### 11.2 Reservation pattern

On `POST /checkout`:

```sql
UPDATE inventory
SET stock_count = stock_count - :qty, version = version + 1
WHERE variant_id = :vid
  AND stock_count >= :qty
  AND version = :expected_version
RETURNING version
```

If 0 rows affected → 409 with "out of stock or stale view". Client retries fresh.

V1 is decrement-on-paid (the soft-hold model is V2 stretch).

### 11.3 Definition of done — Phase 6

- [ ] Variants render correctly on storefront and dashboard.
- [ ] Concurrent-checkout test (10 simultaneous) confirms only `stock_count` orders succeed.
- [ ] SKU is unique per tenant.

---

## 12. Phase 7 in detail — AI marketing copy

**Outcome**: In the dashboard, when an artisan creates or edits a product, a "Generate marketing copy" button calls Claude with the product's description + photo and returns 3 marketing variants, 3 SEO titles, 3 social-post drafts. The artisan picks/edits/discards before publishing.

### 12.1 Prompt

```
You are a marketing copywriter for an indie artisan e-commerce store. Read the product description and look at the photo.

Output JSON:
{
  "marketing_variants": ["...", "...", "..."],
  "seo_titles": ["...", "...", "..."],
  "social_posts": ["...", "...", "..."]
}

Constraints:
- Marketing variants: 50-80 words each, evocative, no superlatives, no "best", no "perfect".
- SEO titles: under 60 chars, contain the product type and a defining attribute.
- Social posts: 1-2 short sentences, mobile-friendly, no emojis unless the artisan's brand uses them.
- Never invent attributes (color, size, material) that aren't in the input.
- Never claim certifications, awards, or origin not stated.
```

Model: `claude-haiku-4-5-20251001`. Multimodal: photo as input. Cost target: ~$0.005 per call.

### 12.2 Implementation

- Endpoint `POST /products/{id}/marketing-copy`.
- Synchronous call (the artisan is waiting for it).
- Result cached in Redis 24 h keyed by product version.
- Costs logged in `ai_calls` table (same as P2 Journal).

### 12.3 Definition of done — Phase 7

- [ ] Generates 3+3+3 variants in < 5 s.
- [ ] Photo input handled correctly.
- [ ] Cost logged.
- [ ] If AI is disabled (`AI_ENABLED=false`), button is hidden.

---

## 13. Phase 8 in detail — audit logs

**Outcome**: Every money-touching action and every admin action records an immutable row capturing actor, action, before-state, after-state, IP, user-agent, request-id.

### 13.1 Schema

```python
class AuditLog(Base):
    __tablename__ = "audit_logs"
    id (UUID), tenant_id, actor_user_id (nullable for system),
    action (str: e.g. "order.paid", "refund.created"),
    target_type, target_id,
    before (JSONB), after (JSONB),
    ip, user_agent, request_id,
    created_at
```

DB-level: REVOKE UPDATE, DELETE on `audit_logs` from the application role. Only INSERT.

### 13.2 What gets logged

- Every order state transition.
- Every payment, refund, payout.
- Every dashboard write action.
- Every Stripe webhook processed.
- Every admin password reset.
- Every Stripe Connect onboarding step.

### 13.3 Definition of done — Phase 8

- [ ] DB-level guard against UPDATE/DELETE asserted in tests.
- [ ] Dashboard `/audit` view shows logs filtered by date / actor / action.
- [ ] Logs survive even if application code is malicious (the guard is the point).

---

## 14. Phase 9 in detail — email pipeline (RabbitMQ + Celery + Postmark)

**Outcome**: Transactional emails (welcome, order confirmation, shipping update, refund) go through Celery to Postmark. RabbitMQ is the broker. Failure is retried with exponential backoff. Successful delivery is recorded.

### 14.1 RabbitMQ + Celery setup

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
    task_default_queue="default",
    task_routes={
        "atelier.email.*": {"queue": "email"},
        "atelier.ai.*":    {"queue": "ai"},
        "atelier.stripe.*": {"queue": "stripe"},
    },
)
```

### 14.2 Tasks

- `atelier.email.send_welcome(user_id)`.
- `atelier.email.send_order_confirmation(order_id)`.
- `atelier.email.send_shipping_update(order_id, tracking)`.
- `atelier.email.send_refund(order_id, amount)`.
- `atelier.stripe.retry_webhook_processing(event_id)` — for the rare case Stripe's signature verify passes but downstream processing fails.

### 14.3 Celery Beat scheduled jobs

- `atelier.cron.expire_pending_orders` — every 15 min, mark `pending` orders older than 24 h as `cancelled`.
- `atelier.cron.reconcile_inventory` — daily, compare DB stock to Stripe metadata for sanity.

### 14.4 Postmark templates

Templates live in Postmark itself, identified by stream. The Python code passes only template variables, never raw HTML.

### 14.5 Definition of done — Phase 9

- [ ] Emails arrive in test inbox via Postmark sandbox.
- [ ] Failed sends retry up to 5 times with exponential backoff.
- [ ] RabbitMQ + Celery + worker run in docker-compose.
- [ ] Worker logs are structured (structlog).

---

## 15. Phase 10 in detail — storefronts + dashboard frontend

**Outcome**: Two React apps. The `dashboard` runs at `dashboard.atelier.<domain>` and the `storefront` runs at `<tenant>.atelier.<domain>`. Both consume the same FastAPI but with different scopes. Stripe Elements is wired in the storefront checkout.

### 15.1 Storefront features

- Product browse with Elasticsearch-backed search (Phase 12-stretch wires ES; Phase 10 uses `tsvector` fallback).
- Product detail page.
- Cart drawer.
- Checkout page with Stripe Elements (`<PaymentElement />`).
- Customer account: order history, addresses, password reset.
- Per-tenant theme tokens applied via CSS variables driven from `Tenant.branding`.

### 15.2 Dashboard features

- Onboarding flow (Stripe Connect status, product creation, AI marketing copy).
- Order management list and detail.
- Inventory management.
- Audit log view.
- Tenant settings (branding tokens, default currency, shipping option).

### 15.3 Storybook

The shared `packages/ui` exposes each shadcn-customized component in Storybook. The storefront and dashboard both import from `packages/ui`.

### 15.4 Definition of done — Phase 10

- [ ] Storefront e2e: browse → cart → checkout (Stripe test card) → order in dashboard.
- [ ] Dashboard e2e: signup → connect Stripe → create product with AI copy → see test-mode order.
- [ ] Lighthouse storefront ≥ 90 on mobile.
- [ ] Storybook builds and is browseable locally.

---

## 16. Phase 11 in detail — hardening

- **Rate limiting**: tighter on `/auth/*`, signup, password reset.
- **CSRF**: SameSite=Lax + an additional `X-CSRF-Token` header for state-changing POSTs in the dashboard.
- **CSP**: strict; no `unsafe-inline`; allow `js.stripe.com` only.
- **HSTS**: 1 year + preload.
- **Security headers**: `X-Frame-Options DENY`, `X-Content-Type-Options nosniff`, `Referrer-Policy strict-origin-when-cross-origin`, `Permissions-Policy` minimal.
- **Secrets**: env-only; pre-commit `gitleaks`; `git secrets --scan` in CI.
- **Stripe webhook signature**: enforced; rejected payloads return 400.
- **Anti-CSRF for cookie-auth**: the storefront customer cookies are tightly scoped + double-submit token.
- **OWASP Top 10 audit**: checklist in `docs/owasp.md`. Each item explicitly addressed or risk-accepted.

### Definition of done — Phase 11

- [ ] `securityheaders.com` shows A+ for any tenant subdomain.
- [ ] CSP report-only first, then enforce after observing zero violations for a week.
- [ ] OWASP checklist 100% green.
- [ ] Penetration-test smoke (zap baseline scan) clean.

---

## 17. Phase 12 in detail — deploy

- Compose stack on Hearth or Render: api, dashboard-static, storefront-ssr-or-static, postgres, redis, rabbitmq, celery worker, celery beat, elasticsearch (for Phase 12+ search; baseline uses tsvector).
- Caddy reverse proxy with wildcard cert: `*.atelier.<domain>` resolves any tenant subdomain. Cloudflare DNS-01 challenge.
- Postgres backups: nightly `pg_dump` into restic-backed storage (Hearth's backup playbook).
- Stripe webhook endpoint: a public URL (Hearth's Caddy or Render's public URL).
- Stripe stays in **test mode** until the user explicitly flips `STRIPE_MODE=live` and signs the audit-log-clean acceptance form.

### Definition of done — Phase 12

- [ ] Deploy from `main` via CI on push.
- [ ] Wildcard cert valid.
- [ ] Backup verified by a restore drill.
- [ ] Health endpoint comprehensive (db, redis, rabbitmq, stripe, postmark, anthropic).

---

## 18. File structure (target)

```
atelier/
├── AGENT.md
├── README.md
├── justfile
├── apps/
│   ├── api/
│   │   ├── pyproject.toml
│   │   ├── alembic.ini
│   │   ├── migrations/
│   │   ├── atelier/
│   │   │   ├── main.py
│   │   │   ├── settings.py
│   │   │   ├── deps.py
│   │   │   ├── auth/
│   │   │   ├── tenants/
│   │   │   ├── products/
│   │   │   ├── orders/
│   │   │   ├── payments/
│   │   │   ├── audit/
│   │   │   ├── ai/
│   │   │   ├── email/
│   │   │   ├── stripe/
│   │   │   ├── search/             # Elasticsearch indexer
│   │   │   ├── celery_app.py
│   │   │   └── tests/
│   │   └── .env.example
│   ├── web/
│   │   ├── dashboard/
│   │   └── storefront/
│   └── packages/
│       ├── ui/                     # shared shadcn-customized components
│       └── api-types/              # generated from OpenAPI
├── infra/
│   ├── compose/
│   │   ├── docker-compose.dev.yml
│   │   └── docker-compose.prod.yml
│   ├── seed/
│   └── runbooks/
├── docs/
│   ├── domain.md
│   ├── invariants.md
│   ├── state-machines.md
│   ├── multi-tenancy.md
│   ├── security.md
│   ├── owasp.md
│   └── ai-prompts.md
└── .github/workflows/
```

---

## 19. Cross-cutting concerns

### 19.1 Testing

- **Backend**: pytest + pytest-asyncio + factory-boy + pytest-postgresql.
- **Stripe** mocked via `respx` and the `stripe.test_helpers`. End-to-end uses Stripe test mode.
- **Celery** tasks tested with `CELERY_TASK_ALWAYS_EAGER` for unit; in e2e, real broker.
- **Frontend**: vitest, MSW for API mocks.
- **E2E**: Playwright with Stripe test mode + Mailpit-style local SMTP.
- **Property tests**: idempotency-key behavior, RLS isolation, state-machine transitions.
- Coverage gate ≥ 80% on `auth/`, `payments/`, `orders/`, `audit/`.

### 19.2 Observability

- structlog JSON logs with `request_id`, `tenant_id`, `user_id`.
- OpenTelemetry FastAPI + SQLAlchemy + Celery instrumentation; OTLP HTTP export to Hearth's Lighthouse stack.
- Health endpoint reports each dependency.

### 19.3 Performance budgets

- Product detail p95 < 200 ms.
- Checkout POST p95 < 500 ms (Stripe round-trip).
- Webhook processing p95 < 200 ms.
- Storefront cold TTI < 2 s on mid-tier mobile + 4G.

### 19.4 Cost target

- AI per-product call ~$0.005.
- Postmark email per send ~$0.001.
- Stripe Connect application fee = 5% of order (configurable per tenant; document the rationale).

### 19.5 Security

- All passwords Argon2id.
- All sessions httpOnly + Secure + SameSite.
- All money-moving endpoints require Idempotency-Key.
- All Stripe webhooks signature-verified + dedup'd.
- All audit-log writes are insert-only at DB level.
- Dependabot weekly + `pip-audit` and `npm audit` in CI.
- Pre-commit gitleaks + custom regex for stripe `sk_live_` keys (block the commit).

---

## 20. Anti-goals (do NOT do)

- **Don't try to clone Shopify.** One product type, one currency, one shipping option per tenant initially.
- **Don't optimize for scale.** Correctness > throughput. Two-figure RPS is fine.
- **No microservices.** One backend, one frontend (well, two: dashboard + storefront), one Postgres.
- **Don't bypass RLS in queries.** If you find yourself wanting to, fix the query, not the policy.
- **Don't process Stripe webhooks synchronously inside the HTTP handler beyond signature-verify + enqueue.** Heavy processing belongs in Celery.
- **Don't trust client-supplied prices.** Server recomputes every total at every step.
- **Don't add a microservice for AI just because.** AI is one Celery task.
- **Don't write a multi-currency system in V1.** Tenant has one currency.
- **Don't go to live Stripe mode without an explicit user-signed acceptance.** Live keys never in CI fixtures.
- **Don't put PII in logs.** Customer email, address, payment-method last4 are explicitly redacted.
- **Don't generate boilerplate the user did not ask for.** No LICENSE until chosen.
- **Don't auto-publish AI-generated marketing copy.** Always artisan-mediated.

---

## 21. Definition of done — V1 (phases 1–9)

- One artisan can sign up, connect Stripe (test), create products, generate AI copy, manage inventory.
- One customer can register, browse, checkout via Stripe Elements (test), receive emails.
- All audit logs captured.
- All tests pass; OWASP checklist green.

## 22. Definition of done — V2 (phases 10–12)

- Storefront + dashboard polished.
- Hardening complete.
- Deployed on Hearth or Render with backups + restore drill.

## 23. Definition of done — V3 (stretch)

- Abandoned-cart flow.
- Per-tenant analytics with materialized views.
- Made-to-order ship-date workflow.

---

## 24. Open questions for the user

1. License (MIT, Apache, AGPL, proprietary).
2. Default Atelier application fee (5% recommended; the user picks).
3. Postmark vs SendGrid vs Resend.
4. Storefront SSR or SPA? V1 default is SPA; SSR is V3.
5. Stretch order — analytics, abandoned cart, or made-to-order first?
6. Tenant signup gating — invite-only or open? V1 default is invite-only.
7. Domain — does the user own a wildcard-cert-friendly domain?
8. Stripe Connect mode — Express (default) or Standard?
9. Refund policy — partial refunds allowed in V1?
10. Tenant-level analytics — exposed to tenant only, or also to platform admin?

---

## 25. References

- `projects.md` §P3 (the source).
- `tools/system-design-leadership.md` Part A.
- `tools/api-design.md`, `tools/auth.md`.
- `tools/postgres.md` §37 (RLS).
- `tools/rabbitmq.md`, `tools/celery.md`.
- `tools/elasticsearch.md`.
- `tools/playwright.md`, `tools/storybook.md`, `tools/css.md`.
- `python/07_web/clase 2.md`.
- `tools/react.md`, `tools/frontend-ecosystem.md`.
- The Stripe Connect docs at https://stripe.com/docs/connect.
- The Stripe webhooks docs at https://stripe.com/docs/webhooks.
- The OWASP Top 10.

---

## 26. The agent's first commit

`chore: phase 1 domain modeling` — `AGENT.md`, README, .gitignore, the empty tree, plus `docs/domain.md` filled in. Subsequent commits add the SQLAlchemy mapper skeleton, the Alembic migration, the invariants doc.

---

## 27. When in doubt

Ask. Especially when the question concerns:

- Money movement (test or real).
- Multi-tenancy boundary breaches.
- Schema changes that require data migration.
- Anything that would change the audit-log shape.
- Adding a new payment provider, email provider, or AI provider.
- Going from test mode to live mode.

Otherwise, proceed.
