import type { MarketingCopyOut, ProductOut, VariantOut } from "@atelier/api-types";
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
  Spinner,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Textarea,
  formatMoney,
} from "@atelier/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../../lib/api";

/* ------------------------------- details ------------------------------- */

const detailsSchema = z.object({
  title: z.string().min(1, "Title is required"),
  description: z.string(),
  primary_image_url: z.union([z.literal(""), z.string().url("Must be a valid URL")]),
});

type DetailsValues = z.infer<typeof detailsSchema>;

function ProductDetailsForm({ product }: { product: ProductOut }) {
  const queryClient = useQueryClient();
  const [apiDetail, setApiDetail] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<DetailsValues>({
    resolver: zodResolver(detailsSchema),
    defaultValues: {
      title: product.title,
      description: product.description,
      primary_image_url: product.primary_image_url ?? "",
    },
  });

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    setSaved(false);
    try {
      await api<ProductOut>(`/dashboard/products/${product.id}`, {
        method: "PATCH",
        body: {
          title: values.title,
          description: values.description,
          primary_image_url: values.primary_image_url || null,
        },
      });
      await queryClient.invalidateQueries({ queryKey: ["product", product.id] });
      await queryClient.invalidateQueries({ queryKey: ["products"] });
      setSaved(true);
    } catch (err) {
      setApiDetail(err instanceof ApiError ? err.detail : "Something went wrong");
    }
  });

  return (
    <form onSubmit={(e) => void onSubmit(e)} className="space-y-4" noValidate>
      <div>
        <Label htmlFor="edit-title">Title</Label>
        <Input id="edit-title" {...register("title")} />
        <FieldError message={errors.title?.message} />
      </div>
      <div>
        <Label htmlFor="edit-description">Description</Label>
        <Textarea id="edit-description" {...register("description")} />
        <FieldError message={errors.description?.message} />
      </div>
      <div>
        <Label htmlFor="edit-image">Primary image URL</Label>
        <Input id="edit-image" placeholder="https://…" {...register("primary_image_url")} />
        <FieldError message={errors.primary_image_url?.message} />
      </div>
      {apiDetail ? <p className="text-sm text-red-700">{apiDetail}</p> : null}
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : "Save changes"}
        </Button>
        {saved ? <span className="text-sm text-emerald-700">Saved</span> : null}
      </div>
    </form>
  );
}

/* -------------------------------- status -------------------------------- */

const STATUS_TONES: Record<string, "neutral" | "success" | "warning"> = {
  draft: "neutral",
  published: "success",
  archived: "warning",
};

function StatusControls({ product }: { product: ProductOut }) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (status: "draft" | "published" | "archived") =>
      api<ProductOut>(`/dashboard/products/${product.id}`, { method: "PATCH", body: { status } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["product", product.id] });
      await queryClient.invalidateQueries({ queryKey: ["products"] });
    },
  });

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Badge tone={STATUS_TONES[product.status] ?? "neutral"}>{product.status}</Badge>
      {product.status === "published" ? (
        <Button
          variant="secondary"
          size="sm"
          disabled={mutation.isPending}
          onClick={() => mutation.mutate("draft")}
        >
          {mutation.isPending ? "Working…" : "Unpublish"}
        </Button>
      ) : (
        <Button size="sm" disabled={mutation.isPending} onClick={() => mutation.mutate("published")}>
          {mutation.isPending ? "Working…" : "Publish"}
        </Button>
      )}
      {mutation.error ? <p className="text-sm text-red-700">{mutation.error.message}</p> : null}
    </div>
  );
}

/* ------------------------------- variants ------------------------------- */

