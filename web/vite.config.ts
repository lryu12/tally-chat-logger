import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the page runs on Vite's server and forwards API and login calls to
// FastAPI, so the login cookie is same-origin and works exactly as it does in
// production, where FastAPI serves the built files itself.
const API = process.env.TALLY_API ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": API, "/auth": API } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
