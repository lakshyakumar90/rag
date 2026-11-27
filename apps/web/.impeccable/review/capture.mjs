import { chromium } from "../../../../node_modules/.pnpm/playwright@1.65.1/node_modules/playwright/index.mjs";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const out = fileURLToPath(new URL("./", import.meta.url));
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true });
const errors = [];

async function login(page) {
  await page.goto("http://localhost:3000/login", { waitUntil: "networkidle", timeout: 60000 });
  await page.locator('input[type="email"]').fill("demo@example.com");
  await page.locator('input[type="password"]').fill("DemoPassw0rd!");
  await page.locator('button[type="submit"]').click();
  await page.waitForURL("**/dashboard", { timeout: 60000 });
  await page.getByText("Your workspaces").waitFor();
  await page.locator('a[href*="/workspaces/"]').first().waitFor();
  await page.waitForTimeout(1800);
}

async function shoot(name, width, height, build, url = "http://localhost:3000/") {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 1,
    colorScheme: "light",
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push(`${name}: ${error.message}`));
  await page.goto(url, { waitUntil: "networkidle", timeout: 60000 });
  if (build) await build(page);
  await page.screenshot({ path: fileURLToPath(new URL(`${name}.png`, import.meta.url)), fullPage: true });
  await page.unrouteAll({ behavior: "ignoreErrors" }).catch(() => {});
  await context.close();
}

await shoot("desktop", 1440, 900, null);
await shoot("mobile", 390, 844, null);
await shoot("dashboard-desktop", 1440, 900, login, "http://localhost:3000/login");
await shoot("dashboard-mobile", 390, 844, login, "http://localhost:3000/login");

await shoot("documents-desktop", 1440, 900, async (page) => {
  await login(page);
  const href = await page.locator('a[href*="/workspaces/"]').first().getAttribute("href");
  await page.route("**/api/v1/workspaces/*/documents**", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (body.items?.[0]) {
      Object.assign(body.items[0], {
        status: "processing",
        ingestion_stage: "chunking",
        progress_percent: 62,
        sections_done: 12,
        sections_total: 20,
        chunks_done: 42,
        chunks_total: 80,
        pages_total: 20,
        pages_done: 20,
      });
    }
    await route.fulfill({ response, body: JSON.stringify(body) });
  });
  await page.goto(`http://localhost:3000${href}`, { waitUntil: "networkidle" });
  await page.getByText("Ingestion pipeline").waitFor({ timeout: 15000 });
}, "http://localhost:3000/login");

await shoot("documents-expanded", 1440, 900, async (page) => {
  await login(page);
  const href = await page.locator('a[href*="/workspaces/"]').first().getAttribute("href");
  await page.route("**/api/v1/workspaces/*/documents**", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (body.items?.[0]) {
      Object.assign(body.items[0], {
        status: "processing", ingestion_stage: "chunking", progress_percent: 62,
        sections_done: 12, sections_total: 20, chunks_done: 42, chunks_total: 80,
        pages_total: 20, pages_done: 20,
      });
    }
    await route.fulfill({ response, body: JSON.stringify(body) });
  });
  await page.goto(`http://localhost:3000${href}`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /Ingestion pipeline/ }).click();
  await page.getByText("Section boundaries: 12 of 20 processed").waitFor();
}, "http://localhost:3000/login");

await browser.close();
console.log(JSON.stringify({ errors }, null, 2));
