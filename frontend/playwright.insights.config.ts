import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  testMatch: "insights-approvals-captures.spec.ts",
  timeout: 240_000,
  workers: 1,
  use: { serviceWorkers: "block", trace: "off" },
});
