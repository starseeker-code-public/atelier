import type { OrderOut, ProductPublic } from "@atelier/api-types";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";

export const PRODUCTS: ProductPublic[] = [
  {
    id: "11111111-1111-1111-1111-111111111111",
    title: "Stoneware Mug",
    slug: "stoneware-mug",
    description: "A hand-thrown mug with a warm speckled glaze.",
    primary_image_url: null,
  },
  {
    id: "22222222-2222-2222-2222-222222222222",
    title: "Linen Apron",
    slug: "linen-apron",
    description: "Stonewashed linen apron with leather straps.",
    primary_image_url: null,
  },
];

export function makeOrder(overrides: Partial<OrderOut> = {}): OrderOut {
  return {
    id: "order-1",
    state: "pending",
    currency: "EUR",
    subtotal_minor: 0,
    total_minor: 0,
    items: [],
    ...overrides,
  };
}

export const handlers = [
  http.get("/api/storefront/tenant", () =>
    HttpResponse.json({
      slug: "demo",
      display_name: "Demo Atelier",
      default_currency: "EUR",
      branding: { primary: "#335544" },
    }),
  ),
  http.get("/api/storefront/config", () =>
    HttpResponse.json({ stripe_publishable_key: "" }),
  ),
  http.get("/api/storefront/products", ({ request }) => {
    const q = new URL(request.url).searchParams.get("q")?.toLowerCase() ?? "";
    return HttpResponse.json(
      PRODUCTS.filter((product) => product.title.toLowerCase().includes(q)),
    );
  }),
  http.get("/api/auth/customer/me", () =>
    HttpResponse.json({ detail: "not_authenticated" }, { status: 401 }),
  ),
];

export const server = setupServer(...handlers);
