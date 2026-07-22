import type { OrderOut } from "@atelier/api-types";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  FieldError,
  Input,
  Label,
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
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api } from "../../lib/api";

const shipSchema = z.object({
  carrier: z.string().min(1, "Carrier is required"),
  tracking_number: z.string().min(1, "Tracking number is required"),
  cost_minor: z.string().regex(/^\d*$/, "Whole number of minor units"),
});

type ShipValues = z.infer<typeof shipSchema>;

function ShipForm({ orderId, onDone }: { orderId: string; onDone: () => void }) {
  const queryClient = useQueryClient();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ShipValues>({
    resolver: zodResolver(shipSchema),
    defaultValues: { carrier: "", tracking_number: "", cost_minor: "" },
  });
  const [apiDetail, setApiDetail] = useState<string | null>(null);

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    try {
      await api<OrderOut>(`/dashboard/orders/${orderId}/ship`, {
        method: "POST",
        body: {
          carrier: values.carrier,
          tracking_number: values.tracking_number,
          cost_minor: values.cost_minor ? Number(values.cost_minor) : undefined,
        },
      });
      await queryClient.invalidateQueries({ queryKey: ["order", orderId] });
      await queryClient.invalidateQueries({ queryKey: ["orders"] });
      onDone();
    } catch (err) {
      setApiDetail(err instanceof Error ? err.message : "Something went wrong");
    }
  });

  return (
    <form
      onSubmit={(e) => void onSubmit(e)}
      className="grid gap-3 rounded-md border border-brand/15 bg-brand/5 p-4 md:grid-cols-[1fr_1fr_1fr_auto]"
      noValidate
    >
      <div>
        <Label htmlFor="ship-carrier">Carrier</Label>
        <Input id="ship-carrier" placeholder="UPS" {...register("carrier")} />
        <FieldError message={errors.carrier?.message} />
      </div>
      <div>
        <Label htmlFor="ship-tracking">Tracking number</Label>
        <Input id="ship-tracking" placeholder="1Z…" {...register("tracking_number")} />
        <FieldError message={errors.tracking_number?.message} />
      </div>
      <div>
        <Label htmlFor="ship-cost">Cost minor (optional)</Label>
        <Input id="ship-cost" inputMode="numeric" placeholder="0" {...register("cost_minor")} />
        <FieldError message={errors.cost_minor?.message} />
      </div>
      <div className="flex items-end gap-2">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Shipping…" : "Confirm ship"}
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
      {apiDetail ? <p className="text-sm text-red-700 md:col-span-4">{apiDetail}</p> : null}
    </form>
  );
}

export function OrderDetailPage({ orderId }: { orderId: string }) {
  const queryClient = useQueryClient();
  const [shipFormOpen, setShipFormOpen] = useState(false);
  const [confirmingRefund, setConfirmingRefund] = useState(false);

  const order = useQuery({
    queryKey: ["order", orderId],
    queryFn: () => api<OrderOut>(`/dashboard/orders/${orderId}`),
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["order", orderId] });
    await queryClient.invalidateQueries({ queryKey: ["orders"] });
  };

  const fulfill = useMutation({
    mutationFn: () => api<OrderOut>(`/dashboard/orders/${orderId}/fulfill`, { method: "POST" }),
    onSuccess: invalidate,
  });
  const refund = useMutation({
    mutationFn: () =>
      api<OrderOut>(`/orders/${orderId}/refund`, {
        method: "POST",
        headers: { "Idempotency-Key": `refund:${orderId}` }, // stable across retries
      }),
    onSuccess: async () => {
      setConfirmingRefund(false);
      await invalidate();
    },
  });

  if (order.isPending) {
    return (
      <div className="flex justify-center p-12">
        <Spinner />
      </div>
    );
  }
  if (order.error) {
    return <p className="text-sm text-red-700">{order.error.message}</p>;
  }
  if (!order.data) return null;

  const data = order.data;
  const canFulfill = data.state === "paid";
  const canShip = data.state === "fulfilling";
  const canRefund = ["paid", "fulfilling", "shipped"].includes(data.state);

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold text-ink">
          Order <span className="font-mono text-lg">{data.id.slice(0, 8)}</span>
        </h1>
        <Badge tone={ORDER_STATE_TONES[data.state] ?? "neutral"}>{data.state}</Badge>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Items</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <Table>
            <THead>
              <TR>
                <TH>Item</TH>
                <TH>Qty</TH>
                <TH>Unit price</TH>
                <TH>Line total</TH>
              </TR>
            </THead>
            <TBody>
              {data.items.map((item) => (
                <TR key={item.id}>
                  <TD className="font-medium text-ink">{item.title}</TD>
                  <TD>{item.quantity}</TD>
                  <TD>{formatMoney(item.unit_price_minor, data.currency)}</TD>
                  <TD>{formatMoney(item.unit_price_minor * item.quantity, data.currency)}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
          <div className="ml-auto w-full max-w-xs space-y-1 text-sm">
            <div className="flex justify-between">
              <span className="text-ink/60">Subtotal</span>
              <span>{formatMoney(data.subtotal_minor, data.currency)}</span>
            </div>
            <div className="flex justify-between font-semibold text-ink">
              <span>Total</span>
              <span>{formatMoney(data.total_minor, data.currency)}</span>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Actions</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-3">
            {canFulfill ? (
              <Button disabled={fulfill.isPending} onClick={() => fulfill.mutate()}>
                {fulfill.isPending ? "Fulfilling…" : "Fulfill"}
              </Button>
            ) : null}
            {canShip ? (
              <Button disabled={shipFormOpen} onClick={() => setShipFormOpen(true)}>
                Ship
              </Button>
            ) : null}
            {canRefund && !confirmingRefund ? (
              <Button variant="destructive" onClick={() => setConfirmingRefund(true)}>
                Refund
              </Button>
            ) : null}
            {!canFulfill && !canShip && !canRefund ? (
              <p className="text-sm text-ink/60">No actions available in state “{data.state}”.</p>
            ) : null}
          </div>

          {confirmingRefund ? (
            <div className="flex flex-wrap items-center gap-3 rounded-md border border-red-200 bg-red-50 p-4">
              <p className="text-sm text-red-900">
                Refund {formatMoney(data.total_minor, data.currency)} to the customer? This cannot be undone.
              </p>
              <Button variant="destructive" size="sm" disabled={refund.isPending} onClick={() => refund.mutate()}>
                {refund.isPending ? "Refunding…" : "Confirm refund"}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setConfirmingRefund(false)}>
                Cancel
              </Button>
            </div>
          ) : null}

          {shipFormOpen ? <ShipForm orderId={data.id} onDone={() => setShipFormOpen(false)} /> : null}

          {fulfill.error ? <p className="text-sm text-red-700">{fulfill.error.message}</p> : null}
          {refund.error ? <p className="text-sm text-red-700">{refund.error.message}</p> : null}
        </CardContent>
      </Card>
    </div>
  );
}
