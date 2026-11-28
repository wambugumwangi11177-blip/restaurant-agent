import { test, expect, devices, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const API = process.env.NEXT_PUBLIC_API_URL || "https://backend-test-production-05524237.up.railway.app";
const FRONT = process.env.LIVE_FRONTEND || "https://frontend-test-production-752b1b7c.up.railway.app";
const OUT = process.env.SHOT_DIR || "/workspace/founder-shots";
const OWNER_PASS = process.env.SEED_OWNER_PASSWORD || "";
const STAFF_PASS = process.env.SEED_STAFF_PASSWORD || "";
const FOUNDER_EMAIL = process.env.FOUNDER_TEST_EMAIL || "founder@leviii.test";
const FOUNDER_PASS = process.env.FOUNDER_TEST_PASSWORD || "";

test.skip(!OWNER_PASS || !STAFF_PASS || !FOUNDER_PASS, "test-stack passwords required");

async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const res = await request.post(`${API}/api/v1/auth/login`, { data: { email, password } });
  expect(res.ok(), `login ${email}`).toBeTruthy();
  return (await res.json()).access_token;
}

const auth = (tok: string) => ({ Authorization: `Bearer ${tok}` });

async function session(browser: Browser, tok: string): Promise<Page> {
  const context = await browser.newContext({
    ...devices["Pixel 5"],
    viewport: { width: 390, height: 844 },
    baseURL: FRONT,
  });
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

test("founder lands on the console, sees restaurants, activity and problems, and cannot write restaurant data", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const founder = await token(request, FOUNDER_EMAIL, FOUNDER_PASS);
  const owner = await token(request, "owner@eleven.leviii", OWNER_PASS);
  const jack = await token(request, "jack@eleven.leviii", STAFF_PASS);
  const amina = await token(request, "amina@eleven.leviii", STAFF_PASS);

  const me = await request.get(`${API}/api/v1/auth/me`, { headers: auth(founder) });
  expect(me.ok()).toBeTruthy();
  expect((await me.json()).is_founder).toBeTruthy();

  const list = await request.get(`${API}/api/v1/founder/restaurants`, { headers: auth(founder) });
  expect(list.ok()).toBeTruthy();
  const restaurants = (await list.json()).restaurants ?? [];
  expect(restaurants.length).toBeGreaterThan(0);
  const jackMe = await (await request.get(`${API}/api/v1/auth/me`, { headers: auth(jack) })).json();
  const eleven = restaurants.find((r: { id: number }) => r.id === jackMe.restaurant_id)
    || restaurants.find((r: { name?: string; tenant_name?: string }) => /eleven/i.test(`${r.name ?? ""} ${r.tenant_name ?? ""}`));
  expect(eleven, "Jack's Eleven restaurant is in the founder list").toBeTruthy();

  // Owner and staff cannot use founder APIs.
  for (const [who, tok] of [["owner", owner], ["jack", jack], ["amina", amina]] as const) {
    const res = await request.get(`${API}/api/v1/founder/restaurants`, { headers: auth(tok) });
    expect([403, 404], `${who} founder list`).toContain(res.status());
    const detail = await request.get(`${API}/api/v1/founder/restaurants/${eleven.id}`, { headers: auth(tok) });
    expect([403, 404], `${who} founder detail`).toContain(detail.status());
  }

  // Founder writes to restaurant data are blocked.
  const stock = await request.post(`${API}/api/v1/store/issue`, {
    headers: auth(founder),
    data: { item_id: 145, quantity: 1, unit: "kg" },
  });
  const price = await request.post(`${API}/api/v1/store/costs`, {
    headers: auth(founder),
    multipart: { kind: "other", label: "Should not save", known: "yes", amount_kes: "10", cadence: "monthly" },
  });
  expect(stock.status()).toBe(403);
  expect(price.status()).toBe(403);

  const unique = `Founder console check ${Date.now()}`;
  const reported = await request.post(`${API}/api/v1/client-errors`, {
    headers: auth(jack),
    data: { kind: "script", screen: "/store/stock", message: unique },
  });
  expect(reported.status()).toBe(202);

  const notes = await request.get(`${API}/api/v1/notifications/`, { headers: auth(founder) });
  expect(notes.ok()).toBeTruthy();
  const problemNotes = ((await notes.json()).items ?? []).filter((n: { event_type?: string; body?: string }) =>
    n.event_type === "founder_problem" && (n.body || "").includes(unique),
  );
  expect(problemNotes.length).toBeGreaterThan(0);

  const page = await session(browser, founder);
  await page.goto("/login");
  await expect(page).toHaveURL(/\/founder/, { timeout: 45_000 });
  await expect(page.getByRole("heading", { name: /client restaurants/i })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText(/eleven/i).first()).toBeVisible();
  await expect(page.getByText(/setup done|in progress/i).first()).toBeVisible();
  await shot(page, "01-founder-restaurants.png");

  await page.getByRole("link", { name: new RegExp(`${eleven.name.replace(/[()]/g, "\\$&")} ·`, "i") }).click();
  await expect(page.getByRole("heading", { name: /team activity/i })).toBeVisible({ timeout: 45_000 });
  await expect(page.getByRole("heading", { name: /^problems$/i })).toBeVisible();
  await expect(page.getByText(unique)).toBeVisible({ timeout: 45_000 });
  await shot(page, "02-eleven-activity-problems.png");

  const problem = page.locator("li", { hasText: unique });
  await problem.getByRole("button", { name: /mark resolved/i }).click();
  await expect(problem.getByText(/^resolved$/i)).toBeVisible({ timeout: 30_000 });
  await shot(page, "03-problem-resolved.png");

  // A second, distinct problem should notify the founder and show in the bell.
  const unique2 = `Founder notify check ${Date.now()}`;
  const reported2 = await request.post(`${API}/api/v1/client-errors`, {
    headers: auth(jack),
    data: { kind: "script", screen: "/store/stock", message: unique2 },
  });
  expect(reported2.status()).toBe(202);
  await expect.poll(async () => {
    const notes = await request.get(`${API}/api/v1/notifications/`, { headers: auth(founder) });
    const items = (await notes.json()).items ?? [];
    return items.some((n: { event_type?: string; body?: string }) => n.event_type === "founder_problem" && (n.body || "").includes(unique2));
  }, { timeout: 30_000 }).toBeTruthy();
  await page.goto("/founder");
  await expect(page.getByRole("heading", { name: /client restaurants/i })).toBeVisible({ timeout: 45_000 });
  await page.getByRole("button", { name: /notifications/i }).click();
  await expect(page.getByText(unique2)).toBeVisible({ timeout: 20_000 });
  await shot(page, "04-founder-problem-notification.png");

  // Owner and staff see no founder chrome, and /founder is not found.
  for (const [who, tok, home, shotName] of [
    ["owner", owner, "/eleven", "05-owner-no-founder-link.png"],
    ["jack", jack, "/store", "06-jack-no-founder-link.png"],
  ] as const) {
    const other = await session(browser, tok);
    await other.goto(home);
    await other.waitForTimeout(1200);
    expect(await other.getByRole("link", { name: /founder/i }).count()).toBe(0);
    expect(other.url()).not.toContain("/founder");
    await shot(other, shotName);
    await other.goto("/founder");
    await expect(other.getByRole("heading", { name: /^not found$/i })).toBeVisible({ timeout: 45_000 });
    await shot(other, who === "owner" ? "07-owner-founder-forbidden.png" : "08-jack-founder-forbidden.png");
  }
});
