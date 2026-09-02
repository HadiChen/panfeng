import { withRspackConfig } from "@rstest/adapter-rspack";
import { defineConfig } from "@rstest/core";

export default defineConfig({
  name: "panfeng-dashboard",
  extends: withRspackConfig({ configPath: "./rspack.config.ts" }),
  globals: true,
  testEnvironment: "jsdom",
  setupFiles: ["./src/test/setup.ts"],
  include: ["src/**/*.test.{ts,tsx}"],
});
