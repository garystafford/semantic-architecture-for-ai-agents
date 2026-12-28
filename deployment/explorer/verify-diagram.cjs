// Compare the default canvas with the published ontology in a fresh browser.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const origin = "http://127.0.0.1:" + (process.env.EXPLORER_PORT || "11445");
async function verify(page) {
  const response = await fetch(origin + "/sparql?graph=urn%3Ahc16%3Aontology", {
    method: "POST",
    headers: { Origin: origin, "Content-Type": "application/sparql-query" },
    body: "SELECT ?s ?p ?o WHERE { ?s ?p ?o }",
  });
  assert.equal(response.status, 200);
  const rows = (await response.json()).results.bindings;
  const iris = new Set();
  const links = new Set();
  for (const { s, p, o } of rows) {
    iris.add(s.value);
    if (o.type === "uri") {
      iris.add(o.value);
      links.add([s.value, p.value, o.value].join(" "));
    }
  }
  assert.ok(iris.size);
  await page.goto(origin, { waitUntil: "networkidle" });
  const cards = page.locator("[data-element-id]");
  assert.equal(await cards.count(), iris.size);
  assert.equal(await page.locator("[data-link-id]").count(), links.size);

  // The saved layout records full IRIs even when two cards share a local name.
  const save = page.getByText("Save diagram", { exact: true });
  await save.click();
  const { elements, links: edges } = await page.evaluate(() =>
    JSON.parse(localStorage.getItem(location.hash.slice(1))).layoutData
  );
  const ids = new Map(elements.map(e => [e["@id"], e.iri]));
  assert.deepEqual(new Set(ids.values()), iris);
  assert.deepEqual(new Set(edges.map(e =>
    [ids.get(e.source["@id"]), e.property, ids.get(e.target["@id"])].join(" ")
  )), links);
  for (const { s, o } of rows) {
    if (o.type === "uri") continue;
    const card = elements.find(e => e.iri === s.value);
    const text = await page.locator(`[data-element-id="${card["@id"]}"]`).innerText();
    assert.ok(text.includes(o.value), o.value);
  }
  const toolbar = await save.boundingBox();
  const bounds = await cards.evaluateAll(nodes => nodes.map(n => n.getBoundingClientRect().toJSON()));
  for (const b of bounds) {
    assert.ok(b.top > toolbar.y + toolbar.height && b.bottom <= page.viewportSize().height);
    assert.ok(b.left >= 0 && b.right <= page.viewportSize().width);
  }
  await page.reload({ waitUntil: "networkidle" });
  assert.equal(await cards.count(), iris.size);
  console.log("Verified", rows.length, "statements and saved layout");
}

(async () => {
  const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL, executablePath: process.env.CHROME_BIN });
  try {
    await verify(await browser.newPage({ viewport: { width: 1440, height: 900 } }));
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
