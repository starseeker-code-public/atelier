import type { AccountStatusOut } from "@atelier/api-types";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Spinner } from "@atelier/ui";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";

function StatusRow({ label, value }: { label: string; value: boolean }) {
  return (
    <div className="flex items-center justify-between border-b border-brand/10 py-2 text-sm last:border-b-0">
      <span>{label}</span>
      <Badge tone={value ? "success" : "warning"}>{value ? "Yes" : "No"}</Badge>
    </div>
  );
}

export function StripePage() {
  const status = useQuery({
    queryKey: ["stripe-status"],
    queryFn: () => api<AccountStatusOut>("/stripe/account/status"),
  });

  const connect = useMutation({
    mutationFn: () => api<{ url: string }>("/stripe/connect", { method: "POST" }),
    onSuccess: (data) => {
      window.location.href = data.url;
    },
  });

  return (
    <div className="max-w-xl space-y-6">
      <h1 className="text-2xl font-semibold text-ink">Stripe</h1>
      <Card>
        <CardHeader>
          <CardTitle>Account status</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {status.isPending ? <Spinner /> : null}
          {status.error ? <p className="text-sm text-red-700">{status.error.message}</p> : null}
          {status.data ? (
            <div>
              <div className="mb-3 flex items-center gap-2">
                <span className="text-sm font-medium">Connected</span>
                <Badge tone={status.data.connected ? "success" : "danger"}>
                  {status.data.connected ? "Yes" : "No"}
                </Badge>
              </div>
              <StatusRow label="Details submitted" value={status.data.details_submitted} />
              <StatusRow label="Charges enabled" value={status.data.charges_enabled} />
              <StatusRow label="Payouts enabled" value={status.data.payouts_enabled} />
            </div>
          ) : null}

          <div className="space-y-2 pt-2">
            <Button disabled={connect.isPending} onClick={() => connect.mutate()}>
              {connect.isPending ? "Redirecting…" : "Connect with Stripe"}
            </Button>
            {connect.error ? (
              <p className="text-sm text-red-700">
                Stripe onboarding is unavailable right now ({connect.error.message}). Try again later.
              </p>
            ) : null}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
