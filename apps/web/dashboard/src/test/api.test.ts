import type { OwnerMeOut } from "@atelier/api-types";
import { HttpResponse, http } from "msw";
import { describe, expect, test, vi } from "vitest";
import { ApiError, api } from "../lib/api";
import { getAccessToken, setAccessToken, setOnSessionExpired } from "../lib/auth";
import { server } from "./server";
import { testMe } from "./utils";

describe("api refresh-on-401", () => {
  test("retries the original request exactly once after a successful refresh", async () => {
    setAccessToken("stale-token");
    let refreshCalls = 0;
    let meCalls = 0;

    server.use(
      http.post("*/api/auth/owner/refresh", () => {
        refreshCalls += 1;
        return HttpResponse.json({ access_token: "fresh-token", token_type: "bearer", expires_in: 900 });
      }),
      http.get("*/api/auth/owner/me", ({ request }) => {
        meCalls += 1;
        if (request.headers.get("authorization") === "Bearer fresh-token") {
          return HttpResponse.json(testMe);
        }
        return HttpResponse.json({ detail: "invalid_token" }, { status: 401 });
      }),
    );

    const me = await api<OwnerMeOut>("/auth/owner/me");

    expect(me.email).toBe("owner@example.com");
    expect(refreshCalls).toBe(1); // exactly one refresh
    expect(meCalls).toBe(2); // original + one retry
    expect(getAccessToken()).toBe("fresh-token");
  });

  test("clears auth state and signals expiry when the refresh fails", async () => {
    setAccessToken("stale-token");
    const expired = vi.fn();
    setOnSessionExpired(expired);
    let refreshCalls = 0;

    server.use(
      http.post("*/api/auth/owner/refresh", () => {
        refreshCalls += 1;
        return HttpResponse.json({ detail: "refresh_expired" }, { status: 401 });
      }),
      http.get("*/api/auth/owner/me", () =>
        HttpResponse.json({ detail: "invalid_token" }, { status: 401 }),
      ),
    );

    await expect(api<OwnerMeOut>("/auth/owner/me")).rejects.toMatchObject({
      status: 401,
      detail: "session_expired",
    });

    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBeNull();
    expect(expired).toHaveBeenCalledTimes(1);
  });

  test("surfaces {detail} from non-401 error responses as ApiError", async () => {
    setAccessToken("good-token");
    server.use(
      http.post("*/api/dashboard/products", () =>
        HttpResponse.json({ detail: "slug_taken" }, { status: 409 }),
      ),
    );

    const promise = api("/dashboard/products", {
      method: "POST",
      body: { title: "Bowl", slug: "bowl", description: "" },
    });
    await expect(promise).rejects.toBeInstanceOf(ApiError);
    await expect(promise).rejects.toMatchObject({ status: 409, detail: "slug_taken" });
  });
});
