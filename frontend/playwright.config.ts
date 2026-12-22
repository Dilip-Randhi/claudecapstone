import { defineConfig } from "@playwright/test";

// Smoke test against the REAL FastAPI backend (seeded SQLite via e2e/serve_api.py) behind the Vite dev proxy.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:5173" },
  webServer: [
    {
      command: ".venv\\Scripts\\python frontend\\e2e\\serve_api.py",
      cwd: "..",
      env: { PYTHONPATH: "." },
      url: "http://127.0.0.1:8000/healthz",
      timeout: 600_000,
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --host 127.0.0.1",
      url: "http://127.0.0.1:5173",
      env: { VITE_API_URL: "/api/v1", VITE_USE_MOCKS: "false", E2E_PROXY: "http://127.0.0.1:8000" },
      reuseExistingServer: false,
    },
  ],
});
