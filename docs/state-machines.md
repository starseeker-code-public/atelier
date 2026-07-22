# Atelier — state machines

> Phase 1 deliverable. Code: `atelier/models/enums.py`
> (`OrderState`, `ORDER_STATE_TRANSITIONS`, `can_transition`).

## Order

```
         ┌──────────────────────┐
         │       pending        │◄──────────────┐  (cart converted to order, not paid)
         └──────────┬───────────┘               │
                    │  payment_intent_created   │ failed (retryable):
                    ▼                           │ back to pending for a new intent
         ┌──────────────────────┐               │
         │       paying         ├───────────────┘
         └─────┬──────────┬─────┘
     succeeded │          │  failed (final) / customer cancelled / 24 h expiry
               ▼          ▼
       ┌───────────────┐  ┌──────────────────────┐
       │     paid      │  │      cancelled       │  (terminal)
       └───┬───────┬───┘  └──────────────────────┘
           │       │  fulfillment_started
  refunded │       ▼
           │  ┌───────────────┐
           │  │  fulfilling   ├────────────┐
           │  └───────┬───────┘            │ refunded
           │          │  shipped (label    │
           │          │  + carrier accept) │
           │          ▼                    │
           │  ┌───────────────┐            │
           │  │    shipped    ├────────────┤
           │  └───────────────┘  refunded  │
           │                               │
           ▼  ┌───────────────┐            │
           └─►│    refunded   │◄───────────┘  (terminal; means FULLY refunded)
              └───────────────┘
```

### Allowed transitions

| From | To | Trigger |
|---|---|---|
| `pending` | `paying` | checkout creates a PaymentIntent |
| `pending` | `cancelled` | customer cancels, or 24 h expiry sweep (Phase 9 cron) |
| `paying` | `paid` | `payment_intent.succeeded` webhook |
| `paying` | `pending` | allowed by the machine; unused in V1 (failures are final) |
| `paying` | `cancelled` | `payment_intent.payment_failed`, customer cancel, or abandonment |
| `paid` | `fulfilling` | artisan starts fulfillment in the dashboard |
| `paid` | `refunded` | refund before fulfillment |
| `fulfilling` | `shipped` | shipping label created + carrier accepted |
| `fulfilling` | `refunded` | refund during fulfillment |
| `shipped` | `refunded` | refund after shipping (returns) |

`cancelled` and `refunded` are terminal. Everything else is rejected by
`can_transition()` and surfaces as a 409.

### Rules bound to transitions

- Every state change writes an `audit_logs` row (before/after states).
- `pending → paying` (checkout) is the ONLY place inventory is taken
  (invariant #3), before the PaymentIntent is created; `paying → cancelled`
  restocks. `paying → paid` happens exactly once per order thanks to webhook
  dedupe (invariant #6) plus a state guard (an order not in `paying` skips
  the transition).
- Totals freeze at `paid` (invariant #2).
- Refunds do not edit the original `Payment` charge row; they append a
  `Payment(kind=refund)` row and (on full refund) move the order to `refunded`.
  A *partial* refund appends the row but may leave the order in its current
  state — the `refunded` state means "fully refunded" in V1.

## Stripe Connect onboarding (implicit machine, Phase 4)

`stripe_accounts` rows progress monotonically via `account.updated` webhooks:

```
created ──► details_submitted ──► charges_enabled ──► payouts_enabled
```

These are independent booleans reported by Stripe, not an enforced enum —
Stripe may flip them in any order; the dashboard simply renders the three flags.
Checkout requires `charges_enabled = true` for the tenant.
