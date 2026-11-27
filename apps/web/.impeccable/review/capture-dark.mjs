import { chromium } from "../../../../node_modules/.pnpm/playwright@1.65.1/node_modules/playwright/index.mjs";
import { fileURLToPath } from "node:url";

const browser = await chromium.launch({ headless: true });
const errors = [];
for (const [name, width, height] of [["dark-desktop", 1440, 900], ["dark-mobile", 390, 844]]) {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 1,
    colorScheme: "dark",
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push(`${name}: ${error.message}`));
  await page.goto("http://localhost:3000/", { waitUntil: "networkidle", timeout: 60000 });
  await page.screenshot({
    path: fileURLToPath(new URL(`${name}.png`, import.meta.url)),
    fullPage: true,
  });
  await context.close();
}
await browser.close();
console.log(JSON.stringify({ errors }, null, 2));
