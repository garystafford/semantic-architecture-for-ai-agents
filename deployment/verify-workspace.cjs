// Browser regression for the analyst workspace. Exercise only model-free reports.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { readFile } = require("node:fs/promises");
const { join } = require("node:path");

async function verify(page) {
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));
  page.setDefaultTimeout(90000);
  const origin = "http://127.0.0.1:" + (process.env.ANALYST_PORT || "8998");
  await page.goto(origin);
  assert.equal(new URL(page.url()).hostname, "127.0.0.1");
  const account = "credit.analyst";
  const file = join(process.env.HC16_HOME || "output/demo7", "secrets", "password-" + account);
  await page.getByLabel("Username").fill(account);
  await page.getByLabel("Password").fill((await readFile(file, "utf8")).trim());
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.locator("#metrics").getByText("258", { exact: true }).waitFor();
  assert.equal(await page.locator("#release option").count(), 1);
  assert.equal(await page.locator("#release").isVisible(), false);
  await page.locator('[data-view="operations"]').click();
  await page.locator("#opsSnapshot tbody tr").first().waitFor();
  assert.equal(await page.locator("#opsSnapshot tbody tr").count(), 5);
  assert.equal(await page.locator("#opsSnapshot").getByText("In sync", { exact: true }).count(), 5);
  await page.locator('[data-view="dashboard"]').click();
  await page.selectOption("#reportTime", "reconstructed");
  await page.selectOption("#day", "2025-12-31");
  await page.locator("#metrics").getByText("$54.94B", { exact: true }).waitFor();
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
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Username").waitFor();
  console.log("All five workspace tabs and the model-free Bennett walkthrough passed.");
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
