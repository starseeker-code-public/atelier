import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory } from "@tanstack/react-router";
import { render } from "@testing-library/react";
import { createAppRouter } from "../router";

/** Mounts the real app (router + query client) at the given path. */
export function renderApp(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  const router = createAppRouter(createMemoryHistory({ initialEntries: [path] }));
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...utils, router, queryClient };
}

/** Common MSW payloads shared across tests. */
export const testMe = {
  user_id: "11111111-1111-4111-8111-111111111111",
  email: "owner@example.com",
  tenant_id: "22222222-2222-4222-8222-222222222222",
  email_verified: true,
};
