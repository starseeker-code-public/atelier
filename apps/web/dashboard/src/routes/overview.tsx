import type { AccountStatusOut, OrderOut, ProductOut } from "@atelier/api-types";
import {
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  ORDER_STATE_TONES,
  Spinner,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  formatMoney,
} from "@atelier/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { api } from "../lib/api";

function BoolBadge({ value }: { value: boolean }) {
  return <Badge tone={value ? "success" : "warning"}>{value ? "Yes" : "No"}</Badge>;
}

export function OverviewPage() {
  const products = useQuery({
    queryKey: ["products"],
    queryFn: () => api<ProductOut[]>("/dashboard/products"),
  });
  const orders = useQuery({
    queryKey: ["orders", ""],
    queryFn: () => api<OrderOut[]>("/dashboard/orders"),
  });
  const stripe = useQuery({
    queryKey: ["stripe-status"],
    queryFn: () => api<AccountStatusOut>("/stripe/account/status"),
  });

  const recentOrders = (orders.data ?? []).slice(0, 5);

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-ink">Overview</h1>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Stripe payouts</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {stripe.isPending ? <Spinner /> : null}
            {stripe.error ? <p className="text-sm text-red-700">{stripe.error.message}</p> : null}
            {stripe.data ? (
              <>
                <div className="flex items-center justify-between text-sm">
                  <span>Connected</span>
                  <BoolBadge value={stripe.data.connected} />
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span>Charges enabled</span>
                  <BoolBadge value={stripe.data.charges_enabled} />
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span>Payouts enabled</span>
                  <BoolBadge value={stripe.data.payouts_enabled} />
                </div>
              </>
            ) : null}
            <Link to="/stripe" className="inline-block pt-1 text-sm font-medium text-ink underline">
              Manage Stripe
            </Link>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Catalog</CardTitle>
          </CardHeader>
          <CardContent>
            {products.isPending ? <Spinner /> : null}
            {products.error ? <p className="text-sm text-red-700">{products.error.message}</p> : null}
            {products.data ? (
              <p className="text-4xl font-semibold text-ink">
                {products.data.length}
                <span className="ml-2 text-base font-normal text-ink/60">
                  product{products.data.length === 1 ? "" : "s"}
                </span>
              </p>
            ) : null}
            <Link to="/products" className="mt-2 inline-block text-sm font-medium text-ink underline">
              Manage products
            </Link>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Recent orders</CardTitle>
        </CardHeader>
        <CardContent>
          {orders.isPending ? <Spinner /> : null}
          {orders.error ? <p className="text-sm text-red-700">{orders.error.message}</p> : null}
          {orders.data && recentOrders.length === 0 ? (
            <p className="text-sm text-ink/60">No orders yet.</p>
          ) : null}
          {recentOrders.length > 0 ? (
            <Table>
              <THead>
                <TR>
                  <TH>Order</TH>
                  <TH>State</TH>
                  <TH>Total</TH>
                </TR>
              </THead>
              <TBody>
                {recentOrders.map((order) => (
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
                    <TD>{formatMoney(order.total_minor, order.currency)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
