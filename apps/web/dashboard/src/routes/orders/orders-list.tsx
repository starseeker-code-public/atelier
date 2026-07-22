import type { OrderOut } from "@atelier/api-types";
import { Badge, Label, ORDER_STATE_TONES, Spinner, TBody, TD, TH, THead, TR, Table, formatMoney } from "@atelier/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { api } from "../../lib/api";

const ORDER_STATES = ["pending", "paying", "paid", "fulfilling", "shipped", "refunded", "cancelled"] as const;

export function OrdersListPage() {
  const [stateFilter, setStateFilter] = useState("");
  const orders = useQuery({
    queryKey: ["orders", stateFilter],
    queryFn: () =>
      api<OrderOut[]>(`/dashboard/orders${stateFilter ? `?state=${encodeURIComponent(stateFilter)}` : ""}`),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl font-semibold text-ink">Orders</h1>
        <div>
          <Label htmlFor="order-state-filter">State</Label>
          <select
            id="order-state-filter"
            className="h-10 rounded-md border border-brand/25 bg-white px-3 text-sm text-ink"
            value={stateFilter}
            onChange={(e) => setStateFilter(e.target.value)}
          >
            <option value="">All states</option>
            {ORDER_STATES.map((state) => (
              <option key={state} value={state}>
                {state}
              </option>
            ))}
          </select>
        </div>
      </div>

      {orders.isPending ? <Spinner /> : null}
      {orders.error ? <p className="text-sm text-red-700">{orders.error.message}</p> : null}

      {orders.data ? (
        orders.data.length === 0 ? (
          <p className="text-sm text-ink/60">No orders{stateFilter ? ` in state “${stateFilter}”` : ""}.</p>
        ) : (
          <Table>
            <THead>
              <TR>
                <TH>Order</TH>
                <TH>State</TH>
                <TH>Items</TH>
                <TH>Total</TH>
              </TR>
            </THead>
            <TBody>
              {orders.data.map((order) => (
                <TR key={order.id}>
                  <TD>
                    <Link
                      to="/orders/$orderId"
                      params={{ orderId: order.id }}
                      className="font-mono text-xs underline"
                    >
                      {order.id.slice(0, 8)}
                    </Link>
                  </TD>
                  <TD>
                    <Badge tone={ORDER_STATE_TONES[order.state] ?? "neutral"}>{order.state}</Badge>
                  </TD>
                  <TD>{order.items.reduce((sum, item) => sum + item.quantity, 0)}</TD>
                  <TD>{formatMoney(order.total_minor, order.currency)}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )
      ) : null}
    </div>
  );
}
