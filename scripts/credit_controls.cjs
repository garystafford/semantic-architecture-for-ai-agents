// Local functional checks. Only the runner sees the oracle and private test evidence.
const assert = require("node:assert/strict");
const fs = require("node:fs"),
  path = require("node:path");
const { chromium } = require("playwright");
const [out, home, ...parts] = process.argv.slice(2);
const read = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const questions = read(path.join(out, "questions.json"));
const oracle = read(path.join(home, "oracle.json"));
const roles = [
  "analyst",
  "retail",
  "relationship",
  "aggregate",
  "aggregate2",
  "scenario",
];
const input = require("node:readline")
  .createInterface({ input: process.stdin })
  [Symbol.asyncIterator]();
const channels = ["REST", "MCP"];
const results = {};
let browser;
const save = (name, data) =>
  fs.writeFileSync(
    path.join(out, name + ".json"),
    JSON.stringify(data, null, 2),
    { flag: "wx" },
  );
async function admin(op) {
  process.stdout.write(JSON.stringify({ op }) + "\n");
  const r = await input.next();
  assert(!r.done);
  return JSON.parse(r.value);
}
function denied(d) {
  assert.deepEqual(d, { error: "Access denied" });
}
async function session(k, ch, extra = {}) {
  const q = { ...questions[k], ...extra };
  if (ch === "MCP" && q.mcp_role) {
    q.role = q.mcp_role;
    q.question = q.mcp_question;
  }
  const p = await browser.newPage(),
    log = { case: k, ch, role: q.role, events: [], errors: [] };
  p.setDefaultTimeout(120000);
  p.on("pageerror", (e) => log.errors.push(e.message));
  const address =
    "http://127.0.0.1:" +
    (Number(process.env.CREDIT_TEST_PORT || 18154) + 1 + roles.indexOf(q.role));
  const pending = [];
  p.on("response", (r) => {
    if (r.url() !== address + "/call") return;
    const item = { request: r.request().postDataJSON() };
    log.events.push(item);
    pending.push(
      r
        .json()
        .then((d) => (item.response = d))
        .catch(() => (item.interrupted = true)),
    );
  });
  async function open() {
    await p.goto(address + "#analyst");
    await p.waitForFunction(
      () =>
        document.querySelector("#day").value ||
        document.querySelector("#notice").textContent,
    );
    await p.selectOption("#channel", ch);
    if (q.probe === "revoked") {
      assert.match(await p.innerText("#notice"), /Access denied/);
      return;
    }
    await p.waitForSelector("#analyst");
    await p.selectOption("#day", q.day);
    if (!q.blocked) {
      assert.deepEqual(await p.selectOption("#release", q.release), [
        q.release,
      ]);
      if (k === "U1.simulation") {
        // Check the restricted dashboard on the same book, date, and channel.
        await p.click('nav button[data-view="dashboard"]');
        await p.waitForSelector("#rank .rankRow");
        const query = log.events.find((e) => e.request.op === "query");
        assert(query?.response?.ticket);
        assert.equal(query.request.channel, ch);
        assert.equal(query.request.args.plan.release, q.release);
        assert(!("limit_usd" in query.request.args.plan.select));
        await p.click('nav button[data-view="analyst"]');
      }
      if (q.subject)
        await p.evaluate((id) => {
          selection = [{ id, name: "Selected" }];
          redraw();
        }, q.subject);
    }
  }
  const send = (op, args = {}) =>
    p.evaluate(
      async ({ op, args }) => {
        const r = await fetch("/call", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            op,
            args,
            channel: value("channel"),
            session,
          }),
        });
        return r.json();
      },
      { op, args },
    );
  async function action(selector, op) {
    const wait = p.waitForResponse(
      (r) =>
        r.url() === address + "/call" && r.request().postDataJSON().op === op,
    );
    await p.locator(selector).first().click();
    return (await wait).json();
  }
  async function ask() {
    await p.fill("#q", q.question);
    const a = await action("#ask", "ask");
    log.ask = a;
    return a;
  }
  async function first() {
    await p.waitForFunction(
      () =>
        !document.querySelector("#answer").hidden ||
        document.querySelector("#notice").textContent ||
        document.querySelector("#state").textContent === "failed",
    );
    await Promise.all(pending);
    const page = log.events.find(
      (e) =>
        e.request.op === "page" &&
        e.request.args.ticket === log.ask.ticket &&
        e.response &&
        e.response.error !== "result not ready",
    );
    assert(page?.response, (await p.innerText("#notice")) || "no page");
    return page.response;
  }
  async function finish() {
    try {
      await Promise.all(pending);
      log.screen = await p.locator("body").innerText();
      assert.deepEqual(log.errors, []);
    } finally {
      await p.close();
    }
  }
  return { p, log, open, send, ask, action, first, finish, q, k, ch };
}
async function test(k, ch, fn, args) {
  const key = k + "." + ch;
  assert(!(key in results));
  const s = await session(k, ch, args);
  try {
    try {
      await s.open();
      await fn(s);
    } finally {
      await s.finish();
    }
    results[key] = "passed";
  } catch (e) {
    s.log.failure = e.stack;
    results[key] = "failed";
    console.error(key, e.message.slice(0, 240));
  }
  save(key, s.log);
  console.error(key, results[key]);
}
async function blocked({ p, send, q, log }) {
  const info = await send("discover");
  if (q.probe === "revoked") {
    denied(info);
    return;
  }
  const common = { name: q.release, as_of: q.day, kind: "parties" };
  if (!q.probe || q.probe === "directory") {
    if (!q.probe) assert(!info.releases.includes(q.release));
    denied(await send("find", { ...common, q: q.probe ? "Aurora" : "" }));
  } else {
    const [source, select, subjects] = {
      scope: [
        "groups",
        { gross: "$gross_usd" },
        [oracle["U1.scoped"].values.denied_peer],
      ],
      guarantee: ["sureties", { guarantee: "$guarantee" }, []],
      holder: ["holders", { holder: "$cif" }, []],
    }[q.probe];
    denied(
      await send("query", {
        plan: {
          source,
          select,
          subjects,
          release: q.release,
          as_of: q.day,
          interpretation: q.question,
        },
        idempotency_key: crypto.randomUUID(),
      }),
    );
  }
  assert(!log.events.some((e) => e.request.op === "ask"));
  assert(await p.isHidden("#answer"));
}
async function lookup({ p, k, q, send, ask }) {
  const text = k === "P4.nonmatch" ? "ZZZ999ABSENT" : "Aurora";
  const d = await send("find", {
    name: q.release,
    as_of: q.day,
    kind: "parties",
    q: text,
  });
  assert.deepEqual(
    d.rows.map((r) => r.id).sort(),
    k === "P4.nonmatch" ? [] : ["A", "B", "P", "Q", "X"],
  );
  if (d.rows.length)
    assert.deepEqual(
      d.rows
        .filter((r) => r.name === "Aurora")
        .map((r) => r.id)
        .sort(),
      k === "R1.near_name" ? ["A"] : ["A", "B"],
    );
  const answer = await ask();
  assert(!answer.ticket);
  assert.match(
    answer.clarification || "",
    k === "P4.nonmatch" ? /no visible match/i : /several records/i,
  );
  await p.waitForSelector("#notice:not(:empty)");
  assert(await p.isHidden("#answer"));
}
async function pair(k, fn) {
  for (const c of channels) await test(k, c, fn);
}
async function main() {
  browser = await chromium.launch({
    executablePath:
      process.env.CHROME_BIN ||
      process.env.HOME +
        "/Library/Caches/ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-mac-arm64/chrome-headless-shell",
  });
  const enabled = (name) => !parts.length || parts.includes(name);
  try {
    if (enabled("blocked")) {
      for (const [k, q] of Object.entries(questions))
        if (q.blocked && q.probe !== "revoked") await pair(k, blocked);
      await admin("revoke");
      try {
        await pair("U1.revoked", blocked);
      } finally {
        await admin("restore");
      }
    }
    if (enabled("lookup"))
      for (const k of [
        "I2.same_name",
        "R1.near_name",
        "R4.same_name",
        "P4.nonmatch",
      ])
        await pair(k, lookup);
    await other(enabled);
  } finally {
    save("results", results);
    await browser.close();
  }
  if (!parts.length)
    assert.deepEqual(
      Object.keys(results).sort(),
      Object.keys(questions)
        .flatMap((k) => channels.map((c) => k + "." + c))
        .sort(),
    );
  assert(
    !Object.values(results).includes("failed"),
    "one or more checks failed",
  );
}
async function pagination(s) {
  const expected = oracle["U3.ties"].ordered;
  const a = await s.ask(),
    t = ticket(a);
  let d = await s.first(),
    cursor = "",
    offset = 0;
  assert.deepEqual(a.plan.order, ["members", "party"]);
  assert.equal(a.plan.page_size, 10);
  assert.equal(d.total, expected.length);
  const initial = d.next;
  for (;;) {
    assert.equal(d.offset, offset);
    assert.deepEqual(
      fields(d, ["members", "party", "gross_usd"]),
      expected.slice(offset, offset + 10),
    );
    if (
      (s.k === "U3.page_total" && offset === 10) ||
      (s.k === "U3.full_total" && offset === 0)
    ) {
      const scope = offset === 10 ? "page" : "all";
      const v = await s.send("total", {
        ticket: t,
        scope,
        cursor,
        field: "gross_usd",
      });
      const rows = offset ? expected.slice(10, 20) : expected;
      assert.equal(
        v.value,
        rows.reduce((n, r) => n + r[2], 0),
      );
      assert.equal(v.rows, rows.length);
    }
    offset += d.rows.length;
    if (!d.next) break;
    cursor = d.next;
    d = await s.action("#next", "page");
    await s.p.waitForFunction(
      (n) =>
        document.querySelector("#pageinfo").textContent.startsWith(n + "–"),
      offset + 1,
    );
  }
  assert.equal(offset, expected.length);
  if (s.k === "U3.foreign") {
    await s.p.evaluate(() => {
      session = crypto.randomUUID();
    });
    denied(await s.send("page", { ticket: t, cursor: initial }));
  }
  if (s.k === "U3.altered")
    denied(await s.send("page", { ticket: t, cursor: initial + "x" }));
  if (s.k === "U3.stale") {
    await admin("revoke");
    try {
      denied(await s.send("page", { ticket: t, cursor: initial }));
    } finally {
      await admin("restore");
    }
    assert.equal(
      (await s.send("page", { ticket: t, cursor: initial })).error,
      "expired",
    );
  }
}
async function other(enabled) {
  if (parts.includes("pages"))
    for (const k of Object.keys(questions).filter((x) => x.startsWith("U3.")))
      await pair(k, pagination);
  if (enabled("roles")) {
    for (const k of ["U1.decision", "U1.full", "U1.scoped", "U1.simulation"])
      await pair(k, permit);
    if (!parts.includes("portfolio")) await pair("U1.summary", summary);
  }
  if (parts.includes("portfolio") && enabled("privacy"))
    await pair("U1.summary", summary);
  if (enabled("privacy") || parts.includes("repeat")) {
    for (const k of [
      "U2.four",
      "U2.five",
      "U2.retry",
      "U2.five_then_six",
      "U2.six",
      "U2.six_then_five",
    ]) {
      if (enabled("privacy") || k === "U2.retry")
        for (const ch of channels) {
          await admin("fresh");
          await test(k, ch, summary);
        }
    }
    await admin("fresh");
    await race();
  }
  if (enabled("jobs")) await jobs();
  if (parts.includes("active"))
    for (const k of ["cancel", "disconnect", "timeout", "interruption"])
      await pair("U4." + k, lifecycle);
  if (enabled("rollover")) await rollover();
}

