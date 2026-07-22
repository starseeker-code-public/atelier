import type { ProductPublic } from "@atelier/api-types";
import { Card, CardContent, Input, Label } from "@atelier/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { ErrorNote, PageSpinner } from "../components/Feedback";
import { api } from "../lib/api";
import { useDebouncedValue } from "../lib/hooks";

export function HomePage() {
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search, 300);

  const products = useQuery({
    queryKey: ["products", q],
    queryFn: () =>
      api.get<ProductPublic[]>(
        `/storefront/products${q ? `?q=${encodeURIComponent(q)}` : ""}`,
      ),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-serif text-2xl font-semibold">Shop</h1>
          <p className="mt-1 text-sm text-ink/60">Handmade goods, made to last.</p>
        </div>
        <div className="w-full sm:w-72">
          <Label htmlFor="product-search">Search products</Label>
          <Input
            id="product-search"
            type="search"
            placeholder="Search…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>

      {products.isPending ? (
        <PageSpinner />
      ) : products.isError ? (
        <ErrorNote error={products.error} />
      ) : products.data.length === 0 ? (
        <p className="py-12 text-center text-ink/60">
          {q ? `No products match “${q}”.` : "No products here yet — check back soon."}
        </p>
      ) : (
        <ul className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {products.data.map((product) => (
            <li key={product.id}>
              <ProductCard product={product} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ProductCard({ product }: { product: ProductPublic }) {
  return (
    <Link to="/products/$slug" params={{ slug: product.slug }} className="group block h-full">
      <Card className="h-full overflow-hidden transition-shadow group-hover:shadow-md">
        {product.primary_image_url ? (
          <img
            src={product.primary_image_url}
            alt={product.title}
            className="aspect-square w-full object-cover"
          />
        ) : (
          <div aria-hidden className="aspect-square w-full bg-brand/10" />
        )}
        <CardContent className="pt-4">
          <h2 className="font-medium transition-colors group-hover:text-brand">{product.title}</h2>
          <p className="mt-1 line-clamp-2 text-sm text-ink/60">{product.description}</p>
        </CardContent>
      </Card>
    </Link>
  );
}
