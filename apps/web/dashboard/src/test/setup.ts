import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { setAccessToken, setOnSessionExpired } from "../lib/auth";
import { server } from "./server";

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));

afterEach(() => {
  server.resetHandlers();
  cleanup();
  setAccessToken(null);
  setOnSessionExpired(null);
});

afterAll(() => server.close());