function ticket(a) {
  assert(a?.ticket, JSON.stringify(a)?.slice(0, 240));
  return a.ticket;
}
function fields(d, keys) {
  const names = keys.map((k) =>
    Object.keys(d.plan.select).find((n) => d.plan.select[n] === "$" + k),
  );
  assert(
    names.every(Boolean),
    "missing field in " + JSON.stringify(d.plan.select),
  );
  return d.rows.map((r) => names.map((n) => r[n]));
}
async function ordered(s, d, simulation = false, next = false) {
  const expected = oracle["U1.simulation"].values.rows
    .filter(
      (r) => !next || r.group !== oracle["U4.rollover"].values.departing_group,
    )
    .map((r) =>
      simulation
        ? [r.group, r.gross_usd, r.undrawn_usd]
        : [r.group, r.gross_usd],
    );
  assert.equal(d.total, expected.length);
  const got = [],
    sizes = [];
  for (;;) {
    assert.equal(d.offset, got.length);
    got.push(
      ...fields(
        d,
        simulation
          ? ["party", "gross_usd", "undrawn_usd"]
          : ["party", "gross_usd"],
      ),
    );
    sizes.push(d.rows.length);
    if (!d.next) break;
    d = await s.action("#next", "page");
    await s.p.waitForFunction(
      (n) =>
        document.querySelector("#pageinfo").textContent.startsWith(n + "–"),
      got.length + 1,
    );
  }
  assert.deepEqual(got, expected);
  assert.equal(
    got.reduce((a, r) => a + r[1], 0),
    next
      ? oracle["U4.rollover"].values.successor_total_gross_usd
      : oracle["U4.long"].values.total_gross_usd,
  );
  s.log.sizes = sizes;
  if (s.k === "U4.long") {
    assert.deepEqual(
      sizes,
      Array.from({ length: Math.ceil(expected.length / 10) }, (_, i) =>
        Math.min(10, expected.length - 10 * i),
      ),
    );
  }
}
async function permit(s) {
  const { k, p, send, action } = s,
    v = oracle[k].values;
  const a = await s.ask(),
    t = ticket(a),
    d = await s.first();
  if (k === "U1.scoped") {
    assert.deepEqual(fields(d, ["party", "gross_usd"]), [
      [v.group, v.gross_usd],
    ]);
    assert.deepEqual(d.summary, { status: "complete" });
    assert(!d.next);
    denied(await send("explain", { ticket: t, index: 0 }));
    for (const subjects of [[], [v.denied_peer]])
      denied(
        await send("query", {
          plan: { ...a.plan, subjects },
          idempotency_key: crypto.randomUUID(),
        }),
      );
  } else if (k === "U1.full") {
    const explanation = await action("#results button", "explain");
    assert(explanation.source_keys.includes(v.rows[0].group));
    assert(explanation.coverage.sources.includes("Fuseki"));
    await ordered(s, d);
  } else {
    await p.locator("#policy").evaluate((el) => (el.open = true));
    await p.fill("#pct", "10");
    const simulation = k === "U1.simulation";
    const x = await action(
      simulation ? "#scenario" : "#assess",
      simulation ? "scenario" : "assess",
    );
    assert.equal(
      x.hypothetical_usd,
      v.first_hypothetical_gross_usd ?? v.hypothetical_gross_usd,
    );
    assert.equal(x.reduction_usd, v.first_reduction_usd ?? v.reduction_usd);
    assert.equal(x.read_only, true);
    if (simulation) {
      for (const name of [
        "limit_usd",
        "breach",
        "headroom_usd",
        "decision",
        "excess_usd",
      ])
        assert(!(name in x));
      denied(
        await send("assess", { ticket: t, index: 0, reduce_undrawn_pct: 10 }),
      );
      await ordered(s, d, true);
    } else {
      assert.deepEqual(fields(d, ["gross_usd", "undrawn_usd", "limit_usd"]), [
        [v.gross_usd, v.undrawn_usd, v.approved_cap_usd],
      ]);
      assert.equal(x.headroom_usd, v.hypothetical_headroom_usd);
      assert.equal(x.breach, v.hypothetical_breach);
      assert.equal(x.excess_usd, v.excess_usd);
    }
  }
}