function VariantRow({ productId, variant }: { productId: string; variant: VariantOut }) {
  const queryClient = useQueryClient();
  const [price, setPrice] = useState(String(variant.price_minor));
  const [stock, setStock] = useState(String(variant.stock_count));

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["product", productId] });
  };

  const priceMutation = useMutation({
    mutationFn: (price_minor: number) =>
      api<VariantOut>(`/dashboard/variants/${variant.id}`, { method: "PATCH", body: { price_minor } }),
    onSuccess: invalidate,
  });
  const stockMutation = useMutation({
    mutationFn: (stock_count: number) =>
      api<VariantOut>(`/dashboard/variants/${variant.id}/stock`, {
        method: "PUT",
        body: { stock_count },
      }),
    onSuccess: invalidate,
  });

  const priceValid = /^\d+$/.test(price);
  const stockValid = /^\d+$/.test(stock);
  const attributeEntries = Object.entries(variant.attributes);

  return (
    <TR>
      <TD className="font-mono text-xs">{variant.sku}</TD>
      <TD className="text-xs text-ink/70">
        {attributeEntries.length === 0
          ? "—"
          : attributeEntries.map(([k, v]) => `${k}: ${String(v)}`).join(", ")}
      </TD>
      <TD>
        <div className="flex items-center gap-2">
          <Input
            aria-label={`Price minor for ${variant.sku}`}
            className="h-8 w-24 font-mono text-xs"
            inputMode="numeric"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
          <Button
            size="sm"
            variant="secondary"
            disabled={!priceValid || priceMutation.isPending}
            onClick={() => priceMutation.mutate(Number(price))}
          >
            {priceMutation.isPending ? "…" : "Save"}
          </Button>
        </div>
        <p className="mt-1 text-xs text-ink/50">{formatMoney(variant.price_minor, variant.currency)}</p>
        {priceMutation.error ? <p className="text-xs text-red-700">{priceMutation.error.message}</p> : null}
      </TD>
      <TD>
        <div className="flex items-center gap-2">
          <Input
            aria-label={`Stock for ${variant.sku}`}
            className="h-8 w-20 font-mono text-xs"
            inputMode="numeric"
            value={stock}
            onChange={(e) => setStock(e.target.value)}
          />
          <Button
            size="sm"
            variant="secondary"
            disabled={!stockValid || stockMutation.isPending}
            onClick={() => stockMutation.mutate(Number(stock))}
          >
            {stockMutation.isPending ? "…" : "Set"}
          </Button>
        </div>
        {stockMutation.error ? <p className="text-xs text-red-700">{stockMutation.error.message}</p> : null}
      </TD>
    </TR>
  );
}

const attributesField = z
  .string()
  .refine((value) => {
    if (!value.trim()) return true;
    try {
      const parsed: unknown = JSON.parse(value);
      return (
        parsed !== null &&
        typeof parsed === "object" &&
        !Array.isArray(parsed) &&
        Object.values(parsed).every((v) => typeof v === "string")
      );
    } catch {
      return false;
    }
  }, 'JSON object of string values, e.g. {"size":"M"}');

const addVariantSchema = z.object({
  sku: z.string().min(1, "SKU is required"),
  price_minor: z.string().regex(/^\d+$/, "Whole number of minor units (e.g. 5000 = 50.00)"),
  weight_g: z.string().regex(/^\d*$/, "Whole number of grams"),
  attributes: attributesField,
});

type AddVariantValues = z.infer<typeof addVariantSchema>;

function AddVariantForm({ productId }: { productId: string }) {
  const queryClient = useQueryClient();
  const [apiDetail, setApiDetail] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<AddVariantValues>({
    resolver: zodResolver(addVariantSchema),
    defaultValues: { sku: "", price_minor: "", weight_g: "", attributes: "" },
  });

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    try {
      await api<VariantOut>(`/dashboard/products/${productId}/variants`, {
        method: "POST",
        body: {
          sku: values.sku,
          price_minor: Number(values.price_minor),
          weight_g: values.weight_g ? Number(values.weight_g) : undefined,
          attributes: values.attributes.trim()
            ? (JSON.parse(values.attributes) as Record<string, string>)
            : undefined,
        },
      });
      await queryClient.invalidateQueries({ queryKey: ["product", productId] });
      reset();
    } catch (err) {
      setApiDetail(err instanceof ApiError ? err.detail : "Something went wrong");
    }
  });

  return (
    <form
      onSubmit={(e) => void onSubmit(e)}
      className="grid gap-3 rounded-md border border-brand/15 bg-brand/5 p-4 md:grid-cols-[1fr_1fr_1fr_1fr_auto]"
      noValidate
    >
      <div>
        <Label htmlFor="variant-sku">SKU</Label>
        <Input id="variant-sku" placeholder="BOWL-M" {...register("sku")} />
        <FieldError message={errors.sku?.message} />
      </div>
      <div>
        <Label htmlFor="variant-price">Price (minor units)</Label>
        <Input id="variant-price" inputMode="numeric" placeholder="5000" {...register("price_minor")} />
        <FieldError message={errors.price_minor?.message} />
      </div>
      <div>
        <Label htmlFor="variant-weight">Weight g (optional)</Label>
        <Input id="variant-weight" inputMode="numeric" placeholder="400" {...register("weight_g")} />
        <FieldError message={errors.weight_g?.message} />
      </div>
      <div>
        <Label htmlFor="variant-attributes">Attributes JSON (optional)</Label>
        <Input id="variant-attributes" placeholder='{"size":"M"}' {...register("attributes")} />
        <FieldError message={errors.attributes?.message} />
      </div>
      <div className="flex items-end">
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Adding…" : "Add variant"}
        </Button>
      </div>
      {apiDetail ? <p className="text-sm text-red-700 md:col-span-5">{apiDetail}</p> : null}
    </form>
  );
}

