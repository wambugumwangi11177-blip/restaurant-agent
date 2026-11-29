import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "founder-console-captures.spec.ts",
  timeout: 300_000,
  workers: 1,
  use: { serviceWorkers: "block", trace: "off" },
});
