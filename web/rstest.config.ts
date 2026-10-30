import { withRspackConfig } from "@rstest/adapter-rspack";
import { defineConfig } from "@rstest/core";

export default defineConfig({
  name: "panfeng-dashboard",
  extends: withRspackConfig({ configPath: "./rspack.config.ts" }),
  globals: true,
  testEnvironment: "jsdom",
  setupFiles: ["./src/test/setup.ts"],
  include: ["src/**/*.test.{ts,tsx}"],
  // jsdom 26+ 的 getComputedStyle 对 antd 6 的大样式表（23 万字符 CSS、
  // CSS Variables 模式）做完整级联计算，单次可达数百 ms；testing-library
  // 的 role/name 查询带可见性过滤，会把用例拖到 8s+/次。锁定 jsdom 25
  // （旧实现，单次 ~1ms），见 package.json。
});
