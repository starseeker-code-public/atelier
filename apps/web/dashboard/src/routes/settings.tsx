import type { TenantSettingsOut } from "@atelier/api-types";
import { Button, Card, CardContent, CardHeader, CardTitle, FieldError, Input, Label, Spinner } from "@atelier/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../lib/api";

const BRANDING_TOKENS = [
  { key: "primary", label: "Primary", fallback: "#7c5c3e" },
  { key: "primary_foreground", label: "Primary foreground", fallback: "#ffffff" },
  { key: "accent", label: "Accent", fallback: "#b8926a" },
  { key: "surface", label: "Surface", fallback: "#faf7f2" },
  { key: "ink", label: "Ink", fallback: "#2b2118" },
] as const;

const HEX = /^#[0-9a-fA-F]{6}$/;

const settingsSchema = z.object({
  display_name: z.string().min(1, "Shop name is required"),
  primary: z.string().regex(HEX, "Hex color"),
  primary_foreground: z.string().regex(HEX, "Hex color"),
  accent: z.string().regex(HEX, "Hex color"),
  surface: z.string().regex(HEX, "Hex color"),
  ink: z.string().regex(HEX, "Hex color"),
});

type SettingsValues = z.infer<typeof settingsSchema>;

function brandingColor(branding: Record<string, unknown>, key: string, fallback: string): string {
  const value = branding[key];
  return typeof value === "string" && HEX.test(value) ? value : fallback;
}

function SettingsForm({ settings }: { settings: TenantSettingsOut }) {
  const queryClient = useQueryClient();
  const [apiDetail, setApiDetail] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SettingsValues>({
    resolver: zodResolver(settingsSchema),
    defaultValues: {
      display_name: settings.display_name,
      primary: brandingColor(settings.branding, "primary", "#7c5c3e"),
      primary_foreground: brandingColor(settings.branding, "primary_foreground", "#ffffff"),
      accent: brandingColor(settings.branding, "accent", "#b8926a"),
      surface: brandingColor(settings.branding, "surface", "#faf7f2"),
      ink: brandingColor(settings.branding, "ink", "#2b2118"),
    },
  });

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    setSaved(false);
    // Preserve unrelated string branding keys, override the five color tokens.
    const branding: Record<string, string> = {};
    for (const [key, value] of Object.entries(settings.branding)) {
      if (typeof value === "string") branding[key] = value;
    }
    for (const token of BRANDING_TOKENS) {
      branding[token.key] = values[token.key];
    }
    try {
      await api<TenantSettingsOut>("/dashboard/tenant", {
        method: "PATCH",
        body: { display_name: values.display_name, branding },
      });
      await queryClient.invalidateQueries({ queryKey: ["tenant-settings"] });
      setSaved(true);
    } catch (err) {
      setApiDetail(err instanceof ApiError ? err.detail : "Something went wrong");
    }
  });

  return (
    <form onSubmit={(e) => void onSubmit(e)} className="space-y-6" noValidate>
      <div className="max-w-md">
        <Label htmlFor="settings-display-name">Shop name</Label>
        <Input id="settings-display-name" {...register("display_name")} />
        <FieldError message={errors.display_name?.message} />
      </div>

      <fieldset>
        <legend className="mb-2 text-sm font-medium text-ink/80">Branding colors</legend>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {BRANDING_TOKENS.map((token) => (
            <div key={token.key}>
              <Label htmlFor={`branding-${token.key}`}>{token.label}</Label>
              <input
                id={`branding-${token.key}`}
                type="color"
                className="h-10 w-full cursor-pointer rounded-md border border-brand/25 bg-white p-1"
                {...register(token.key)}
              />
              <FieldError message={errors[token.key]?.message} />
            </div>
          ))}
        </div>
      </fieldset>

      {apiDetail ? <p className="text-sm text-red-700">{apiDetail}</p> : null}
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : "Save settings"}
        </Button>
        {saved ? <span className="text-sm text-emerald-700">Saved</span> : null}
      </div>
    </form>
  );
}

export function SettingsPage() {
  const settings = useQuery({
    queryKey: ["tenant-settings"],
    queryFn: () => api<TenantSettingsOut>("/dashboard/tenant"),
  });

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold text-ink">Settings</h1>

      {settings.isPending ? <Spinner /> : null}
      {settings.error ? <p className="text-sm text-red-700">{settings.error.message}</p> : null}

      {settings.data ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Shop</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1 text-sm text-ink/70">
              <p>
                Slug: <span className="font-mono">{settings.data.slug}</span>
              </p>
              <p>Currency: {settings.data.default_currency}</p>
              <p>Country: {settings.data.country}</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Profile &amp; branding</CardTitle>
            </CardHeader>
            <CardContent>
              <SettingsForm
                key={`${settings.data.display_name}-${JSON.stringify(settings.data.branding)}`}
                settings={settings.data}
              />
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}
