import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // Fixed port: the backend only accepts changes from known origins.
    port: 5183,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8765" },
  },
  // Plotly is a single 4 MB file loaded on demand; splitting it further is not possible.
  build: { chunkSizeWarningLimit: 5000 },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    css: false,
  },
});
