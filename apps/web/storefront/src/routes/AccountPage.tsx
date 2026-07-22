import type { CustomerMeOut, OrderOut } from "@atelier/api-types";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  FieldError,
  Label,
  ORDER_STATE_TONES,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  cn,
  formatMoney,
} from "@atelier/ui";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { RefInput } from "../components/form";
import { api, friendlyMessage } from "../lib/api";
import { clearCartId } from "../lib/cart";
import { useMe } from "../lib/hooks";

export function AccountPage() {
  const me = useMe();
  if (me.isPending) return <PageSpinner />;
  if (me.isError) return <ErrorNote error={me.error} />;
  if (me.data) return <ProfileView me={me.data} />;
  return <AuthTabs />;
}

/* ------------------------------- auth forms ------------------------------ */

const credentialsSchema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});
type CredentialsValues = z.infer<typeof credentialsSchema>;

function AuthTabs() {
  const [tab, setTab] = useState<"login" | "register">("login");
  return (
    <div className="mx-auto max-w-md">
      <Card>
        <CardHeader>
          <div role="tablist" aria-label="Account" className="grid grid-cols-2 gap-1 rounded-md bg-brand/10 p-1">
            {(["login", "register"] as const).map((value) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={tab === value}
                onClick={() => setTab(value)}
                className={cn(
                  "rounded px-3 py-2 text-sm font-medium transition-colors",
                  tab === value ? "bg-white text-ink shadow-sm" : "text-ink/60 hover:text-ink",
                )}
              >
                {value === "login" ? "Sign in" : "Create account"}
              </button>
            ))}
          </div>
        </CardHeader>
        <CardContent>{tab === "login" ? <LoginForm /> : <RegisterForm />}</CardContent>
      </Card>
      <p className="mt-4 text-center text-sm text-ink/60">
        Forgot your password?{" "}
        <Link to="/reset" className="text-brand underline">
          Reset it
        </Link>
      </p>
    </div>
  );
}

export function LoginForm() {
  const queryClient = useQueryClient();
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<CredentialsValues>({ resolver: zodResolver(credentialsSchema) });

  const onSubmit = handleSubmit(async (values) => {
    setServerError(null);
    try {
      const me = await api.post<CustomerMeOut>("/auth/customer/login", values);
      queryClient.setQueryData(["me"], me);
      void queryClient.invalidateQueries({ queryKey: ["cart"] });
    } catch (error) {
      setServerError(friendlyMessage(error));
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      <div>
        <Label htmlFor="login-email">Email</Label>
        <RefInput id="login-email" type="email" autoComplete="email" {...register("email")} />
        <FieldError message={errors.email?.message} />
      </div>
      <div>
        <Label htmlFor="login-password">Password</Label>
        <RefInput
          id="login-password"
          type="password"
          autoComplete="current-password"
          {...register("password")}
        />
        <FieldError message={errors.password?.message} />
      </div>
      {serverError && (
        <p role="alert" className="text-sm text-red-700">
          {serverError}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={isSubmitting}>
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}

function RegisterForm() {
  const queryClient = useQueryClient();
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<CredentialsValues>({ resolver: zodResolver(credentialsSchema) });

  const onSubmit = handleSubmit(async (values) => {
    setServerError(null);
    try {
      const me = await api.post<CustomerMeOut>("/auth/customer/register", values);
      queryClient.setQueryData(["me"], me);
    } catch (error) {
      setServerError(friendlyMessage(error));
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      <div>
        <Label htmlFor="register-email">Email</Label>
        <RefInput id="register-email" type="email" autoComplete="email" {...register("email")} />
        <FieldError message={errors.email?.message} />
      </div>
      <div>
        <Label htmlFor="register-password">Password</Label>
        <RefInput
          id="register-password"
          type="password"
          autoComplete="new-password"
          {...register("password")}
        />
        <FieldError message={errors.password?.message} />
      </div>
      {serverError && (
        <p role="alert" className="text-sm text-red-700">
          {serverError}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={isSubmitting}>
        {isSubmitting ? "Creating account…" : "Create account"}
      </Button>
    </form>
  );
}

/* --------------------------------- profile ------------------------------- */

function ProfileView({ me }: { me: CustomerMeOut }) {
  const queryClient = useQueryClient();

  const orders = useQuery({
    queryKey: ["orders"],
    queryFn: () => api.get<OrderOut[]>("/orders"),
  });

  const logout = useMutation({
    mutationFn: () => api.post<undefined>("/auth/customer/logout"),
    onSuccess: () => {
      clearCartId();
      queryClient.setQueryData(["me"], null);
      queryClient.setQueryData(["cart"], null);
      void queryClient.invalidateQueries({ queryKey: ["orders"] });
    },
  });

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Your account</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="font-medium">{me.email}</span>
            <Badge tone={me.email_verified ? "success" : "warning"}>
              {me.email_verified ? "Verified" : "Unverified"}
            </Badge>
          </div>
          <Button
            variant="secondary"
            size="sm"
            disabled={logout.isPending}
            onClick={() => logout.mutate()}
          >
            Sign out
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Order history</CardTitle>
        </CardHeader>
        <CardContent>
          {orders.isPending ? (
            <PageSpinner />
          ) : orders.isError ? (
            <ErrorNote error={orders.error} />
          ) : orders.data.length === 0 ? (
            <p className="py-6 text-center text-sm text-ink/60">No orders yet.</p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Order</TH>
                  <TH>Status</TH>
                  <TH>Items</TH>
                  <TH>Total</TH>
                  <TH>
                    <span className="sr-only">View</span>
                  </TH>
                </TR>
              </THead>
              <TBody>
                {orders.data.map((order) => (
                  <TR key={order.id}>
                    <TD className="font-mono text-xs">{order.id.slice(0, 8)}</TD>
                    <TD>
                      <Badge tone={ORDER_STATE_TONES[order.state] ?? "neutral"}>
                        {order.state}
                      </Badge>
                    </TD>
                    <TD className="tabular-nums">
                      {order.items.reduce((sum, item) => sum + item.quantity, 0)}
                    </TD>
                    <TD className="tabular-nums">
                      {formatMoney(order.total_minor, order.currency)}
                    </TD>
                    <TD>
                      <Link
                        to="/orders/$orderId"
                        params={{ orderId: order.id }}
                        className="text-brand underline"
                      >
                        View
                      </Link>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
