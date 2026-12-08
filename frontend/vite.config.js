import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser only talks to this dev server. It forwards API calls to the
// backend, so the backend port doesn't need to be published.
// In Docker the backend is http://backend:8000; run locally it's localhost.
const API = process.env.API_PROXY_TARGET || "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  envDir: "..", // read VITE_* from the repo-root .env (local runs only)
  server: {
    port: 5173,
    proxy: {
      "/api": API,
      "/docs": API,          // FastAPI interactive docs at http://localhost:5173/docs
      "/openapi.json": API,
    },
    // Docker on some hosts doesn't pass file-change events through mounts.
    watch: process.env.WATCH_POLLING ? { usePolling: true, interval: 500 } : undefined,
  },
});
