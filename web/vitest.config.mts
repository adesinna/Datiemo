import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    environment: "node",
    // Outside src/, because these tests need a loopback address and R14 bans one there.
    include: ["tests/**/*.test.{ts,tsx}"],
  },
});
