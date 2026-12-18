/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

declare const process: { env: Record<string, string | undefined> }; // Node global (E2E proxy only)

// The web app talks only to the API (/api/v1). VITE_API_URL sets the base URL; VITE_USE_MOCKS=true serves mock data.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // E2E only: same-origin proxy to the real API (the API sends no CORS headers)
    proxy: process.env.E2E_PROXY ? { "/api": process.env.E2E_PROXY } : undefined,
  },
  test: {
    environment: "jsdom",
    globals: true,
    exclude: ["e2e/**", "node_modules/**"],
    setupFiles: ["./src/test/setup.ts"],
    env: { VITE_USE_MOCKS: "true" },
    css: false,
  },
});
