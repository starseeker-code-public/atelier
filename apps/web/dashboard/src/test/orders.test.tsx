import type { OrderOut } from "@atelier/api-types";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { setAccessToken } from "../lib/auth";
import { server } from "./server";
import { renderApp, testMe } from "./utils";

const orders: OrderOut[] = [
  {
    id: "aaaa1111-0000-4000-8000-000000000001",
    state: "paid",
    currency: "USD",
    subtotal_minor: 5000,
    total_minor: 5000,
    items: [
      {
        id: "bbbb1111-0000-4000-8000-000000000001",
        variant_id: "cccc1111-0000-4000-8000-000000000001",
        quantity: 2,
        unit_price_minor: 2500,
        title: "Raku Bowl",
      },
    ],
  },
  {
    id: "aaaa2222-0000-4000-8000-000000000002",
    state: "shipped",
    currency: "USD",
    subtotal_minor: 12000,
    total_minor: 12000,
    items: [],
  },
  {
    id: "aaaa3333-0000-4000-8000-000000000003",
    state: "cancelled",
    currency: "USD",
    subtotal_minor: 700,
    total_minor: 700,
    items: [],
  },
];

test("orders table renders rows and state badges from the API", async () => {
  setAccessToken("test-token");
  server.use(
    http.get("*/api/auth/owner/me", () => HttpResponse.json(testMe)),
    http.get("*/api/dashboard/orders", () => HttpResponse.json(orders)),
  );

  renderApp("/orders");

  // One row (link) per order, id shortened to 8 chars.
  expect(await screen.findByText("aaaa1111")).toBeTruthy();
  expect(screen.getByText("aaaa2222")).toBeTruthy();
  expect(screen.getByText("aaaa3333")).toBeTruthy();

  // State badges rendered with the state text (scoped to the table; the
  // filter <select> also contains the state words as options).
  const table = within(screen.getByRole("table"));
  expect(table.getByText("paid")).toBeTruthy();
  expect(table.getByText("shipped")).toBeTruthy();
  expect(table.getByText("cancelled")).toBeTruthy();

  // Item quantities summed per order.
  expect(table.getByText("2")).toBeTruthy();
});

test("orders state filter requests the filtered list", async () => {
  setAccessToken("test-token");
  const seenStates: (string | null)[] = [];
  server.use(
    http.get("*/api/auth/owner/me", () => HttpResponse.json(testMe)),
    http.get("*/api/dashboard/orders", ({ request }) => {
      const state = new URL(request.url).searchParams.get("state");
      seenStates.push(state);
      return HttpResponse.json(state ? orders.filter((o) => o.state === state) : orders);
    }),
  );

  const { default: userEvent } = await import("@testing-library/user-event");
  renderApp("/orders");
  const user = userEvent.setup();

  await screen.findByText("aaaa1111");
  await user.selectOptions(screen.getByLabelText(/state/i), "shipped");

  expect(await screen.findByText("aaaa2222")).toBeTruthy();
  expect(seenStates).toContain("shipped");
  expect(screen.queryByText("aaaa1111")).toBeNull();
});
