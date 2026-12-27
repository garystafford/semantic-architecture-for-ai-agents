// Node 20+. Exercise the same-origin analyst routes without invoking any model.
import assert from "node:assert/strict";
import { setTimeout as pause } from "node:timers/promises";

const origin = "http://127.0.0.1:" + (process.env.ANALYST_PORT || "8898");
const release = "h16v5port2";
const as_of = "2025-12-31";
assert.equal((await fetch(origin + "/ready")).status, 200);
assert.match(await (await fetch(origin)).text(), /Harbor Credit/);
assert.equal((await fetch(origin + "/call", {
  method: "POST", headers: { Origin: "https://example.invalid" },
  body: "{}",
})).status, 403);

for (const channel of ["REST", "MCP"]) {
  const session = crypto.randomUUID();
  async function call(op, args = {}) {
    const response = await fetch(origin + "/call", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: origin },
      body: JSON.stringify({ channel, session, op, args }),
    });
    assert.equal(response.status, 200, op);
    const result = await response.json();
    assert.ok(!result.error, op + ": " + result.error);
    return result;
  }

  const catalog = await call("discover");
  assert.ok(catalog.credit_releases.includes(release));
  const company = "Pd1467948e616a26f";
  const matches = await call("find", {
    name: release, q: "Bennett Motor Group", kind: "parties", as_of, offset: 0,
  });
  assert.ok(matches.rows.some(row => row.id === company));
  const plan = {
    source: "groups", release, as_of, subjects: [company],
    interpretation: "Group gross exposure and approved limit", page_size: 10,
    select: { name: "$name", gross_usd: "$gross_usd", members: "$members",
      headroom_usd: "$headroom_usd" },
    reduction_pct: 50,
  };
  const { ticket } = await call("query", { plan, idempotency_key: crypto.randomUUID() });
  assert.ok(ticket);
  const deadline = Date.now() + 180000;
  while (true) {
    const { state } = await call("status", { ticket });
    if (state === "completed") break;
    assert.ok(["queued", "running"].includes(state), state);
    assert.ok(Date.now() < deadline, "Report timed out");
    await pause(1000);
  }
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
