import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    host: "127.0.0.1",
    strictPort: true,
    port: 5173,
    cors: false,
    fs: { strict: true, allow: [process.cwd()] },
    proxy: {
      "/api": {
        target: "http://127.0.0.1:" + (process.env.RESOLVE_API_PORT || "8000"),
        changeOrigin: true,
        rewrite: (p) => p.slice(4),
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.tsx"],
    maxWorkers: 1,
    pool: "threads",
  },
});
