import type { ProductOut } from "@atelier/api-types";
import { Button, Card, CardContent, CardHeader, CardTitle, FieldError, Input, Label, Textarea } from "@atelier/ui";
import { useNavigate } from "@tanstack/react-router";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, api } from "../../lib/api";

const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/;

const productSchema = z.object({
  title: z.string().min(1, "Title is required"),
  slug: z
    .string()
    .min(3, "At least 3 characters")
    .max(63, "At most 63 characters")
    .regex(SLUG_RE, "Lowercase letters, digits and hyphens only; must start and end with a letter or digit"),
  description: z.string(),
  primary_image_url: z.union([z.literal(""), z.string().url("Must be a valid URL")]),
});

type ProductValues = z.infer<typeof productSchema>;

export function ProductNewPage() {
  const navigate = useNavigate();
  const [apiDetail, setApiDetail] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ProductValues>({
    resolver: zodResolver(productSchema),
    defaultValues: { title: "", slug: "", description: "", primary_image_url: "" },
  });

  const onSubmit = handleSubmit(async (values) => {
    setApiDetail(null);
    try {
      const created = await api<ProductOut>("/dashboard/products", {
        method: "POST",
        body: {
          title: values.title,
          slug: values.slug,
          description: values.description,
          primary_image_url: values.primary_image_url || undefined,
        },
      });
      await navigate({ to: "/products/$productId", params: { productId: created.id } });
    } catch (err) {
      setApiDetail(err instanceof ApiError ? err.detail : "Something went wrong");
    }
  });

  return (
    <div className="max-w-xl space-y-6">
      <h1 className="text-2xl font-semibold text-ink">New product</h1>
      <Card>
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void onSubmit(e)} className="space-y-4" noValidate>
            <div>
              <Label htmlFor="product-title">Title</Label>
              <Input id="product-title" placeholder="Raku Bowl" {...register("title")} />
              <FieldError message={errors.title?.message} />
            </div>
            <div>
              <Label htmlFor="product-slug">Slug</Label>
              <Input id="product-slug" placeholder="raku-bowl" {...register("slug")} />
              <FieldError message={errors.slug?.message} />
            </div>
            <div>
              <Label htmlFor="product-description">Description</Label>
              <Textarea
                id="product-description"
                placeholder="Tell the story of this piece…"
                {...register("description")}
              />
              <FieldError message={errors.description?.message} />
            </div>
            <div>
              <Label htmlFor="product-image">Primary image URL (optional)</Label>
              <Input id="product-image" placeholder="https://…" {...register("primary_image_url")} />
              <FieldError message={errors.primary_image_url?.message} />
            </div>
            {apiDetail ? <p className="text-sm text-red-700">{apiDetail}</p> : null}
            <div className="flex gap-3">
              <Button type="submit" disabled={isSubmitting}>
                {isSubmitting ? "Creating…" : "Create product"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => void navigate({ to: "/products" })}>
                Cancel
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
