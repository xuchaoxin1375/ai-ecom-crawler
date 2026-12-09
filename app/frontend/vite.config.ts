import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const env =
  (globalThis as { process?: { env?: Record<string, string | undefined> } }).process
    ?.env ?? {};
const API_TARGET = env.ECOM_API_TARGET || "http://127.0.0.1:8765";

export default defineConfig({
  base: "/",
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            // Streamdown's raw-HTML path pulls in parse5 and entities. Both
            // are leaf vendor packages, so keeping them in a separate lazy
            // chunk avoids a >500 kB Agent conversation chunk without
            // creating a circular chunk graph.
            {
              name: "html-parser",
              test: /node_modules[\\/](?:parse5|entities)(?:[\\/]|$)/,
            },
          ],
        },
      },
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5175,
    proxy: {
      "/api": {
        target: API_TARGET,
        changeOrigin: true,
        // The instance log tab streams mihomo /logs through the app; without
        // this the Vite dev proxy upgrades fail and only 8765 works.
        ws: true,
        headers: {
          // The backend enforces Origin == Host for writes. Keep both on the
          // API origin while the UI runs on the Vite dev origin.
          Origin: API_TARGET,
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    // vmThreads 在 VM 上下文里跑文件（保隔离），环境创建比默认 forks 池便宜；
    // 实测对比 isolate:false（复用环境快但跨文件污染 128 项失败，不采用）。
    pool: "vmThreads",
  },
});
