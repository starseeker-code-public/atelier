import { createHmac, randomUUID } from "node:crypto";
import { expect, request, test, type APIRequestContext } from "@playwright/test";

const API = "http://localhost:8004"; // matches playwright.config webServer port
const WEBHOOK_SECRET = "whsec_e2e_secret"; // matches playwright.config webServer env
const RUN = Date.now().toString(36);
const SLUG = `e2e${RUN}`;
const STORE = `http://${SLUG}.atelier.localhost:5177`;
const DASH = "http://atelier.localhost:5178";
const OWNER_EMAIL = `owner-${SLUG}@example.com`;
const CUSTOMER_EMAIL = `buyer-${SLUG}@example.com`;
const PASSWORD = "e2e-password-123";

const PLATFORM = { host: "atelier.localhost" };

/** Owner + published product + fake-connected Stripe account, all via the API. */
async function seedShop(api: APIRequestContext): Promise<void> {
  const signup = await api.post(`${API}/auth/owner/signup`, {
    headers: PLATFORM,
    data: {
      email: OWNER_EMAIL,
      password: PASSWORD,
      slug: SLUG,
      display_name: "E2E Atelier",
      default_currency: "USD",
      country: "US",
    },
  });
  expect(signup.status(), await signup.text()).toBe(201);

  const login = await api.post(`${API}/auth/owner/login`, {
    headers: PLATFORM,
    data: { email: OWNER_EMAIL, password: PASSWORD },
  });
  expect(login.status()).toBe(200);
  const { access_token } = (await login.json()) as { access_token: string };
  const auth = { ...PLATFORM, authorization: `Bearer ${access_token}` };

  const product = await api.post(`${API}/dashboard/products`, {
    headers: auth,
    data: { title: "Raku Tea Bowl", slug: "raku-tea-bowl", description: "Hand-thrown." },
  });
  expect(product.status(), await product.text()).toBe(201);
  const productId = ((await product.json()) as { id: string }).id;

  const variant = await api.post(`${API}/dashboard/products/${productId}/variants`, {
    headers: auth,
    data: { sku: `E2E-${RUN}`, attributes: { glaze: "ash" }, price_minor: 4200 },
  });
  expect(variant.status(), await variant.text()).toBe(201);
  const variantId = ((await variant.json()) as { id: string }).id;

  const stock = await api.put(`${API}/dashboard/variants/${variantId}/stock`, {
    headers: auth,
    data: { stock_count: 5 },
  });
  expect(stock.status()).toBe(200);

  const publish = await api.patch(`${API}/dashboard/products/${productId}`, {
    headers: auth,
    data: { status: "published" },
  });
  expect(publish.status()).toBe(200);

  // STRIPE_FAKE: connect creates a fake account; status refresh flips all flags on
  expect((await api.post(`${API}/stripe/connect`, { headers: auth })).status()).toBe(200);
  const status = await api.get(`${API}/stripe/account/status`, { headers: auth });
  expect(((await status.json()) as { charges_enabled: boolean }).charges_enabled).toBe(true);
}

function stripeSignature(payload: string): string {
  const t = Math.floor(Date.now() / 1000);
  const v1 = createHmac("sha256", WEBHOOK_SECRET).update(`${t}.${payload}`).digest("hex");
  return `t=${t},v1=${v1}`;
}

async function deliverPaymentSucceeded(
  api: APIRequestContext,
  orderId: string,
  tenantIdUnknown = "e2e",
): Promise<void> {
  const pi = `pi_fake_${orderId.replace(/-/g, "").slice(0, 24)}`; // fake_payment_intent_id()
  const payload = JSON.stringify({
    id: `evt_${randomUUID().replace(/-/g, "")}`,
    object: "event",
    api_version: "2024-06-20",
    created: Math.floor(Date.now() / 1000),
    type: "payment_intent.succeeded",
    data: {
      object: {
        id: pi,
        object: "payment_intent",
        amount_received: 8400,
        latest_charge: `ch_${RUN}`,
        metadata: { order_id: orderId, tenant_id: tenantIdUnknown },
      },
    },
  });
  const response = await api.post(`${API}/stripe/webhook`, {
    headers: {
      ...PLATFORM,
      "content-type": "application/json",
      "stripe-signature": stripeSignature(payload),
    },
    data: payload,
  });
  expect(response.status(), await response.text()).toBe(200);
  expect(((await response.json()) as { status: string }).status).toBe("processed");
}

