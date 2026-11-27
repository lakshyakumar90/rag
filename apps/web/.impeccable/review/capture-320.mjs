import { chromium } from "../../../../node_modules/.pnpm/playwright@1.65.1/node_modules/playwright/index.mjs";
import { fileURLToPath } from "node:url";

const browser = await chromium.launch({ headless: true });
const errors = [];
const context = await browser.newContext({
  viewport: { width: 320, height: 720 },
  deviceScaleFactor: 1,
  colorScheme: "light",
});
const page = await context.newPage();
page.on("pageerror", (error) => errors.push(error.message));
await page.goto("http://localhost:3000/", { waitUntil: "networkidle", timeout: 60000 });
const landingOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
await page.screenshot({
  path: fileURLToPath(new URL("mobile-320-new.png", import.meta.url)),
  fullPage: true,
});
await browser.close();
console.log(JSON.stringify({ landingOverflow, errors }, null, 2));
