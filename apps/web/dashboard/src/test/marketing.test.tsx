import type { ProductOut } from "@atelier/api-types";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { setAccessToken } from "../lib/auth";
import { server } from "./server";
import { renderApp, testMe } from "./utils";

const product: ProductOut = {
  id: "dddd1111-0000-4000-8000-000000000001",
  title: "Raku Bowl",
  slug: "raku-bowl",
  description: "Hand-thrown, one of a kind.",
  status: "published",
  primary_image_url: null,
  variants: [],
};

const copy = {
  marketing_variants: ["Marketing one", "Marketing two", "Marketing three"],
  seo_titles: ["SEO one", "SEO two", "SEO three"],
  social_posts: ["Social one", "Social two", "Social three"],
};

test("generate marketing copy renders 3+3+3 results and the cached badge", async () => {
  setAccessToken("test-token");
  server.use(
    http.get("*/api/auth/owner/me", () => HttpResponse.json(testMe)),
    http.get(`*/api/dashboard/products/${product.id}`, () => HttpResponse.json(product)),
    http.post(`*/api/dashboard/products/${product.id}/marketing-copy`, () =>
      HttpResponse.json({ copy, cached: true }),
    ),
  );

  renderApp(`/products/${product.id}`);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: /generate marketing copy/i }));

  for (const text of [...copy.marketing_variants, ...copy.seo_titles, ...copy.social_posts]) {
    expect(await screen.findByText(text)).toBeTruthy();
  }
  expect(screen.getByText("cached")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^copy$/i })).toHaveLength(9);
});

test("the AI button hides when marketing copy returns 404", async () => {
  setAccessToken("test-token");
  server.use(
    http.get("*/api/auth/owner/me", () => HttpResponse.json(testMe)),
    http.get(`*/api/dashboard/products/${product.id}`, () => HttpResponse.json(product)),
    http.post(`*/api/dashboard/products/${product.id}/marketing-copy`, () =>
      HttpResponse.json({ detail: "not_found" }, { status: 404 }),
    ),
  );

  renderApp(`/products/${product.id}`);
  const user = userEvent.setup();

  const button = await screen.findByRole("button", { name: /generate marketing copy/i });
  await user.click(button);

  // Whole marketing section disappears when the feature is disabled.
  expect(screen.queryByRole("button", { name: /generate marketing copy/i })).toBeNull();
});
