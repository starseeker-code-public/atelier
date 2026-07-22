import {
  Outlet,
  createRootRoute,
  createRoute,
  createRouter,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import { ensureAuthed } from "./lib/auth";
import { AppLayout } from "./routes/app-layout";
import { AuditPage } from "./routes/audit";
import { LoginPage } from "./routes/login";
import { OrderDetailPage } from "./routes/orders/order-detail";
import { OrdersListPage } from "./routes/orders/orders-list";
import { OverviewPage } from "./routes/overview";
import { ProductDetailPage } from "./routes/products/product-detail";
import { ProductNewPage } from "./routes/products/product-new";
import { ProductsListPage } from "./routes/products/products-list";
import { SettingsPage } from "./routes/settings";
import { SignupPage } from "./routes/signup";
import { StripePage } from "./routes/stripe";

const rootRoute = createRootRoute({
  component: () => <Outlet />,
});

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/login",
  component: LoginPage,
});

const signupRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/signup",
  component: SignupPage,
});

/** Pathless layout: every app route requires auth. No token in memory →
 * one refresh attempt; failing that, off to /login. */
const appRoute = createRoute({
  id: "app",
  getParentRoute: () => rootRoute,
  beforeLoad: async () => {
    if (!(await ensureAuthed())) {
      throw redirect({ to: "/login" });
    }
  },
  component: AppLayout,
});

const overviewRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/",
  component: OverviewPage,
});

const productsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/products",
  component: ProductsListPage,
});

const productNewRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/products/new",
  component: ProductNewPage,
});

const productDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/products/$productId",
  component: ProductDetailRouteComponent,
});

function ProductDetailRouteComponent() {
  const { productId } = productDetailRoute.useParams();
  return <ProductDetailPage productId={productId} />;
}

const ordersRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/orders",
  component: OrdersListPage,
});

const orderDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/orders/$orderId",
  component: OrderDetailRouteComponent,
});

function OrderDetailRouteComponent() {
  const { orderId } = orderDetailRoute.useParams();
  return <OrderDetailPage orderId={orderId} />;
}

const stripeRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/stripe",
  component: StripePage,
});

const auditRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/audit",
  component: AuditPage,
});

const settingsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/settings",
  component: SettingsPage,
});

const routeTree = rootRoute.addChildren([
  loginRoute,
  signupRoute,
  appRoute.addChildren([
    overviewRoute,
    productsRoute,
    productNewRoute,
    productDetailRoute,
    ordersRoute,
    orderDetailRoute,
    stripeRoute,
    auditRoute,
    settingsRoute,
  ]),
]);

export function createAppRouter(history?: RouterHistory) {
  return createRouter({
    routeTree,
    history,
    defaultPreload: false,
  });
}

export type AppRouter = ReturnType<typeof createAppRouter>;

declare module "@tanstack/react-router" {
  interface Register {
    router: AppRouter;
  }
}
