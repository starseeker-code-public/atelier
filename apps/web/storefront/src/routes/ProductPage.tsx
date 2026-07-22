import type { OrderOut, ProductDetailPublic, VariantPublic } from "@atelier/api-types";
import { Button, Input, Label, cn, formatMoney } from "@atelier/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { useState } from "react";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { ApiError, api } from "../lib/api";
import { addToCart } from "../lib/cart";
import { useMe } from "../lib/hooks";

function variantLabel(variant: VariantPublic): string {
  const attrs = Object.entries(variant.attributes)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(" · ");
  return attrs || variant.sku;
}

export function ProductPage() {
  const params = useParams({ strict: false });
  const slug = params.slug ?? "";

  const product = useQuery({
    queryKey: ["product", slug],
    enabled: slug.length > 0,
    queryFn: () => api.get<ProductDetailPublic>(`/storefront/products/${slug}`),
  });

  if (product.isPending) return <PageSpinner />;
  if (product.isError) return <ErrorNote error={product.error} />;
  return <ProductDetail product={product.data} />;
}

function ProductDetail({ product }: { product: ProductDetailPublic }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const me = useMe();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [quantity, setQuantity] = useState(1);
  const [added, setAdded] = useState(false);

  const variants = product.variants;
  const selected =
    variants.find((v) => v.id === selectedId) ??
    variants.find((v) => v.stock_count > 0) ??
    variants[0];

  const add = useMutation({
    mutationFn: (input: { variantId: string; quantity: number }) =>
      addToCart(input.variantId, input.quantity),
    onSuccess: (order: OrderOut) => {
      queryClient.setQueryData(["cart"], order);
      setAdded(true);
    },
    onError: (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) {
        void navigate({ to: "/account" });
      }
    },
  });

  function handleAdd() {
    if (!selected || selected.stock_count <= 0) return;
    // The cart API needs a session; send guests to sign in first.
    if (!me.data) {
      void navigate({ to: "/account" });
      return;
    }
    setAdded(false);
    add.mutate({ variantId: selected.id, quantity });
  }

  return (
    <div className="grid gap-8 md:grid-cols-2">
      {product.primary_image_url ? (
        <img
          src={product.primary_image_url}
          alt={product.title}
          className="aspect-square w-full rounded-lg border border-brand/15 object-cover"
        />
      ) : (
        <div aria-hidden className="aspect-square w-full rounded-lg bg-brand/10" />
      )}

      <div className="space-y-6">
        <div>
          <h1 className="font-serif text-3xl font-semibold">{product.title}</h1>
          {product.description && (
            <p className="mt-3 whitespace-pre-line text-ink/70">{product.description}</p>
          )}
        </div>

        {variants.length === 0 ? (
          <p className="text-ink/60">This product is currently unavailable.</p>
        ) : (
          <>
            <div role="radiogroup" aria-label="Options" className="space-y-2">
              {variants.map((variant) => {
                const isSelected = selected?.id === variant.id;
                const soldOut = variant.stock_count <= 0;
                return (
                  <button
                    key={variant.id}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    disabled={soldOut}
                    onClick={() => setSelectedId(variant.id)}
                    className={cn(
                      "w-full rounded-md border p-3 text-left text-sm transition-colors",
                      isSelected
                        ? "border-brand bg-brand/5"
                        : "border-brand/20 hover:border-brand/40",
                      soldOut && "cursor-not-allowed opacity-50",
                    )}
                  >
                    <span className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">{variantLabel(variant)}</span>
                      <span className="tabular-nums">
                        {formatMoney(variant.price_minor, variant.currency)}
                      </span>
                    </span>
                    <span
                      className={cn(
                        "mt-1 block text-xs",
                        soldOut
                          ? "text-red-700"
                          : variant.stock_count <= 3
                            ? "text-amber-700"
                            : "text-ink/50",
                      )}
                    >
                      {soldOut
                        ? "Sold out"
                        : variant.stock_count <= 3
                          ? `Only ${variant.stock_count} left`
                          : "In stock"}
                    </span>
                  </button>
                );
              })}
            </div>

            <div className="flex items-end gap-3">
              <div>
                <Label htmlFor="quantity">Quantity</Label>
                <Input
                  id="quantity"
                  type="number"
                  min={1}
                  max={100}
                  value={quantity}
                  onChange={(event) => {
                    const parsed = Number(event.target.value);
                    setQuantity(
                      Number.isNaN(parsed) ? 1 : Math.min(100, Math.max(1, Math.trunc(parsed))),
                    );
                  }}
                  className="w-24"
                />
              </div>
              <Button
                onClick={handleAdd}
                disabled={!selected || selected.stock_count <= 0 || add.isPending}
              >
                {add.isPending ? "Adding…" : "Add to cart"}
              </Button>
            </div>

            {add.isError && !(add.error instanceof ApiError && add.error.status === 401) && (
              <ErrorNote error={add.error} />
            )}
            {added && (
              <p role="status" className="text-sm text-emerald-800">
                Added to cart.{" "}
                <Link to="/cart" className="text-brand underline">
                  View cart
                </Link>
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
