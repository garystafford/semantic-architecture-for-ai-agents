// Browser regression for the analyst workspace. Exercise only model-free reports.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function verify(page) {
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));
  page.setDefaultTimeout(90000);
  await page.goto("http://127.0.0.1:" + (process.env.ANALYST_PORT || "8898"));
  await page.locator("#metrics").getByText("258", { exact: true }).waitFor();
  assert.match(await page.locator("#metrics .card").first().getAttribute("title"), /54,938,327,539/);
  await page.locator('[data-view="products"]').click();
  await page.locator("#book tbody tr").first().waitFor();
  await page.locator('[data-view="customers"]').click();
  await page.locator("#term").fill("Bennett");
  await page.locator("#term").press("Enter");
  const customer = page.locator("#book tr").filter({
    has: page.locator('td[data-label="Customer"]').filter({ hasText: /^Bennett Motor Group Ltd$/ })
  });
  await customer.getByRole("button", { name: /Analyze/ }).click();
  await page.locator('[data-view="analyst"][aria-current="page"]').waitFor();
  await page.locator("#change").fill("50");
  await page.locator("#stress").click();
  await page.locator("#results").getByText(/325,840,392/).first().waitFor();
  assert.match(await page.locator("#results").innerText(), /840,392/);
  await page.locator("#results").getByRole("button", { name: "Explain" }).first().waitFor();
  assert.deepEqual(errors, []);
  console.log("Dashboard, Products, Customers, and AI Analyst passed the Bennett walkthrough.");
}

(async () => {
  const browser = await chromium.launch({
    channel: process.env.CHROME_CHANNEL, executablePath: process.env.CHROME_BIN
  });
  try {
    await verify(await browser.newPage({ viewport: { width: 1440, height: 900 } }));
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
