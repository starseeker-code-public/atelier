import type { AccessTokenOut } from "@atelier/api-types";

/** Access token lives only in module memory (never persisted); the refresh
 * cookie (HttpOnly, sent via credentials: "include") re-establishes it. */
let accessToken: string | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

let onSessionExpired: (() => void) | null = null;

/** Wired up in main.tsx to route the user back to /login. */
export function setOnSessionExpired(handler: (() => void) | null): void {
  onSessionExpired = handler;
}

export function sessionExpired(): void {
  accessToken = null;
  onSessionExpired?.();
}

let refreshInFlight: Promise<boolean> | null = null;

/** POST /auth/owner/refresh once (concurrent callers share one attempt).
 * Stores the new access token on success. */
export function tryRefresh(): Promise<boolean> {
  refreshInFlight ??= doRefresh().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

async function doRefresh(): Promise<boolean> {
  try {
    const res = await fetch(`${window.location.origin}/api/auth/owner/refresh`, {
      method: "POST",
      credentials: "include",
    });
    if (!res.ok) return false;
    const body = (await res.json()) as AccessTokenOut;
    accessToken = body.access_token;
    return true;
  } catch {
    return false;
  }
}

/** Route-guard helper: true when a token is present or a refresh restores one. */
export async function ensureAuthed(): Promise<boolean> {
  if (accessToken) return true;
  return tryRefresh();
}
