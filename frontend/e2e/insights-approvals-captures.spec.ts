import { test, expect, type APIRequestContext } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const OUT = "/opt/cursor/artifacts";
const API =
  process.env.NEXT_PUBLIC_API_URL || "https://backend-test-production-05524237.up.railway.app";
const OWNER = "owner-empty@eleven.leviii";
const AMINA = "amina-empty@eleven.leviii";
const JACK = "jack-empty@eleven.leviii";
const OWNER_PASS = process.env.SEED_OWNER_PASSWORD || process.env.OWNER_PASSWORD || "";
const STAFF_PASS = process.env.SEED_STAFF_PASSWORD || "";

async function token(request: APIRequestContext, email: string, password: string) {
  const res = await request.post(`${API}/api/v1/auth/login`, { data: { username: email, password } });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).access_token as string;
}

test.describe("insights + register captures", () => {
  test.skip(!OWNER_PASS, "Needs SEED_OWNER_PASSWORD for test stack");

  test("owner insight, jack non-money, register open", async ({ page, request }) => {
    fs.mkdirSync(OUT, { recursive: true });
    const ownerTok = await token(request, OWNER, OWNER_PASS);
    const staffPass = STAFF_PASS || OWNER_PASS;

    const money = await request.post(`${API}/api/v1/test/store-insight`, {
      headers: { Authorization: `Bearer ${ownerTok}` },
      data: { touches_money: true, noticed: "Cooking oil price jumped on last delivery.", insight_type: "supplier_price" },
    });
    if (money.status() === 403) test.skip(true, "SEED_TEST_DATA not enabled on API");
    expect(money.ok()).toBeTruthy();
    const moneyId = (await money.json()).id;

    await page.goto("/login");
    await page.getByLabel(/email/i).fill(OWNER);
    await page.getByLabel(/password/i).fill(OWNER_PASS);
    await page.getByRole("button", { name: /sign in/i }).click();
    await page.goto(`/eleven/decisions/insight/${moneyId}`);
    await expect(page.getByText(/what we noticed/i)).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: path.join(OUT, "insight-owner-money-card.png"), fullPage: true });

    await page.getByRole("button", { name: /^Approve$/ }).click();
    await page.waitForURL("**/eleven**", { timeout: 20_000 });
    await page.screenshot({ path: path.join(OUT, "insight-owner-after-approve.png"), fullPage: true });

    const jackTok = await token(request, JACK, staffPass);
    const stock = await request.post(`${API}/api/v1/test/store-insight`, {
      headers: { Authorization: `Bearer ${jackTok}` },
      failOnStatusCode: false,
      data: { touches_money: false, actor: "stockkeeper", noticed: "Sugar barely moved this month.", insight_type: "slow_mover" },
    });
    expect([200, 403]).toContain(stock.status());
    if (stock.ok()) {
      const stockId = (await stock.json()).id;
      await page.goto("/login");
      await page.getByLabel(/email/i).fill(JACK);
      await page.getByLabel(/password/i).fill(staffPass);
      await page.getByRole("button", { name: /sign in/i }).click();
      await page.goto(`/eleven/decisions/insight/${stockId}`);
      await expect(page.getByText(/what we noticed/i)).toBeVisible({ timeout: 30_000 });
      await page.screenshot({ path: path.join(OUT, "insight-jack-stock-card.png"), fullPage: true });
      await page.getByRole("button", { name: /^Dismiss$/ }).click();
    }

    const aminaTok = await token(request, AMINA, staffPass);
    await page.goto("/login");
    await page.getByLabel(/email/i).fill(AMINA);
    await page.getByLabel(/password/i).fill(staffPass);
    await page.getByRole("button", { name: /sign in/i }).click();
    await page.goto("/store/cash-close");
    await expect(page.getByText(/opening float/i)).toBeVisible({ timeout: 30_000 });
    await page.screenshot({ path: path.join(OUT, "register-opening-float.png"), fullPage: true });

    const status = await request.get(`${API}/api/v1/store/cash-close/status`, {
      headers: { Authorization: `Bearer ${aminaTok}` },
    });
    expect(status.ok()).toBeTruthy();
  });
});