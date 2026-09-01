import { defineConfig } from "@playwright/test";

// Full-stack e2e (brief §15.4): real API (STRIPE_FAKE payment seams), real
// Postgres/Redis from the dev compose stack, both Vite dev servers.
// *.atelier.localhost resolves to 127.0.0.1 (RFC 6761 localhost zone).
// NOTE: runs against the DEV database on purpose (assertions are scoped to
// per-run tenants/customers, so reruns are safe).
export default defineConfig({
  testDir: "./tests",
  timeout: 90_000,
  expect: { timeout: 10_000 },
  retries: 0,
  workers: 1, // flows share the dev database; keep them ordered
  use: {
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command:
        "uv run uvicorn atelier.main:app --host 0.0.0.0 --port 8004",
      cwd: "../../api",
      url: "http://localhost:8004/healthz",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        SECRET_KEY: "e2e-secret-key-not-production",
        STRIPE_FAKE: "true",
        STRIPE_WEBHOOK_SIGNING_SECRET: "whsec_e2e_secret",
        EMAIL_BACKEND: "console",
      },
    },
    {
      command: "npm run dev -w @atelier/storefront",
      cwd: "../../..",
      url: "http://localhost:5177",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run dev -w @atelier/dashboard",
      cwd: "../../..",
      url: "http://localhost:5178",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
