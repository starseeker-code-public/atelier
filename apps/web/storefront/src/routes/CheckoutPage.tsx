import type { CheckoutOut } from "@atelier/api-types";
import { Button, Card, CardContent, CardHeader, CardTitle } from "@atelier/ui";
import { Elements, PaymentElement, useElements, useStripe } from "@stripe/react-stripe-js";
import { loadStripe } from "@stripe/stripe-js";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { OrderSummary } from "../components/OrderSummary";
import { api } from "../lib/api";
import { getCartId } from "../lib/cart";
import { useConfig } from "../lib/hooks";

export function CheckoutPage() {
  // Capture the cart id once: checkout success clears localStorage and we
  // must keep rendering the payment form for that order afterwards.
  const [orderId] = useState<string | null>(getCartId);
  const queryClient = useQueryClient();
  const config = useConfig();

  // A query (not a mutation) so React StrictMode's double effects can never
  // fire the POST twice — react-query dedupes on the key.
  const checkout = useQuery({
    queryKey: ["checkout", orderId],
    enabled: orderId !== null,
    retry: false,
    staleTime: Infinity,
    queryFn: () =>
      // Deterministic key: a refresh or remount replays the SAME checkout and
      // gets the same client_secret back instead of a dead 409.
      api.post<CheckoutOut>(
        "/checkout",
        { order_id: orderId },
        { idempotencyKey: `checkout:${orderId}` },
      ),
  });

  useEffect(() => {
    if (checkout.data) {
      // The cart id stays until the order leaves `pending` server-side —
      // fetchCart clears it then. Clearing here would strand a paying order
      // (and its reserved stock) behind a refresh with no way back.
      void queryClient.invalidateQueries({ queryKey: ["cart"] });
    }
  }, [checkout.data, queryClient]);

  if (!orderId) {
    return (
      <div className="py-16 text-center">
        <h1 className="font-serif text-2xl font-semibold">Nothing to check out</h1>
        <p className="mt-2 text-ink/60">Your cart is empty.</p>
        <Link to="/" className="mt-4 inline-block text-brand underline">
          Browse products
        </Link>
      </div>
    );
  }

  if (checkout.isPending || config.isPending) return <PageSpinner />;

  if (checkout.isError) {
    return (
      <div className="mx-auto max-w-md space-y-4">
        <h1 className="font-serif text-2xl font-semibold">Checkout</h1>
        <ErrorNote error={checkout.error} />
        <Link to="/cart" className="inline-block text-brand underline">
          Back to cart
        </Link>
      </div>
    );
  }

  const { order, client_secret } = checkout.data;
  const publishableKey = config.data?.stripe_publishable_key ?? "";

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <h1 className="font-serif text-2xl font-semibold">Checkout</h1>
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Order summary</CardTitle>
          </CardHeader>
          <CardContent>
            <OrderSummary order={order} />
          </CardContent>
        </Card>

        {publishableKey ? (
          <PaymentCard
            publishableKey={publishableKey}
            clientSecret={client_secret}
            orderId={order.id}
          />
        ) : (
          <Card>
            <CardHeader>
              <CardTitle>Payments are not configured yet</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-ink/70">
              <p>
                This shop has not finished setting up payments. Your order has been saved — please
                check back soon to complete it.
              </p>
              <Link
                to="/orders/$orderId"
                params={{ orderId: order.id }}
                className="inline-block text-brand underline"
              >
                View order
              </Link>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}

function PaymentCard({
  publishableKey,
  clientSecret,
  orderId,
}: {
  publishableKey: string;
  clientSecret: string;
  orderId: string;
}) {
  const stripePromise = useMemo(() => loadStripe(publishableKey), [publishableKey]);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Payment</CardTitle>
      </CardHeader>
      <CardContent>
        <Elements stripe={stripePromise} options={{ clientSecret }}>
          <PaymentForm orderId={orderId} />
        </Elements>
      </CardContent>
    </Card>
  );
}

function PaymentForm({ orderId }: { orderId: string }) {
  const stripe = useStripe();
  const elements = useElements();
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!stripe || !elements) return;
    setSubmitting(true);
    setError(null);
    const result = await stripe.confirmPayment({
      elements,
      confirmParams: {
        return_url: `${window.location.origin}/orders/${orderId}`,
      },
    });
    // On success Stripe redirects to return_url; we only land here on error.
    if (result.error) {
      setError(result.error.message ?? "Payment failed. Please try again.");
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <PaymentElement />
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={!stripe || submitting}>
        {submitting ? "Processing…" : "Pay"}
      </Button>
    </form>
  );
}
