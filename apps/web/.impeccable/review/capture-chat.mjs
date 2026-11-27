import { chromium } from "../../../../node_modules/.pnpm/playwright@1.65.1/node_modules/playwright/index.mjs";
import { fileURLToPath } from "node:url";

const browser = await chromium.launch({ headless: true });
const ctx = await browser.newContext({ viewport: { width: 1000, height: 800 }, colorScheme: "dark" });
const page = await ctx.newPage();
const login = await page.request.post("http://localhost:8000/api/v1/auth/login", {
  data: { email: "demo@example.com", password: "DemoPassw0rd!" },
});
const { access_token } = await login.json();
const h = { Authorization: `Bearer ${access_token}` };
const ws = await (await page.request.get("http://localhost:8000/api/v1/workspaces", { headers: h })).json();
const convs = await (await page.request.get(`http://localhost:8000/api/v1/workspaces/${ws[0].id}/conversations`, { headers: h })).json();
await page.goto("http://localhost:3000/login", { waitUntil: "networkidle" });
await page.locator('input[type="email"]').fill("demo@example.com");
await page.locator('input[type="password"]').fill("DemoPassw0rd!");
await page.locator('button[type="submit"]').click();
await page.waitForURL("**/dashboard");
await page.goto(`http://localhost:3000/workspaces/${ws[0].id}/chat`, { waitUntil: "networkidle" });
await page.waitForTimeout(2000);
await page.screenshot({ path: fileURLToPath(new URL("chat-actions.png", import.meta.url)), fullPage: true });
await browser.close();
console.log("captured", { conversations: convs?.length });
