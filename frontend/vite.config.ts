/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The web app talks only to the API (/api/v1). VITE_API_URL sets the base URL; VITE_USE_MOCKS=true serves mock data.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    env: { VITE_USE_MOCKS: "true" },
    css: false,
  },
});
