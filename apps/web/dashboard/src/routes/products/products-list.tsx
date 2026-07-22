import type { ProductOut } from "@atelier/api-types";
import { Badge, Button, Spinner, TBody, TD, TH, THead, TR, Table } from "@atelier/ui";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { api } from "../../lib/api";

const STATUS_TONES: Record<string, "neutral" | "success" | "warning"> = {
  draft: "neutral",
  published: "success",
  archived: "warning",
};

export function ProductsListPage() {
  const navigate = useNavigate();
  const products = useQuery({
    queryKey: ["products"],
    queryFn: () => api<ProductOut[]>("/dashboard/products"),
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-ink">Products</h1>
        <Button onClick={() => void navigate({ to: "/products/new" })}>New product</Button>
      </div>

      {products.isPending ? <Spinner /> : null}
      {products.error ? <p className="text-sm text-red-700">{products.error.message}</p> : null}

      {products.data ? (
        products.data.length === 0 ? (
          <p className="text-sm text-ink/60">No products yet — create your first one.</p>
        ) : (
          <Table>
            <THead>
              <TR>
                <TH>Title</TH>
                <TH>Status</TH>
                <TH>Variants</TH>
                <TH>Actions</TH>
              </TR>
            </THead>
            <TBody>
              {products.data.map((product) => (
                <TR key={product.id}>
                  <TD className="font-medium text-ink">{product.title}</TD>
                  <TD>
                    <Badge tone={STATUS_TONES[product.status] ?? "neutral"}>{product.status}</Badge>
                  </TD>
                  <TD>{product.variants.length}</TD>
                  <TD>
                    <Link
                      to="/products/$productId"
                      params={{ productId: product.id }}
                      className="text-sm font-medium underline"
                    >
                      Edit
                    </Link>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )
      ) : null}
    </div>
  );
}
