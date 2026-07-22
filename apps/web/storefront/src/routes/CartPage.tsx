import type { OrderOut } from "@atelier/api-types";
import {
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  formatMoney,
} from "@atelier/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { api } from "../lib/api";
import { useCart } from "../lib/cart";

export function CartPage() {
  const cart = useCart();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const removeItem = useMutation({
    mutationFn: (itemId: string) => api.delete<OrderOut>(`/cart/items/${itemId}`),
    onSuccess: (order) => queryClient.setQueryData(["cart"], order),
  });

  if (cart.isPending) return <PageSpinner />;
  if (cart.isError) return <ErrorNote error={cart.error} />;

  const order = cart.data;
  if (!order || order.items.length === 0) {
    return (
      <div className="py-16 text-center">
        <h1 className="font-serif text-2xl font-semibold">Your cart is empty</h1>
        <p className="mt-2 text-ink/60">Find something you love in the shop.</p>
        <Link to="/" className="mt-4 inline-block text-brand underline">
          Browse products
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="font-serif text-2xl font-semibold">Your cart</h1>

      <Card>
        <CardContent className="pt-5">
          <Table>
            <THead>
              <TR>
                <TH>Item</TH>
                <TH>Qty</TH>
                <TH>Price</TH>
                <TH>Line total</TH>
                <TH>
                  <span className="sr-only">Remove</span>
                </TH>
              </TR>
            </THead>
            <TBody>
              {order.items.map((item) => (
                <TR key={item.id}>
                  <TD className="font-medium">{item.title}</TD>
                  <TD className="tabular-nums">{item.quantity}</TD>
                  <TD className="tabular-nums">
                    {formatMoney(item.unit_price_minor, order.currency)}
                  </TD>
                  <TD className="tabular-nums">
                    {formatMoney(item.unit_price_minor * item.quantity, order.currency)}
                  </TD>
                  <TD>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={removeItem.isPending}
                      onClick={() => removeItem.mutate(item.id)}
                      aria-label={`Remove ${item.title} from cart`}
                    >
                      Remove
                    </Button>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
          {removeItem.isError && (
            <div className="mt-3">
              <ErrorNote error={removeItem.error} />
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Summary</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="space-y-1 text-sm">
            <div className="flex justify-between">
              <dt className="text-ink/60">Subtotal</dt>
              <dd className="tabular-nums">{formatMoney(order.subtotal_minor, order.currency)}</dd>
            </div>
            <div className="flex justify-between text-base font-semibold">
              <dt>Total</dt>
              <dd className="tabular-nums">{formatMoney(order.total_minor, order.currency)}</dd>
            </div>
          </dl>
          <Button className="mt-5 w-full" onClick={() => void navigate({ to: "/checkout" })}>
            Checkout
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
