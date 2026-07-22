# Atelier — invariants

> Phase 1 deliverable. These rules MUST hold at all times, in every environment.
> Each lists its enforcement mechanism and the phase that wires it.
> A violated invariant is a sev-1 bug regardless of user impact.

## 1. Tenant isolation

Every row in every business table has `tenant_id`. Queries without a
`tenant_id` filter return zero rows.

- **Enforcement**: Postgres row-level security. Every request sets
  `app.tenant_id` from the subdomain; policies compare
  `tenant_id::text = current_setting('app.tenant_id', true)`. The application
  role has no `BYPASSRLS`; a separate role exists for migrations/admin. (Phase 2)
- **Tested by**: cross-tenant fuzz test — tenant A's session must see zero of
  tenant B's rows in every table.

## 2. Order totals are immutable post-paid

Once an order is `paid`, its line items, prices, and totals cannot be edited.
Refunds are separate `Payment` rows, never mutations of the charge.

- **Enforcement**: service layer refuses writes to items/totals unless state is
  `pending`; `order_items` snapshots (`title_snapshot`, `unit_price_minor`)
  freeze at add-to-cart time; audit log records before/after on any order write. (Phase 5)

## 3. Inventory reserves at checkout, never in the cart

Items sitting in a cart (`pending`) hold no stock. The `pending → paying`
transition (checkout) takes the stock — atomically, BEFORE any money moves —
so a PaymentIntent is only ever created for goods that are actually secured.
Stock returns on cancellation (`paying → cancelled`, which is also where
final payment failures land in V1). `paying → paid` changes nothing further.
Soft holds with TTL on carts remain a V2 stretch.

- **Enforcement**: single-statement conditional `UPDATE inventory SET
  stock_count = stock_count - qty, version = version + 1 WHERE variant_id = …
  AND stock_count >= qty` per line item; 0 rows affected → 409 and the whole
  checkout transaction rolls back (including sibling lines). Never negative
  stock (also a CHECK constraint). `version` is bumped for observers; the
  guard is the predicate itself. (Phases 5–6)
- **Tested by**: 10 concurrent checkouts against stock of N → exactly N succeed.

## 4. Audit log is append-only

No `UPDATE` or `DELETE` ever runs against `audit_logs`.

- **Enforcement**: `REVOKE UPDATE, DELETE ON audit_logs FROM <application role>`
  at the database level — protection survives malicious application code. The
  ORM model exposes no update path. (Phase 8)
- **Tested by**: attempting UPDATE/DELETE through the app connection must raise
  `insufficient_privilege`.

## 5. Idempotency on money-touching POSTs

Every money-touching POST endpoint requires an `Idempotency-Key` header and
dedupes on it.

- **Enforcement**: `SET idem:<route>:<key> <request-body-hash> NX EX 86400` in
  Redis. Same key + same body hash → replay the cached response. Same key +
  different body → 409. Missing header on a money route → 422. (Phase 5)

## 6. Webhook signatures verified, events processed once

Stripe webhooks are signature-verified BEFORE any processing, and each
`event.id` is applied at most once.

- **Enforcement**: `stripe.Webhook.construct_event` with the signing secret →
  400 on failure, nothing else runs. Then, before applying state changes, the
  event id is checked against a Redis processed-events set (`SET NX`, TTL 7
  days) — a replayed event is acknowledged (200) but changes nothing. The state
  machine guard (#2/#3) is the third layer. (Phases 4–5)
- **Tested by**: forged-signature request → 400 and zero side effects; the same
  event delivered 5× → exactly one state change.

## 7. Currency is per-tenant

Tenants are single-currency in V1. `orders.currency`, every
`variants.currency`, and every `payments.currency` equal the tenant's
`default_currency`.

- **Enforcement**: service layer sets currency from the tenant, never from
  client input; creating a variant with a mismatched currency is a 422.
  Multi-currency is explicitly out of V1 scope — ask the user before touching it.

---

### Cross-cutting corollaries

- **Prices come from the database.** The server recomputes every total at every
  step; client-supplied amounts are display hints at best.
- **PII stays out of logs.** Email, addresses, payment-method details are
  redacted in structlog processors; passwords are Argon2id-hashed and a test
  asserts they never appear in captured log output.
- **Live Stripe keys never enter the repo or CI.** Pre-commit + CI grep for
  `sk_live_`; `STRIPE_MODE=live` requires explicit user sign-off.
