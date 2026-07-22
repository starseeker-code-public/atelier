# Atelier — security notes

> Started in the Phase 3–5 review cycle; Phase 11 (hardening) expands this
> into the full checklist alongside docs/owasp.md.

## Auth decisions and accepted trade-offs

- **Password reset revokes sessions.** Customer sessions are server-side
  (Redis) and indexed per user; `password-reset/confirm` deletes them all
  (OWASP ASVS 3.3). Owner access JWTs are stateless but live only 15 minutes,
  and the refresh endpoint re-loads the user from the DB — a deleted or
  demoted owner stops minting tokens at the next refresh. Full refresh-token
  revocation lists are deliberately out of V1 scope.
- **User enumeration**: login is timing-safe (dummy Argon2 verify) and
  password-reset requests always return 202. Signup/registration *do* return
  409 on duplicates — a deliberate UX trade-off, throttled by the per-IP
  signup rate limit (10/hour default). Revisit in Phase 11 if needed.
- **Owner email uniqueness** is enforced at the DB (partial unique index on
  `lower(email) WHERE role='owner'`), so concurrent signups cannot create
  duplicate owner accounts.
- **Cookies**: httpOnly + SameSite=Lax always; `Secure` everywhere except
  `environment` ∈ {development, test} (fail-toward-secure for unknown values).

## Payments exactly-once model

- Order state transitions are conditional UPDATEs (`WHERE state = expected`)
  — the state machine is enforced by Postgres, not Python memory. Side
  effects (Payment rows, restock, emails) run only after a won transition.
- Webhook intake: signature verify → Redis claim (`processing` → `done`
  promoted only after the DB commit; released on failure so Stripe's retry is
  processed, not dropped) → conditional transition as the final guard.
- A successful charge landing on a cancelled/refunded order is recorded as a
  Payment row + `payment.orphaned_success` audit entry + CRITICAL log for
  manual reconciliation. Money is never moved automatically (brief §2).
- Cancelling a `paying` order requires the Stripe-side PaymentIntent cancel
  to succeed first; if Stripe reports the payment already went through, the
  cancel is refused (409) and the webhook decides.
- Client idempotency claims are released when nothing durable happened, and
  retained (with the cached response) after a successful commit. If response
  caching fails post-commit the claim is kept: replays 409 until the TTL —
  annoying but never double-executes a committed money operation.
