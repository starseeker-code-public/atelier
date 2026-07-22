import type { OrderOut } from "@atelier/api-types";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  ORDER_STATE_TONES,
} from "@atelier/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearch } from "@tanstack/react-router";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { OrderSummary } from "../components/OrderSummary";
import { api } from "../lib/api";

export function OrderPage() {
  const params = useParams({ strict: false });
  const orderId = params.orderId ?? "";
  const search = useSearch({ strict: false });
  const queryClient = useQueryClient();

  const order = useQuery({
    queryKey: ["order", orderId],
    enabled: orderId.length > 0,
    queryFn: () => api.get<OrderOut>(`/orders/${orderId}`),
  });

  const cancel = useMutation({
    mutationFn: () =>
      api.post<OrderOut>(`/orders/${orderId}/cancel`, undefined, {
        idempotencyKey: `cancel:${orderId}`,
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["order", orderId], updated);
      void queryClient.invalidateQueries({ queryKey: ["orders"] });
      void queryClient.invalidateQueries({ queryKey: ["cart"] });
    },
  });

  if (order.isPending) return <PageSpinner />;
  if (order.isError) return <ErrorNote error={order.error} />;

  const data = order.data;
  const paymentSucceeded = search.redirect_status === "succeeded";

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      {paymentSucceeded && (
        <p role="status" className="rounded-md bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          Thank you! Your payment was submitted — the order status below will update shortly.
        </p>
      )}

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>
              Order <span className="font-mono text-base">{data.id.slice(0, 8)}</span>
            </CardTitle>
            <Badge tone={ORDER_STATE_TONES[data.state] ?? "neutral"}>{data.state}</Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <OrderSummary order={data} />
          {(data.state === "pending" || data.state === "paying") && (
            <Button
              variant="destructive"
              size="sm"
              disabled={cancel.isPending}
              onClick={() => cancel.mutate()}
            >
              {cancel.isPending ? "Cancelling…" : "Cancel order"}
            </Button>
          )}
          {cancel.isError && <ErrorNote error={cancel.error} />}
        </CardContent>
      </Card>

      <Link to="/account" className="inline-block text-brand underline">
        Back to your account
      </Link>
    </div>
  );
}
