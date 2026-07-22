import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { ApiError, api, friendlyMessage, newIdempotencyKey } from "../lib/api";
import { makeOrder, server } from "./server";

describe("api client", () => {
  it("maps error responses to a typed ApiError with status and detail", async () => {
    server.use(
      http.post("/api/checkout", () =>
        HttpResponse.json({ detail: "out_of_stock" }, { status: 409 }),
      ),
    );

    const error: unknown = await api
      .post("/checkout", { order_id: "x" }, { idempotencyKey: newIdempotencyKey() })
      .catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(409);
    expect(apiError.detail).toBe("out_of_stock");
    expect(friendlyMessage(apiError)).toMatch(/no longer in stock/i);
  });

  it("sends the caller's stable Idempotency-Key on money POSTs only", async () => {
    const seen: Array<string | null> = [];
    server.use(
      http.post("/api/cart", ({ request }) => {
        seen.push(request.headers.get("Idempotency-Key"));
        return HttpResponse.json(makeOrder(), { status: 201 });
      }),
      http.post("/api/auth/customer/logout", ({ request }) => {
        seen.push(request.headers.get("Idempotency-Key"));
        return new HttpResponse(null, { status: 204 });
      }),
    );

    const key = newIdempotencyKey();
    await api.post("/cart", undefined, { idempotencyKey: key });
    await api.post("/cart", undefined, { idempotencyKey: key }); // retry reuses it
    await api.post("/auth/customer/logout");

    expect(seen[0]).toBe(key);
    expect(seen[1]).toBe(key); // stable across retries — backend replays
    expect(seen[2]).toBeNull();
  });

  it("echoes the atelier_csrf cookie as X-CSRF-Token on mutating requests", async () => {
    document.cookie = "atelier_csrf=csrf-token-123";
    let postHeader: string | null = null;
    let getHeader: string | null = null;
    server.use(
      http.post("/api/cart", ({ request }) => {
        postHeader = request.headers.get("X-CSRF-Token");
        return HttpResponse.json(makeOrder(), { status: 201 });
      }),
      http.get("/api/orders", ({ request }) => {
        getHeader = request.headers.get("X-CSRF-Token");
        return HttpResponse.json([]);
      }),
    );

    await api.post("/cart", undefined, { idempotencyKey: newIdempotencyKey() });
    await api.get("/orders");

    expect(postHeader).toBe("csrf-token-123");
    expect(getHeader).toBeNull();
  });
});
