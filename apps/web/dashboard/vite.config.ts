import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The dashboard is a platform surface: browse via http://atelier.localhost:5174
// (owner endpoints don't need a tenant subdomain; the Host header still must
// be a platform host, so keep changeOrigin: false).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    allowedHosts: [".atelier.localhost", "atelier.localhost"],
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: true,
  },
});
