import type { AccessTokenOut } from "@atelier/api-types";
import { Button, Card, CardContent, CardHeader, CardTitle, FieldError, Input, Label } from "@atelier/ui";
import { Link, useNavigate } from "@tanstack/react-router";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../lib/api";
import { setAccessToken } from "../lib/auth";

const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/;

const signupSchema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(8, "At least 8 characters"),
  slug: z
    .string()
    .min(3, "At least 3 characters")
    .max(63, "At most 63 characters")
    .regex(SLUG_RE, "Lowercase letters, digits and hyphens only; must start and end with a letter or digit"),
  display_name: z.string().min(1, "Shop name is required"),
  default_currency: z.string().regex(/^[A-Za-z]{3}$/, "3-letter currency code (e.g. USD)"),
  country: z.string().regex(/^[A-Za-z]{2}$/, "2-letter country code (e.g. US)"),
});

type SignupValues = z.infer<typeof signupSchema>;

export function SignupPage() {
  const navigate = useNavigate();
  const [apiDetail, setApiDetail] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignupValues>({ resolver: zodResolver(signupSchema), mode: "onChange" });

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    const payload = {
      ...values,
      default_currency: values.default_currency.toUpperCase(),
      country: values.country.toUpperCase(),
    };
    try {
      await api<{ tenant_slug: string; user_id: string }>("/auth/owner/signup", {
        method: "POST",
        body: payload,
        auth: false,
      });
      // Signup doesn't return a token; log the new owner straight in.
      try {
        const token = await api<AccessTokenOut>("/auth/owner/login", {
          method: "POST",
          body: { email: values.email, password: values.password },
          auth: false,
        });
        setAccessToken(token.access_token);
        await navigate({ to: "/" });
      } catch {
        await navigate({ to: "/login" });
      }
    } catch (err) {
      setApiDetail(err instanceof ApiError ? err.detail : "Something went wrong");
    }
  });

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-lg">
        <CardHeader>
          <CardTitle>Create your shop</CardTitle>
          <p className="text-sm text-ink/60">Set up your artisan storefront on Atelier.</p>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void onSubmit(e)} className="space-y-4" noValidate>
            <div>
              <Label htmlFor="signup-email">Email</Label>
              <Input
                id="signup-email"
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                {...register("email")}
              />
              <FieldError message={errors.email?.message} />
            </div>
            <div>
              <Label htmlFor="signup-password">Password</Label>
              <Input
                id="signup-password"
                type="password"
                autoComplete="new-password"
                {...register("password")}
              />
              <FieldError message={errors.password?.message} />
            </div>
            <div>
              <Label htmlFor="signup-display-name">Shop name</Label>
              <Input id="signup-display-name" placeholder="Raku Ceramics" {...register("display_name")} />
              <FieldError message={errors.display_name?.message} />
            </div>
            <div>
              <Label htmlFor="signup-slug">Shop slug</Label>
              <Input id="signup-slug" placeholder="raku-ceramics" {...register("slug")} />
              <p className="mt-1 text-xs text-ink/50">Your storefront address: &lt;slug&gt;.atelier.example</p>
              <FieldError message={errors.slug?.message} />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label htmlFor="signup-currency">Currency</Label>
                <Input id="signup-currency" placeholder="USD" maxLength={3} {...register("default_currency")} />
                <FieldError message={errors.default_currency?.message} />
              </div>
              <div>
                <Label htmlFor="signup-country">Country</Label>
                <Input id="signup-country" placeholder="US" maxLength={2} {...register("country")} />
                <FieldError message={errors.country?.message} />
              </div>
            </div>
            {apiDetail ? <p className="text-sm text-red-700">{apiDetail}</p> : null}
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Creating shop…" : "Create shop"}
            </Button>
          </form>
          <p className="mt-4 text-center text-sm text-ink/60">
            Already have a shop?{" "}
            <Link to="/login" className="font-medium text-ink underline">
              Sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
