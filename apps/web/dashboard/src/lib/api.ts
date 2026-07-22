import { getAccessToken, sessionExpired, tryRefresh } from "./auth";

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

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  /** false for endpoints that don't take a Bearer token (login/signup/refresh). */
  auth?: boolean;
}

async function readDetail(res: Response): Promise<string> {
  try {
    const data: unknown = await res.json();
    if (data !== null && typeof data === "object" && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
      return JSON.stringify(detail);
    }
  } catch {
    // non-JSON body; fall through
  }
  return `request_failed_${res.status}`;
}

/** Typed fetch wrapper for the same-origin /api surface.
 *
 * Adds Authorization when a token is in memory; on a 401 from a Bearer call it
 * attempts exactly one refresh, retries the original request once, and on
 * refresh failure clears auth state and signals session expiry. */
export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, headers = {}, auth = true } = options;

  const send = (): Promise<Response> => {
    const h: Record<string, string> = { ...headers };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const token = getAccessToken();
    if (auth && token) h["Authorization"] = `Bearer ${token}`;
    return fetch(`${window.location.origin}/api${path}`, {
      method,
      headers: h,
      credentials: "include",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  };

  let res = await send();

  if (res.status === 401 && auth) {
    const refreshed = await tryRefresh();
    if (!refreshed) {
      sessionExpired();
      throw new ApiError(401, "session_expired");
    }
    res = await send();
    if (res.status === 401) {
      sessionExpired();
      throw new ApiError(401, "session_expired");
    }
  }

  if (!res.ok) throw new ApiError(res.status, await readDetail(res));
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
