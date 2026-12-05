import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  build: {
    // The gateway serves the build (gateway/src/cratedeck_gateway/app.py);
    // .gitignore keeps it out of the repository.
    outDir: "../gateway/src/cratedeck_gateway/static",
    emptyOutDir: true,
    sourcemap: false,
  },
  server: {
    // This machine only; /api goes to the gateway (`make dev-gateway`).
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8080" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    restoreMocks: true,
  },
});
