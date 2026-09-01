import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The API resolves the tenant from the Host header, so the dev proxy must NOT
// rewrite it (changeOrigin: false). Browse via http://<slug>.atelier.localhost:5177
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    allowedHosts: [".atelier.localhost"],
    proxy: {
      "/api": {
        target: "http://localhost:8004",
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