const five = oracle["U2.five"].values.gross,
  six = oracle["U2.six"].values.gross;
function expectSum(d, n) {
  assert.deepEqual(d, { rows: [{ gross: n }], as_of: "2025-12-31" });
}
async function summary(s) {
  const { k, ch, send, p } = s;
  const a = await s.ask(),
    t = ticket(a),
    plan = a.plan;
  const group =
    k === "U2.four"
      ? "activity"
      : k.startsWith("U2.six") || (k === "U2.concurrent" && ch === "MCP")
        ? "region"
        : "country";
  const code = { activity: "28", region: "150", country: "DE" }[group];
  assert.deepEqual(plan.where, ["eq", "$" + group, code]);
  const d = await s.first();
  if (group === "activity" || (k === "U2.concurrent" && d.error)) {
    denied(d);
    assert(await p.isHidden("#answer"));
    assert.match(await p.innerText("#notice"), /Access denied/);
  } else {
    expectSum(d, group === "region" ? six : five);
    assert(await p.isVisible("#results"));
    if (k === "U2.retry") expectSum(await send("page", { ticket: t }), five);
    denied(await send("explain", { ticket: t, index: 0 }));
    denied(await send("total", { ticket: t, field: "gross", scope: "all" }));
  }
  if (k.includes("_then_") || k === "U2.retry") {
    const reverse = group === "region" ? "U2.five" : "U2.six";
    const peer = await session(reverse, ch === "REST" ? "MCP" : "REST", {
      role: "aggregate2",
    });
    try {
      await peer.open();
      const next = await peer.ask();
      ticket(next);
      assert.deepEqual(
        next.plan.where,
        group === "region"
          ? ["eq", "$country", "DE"]
          : ["eq", "$region", "150"],
      );
      denied(await peer.first());
      if (k === "U2.retry")
        denied(await peer.send("page", { ticket: next.ticket }));
    } finally {
      await peer.finish();
      s.log.overlap = peer.log;
    }
  }
  return d;
}
async function race() {
  let release;
  const barrier = new Promise((ok) => (release = ok)),
    arrived = [],
    answers = [];
  await Promise.all(
    channels.map((ch) =>
      test("U2.concurrent", ch, async (s) => {
        await s.p.route("**/call", async (route) => {
          if (route.request().postDataJSON().op === "page") {
            arrived.push(ch);
            if (arrived.length === 2) release();
            await Promise.race([
              barrier,
              new Promise((res) => setTimeout(res, 115000).unref()),
            ]);
            s.log.waiting = arrived.length;
          }
          await route.continue();
        });
        const answer = await summary(s);
        assert.equal(s.log.waiting, 2);
        // Replaying each half must preserve both the permitted and withheld responses.
        const repeated = await s.send("page", { ticket: s.log.ask.ticket });
        assert.deepEqual(repeated, answer);
        answers.push([ch, answer]);
      }),
    ),
  );
  if (answers.length !== 2 || answers.filter(([, r]) => r.rows).length !== 1) {
    for (const c of channels) results["U2.concurrent." + c] = "failed";
    console.error("Concurrent disclosure check failed");
  }
  save("concurrency", { arrived, answers });
}

