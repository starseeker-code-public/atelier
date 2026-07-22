# Atelier — domain model

> Phase 1 deliverable. Source of truth for entities and relationships.
> Mapper code: `apps/api/atelier/models/`. State machines: [state-machines.md](state-machines.md).
> Rules that must always hold: [invariants.md](invariants.md).

## Overview

Atelier is a multi-tenant marketplace for made-to-order artisan goods. A **Tenant**
is one artisan shop, reachable at `<slug>.atelier.<domain>`, with exactly one
currency and (V1) one shipping option. Customers belong to a tenant — the same
person shopping at two artisan stores is two `User` rows.

Money never sits in Atelier's account: Stripe Connect **direct charges** pay the
artisan's Express account, and Atelier takes an application fee (default 5%).

## Entities

| Entity | Table | Purpose |
|---|---|---|
| Tenant | `tenants` | The artisan account: subdomain slug, branding, currency, country |
| StripeAccount | `stripe_accounts` | Stripe Connect Express account state per tenant |
| User | `users` | Humans — `owner` (artisan, dashboard) or `customer` (storefront) |
| Product | `products` | Sellable item; belongs to a tenant; `draft`/`published`/`archived` |
| Variant | `variants` | Configurable option (size, color, custom spec); owns price + SKU |
| Inventory | `inventory` | Stock per variant; `version` column for optimistic concurrency |
| Order | `orders` | Customer intent to buy; state machine; denormalized totals |
| OrderItem | `order_items` | Line items; title + unit price are immutable snapshots |
| Payment | `payments` | One money movement (charge or refund); refunds are new rows |
| ShippingLabel | `shipping_labels` | Fulfillment artifact: carrier, tracking number, cost |
| AuditLog | `audit_logs` | Append-only event log for money-touching + admin actions |

Every business table carries `tenant_id` (invariant #1) — including child tables
like `order_items` where it is technically derivable, because Postgres RLS
policies need the column on the row itself.

## Relationships

```mermaid
erDiagram
    Tenant ||--o| StripeAccount : "has"
    Tenant ||--o{ User : "has"
    Tenant ||--o{ Product : "has"
    Product ||--o{ Variant : "has"
    Variant ||--o| Inventory : "has stock"
    User ||--o{ Order : "places (customer)"
    Order ||--|{ OrderItem : "contains"
    OrderItem }o--|| Variant : "references"
    Order ||--o{ Payment : "is paid/refunded by"
    Order ||--o{ ShippingLabel : "is fulfilled by"
    Tenant ||--o{ AuditLog : "scopes"
    User |o--o{ AuditLog : "acts in (nullable = system)"
```

Cardinality notes:

- Stripe account ids live **only** in `stripe_accounts` (RLS-guarded).
  The `tenants` table is readable by every tenant session (storefronts need
  branding for any host), so it deliberately carries nothing sensitive.
  Onboarding status is refreshed by `account.updated` webhooks.
- An `Order` can have multiple `Payment` rows: one `charge`, zero or more
  `refund`s (partial refunds are separate rows).
- `Inventory` is one-to-one with `Variant` (PK = `variant_id`). It exists as
  its own table so stock writes contend on a narrow row and carry a `version`.

## Field conventions

- **Primary keys**: UUIDv4, client-generated.
- **Money**: integer minor units (`*_minor`, cents), `BIGINT`. Never floats.
  Currency alongside every amount, ISO 4217, always equal to the tenant's
  `default_currency` in V1.
- **Timestamps**: `TIMESTAMPTZ`, set by the database (`now()`), UTC.
- **Enums**: Python `StrEnum` stored as `VARCHAR` + CHECK (no native PG enum —
  cheap to evolve).
- **Snapshots**: `order_items.title_snapshot` and `unit_price_minor` freeze
  what the customer saw; later product edits don't rewrite history.

## What is deliberately absent (V1)

- Multi-currency (tenant is single-currency; ask before introducing).
- Soft stock holds with TTL (V1 decrements on `paid`; holds are a V2 stretch).
- Addresses/shipping-rate tables (one shipping option per tenant in V1;
  the storefront collects a shipping address on the order in Phase 5+ as JSON
  if needed, promoted to a table only when rates appear).
- Full-text search columns (Phase 10 adds a `tsvector` fallback; Elasticsearch
  is the stretch indexer).
