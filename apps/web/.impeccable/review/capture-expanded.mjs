import { chromium } from "../../../../node_modules/.pnpm/playwright@1.65.1/node_modules/playwright/index.mjs";
import { fileURLToPath } from "node:url";

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
const page = await context.newPage();
await page.goto("http://localhost:3000/login", { waitUntil: "networkidle" });
await page.locator('input[type="email"]').fill("demo@example.com");
await page.locator('input[type="password"]').fill("DemoPassw0rd!");
await page.locator('button[type="submit"]').click();
await page.waitForURL("**/dashboard");
const href = await page.locator('a[href*="/workspaces/"]').first().getAttribute("href");
await page.route("**/api/v1/workspaces/*/documents**", async (route) => {
  try {
    const response = await route.fetch();
    const body = await response.json();
    if (body.items?.[0]) Object.assign(body.items[0], {
      status: "processing", ingestion_stage: "chunking", progress_percent: 62,
      sections_done: 12, sections_total: 20, chunks_done: 42, chunks_total: 80,
      pages_total: 20, pages_done: 20,
    });
    await route.fulfill({ response, body: JSON.stringify(body) });
  } catch {
    await route.abort();
  }
});
await page.goto(`http://localhost:3000${href}`, { waitUntil: "domcontentloaded" });
await page.getByRole("button", { name: /Ingestion pipeline/ }).click();
await page.getByText("Section boundaries: 12 of 20 processed").waitFor();
await page.screenshot({ path: fileURLToPath(new URL("documents-expanded.png", import.meta.url)), fullPage: true });
await page.unrouteAll({ behavior: "ignoreErrors" }).catch(() => {});
await browser.close();
console.log("captured");
