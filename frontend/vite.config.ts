import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The web app talks only to the API (/api/v1). Proxy target arrives with T18/T19.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
});
