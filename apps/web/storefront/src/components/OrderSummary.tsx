import type { OrderOut } from "@atelier/api-types";
import { formatMoney } from "@atelier/ui";

/** Line items plus subtotal/total, shared by checkout and order pages. */
export function OrderSummary({ order }: { order: OrderOut }) {
  return (
    <div>
      <ul className="divide-y divide-brand/10">
        {order.items.map((item) => (
          <li key={item.id} className="flex items-center justify-between gap-3 py-2 text-sm">
            <span>
              {item.title} <span className="text-ink/50">&times; {item.quantity}</span>
            </span>
            <span className="tabular-nums">
              {formatMoney(item.unit_price_minor * item.quantity, order.currency)}
            </span>
          </li>
        ))}
      </ul>
      <dl className="mt-3 space-y-1 border-t border-brand/15 pt-3 text-sm">
        <div className="flex justify-between">
          <dt className="text-ink/60">Subtotal</dt>
          <dd className="tabular-nums">{formatMoney(order.subtotal_minor, order.currency)}</dd>
        </div>
        <div className="flex justify-between font-semibold">
          <dt>Total</dt>
          <dd className="tabular-nums">{formatMoney(order.total_minor, order.currency)}</dd>
        </div>
      </dl>
    </div>
  );
}
