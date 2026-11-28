import { test, expect, devices, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

// Live test-stack spec. Needs SEED_OWNER_PASSWORD and SEED_STAFF_PASSWORD in the environment.
const API = process.env.NEXT_PUBLIC_API_URL || "https://backend-test-production-05524237.up.railway.app";
const FRONT = process.env.LIVE_FRONTEND || "https://frontend-test-production-752b1b7c.up.railway.app";
const OUT = process.env.SHOT_DIR || "/workspace/insights-shots";
const OWNER_PASS = process.env.SEED_OWNER_PASSWORD || "";
const STAFF_PASS = process.env.SEED_STAFF_PASSWORD || "";

test.skip(!OWNER_PASS || !STAFF_PASS, "SEED_OWNER_PASSWORD and SEED_STAFF_PASSWORD required (test stack)");

async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const res = await request.post(`${API}/api/v1/auth/login`, { data: { email, password } });
  expect(res.ok(), `login ${email}`).toBeTruthy();
  return (await res.json()).access_token;
}

const auth = (tok: string) => ({ Authorization: `Bearer ${tok}` });

async function session(browser: Browser, tok: string): Promise<Page> {
  const context = await browser.newContext({ ...devices["Pixel 5"], viewport: { width: 390, height: 844 }, baseURL: FRONT });
  await context.addInitScript((t) => {
    window.sessionStorage.setItem("access_token", t);
    window.sessionStorage.setItem("app_pin_unlocked", "1");
    window.sessionStorage.setItem("app_last_activity", String(Date.now()));
  }, tok);
  return context.newPage();
}

async function shot(page: Page, name: string) {
  fs.mkdirSync(OUT, { recursive: true });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT, name), fullPage: true });
}

async function seed(request: APIRequestContext, tok: string, data: Record<string, unknown>) {
  const res = await request.post(`${API}/api/v1/test/store-insight`, { headers: auth(tok), data });
  expect(res.ok(), `seed ${JSON.stringify(data)}`).toBeTruthy();
  return (await res.json()).id as number;
}

async function approvalsFor(request: APIRequestContext, tok: string) {
  const res = await request.get(`${API}/api/v1/store/approvals`, { headers: auth(tok) });
  expect(res.ok()).toBeTruthy();
  const body = await res.json();
  const rows = body.pending ?? [];
  return rows.filter((r: { kind?: string }) => r.kind === "insight") as { id: number }[];
}

async function costs(request: APIRequestContext, tok: string): Promise<Record<string, number>> {
  const res = await request.get(`${API}/api/v1/eleven/money/supplier-prices`, { headers: auth(tok) });
  expect(res.ok()).toBeTruthy();
  const out: Record<string, number> = {};
  for (const l of (await res.json()).lines ?? []) out[l.name] = Number(l.kes_per_unit);
  return out;
}

async function costedItem(request: APIRequestContext, tok: string): Promise<{ id: number; name: string; cost: number }> {
  const res = await request.get(`${API}/api/v1/store/items`, { headers: auth(tok) });
  expect(res.ok()).toBeTruthy();
  const known = await costs(request, tok);
  const row = ((await res.json()).items ?? []).find((r: { item_name: string }) => known[r.item_name] > 0);
  expect(row, "an item with a cost").toBeTruthy();
  return { id: row.id, name: row.item_name, cost: known[row.item_name] };
}

test("money card is owner-only and applies only on approve; stock card goes to Jack and can be dismissed", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const owner = await token(request, "owner@eleven.leviii", OWNER_PASS);
  const jack = await token(request, "jack@eleven.leviii", STAFF_PASS);
  const item = await costedItem(request, owner);
  const itemCost = async () => (await costs(request, owner))[item.name];
  const newCost = Math.round((item.cost + 7) * 100) / 100;

  const moneyId = await seed(request, owner, {
    insight_type: "supplier_price",
    touches_money: true,
    noticed: "The price of this item rose on the last delivery.",
    item_id: item.id,
    cost_per_unit: newCost,
  });
  const stockId = await seed(request, owner, {
    insight_type: "wastage_pattern",
    touches_money: false,
    actor: "stockkeeper",
    noticed: "This item was thrown out three times this week.",
  });

  // Jack sees the stock card, never the money card.
  const jackIds = (await approvalsFor(request, jack)).map((r) => r.id);
  expect(jackIds).toContain(stockId);
  expect(jackIds).not.toContain(moneyId);
  const jackTriesMoney = await request.post(`${API}/api/v1/store/insights/${moneyId}/resolve`, {
    headers: auth(jack),
    data: { decision: "approve" },
    failOnStatusCode: false,
  });
  expect([403, 404]).toContain(jackTriesMoney.status());
  expect(await itemCost()).toBeCloseTo(item.cost, 2);

  // Owner sees the money card and nothing changes before approval.
  expect((await approvalsFor(request, owner)).map((r) => r.id)).toContain(moneyId);
  const ownerPage = await session(browser, owner);
  await ownerPage.goto(`/eleven/decisions/insight/${moneyId}`);
  await expect(ownerPage.getByRole("heading", { name: /what we noticed/i }).first()).toBeVisible({ timeout: 45_000 });
  await shot(ownerPage, "01-owner-money-card.png");
  expect(await itemCost()).toBeCloseTo(item.cost, 2);

  await ownerPage.getByRole("button", { name: /^Approve$/ }).click();
  await expect.poll(itemCost, { timeout: 30_000 }).toBeCloseTo(newCost, 2);
  await shot(ownerPage, "02-owner-after-approve.png");

  // Put the cost back so the stack is unchanged.
  await seed(request, owner, { insight_type: "supplier_price", touches_money: true, item_id: item.id, cost_per_unit: item.cost })
    .then((id) => request.post(`${API}/api/v1/store/insights/${id}/resolve`, { headers: auth(owner), data: { decision: "approve" } }));

  // Jack opens the stock card and dismisses it.
  const jackPage = await session(browser, jack);
  await jackPage.goto("/store/requests");
  await shot(jackPage, "03-jack-requests.png");
  await jackPage.goto(`/eleven/decisions/insight/${stockId}`);
  await expect(jackPage.getByRole("heading", { name: /what we noticed/i }).first()).toBeVisible({ timeout: 45_000 });
  await shot(jackPage, "04-jack-stock-card.png");
  await jackPage.getByRole("button", { name: /^Dismiss$/ }).click();
  await expect.poll(async () => (await approvalsFor(request, jack)).map((r) => r.id), { timeout: 30_000 }).not.toContain(stockId);
  await shot(jackPage, "05-jack-after-dismiss.png");
});

test("register opening float and closing count show on the cash screen", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const amina = await token(request, "amina@eleven.leviii", STAFF_PASS);
  const status = await request.get(`${API}/api/v1/store/cash-close/status`, { headers: auth(amina) });
  expect(status.ok()).toBeTruthy();
  const page = await session(browser, amina);
  await page.goto("/store/cash-close");
  await expect(page.getByText(/Opening float:/i)).toBeVisible({ timeout: 45_000 });
  await shot(page, "06-register-before.png");
  const open = page.getByRole("button", { name: /Confirm opening float/i });
  if (await open.isVisible().catch(() => false)) {
    await page.getByLabel(/Opening float \(KES\)/i).fill("500");
    await open.click();
    await expect(page.getByText(/Opening float: Done/i)).toBeVisible({ timeout: 30_000 });
  }
  await shot(page, "07-register-open-done.png");
  await expect(page.getByLabel(/Drawer cash counted/i).or(page.getByText(/recorded/i))).toBeVisible();
  await shot(page, "08-register-closing-count.png");
});
