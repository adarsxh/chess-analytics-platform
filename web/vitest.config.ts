import path from "node:path";

import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
      // `server-only` throws outside a React server build; tests run server code directly.
      "server-only": path.resolve(__dirname, "tests/server-only.ts"),
    },
  },
  test: { include: ["tests/**/*.test.ts"] },
});
