import { cn } from "@atelier/ui";
import { Link, Outlet } from "@tanstack/react-router";
import { useEffect } from "react";
import { useCart } from "../lib/cart";
import { useTenant } from "../lib/hooks";

/** Tenant.branding keys mapped onto the theme's CSS custom properties. */
const BRAND_VARS: Record<string, string> = {
  primary: "--brand-primary",
  primary_foreground: "--brand-primary-foreground",
  accent: "--brand-accent",
  surface: "--brand-surface",
  ink: "--brand-ink",
};

const navLinkClass = cn(
  "rounded-md px-3 py-2 text-sm font-medium text-ink/70 transition-colors",
  "hover:bg-brand/10 hover:text-ink",
);

export function RootLayout() {
  const tenant = useTenant();
  const cart = useCart();

  useEffect(() => {
    const branding = tenant.data?.branding;
    if (!branding) return;
    const root = document.documentElement;
    for (const [key, cssVar] of Object.entries(BRAND_VARS)) {
      const value = branding[key];
      if (typeof value === "string" && value) root.style.setProperty(cssVar, value);
    }
  }, [tenant.data]);

  useEffect(() => {
    if (tenant.data) document.title = tenant.data.display_name;
  }, [tenant.data]);

  const cartCount = cart.data?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-10 border-b border-brand/15 bg-surface/95 backdrop-blur">
        <div className="mx-auto flex h-16 w-full max-w-5xl items-center justify-between px-4">
          <Link to="/" className="font-serif text-xl font-semibold tracking-tight text-brand">
            {tenant.data?.display_name ?? "Atelier"}
          </Link>
          <nav aria-label="Main" className="flex items-center gap-1">
            <Link to="/" className={navLinkClass}>
              Shop
            </Link>
            <Link to="/cart" className={navLinkClass}>
              Cart
              {cartCount > 0 && (
                <span
                  aria-label={`${cartCount} items in cart`}
                  className="ml-1.5 inline-flex min-w-5 items-center justify-center rounded-full bg-brand px-1.5 text-xs font-semibold text-brand-foreground"
                >
                  {cartCount}
                </span>
              )}
            </Link>
            <Link to="/account" className={navLinkClass}>
              Account
            </Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">
        <Outlet />
      </main>
      <footer className="mt-12 border-t border-brand/10 py-6 text-center text-sm text-ink/50">
        {tenant.data ? `${tenant.data.display_name} — crafted with care` : "Crafted with care"}
      </footer>
    </div>
  );
}

export function NotFound() {
  return (
    <div className="py-16 text-center">
      <h1 className="font-serif text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-ink/60">The page you are looking for does not exist.</p>
      <Link to="/" className="mt-4 inline-block text-brand underline">
        Back to the shop
      </Link>
    </div>
  );
}