test.describe.configure({ mode: "serial" });

let orderId: string;

test.beforeAll(async () => {
  const api = await request.newContext();
  await seedShop(api);
  await api.dispose();
});

test("storefront: register, browse, cart, checkout", async ({ page }) => {
  // register a customer on the tenant storefront
  await page.goto(`${STORE}/account`);
  await page.getByRole("tab", { name: "Create account" }).click();
  await page.locator("#register-email").fill(CUSTOMER_EMAIL);
  await page.locator("#register-password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText(CUSTOMER_EMAIL)).toBeVisible();

  // browse → product detail. SPA-navigate (header link) so the session query
  // cache from the account page persists — a guest "Add to cart" click would
  // bounce to /account.
  await page.getByRole("link", { name: "Shop" }).click();
  await expect(page.getByText("E2E Atelier").first()).toBeVisible(); // tenant branding
  await page.getByText("Raku Tea Bowl").first().click();
  await expect(page.getByText(/42\.00/).first()).toBeVisible(); // price from formatMoney

  // add 2 to cart, wait for the confirmation status line
  const quantity = page.getByLabel(/quantity/i);
  await quantity.fill("2");
  await page.getByRole("button", { name: "Add to cart" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Added to cart" })).toBeVisible();

  // cart → checkout
  await page.goto(`${STORE}/cart`);
  await expect(page.getByText("Raku Tea Bowl")).toBeVisible();
  await expect(page.getByText(/84\.00/).first()).toBeVisible(); // 2 × 42.00
  await page.getByRole("button", { name: "Checkout" }).click();

  // no publishable key in e2e → friendly not-configured card + order created
  await expect(page.getByText(/payments are not configured/i)).toBeVisible();

  // the order exists and is paying (cookie-authed browser request)
  const orders = await page.request.get(`${STORE}/api/orders`);
  expect(orders.status()).toBe(200);
  const list = (await orders.json()) as Array<{ id: string; state: string }>;
  expect(list.length).toBe(1);
  expect(list[0]!.state).toBe("paying");
  orderId = list[0]!.id;
});

test("webhook marks the order paid; customer sees it", async ({ page }) => {
  const api = await request.newContext();
  await deliverPaymentSucceeded(api, orderId);
  await api.dispose();

  await page.goto(`${STORE}/account`);
  await page.locator("#login-email").fill(CUSTOMER_EMAIL);
  await page.locator("#login-password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await expect(page.getByText("Order history")).toBeVisible();
  await expect(page.getByText("paid").first()).toBeVisible();
});

test("dashboard: owner fulfills and ships the order", async ({ page }) => {
  await page.goto(`${DASH}/login`);
  await page.locator("#login-email").fill(OWNER_EMAIL);
  await page.locator("#login-password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();

  // orders list → the paid order (Badge in the table, not the filter option)
  await page.getByRole("link", { name: /orders/i }).first().click();
  await expect(page.locator("table").getByText("paid", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: orderId.slice(0, 8) }).click();

  await page.getByRole("button", { name: "Fulfill" }).click();
  await expect(page.getByText("fulfilling").first()).toBeVisible();

  await page.getByRole("button", { name: "Ship", exact: true }).click();
  await page.locator("#ship-carrier").fill("usps");
  await page.locator("#ship-tracking").fill(`9400-e2e-${RUN}`);
  await page.getByRole("button", { name: "Confirm ship" }).click();
  await expect(page.getByText("shipped").first()).toBeVisible();
});
