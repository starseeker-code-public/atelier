import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { server } from "./server";
import { renderApp } from "./utils";

test("signup form blocks invalid slugs client-side (no request sent)", async () => {
  let signupCalls = 0;
  server.use(
    http.post("*/api/auth/owner/signup", () => {
      signupCalls += 1;
      return HttpResponse.json({ tenant_slug: "x", user_id: "u" }, { status: 201 });
    }),
  );

  renderApp("/signup");
  const user = userEvent.setup();

  await user.type(await screen.findByLabelText(/email/i), "owner@example.com");
  await user.type(screen.getByLabelText(/password/i), "supersecret");
  await user.type(screen.getByLabelText(/shop name/i), "Raku Ceramics");
  await user.type(screen.getByLabelText(/shop slug/i), "Bad_Slug!");
  await user.type(screen.getByLabelText(/currency/i), "USD");
  await user.type(screen.getByLabelText(/country/i), "US");

  // Live validation (mode: onChange) surfaces the slug error before submit.
  expect(await screen.findByText(/lowercase letters, digits and hyphens/i)).toBeTruthy();

  await user.click(screen.getByRole("button", { name: /create shop/i }));

  // Still showing the error, and the API was never called.
  expect(screen.getByText(/lowercase letters, digits and hyphens/i)).toBeTruthy();
  expect(signupCalls).toBe(0);
});

test("signup form rejects a too-short slug", async () => {
  let signupCalls = 0;
  server.use(
    http.post("*/api/auth/owner/signup", () => {
      signupCalls += 1;
      return HttpResponse.json({ tenant_slug: "x", user_id: "u" }, { status: 201 });
    }),
  );

  renderApp("/signup");
  const user = userEvent.setup();

  await user.type(await screen.findByLabelText(/shop slug/i), "ab");
  await user.click(screen.getByRole("button", { name: /create shop/i }));

  expect(await screen.findByText(/at least 3 characters/i)).toBeTruthy();
  expect(signupCalls).toBe(0);
});
