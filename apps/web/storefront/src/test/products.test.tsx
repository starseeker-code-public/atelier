import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { renderApp } from "./utils";

describe("product grid", () => {
  it("renders products from the API", async () => {
    renderApp("/");

    expect(await screen.findByText("Stoneware Mug")).toBeTruthy();
    expect(screen.getByText("Linen Apron")).toBeTruthy();
  });

  it("filters via the debounced search input", async () => {
    renderApp("/");
    await screen.findByText("Stoneware Mug");

    await userEvent.type(screen.getByLabelText(/search products/i), "mug");

    // The refetch replaces the grid; wait for the filtered result to settle.
    await waitFor(() => expect(screen.queryByText("Linen Apron")).toBeNull());
    expect(await screen.findByText("Stoneware Mug")).toBeTruthy();
    expect(screen.queryByText("Linen Apron")).toBeNull();
  });
});
