import { defineConfig } from "@playwright/test";

// Smoke test against the REAL Flask backend (seeded SQLite via e2e/serve_api.py) behind the Vite dev proxy.
const API_PORT = process.env.E2E_API_PORT ?? "8000";
const UI_PORT = process.env.E2E_UI_PORT ?? "5173";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${UI_PORT}` },
  webServer: [
    {
      command: ".venv\\Scripts\\python frontend\\e2e\\serve_api.py",
      cwd: "..",
      env: { PYTHONPATH: ".", API_PORT },
      url: `http://127.0.0.1:${API_PORT}/healthz`,
      timeout: 600_000,
      reuseExistingServer: false,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${UI_PORT} --bypass-lock`,
      url: `http://127.0.0.1:${UI_PORT}`,
      env: { VITE_API_URL: "/api/v1", VITE_USE_MOCKS: "false", E2E_PROXY: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: false,
    },
  ],
});
