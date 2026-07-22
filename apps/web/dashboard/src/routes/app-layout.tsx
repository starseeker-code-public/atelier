import type { OwnerMeOut } from "@atelier/api-types";
import { Button } from "@atelier/ui";
import { useQuery } from "@tanstack/react-query";
import { Link, Outlet, useNavigate } from "@tanstack/react-router";
import { api } from "../lib/api";
import { setAccessToken } from "../lib/auth";

const NAV = [
  { to: "/", label: "Overview" },
  { to: "/products", label: "Products" },
  { to: "/orders", label: "Orders" },
  { to: "/stripe", label: "Stripe" },
  { to: "/audit", label: "Audit" },
  { to: "/settings", label: "Settings" },
] as const;

export function AppLayout() {
  const navigate = useNavigate();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<OwnerMeOut>("/auth/owner/me"),
    staleTime: 60_000,
  });

  const signOut = () => {
    // Server-side first: clears the 30-day refresh cookie so a shared
    // browser cannot silently re-authenticate. Best effort — local state
    // clears regardless.
    void api("/auth/owner/logout", { method: "POST" }).catch(() => undefined);
    setAccessToken(null);
    void navigate({ to: "/login" });
  };

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="flex w-full items-center gap-2 overflow-x-auto border-b border-brand/15 bg-white px-3 py-2 md:w-56 md:shrink-0 md:flex-col md:items-stretch md:border-b-0 md:border-r md:px-4 md:py-6">
        <div className="mr-2 shrink-0 text-lg font-semibold text-ink md:mr-0 md:mb-6">Atelier</div>
        <nav className="flex items-center gap-1 md:flex-col md:items-stretch">
          {NAV.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              activeOptions={{ exact: item.to === "/" }}
              className="whitespace-nowrap rounded-md px-3 py-2 text-sm text-ink/70 hover:bg-brand/10"
              activeProps={{ className: "bg-brand/10 font-medium text-ink" }}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex shrink-0 items-center gap-2 md:ml-0 md:mt-auto md:flex-col md:items-stretch">
          {me.data ? (
            <p className="hidden truncate text-xs text-ink/50 md:block" title={me.data.email}>
              {me.data.email}
            </p>
          ) : null}
          <Button variant="ghost" size="sm" onClick={signOut}>
            Sign out
          </Button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-8">
        <Outlet />
      </main>
    </div>
  );
}
