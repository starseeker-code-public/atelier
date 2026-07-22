# OWASP Top 10 (2021) checklist — Atelier V1

> Phase 11 deliverable. Each item is addressed or explicitly risk-accepted.
> Enforcement locations link to code; tests named where they exist.

## A01 — Broken Access Control — ✅ addressed
- Tenant isolation enforced by Postgres RLS, fail-closed (docs/multi-tenancy.md);
  fuzz-tested across every business table (`test_rls.py`).
- Dashboard writes run on an RLS-scoped session (`get_owner_session`) —
  cross-tenant access 404s (`test_catalog.py`, `test_audit.py`).
- Customer resources checked for ownership (`test_checkout.py` cross-customer 404s).
- Platform (RLS-bypassing) sessions used only for tenant resolution, owner auth,
  webhooks and refunds — refunds filter `tenant_id` explicitly.

## A02 — Cryptographic Failures — ✅ addressed
- Passwords: Argon2id (t=3, m=64MiB, p=4). Sessions/tokens: 256-bit
  `secrets.token_urlsafe`. JWTs: HS256 with pinned algorithm list, `kid` map
  for rotation. TLS termination + HSTS (1y, preload) at the edge; HSTS header
  set by the API in production. Secrets are env-only; gitleaks in pre-commit
  and `sk_live_` grep blocks live Stripe keys.

## A03 — Injection — ✅ addressed
- SQLAlchemy bound parameters everywhere; the few raw SQL statements
  (inventory, GUC, stock set) use named binds. Table names in the RLS
  migration are static literals.
- No shell-outs, no template rendering of user input (emails are plain text).

## A04 — Insecure Design — ✅ addressed
- Money: integer minor units; server recomputes totals; DB-level state machine
  (conditional UPDATEs); idempotency keys on money POSTs; webhook
  signature → claim lease → state guard (docs/security.md). Orphaned charges
  are recorded + flagged, never silently dropped; refunds are manual-first.

## A05 — Security Misconfiguration — ✅ addressed
- Security headers on every response (X-Frame-Options DENY, nosniff,
  Referrer-Policy, minimal Permissions-Policy, CSP `default-src 'none'` on the
  JSON API; SPA CSPs allow only 'self' + js.stripe.com, set at the edge).
- **Documented CSP deviations from the brief's "no unsafe-inline"**:
  `style-src 'unsafe-inline'` (SPA inline style attributes; script-src stays
  strict, which is what matters) and `img-src https:` (artisan product images
  live on arbitrary hosts). Stripe telemetry (`r.stripe.com`) is deliberately
  not allow-listed — Stripe.js tolerates it; re-check Stripe's CSP guidance
  before go-live. Production boot fails fast on placeholder SECRET_KEY or
  STRIPE_FAKE.
- Cookies: httpOnly (except the deliberate CSRF mirror), SameSite=Lax,
  Secure outside dev/test. FastAPI docs/openapi remain enabled — accepted
  for V1 (no secrets in the schema); revisit for production exposure.

## A06 — Vulnerable & Outdated Components — ✅ addressed (process)
- `uv.lock`/`package-lock.json` pin everything; CI runs `pip-audit` and
  `npm audit`; Dependabot weekly (`.github/dependabot.yml`, Phase 12).

## A07 — Identification & Authentication Failures — ✅ addressed
- Rate limits: 5/15min per (ip,email) login, 10/h signup, 30/h token
  endpoints (Redis token buckets, server-clocked).
- Timing-safe unknown-email login; password reset revokes customer sessions;
  refresh re-loads the user; verification/reset tokens single-use with TTL.
- **Risk accepted**: signup/registration return 409 on duplicates (user
  enumeration oracle) — deliberate UX trade-off, throttled by rate limits.
- **Risk accepted**: owner refresh JWTs have no revocation list (15-min
  access + DB re-check on refresh bounds the damage window).

## A08 — Software & Data Integrity Failures — ✅ addressed
- Stripe webhooks signature-verified before any processing; replay-deduped;
  append-only audit log enforced at the DB (`REVOKE UPDATE, DELETE`).
- CI installs from lockfiles only. No dynamic code loading.

## A09 — Security Logging & Monitoring Failures — ✅ addressed
- Append-only audit rows for every money-touching/admin action with actor,
  ip, user-agent, request-id; structlog JSON in production; CRITICAL logs on
  payment anomalies. PII (emails, addresses) kept out of logs — asserted by
  test (`test_password_never_appears_in_logs`).

## A10 — Server-Side Request Forgery — ✅ addressed
- The API never fetches user-supplied URLs. `primary_image_url` is passed to
  Anthropic's fetcher (their egress, not ours) and rendered by browsers.
  Postmark/Stripe/Anthropic endpoints are hardcoded constants.

---

### Operational follow-ups (deploy-time, Phase 12+)
- Run CSP report-only on the SPAs for a week before enforcing (brief §16).
- `securityheaders.com` scan against a tenant subdomain after deploy.
- ZAP baseline scan against staging.
- Set `forwarded-allow-ips` (trusted proxy) so client IPs behind Caddy are
  real — until then rate-limit buckets key on the proxy hop in production.
