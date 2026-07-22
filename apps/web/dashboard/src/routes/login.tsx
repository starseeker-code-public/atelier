import type { AccessTokenOut } from "@atelier/api-types";
import { Button, Card, CardContent, CardHeader, CardTitle, FieldError, Input, Label } from "@atelier/ui";
import { Link, useNavigate } from "@tanstack/react-router";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../lib/api";
import { setAccessToken } from "../lib/auth";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(1, "Password is required"),
});

type LoginValues = z.infer<typeof loginSchema>;

export function LoginPage() {
  const navigate = useNavigate();
  const [apiDetail, setApiDetail] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    try {
      const token = await api<AccessTokenOut>("/auth/owner/login", {
        method: "POST",
        body: values,
        auth: false,
      });
      setAccessToken(token.access_token);
      await navigate({ to: "/" });
    } catch (err) {
      setApiDetail(err instanceof ApiError ? err.detail : "Something went wrong");
    }
  });

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>Sign in to Atelier</CardTitle>
          <p className="text-sm text-ink/60">Manage your shop, products and orders.</p>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void onSubmit(e)} className="space-y-4" noValidate>
            <div>
              <Label htmlFor="login-email">Email</Label>
              <Input
                id="login-email"
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                {...register("email")}
              />
              <FieldError message={errors.email?.message} />
            </div>
            <div>
              <Label htmlFor="login-password">Password</Label>
              <Input
                id="login-password"
                type="password"
                autoComplete="current-password"
                {...register("password")}
              />
              <FieldError message={errors.password?.message} />
            </div>
            {apiDetail ? <p className="text-sm text-red-700">{apiDetail}</p> : null}
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>
          <p className="mt-4 text-center text-sm text-ink/60">
            New to Atelier?{" "}
            <Link to="/signup" className="font-medium text-ink underline">
              Create your shop
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