/* ---------------------------- marketing copy ---------------------------- */

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        });
      }}
    >
      {copied ? "Copied" : "Copy"}
    </Button>
  );
}

function CopyGroup({ title, items }: { title: string; items: string[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {items.map((text, index) => (
          <div
            key={index}
            className="flex items-start justify-between gap-3 rounded-md border border-brand/10 p-3"
          >
            <p className="text-sm">{text}</p>
            <CopyButton text={text} />
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function MarketingCopySection({ productId }: { productId: string }) {
  const [aiUnavailable, setAiUnavailable] = useState(false);
  const mutation = useMutation({
    mutationFn: () =>
      api<MarketingCopyOut>(`/dashboard/products/${productId}/marketing-copy`, { method: "POST" }),
    onError: (err) => {
      if (err instanceof ApiError && err.status === 404) setAiUnavailable(true);
    },
  });

  if (aiUnavailable) return null;

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>Marketing copy</CardTitle>
        <div className="flex items-center gap-2">
          {mutation.data?.cached ? <Badge tone="info">cached</Badge> : null}
          <Button variant="secondary" size="sm" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending ? "Generating…" : "Generate marketing copy"}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {mutation.error && !(mutation.error instanceof ApiError && mutation.error.status === 404) ? (
          <p className="text-sm text-red-700">{mutation.error.message}</p>
        ) : null}
        {mutation.data ? (
          <div className="grid gap-4 lg:grid-cols-3">
            <CopyGroup title="Marketing variants" items={mutation.data.copy.marketing_variants} />
            <CopyGroup title="SEO titles" items={mutation.data.copy.seo_titles} />
            <CopyGroup title="Social posts" items={mutation.data.copy.social_posts} />
          </div>
        ) : (
          <p className="text-sm text-ink/60">
            Generate AI-drafted marketing variants, SEO titles and social posts for this product.
          </p>
        )}
      </CardContent>
    </Card>
  );
}

/* --------------------------------- page --------------------------------- */

export function ProductDetailPage({ productId }: { productId: string }) {
  const product = useQuery({
    queryKey: ["product", productId],
    queryFn: () => api<ProductOut>(`/dashboard/products/${productId}`),
  });

  if (product.isPending) {
    return (
      <div className="flex justify-center p-12">
        <Spinner />
      </div>
    );
  }
  if (product.error) {
    return <p className="text-sm text-red-700">{product.error.message}</p>;
  }
  if (!product.data) return null;

  const data = product.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-ink">{data.title}</h1>
        <StatusControls product={data} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent>
          <ProductDetailsForm key={`${data.id}-${data.title}-${data.description}`} product={data} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Variants</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {data.variants.length === 0 ? (
            <p className="text-sm text-ink/60">No variants yet — add one below.</p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>SKU</TH>
                  <TH>Attributes</TH>
                  <TH>Price</TH>
                  <TH>Stock</TH>
                </TR>
              </THead>
              <TBody>
                {data.variants.map((variant) => (
                  <VariantRow key={variant.id} productId={data.id} variant={variant} />
                ))}
              </TBody>
            </Table>
          )}
          <AddVariantForm productId={data.id} />
        </CardContent>
      </Card>

      <MarketingCopySection productId={data.id} />
    </div>
  );
}