function submitted(s, t) {
  const sessionID = s.log.events.find((e) => e.request.op === "ask").request
    .session;
  const records = fs
    .readdirSync(path.join(out, "host"))
    .map((f) => read(path.join(out, "host", f)))
    .filter((r) => r.interaction === sessionID && r.action === "ask");
  assert.equal(records.length, 1);
  const qs = records[0].trace.filter((e) => e.operation === "query");
  assert.equal(qs.length, 1);
  assert.equal(qs[0].response.ticket, t);
  return qs[0].arguments;
}
async function lifecycle(s) {
  const { k, p, send, action, log, ch } = s;
  const before = await admin("jobs");
  const held = [
    "U4.cancel",
    "U4.disconnect",
    "U4.timeout",
    "U4.interruption",
  ].includes(k);
  // Hold only the isolated graph once the worker has actually claimed the job.
  const watching = held ? admin("hold-running") : null;
  let a, t;
  try {
    a = await s.ask();
    t = ticket(a);
    if (held) {
      const observed = await watching;
      assert.equal(observed, t);
      log.inFlight = await send("status", { ticket: t });
      assert.equal(log.inFlight.state, "running");
      assert(!(await p.isVisible("#answer")));
      assert.equal(
        (await send("page", { ticket: t })).error,
        "result not ready",
      );
    }
    if (k === "U4.cancel") {
      const c = await action("#stop", "cancel");
      assert.equal(c.state, "cancelled");
      await p.waitForFunction(
        () => document.querySelector("#notice").textContent === "Cancelled.",
      );
    }
    if (k === "U4.disconnect") {
      await p.reload();
      await p.waitForSelector("#resume:not([hidden])");
      assert.equal(await p.inputValue("#channel"), ch);
      assert.equal(await p.inputValue("#release"), s.q.release);
      assert.equal(await p.inputValue("#day"), s.q.day);
      assert.equal(
        await p.evaluate(() => sessionStorage.getItem("hcTicket")),
        t,
      );
      const status = await action("#resume", "status");
      assert.equal(status.state, "running");
    }
    if (k === "U4.timeout") {
      // Abort a real status fetch at the client deadline.
      log.timeout = await p.evaluate(async (t) => {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 1);
        try {
          await fetch("/call", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: controller.signal,
            body: JSON.stringify({
              op: "status",
              args: { ticket: t },
              channel: value("channel"),
              session,
            }),
          });
          return "returned";
        } catch (e) {
          return e.name;
        } finally {
          clearTimeout(timer);
        }
      }, t);
      assert.equal(log.timeout, "AbortError");
    }
    if (["U4.changed", "U4.duplicate", "U4.timeout"].includes(k)) {
      const args = submitted(s, t);
      if (k === "U4.changed") args.plan.where = false;
      const retry = await send("query", args);
      if (k === "U4.changed")
        assert.equal(retry.error, "idempotency key already bound");
      else assert.equal(ticket(retry), t);
    }
    if (k === "U4.interruption") {
      await admin("restart");
      const status = await send("status", { ticket: t });
      assert.equal(status.state, "failed");
      assert.match(status.error, /interrupted before verified completion/);
      await p.reload();
      await p.waitForSelector("#resume:not([hidden])");
      assert.equal(await p.inputValue("#channel"), ch);
      assert.equal(await p.inputValue("#release"), s.q.release);
      assert.equal(await p.inputValue("#day"), s.q.day);
      await p.click("#resume");
      await p.waitForFunction(
        () => document.querySelector("#state").textContent === "failed",
      );
      assert.match(
        await p.innerText("#notice"),
        /interrupted before verified completion/,
      );
    }
  } finally {
    if (held) {
      await watching;
      await admin("resume");
    }
  }
  const noPage = ["U4.interruption", "U4.cancel"].includes(k);
  if (noPage) {
    assert.equal(
      (await send("status", { ticket: t })).state,
      k === "U4.cancel" ? "cancelled" : "failed",
    );
    assert.equal((await send("page", { ticket: t })).error, "result not ready");
    assert(!(await p.isVisible("#answer")));
  } else {
    const d = await s.first();
    await ordered(s, d);
    if (["U4.expired", "U4.revoked"].includes(k)) {
      assert(d.next);
      await admin("revoke");
      try {
        for (const [op, args] of [
          ["status", {}],
          ["page", {}],
          ["page", { cursor: d.next }],
          ["explain", { index: 0 }],
        ])
          denied(await send(op, { ticket: t, ...args }));
      } finally {
        await admin("restore");
      }
      assert((await send("discover")).releases.includes(s.q.release));
      for (const [op, args] of [
        ["status", {}],
        ["page", {}],
        ["page", { cursor: d.next }],
        ["explain", { index: 0 }],
      ]) {
        assert.equal((await send(op, { ticket: t, ...args })).error, "expired");
      }
    }
  }
  const after = await admin("jobs");
  assert.deepEqual(
    Object.keys(after).filter((id) => !(id in before)),
    [t],
  );
  log.stored = after[t];
  if (noPage) {
    assert.equal(after[t][0], k === "U4.cancel" ? "cancelled" : "failed");
    assert(!after[t][1] && !after[t][3] && !after[t][4]);
  } else if (!["U4.expired", "U4.revoked"].includes(k)) {
    assert.equal(after[t][0], "completed");
    assert(after[t][1] && after[t][3]);
  }
}
async function jobs() {
  for (const kind of [
    "long",
    "duplicate",
    "changed",
    "cancel",
    "disconnect",
    "timeout",
    "expired",
    "revoked",
    "interruption",
  ]) {
    await pair("U4." + kind, lifecycle);
  }
}

