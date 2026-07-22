/**
 * Typed client for the storefront API.
 *
 * All requests are same-origin under the `/api` prefix (the dev proxy strips
 * it) and carry the session cookie. Money-mutating POSTs get an
 * Idempotency-Key header; every mutating request echoes the double-submit
 * CSRF cookie (`atelier_csrf`) as an `X-CSRF-Token` header.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

const DETAIL_MESSAGES: Record<string, string> = {
  invalid_credentials: "Incorrect email or password.",
  rate_limited: "Too many attempts. Please wait a moment and try again.",
  out_of_stock: "Some items in your cart are no longer in stock.",
  payments_not_enabled: "Payments are not configured for this shop yet.",
  order_not_pending: "This order has already been processed.",
  cart_empty: "Your cart is empty.",
  csrf_failed: "Your session expired. Please refresh the page and try again.",
};

/** Map an unknown error (usually an ApiError) to a human-readable message. */
export function friendlyMessage(error: unknown): string {
  if (error instanceof ApiError) return DETAIL_MESSAGES[error.detail] ?? error.detail;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

const CSRF_COOKIE = "atelier_csrf";

/** Read the JS-visible CSRF cookie set by the API on login/register. */
export function getCsrfToken(): string | null {
  const entry = document.cookie
    .split("; ")
    .find((part) => part.startsWith(`${CSRF_COOKIE}=`));
  if (!entry) return null;
  const value = entry.slice(CSRF_COOKIE.length + 1);
  return value ? decodeURIComponent(value) : null;
}

interface RequestOptions {
  body?: unknown;
  /** Idempotency-Key for money-mutating POSTs. MUST be stable for one logical
   * operation (created once per user action, or derived from the target id)
   * so a retry after a lost response replays the cached result instead of
   * re-executing — the backend dedupes on (key, body). */
  idempotencyKey?: string;
}

/** One key per logical operation; hold onto it across retries. */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

async function parseDetail(res: Response): Promise<string> {
  try {
    const data: unknown = await res.json();
    if (data !== null && typeof data === "object" && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
      // FastAPI 422 validation errors: [{loc, msg, type}, ...]
      if (Array.isArray(detail)) {
        const messages = detail
          .map((entry) =>
            entry !== null && typeof entry === "object" && "msg" in entry
              ? String((entry as { msg: unknown }).msg)
              : "",
          )
          .filter(Boolean);
        if (messages.length > 0) return messages.join("; ");
      }
    }
  } catch {
    // Non-JSON error body; fall through.
  }
  return res.statusText || `Request failed (${res.status})`;
}

async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
  if (method !== "GET" && method !== "HEAD") {
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  const res = await fetch(new URL(`/api${path}`, window.location.origin), {
    method,
    credentials: "include",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (!res.ok) throw new ApiError(res.status, await parseDetail(res));

  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  get: <T>(path: string): Promise<T> => request<T>("GET", path),
  post: <T>(path: string, body?: unknown, options?: { idempotencyKey?: string }): Promise<T> =>
    request<T>("POST", path, { body, ...options }),
  delete: <T>(path: string): Promise<T> => request<T>("DELETE", path),
};
