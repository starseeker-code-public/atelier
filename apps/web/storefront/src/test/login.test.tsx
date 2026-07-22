import { HttpResponse, http } from "msw";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { server } from "./server";
import { renderApp } from "./utils";

describe("login form", () => {
  it("blocks invalid email and short password before any network call", async () => {
    let loginCalled = false;
    server.use(
      http.post("/api/auth/customer/login", () => {
        loginCalled = true;
        return HttpResponse.json({ email: "a@b.co", email_verified: true });
      }),
    );

    renderApp("/account");

    await userEvent.type(await screen.findByLabelText("Email"), "not-an-email");
    await userEvent.type(screen.getByLabelText("Password"), "short");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByText(/valid email address/i)).toBeTruthy();
    expect(screen.getByText(/at least 8 characters/i)).toBeTruthy();
    expect(loginCalled).toBe(false);
  });

  it("surfaces the API detail for rejected credentials", async () => {
    server.use(
      http.post("/api/auth/customer/login", () =>
        HttpResponse.json({ detail: "invalid_credentials" }, { status: 401 }),
      ),
    );

    renderApp("/account");

    await userEvent.type(await screen.findByLabelText("Email"), "shopper@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "password123");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/incorrect email or password/i)).toBeTruthy();
  });
});