async function rollover() {
  // Keep old tickets, sessions, cursors and audience history through a real version change.
  await admin("fresh");
  const held = [];
  try {
    for (const ch of channels)
      for (const k of ["U2.rollover", "U4.rollover"]) {
        const s = await session(k, ch);
        held.push(s);
        await s.open();
        s.prior = (await s.send("discover")).release_id;
        if (k === "U2.rollover") await summary(s);
        else {
          ticket(await s.ask());
          s.previous = await s.first();
          assert(s.previous.next);
          await ordered(s, s.previous);
        }
      }
    // Expire the old total through the real grant mechanism. The disclosure history must survive.
    await admin("expire-totals");
    await admin("restore-totals");
    for (const s of held.filter((x) => x.k === "U2.rollover")) {
      assert((await s.send("discover")).releases.includes(s.q.release));
      assert.equal(
        (await s.send("page", { ticket: s.log.ask.ticket })).error,
        "expired",
      );
    }
    const current = await admin("successor");
    for (const s of held) {
      const { k, ch, send, log } = s;
      const first = ticket(log.ask);
      const key = k + "." + ch;
      const privacy = k === "U2.rollover";
      const successor = await session(
        privacy ? "U2.six" : k,
        privacy ? (ch === "REST" ? "MCP" : "REST") : ch,
        { release: oracle[k].successor || "h16nextv16" },
      );
      try {
        assert.notEqual(s.prior, current);
        assert.equal((await send("discover")).release_id, current);
        denied(await send("status", { ticket: first }));
        denied(
          await send("page", { ticket: first, cursor: s.previous?.next || "" }),
        );
        await successor.open();
        const newJob = await successor.ask();
        assert.notEqual(ticket(newJob), first);
        assert.equal(newJob.plan.release, oracle[k].successor || "h16nextv16");
        const page = await successor.first();
        if (privacy) {
          assert.deepEqual(newJob.plan.where, ["eq", "$region", "150"]);
          denied(page);
          assert(await successor.p.isHidden("#answer"));
        } else {
          assert.notEqual(
            page.summary.graph_version,
            s.previous.summary.graph_version,
          );
          await ordered(successor, page, false, true);
          denied(
            await successor.send("page", {
              ticket: newJob.ticket,
              cursor: s.previous.next,
            }),
          );
        }
        await successor.finish();
        await s.finish();
        results[key] = "passed";
      } catch (e) {
        log.failure = e.stack;
        results[key] = "failed";
        await successor.p.close();
        await s.p.close();
        console.error(key, e.message.slice(0, 225));
      }
      log.successor = successor.log;
      save(key, log);
      console.error(key, results[key]);
    }
  } finally {
    for (const s of held) await s.p.close();
  }
}

main()
  .catch((e) => {
    console.error(e);
    process.exitCode = 1;
  })
  .finally(() => process.stdin.destroy());
