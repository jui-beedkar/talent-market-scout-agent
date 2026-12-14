import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": import.meta.dirname ? new URL("./src", import.meta.url).pathname : "/src",
    },
  },
  server: {
    // Forward API calls to the FastAPI backend so the frontend default
    // (window.location.origin) reaches the agent during local development.
    // Override with VITE_API_BASE_URL for other deployments.
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
