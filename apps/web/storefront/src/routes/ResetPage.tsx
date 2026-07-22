import { Button, Card, CardContent, CardHeader, CardTitle, FieldError, Label } from "@atelier/ui";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link, useSearch } from "@tanstack/react-router";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { RefInput } from "../components/form";
import { api, friendlyMessage } from "../lib/api";

const requestSchema = z.object({
  email: z.string().email("Enter a valid email address"),
});
type RequestValues = z.infer<typeof requestSchema>;

const confirmSchema = z.object({
  token: z.string().min(1, "Paste the token from your email"),
  new_password: z.string().min(8, "Password must be at least 8 characters"),
});
type ConfirmValues = z.infer<typeof confirmSchema>;

export function ResetPage() {
  const search = useSearch({ strict: false });
  const initialToken = typeof search.token === "string" ? search.token : "";

  return (
    <div className="mx-auto max-w-md space-y-6">
      <h1 className="font-serif text-2xl font-semibold">Reset your password</h1>
      <RequestResetCard />
      <ConfirmResetCard initialToken={initialToken} />
      <p className="text-center text-sm text-ink/60">
        Remembered it?{" "}
        <Link to="/account" className="text-brand underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}

function RequestResetCard() {
  const [sent, setSent] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RequestValues>({ resolver: zodResolver(requestSchema) });

  const onSubmit = handleSubmit(async (values) => {
    setServerError(null);
    try {
      await api.post<undefined>("/auth/password-reset/request", values);
      setSent(true);
    } catch (error) {
      setServerError(friendlyMessage(error));
    }
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Request a reset link</CardTitle>
      </CardHeader>
      <CardContent>
        {sent ? (
          <p role="status" className="text-sm text-emerald-800">
            If that address has an account, a reset email is on its way.
          </p>
        ) : (
          <form onSubmit={onSubmit} noValidate className="space-y-4">
            <div>
              <Label htmlFor="reset-email">Email</Label>
              <RefInput
                id="reset-email"
                type="email"
                autoComplete="email"
                {...register("email")}
              />
              <FieldError message={errors.email?.message} />
            </div>
            {serverError && (
              <p role="alert" className="text-sm text-red-700">
                {serverError}
              </p>
            )}
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Sending…" : "Send reset link"}
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

function ConfirmResetCard({ initialToken }: { initialToken: string }) {
  const [done, setDone] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ConfirmValues>({
    resolver: zodResolver(confirmSchema),
    defaultValues: { token: initialToken, new_password: "" },
  });

  const onSubmit = handleSubmit(async (values) => {
    setServerError(null);
    try {
      await api.post<undefined>("/auth/password-reset/confirm", values);
      setDone(true);
    } catch (error) {
      setServerError(friendlyMessage(error));
    }
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Choose a new password</CardTitle>
      </CardHeader>
      <CardContent>
        {done ? (
          <p role="status" className="text-sm text-emerald-800">
            Password updated.{" "}
            <Link to="/account" className="text-brand underline">
              Sign in
            </Link>
          </p>
        ) : (
          <form onSubmit={onSubmit} noValidate className="space-y-4">
            <div>
              <Label htmlFor="reset-token">Reset token</Label>
              <RefInput id="reset-token" type="text" {...register("token")} />
              <FieldError message={errors.token?.message} />
            </div>
            <div>
              <Label htmlFor="reset-new-password">New password</Label>
              <RefInput
                id="reset-new-password"
                type="password"
                autoComplete="new-password"
                {...register("new_password")}
              />
              <FieldError message={errors.new_password?.message} />
            </div>
            {serverError && (
              <p role="alert" className="text-sm text-red-700">
                {serverError}
              </p>
            )}
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Updating…" : "Set new password"}
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
