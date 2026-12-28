// Node 20+. Exercise the same-origin analyst routes without invoking any model.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";

const origin = new URL("http://127.0.0.1:" + (process.env.ANALYST_PORT || "8998")).origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");
const as_of = "2025-12-31";
assert.equal((await fetch(origin + "/ready")).status, 200);
assert.match(await (await fetch(origin)).text(), /Harbor Credit/);
assert.equal((await fetch(origin + "/call", {
  method: "POST", headers: { Origin: "https://example.invalid" },
  body: "{}",
})).status, 403);

const account = "credit.analyst";
const password = await readFile(join(process.env.HC16_HOME || "output/demo7", "secrets", "password-" + account), "utf8");
const login = await fetch(origin + "/session", {
  method: "POST", redirect: "error",
  headers: { "Content-Type": "application/json", Origin: origin },
  body: JSON.stringify({ account, password: password.trim() }),
});
assert.ok(login.ok, "Sign-in failed");
const cookie = login.headers.get("set-cookie").split(";")[0];
const headers = { "Content-Type": "application/json", Origin: origin, Cookie: cookie };

async function verify(channel) {
  const session = crypto.randomUUID();
  async function call(op, args = {}) {
    const response = await fetch(origin + "/call", {
      method: "POST",
      headers, redirect: "error",
      body: JSON.stringify({ channel, session, op, args }),
    });
    assert.equal(response.status, 200, op);
    const result = await response.json();
    assert.ok(!result.error, op + ": " + result.error);
    return result;
  }

  const catalog = await call("discover");
  assert.equal(catalog.releases.length, 1);
  assert.deepEqual(catalog.releases, catalog.credit_releases);
  const [release] = catalog.releases;
  assert.equal(catalog.populations[release], "corporate");
  assert.ok(catalog.can_monitor);
  if (channel === "REST") {
    const { systems, release: observed } = await call("operations", { release });
    assert.equal(observed, release);
    assert.equal(systems.length, 5);
    assert.ok(systems.every(s => s.coverage === "current" && s.publication === "synced"));
    const { documents } = await call("documents");
    assert.ok(documents.every(d => d.release === release));
  }
  const company = "Pd1467948e616a26f";
  const matches = await call("find", {
    name: release, q: "Bennett Motor Group", kind: "parties", as_of, offset: 0,
  });
  assert.ok(matches.rows.some(row => row.id === company));
  const plan = {
    source: "groups", release, as_of, reporting: "reconstructed", subjects: [company],
    interpretation: "Group gross exposure and approved limit", page_size: 10,
    select: { name: "$name", gross_usd: "$gross_usd", members: "$members",
      headroom_usd: "$headroom_usd" },
    reduction_pct: 50,
  };
  const { ticket } = await call("query", { plan, idempotency_key: crypto.randomUUID() });
  assert.ok(ticket);
  assert.equal((await call("wait", { ticket })).state, "completed");
  const { rows, summary } = await call("page", { ticket, cursor: "" });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].name, "Bennett Motor Group Ltd");
  assert.equal(rows[0].gross_usd, 370831100);
  assert.equal(rows[0].members, 11);
  assert.equal(rows[0].projected_headroom_usd, -840392);
  assert.deepEqual(summary.sources.sort(), ["Fuseki", "core", "kyc", "lending", "risk", "trading"]);
  const evidence = await call("explain", { ticket, cursor: "", index: 0 });
  assert.ok(Object.keys(evidence.source_keys).length);
  console.log(channel, "Bennett report, scenario, and source evidence passed");
}

try {
  for (const channel of ["REST", "MCP"]) await verify(channel);
} finally {
  await fetch(origin + "/session", {
    method: "POST", headers, redirect: "error", body: JSON.stringify({ logout: true }),
  });
}
