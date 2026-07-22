# Atelier — multi-tenancy model

> Phase 2 deliverable. Enforces invariant #1 (tenant isolation).

## The idea

Isolation is enforced by the **database**, not by remembering to add
`WHERE tenant_id = ...` to every query. A query that forgets the filter
returns zero rows instead of leaking another artisan's data.

Three pieces:

1. **Subdomain → tenant middleware** (`atelier/tenants/middleware.py`).
   `Host: <slug>.atelier.<domain>` resolves the `Tenant` by slug and stores it
   on `request.state.tenant`. Platform hosts (`atelier.<domain>`, `www.`,
   `api.`, `dashboard.`) carry no tenant. Unknown slugs are a 404 before any
   route runs.

2. **Two database roles** (`atelier/db.py`):

   | Role | Used by | RLS |
   |---|---|---|
   | `atelier_app` | every tenant-scoped request (`get_session`) | **enforced** |
   | `atelier` (table owner) | Alembic migrations, tenant resolution, owner signup, admin (`get_platform_session`) | bypassed (owner exemption) |

   The app role is created by migration `8e41b7c9d2a0` with a dev password;
   production overrides it out of band (`ALTER ROLE atelier_app PASSWORD ...`).

3. **Row-level security policies** on every table with `tenant_id`:

   ```sql
   ALTER TABLE products ENABLE ROW LEVEL SECURITY;
   CREATE POLICY tenant_isolation ON products
       USING (tenant_id::text = current_setting('app.tenant_id', true))
       WITH CHECK (tenant_id::text = current_setting('app.tenant_id', true));
   ```

   `current_setting(..., true)` returns NULL when unset, so a session that
   never set `app.tenant_id` sees (and can write) **nothing** — fail closed.
   `WITH CHECK` also blocks inserting/updating rows for a *different* tenant.

   The `tenants` table itself has no `tenant_id`; the app role may only
   SELECT it (storefronts need branding). Writes go through the platform role.

## Request lifecycle

```
request → tenant_middleware (resolve slug, platform engine)
        → get_session dependency:
              BEGIN;
              SELECT set_config('app.tenant_id', '<uuid>', true);  -- SET LOCAL semantics
              ... handlers flush, never commit ...
              COMMIT;  -- on clean exit (rollback on exception)
```

One transaction per request. The GUC is transaction-local, so it can never
leak across pooled connections (covered by a request-sequence test). Handlers
must **not** call `commit()` — the `session.begin()` context is then closed,
so the next statement raises `InvalidRequestError` → a loud 500, never a
silent cross-tenant result.

## Why not FORCE ROW LEVEL SECURITY?

`FORCE` would subject the owner role to the policies too, breaking
migrations and platform operations (tenant resolution has no tenant context
yet). The owner role is the deliberate, narrow escape hatch — equivalent to
the `BYPASSRLS` admin role the brief calls for — and application code only
reaches it through `get_platform_session`, which no tenant-scoped route uses.

## Tests (`atelier/tests/test_rls.py`)

- Cross-tenant fuzz: for **every** business table, tenant A sees exactly its
  own rows and zero of tenant B's.
- No GUC → zero rows everywhere.
- Inserting a row with another tenant's `tenant_id` → rejected (`WITH CHECK`).
- App role cannot write `tenants`.
