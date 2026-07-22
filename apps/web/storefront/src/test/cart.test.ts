import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { CART_STORAGE_KEY, addToCart, setCartId } from "../lib/cart";
import { makeOrder, server } from "./server";

const ITEM = {
  id: "item-1",
  variant_id: "variant-1",
  quantity: 2,
  unit_price_minor: 2400,
  title: "Stoneware Mug",
};

describe("add-to-cart flow", () => {
  it("creates a cart first, adds the item, and persists the cart id", async () => {
    const idempotencyKeys: Array<string | null> = [];
    let itemBody: { order_id: string; variant_id: string; quantity: number } | null = null;

    server.use(
      http.post("/api/cart", ({ request }) => {
        idempotencyKeys.push(request.headers.get("Idempotency-Key"));
        return HttpResponse.json(makeOrder(), { status: 201 });
      }),
      http.post("/api/cart/items", async ({ request }) => {
        idempotencyKeys.push(request.headers.get("Idempotency-Key"));
        itemBody = (await request.json()) as typeof itemBody;
        return HttpResponse.json(
          makeOrder({ items: [ITEM], subtotal_minor: 4800, total_minor: 4800 }),
        );
      }),
    );

    const order = await addToCart("variant-1", 2);

    expect(localStorage.getItem(CART_STORAGE_KEY)).toBe("order-1");
    expect(order.items).toHaveLength(1);
    expect(itemBody).toEqual({ order_id: "order-1", variant_id: "variant-1", quantity: 2 });
    expect(idempotencyKeys).toHaveLength(2);
    for (const key of idempotencyKeys) expect(key).toBeTruthy();
  });

  it("replaces a stored cart that is no longer pending", async () => {
    setCartId("stale-order");
    let cartCreated = false;

    server.use(
      http.get("/api/orders/stale-order", () =>
        HttpResponse.json(makeOrder({ id: "stale-order", state: "paid" })),
      ),
      http.post("/api/cart", () => {
        cartCreated = true;
        return HttpResponse.json(makeOrder({ id: "fresh-order" }), { status: 201 });
      }),
      http.post("/api/cart/items", () =>
        HttpResponse.json(makeOrder({ id: "fresh-order", items: [ITEM] })),
      ),
    );

    await addToCart("variant-1", 1);

    expect(cartCreated).toBe(true);
    expect(localStorage.getItem(CART_STORAGE_KEY)).toBe("fresh-order");
  });
});
