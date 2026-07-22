import type { OrderOut } from "@atelier/api-types";
import { useQuery } from "@tanstack/react-query";
import { ApiError, api, newIdempotencyKey } from "./api";

export const CART_STORAGE_KEY = "atelier_cart_id";

export function getCartId(): string | null {
  return localStorage.getItem(CART_STORAGE_KEY);
}

export function setCartId(id: string): void {
  localStorage.setItem(CART_STORAGE_KEY, id);
}

export function clearCartId(): void {
  localStorage.removeItem(CART_STORAGE_KEY);
}

/**
 * Fetch the active (still pending) cart, or null when there is none, the
 * stored order has moved on, or the visitor has no session.
 */
export async function fetchCart(): Promise<OrderOut | null> {
  const id = getCartId();
  if (!id) return null;
  try {
    const order = await api.get<OrderOut>(`/orders/${id}`);
    if (order.state !== "pending") {
      clearCartId();
      return null;
    }
    return order;
  } catch (error) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 404)) {
      return null;
    }
    throw error;
  }
}

/** The active cart order, shared by the header badge and the cart page. */
export function useCart() {
  return useQuery({ queryKey: ["cart"], queryFn: fetchCart });
}

/** Make sure a pending cart exists (creating one when needed) and return it. */
export async function ensureCart(): Promise<OrderOut> {
  const existing = await fetchCart();
  if (existing) return existing;
  const order = await api.post<OrderOut>("/cart", undefined, {
    idempotencyKey: newIdempotencyKey(),
  });
  setCartId(order.id);
  return order;
}

/** Add a variant to the active cart, creating the cart first if needed. */
export async function addToCart(variantId: string, quantity: number): Promise<OrderOut> {
  const cart = await ensureCart();
  return api.post<OrderOut>(
    "/cart/items",
    { order_id: cart.id, variant_id: variantId, quantity },
    { idempotencyKey: newIdempotencyKey() }, // one key per click; no auto-retry
  );
}
