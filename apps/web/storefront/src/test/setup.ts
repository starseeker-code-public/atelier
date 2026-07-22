import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { server } from "./server";

// Node >= 22 ships an experimental global `localStorage` that evaluates to
// undefined unless --localstorage-file is set, and it shadows jsdom's
// implementation. Install a spec-shaped in-memory shim instead.
function createStorageShim(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear: () => store.clear(),
    getItem: (key: string) => store.get(key) ?? null,
    key: (index: number) => [...store.keys()][index] ?? null,
    removeItem: (key: string) => void store.delete(key),
    setItem: (key: string, value: string) => void store.set(key, String(value)),
  };
}

Object.defineProperty(globalThis, "localStorage", {
  value: createStorageShim(),
  configurable: true,
});

// jsdom does not implement scrolling; the router calls it on navigation.
window.scrollTo = () => {};

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));

afterEach(() => {
  server.resetHandlers();
  cleanup();
  localStorage.clear();
  // Expire any cookies a test set (jsdom keeps them between tests otherwise).
  for (const part of document.cookie.split("; ")) {
    const name = part.split("=")[0];
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT`;
  }
});

afterAll(() => server.close());
