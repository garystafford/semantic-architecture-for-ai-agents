// Same-origin adapter for Zazuko's SPARQL provider. The UI never reads the graph key.
"use strict";
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { Parser } = require("sparqljs");
const key = fs.readFileSync("/run/secrets/graph", "utf8").trim();
const version = process.env.GRAPH_VERSION;
if (key.length < 40 || !/^[a-f0-9]{64}$/.test(version))
  throw Error("Missing graph binding");
const ontology = "urn:hc16:ontology";
const media = "application/sparql-results+json";
const site = path.join(__dirname, "site");
const hosts = new Set(["localhost:10444", "127.0.0.1:10444"]);
const mime = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".woff2": "font/woff2",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".txt": "text/plain",
  ".md": "text/plain",
};
const fail = (status) => {
  throw Object.assign(new Error("Unavailable"), { status });
};

async function upstream(query, graph, accept = media) {
  const url = new URL("http://ontology:3030/ontology/query");
  if (graph) url.searchParams.set("default-graph-uri", graph);
  url.searchParams.set("timeout", "10000");
  const r = await fetch(url, {
    method: "POST",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
    headers: {
      "X-Graph-Key": key,
      "X-Graph-Release": version,
      Accept: accept,
      "Content-Type": "application/sparql-query; charset=utf-8",
    },
    body: query,
  });
  if (!r.ok || r.headers.get("X-Graph-Release") !== version) {
    await r.body?.cancel();
    fail(r.status === 400 ? 400 : 502);
  }
  const data = [];
  let size = 0;
  for await (const chunk of r.body) {
    size += chunk.length;
    if (size > 8 * 1024 * 1024) fail(413);
    data.push(chunk);
  }
  return Buffer.concat(data);
}

let catalog,
  loaded = 0;
async function graphs() {
  if (!catalog || Date.now() - loaded > 60000) {
    const raw = await upstream(
      'SELECT DISTINCT ?g WHERE { GRAPH ?g {} FILTER(STRSTARTS(STR(?g), "urn:hc16:")) }'
    );
    const names = JSON.parse(raw).results.bindings.map((r) => r.g.value);
    if (!names.includes(ontology)) fail(503);
    catalog = new Set(names);
    loaded = Date.now();
  }
  return catalog;
}

// Only the provider's local, single-graph SELECT and CONSTRUCT operations.
function check(query) {
  let ast;
  try {
    ast = new Parser().parse(query);
  } catch {
    fail(400);
  }
  if (ast.type !== "query" || !["SELECT", "CONSTRUCT"].includes(ast.queryType))
    fail(403);
  function visit(obj) {
    if (!obj || typeof obj !== "object") return;
    if (obj.from || ["service", "graph", "functionCall"].includes(obj.type))
      fail(403);
    for (const part of Object.values(obj)) visit(part);
  }
  visit(ast);
  return ast.queryType === "SELECT" ? media : "text/turtle";
}

async function handle(req, res) {
  const host = req.headers.host;
  if (
    !hosts.has(host) ||
    (req.headers.origin && req.headers.origin !== "http://" + host)
  )
    fail(403);
  const url = new URL(req.url, "http://" + host);
  if (url.host !== host || url.protocol !== "http:") fail(403);
  function send(mime, data) {
    res.setHeader("Content-Type", mime);
    res.end(data);
  }
  if (url.pathname === "/sparql") {
    if (req.method !== "POST") fail(405);
    if (
      !/^application\/sparql-query(?:;|$)/i.test(
        req.headers["content-type"] || ""
      )
    )
      fail(415);
    if (req.headers.origin !== "http://" + host) fail(403);
    const name = url.searchParams.get("graph");
    if (!(await graphs()).has(name)) fail(404);
    let text = "";
    req.setEncoding("utf8");
    for await (const chunk of req) {
      text += chunk;
      if (text.length > 65536) fail(413);
    }
    const type = check(text);
    const body = await upstream(text, name, type);
    return send(type, body);
  }
  if (req.method !== "GET") fail(405);
  if (url.pathname === "/health") {
    const raw = await upstream("ASK { ?s ?p ?o }", ontology);
    if (JSON.parse(raw).boolean !== true) fail(503);
    return send("text/plain", "ready");
  }
  if (url.pathname === "/graphs") {
    if (
      req.headers["sec-fetch-site"] &&
      req.headers["sec-fetch-site"] !== "same-origin"
    )
      fail(403);
    return send(
      "application/json",
      JSON.stringify({ release: version, graphs: [...(await graphs())] })
    );
  }
  const file = url.pathname === "/" ? "/index.html" : url.pathname;
  if (!/^\/[\w./-]+$/.test(file) || file.includes("..")) fail(404);
  const type =
    mime[path.extname(file)] || (file === "/LICENSE" ? "text/plain" : null);
  if (!type) fail(404);
  let bytes;
  try {
    bytes = await fs.promises.readFile(path.join(site, file));
  } catch {
    fail(404);
  }
  send(type, bytes);
}

http
  .createServer({ requestTimeout: 20000 }, (req, res) => {
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("Referrer-Policy", "no-referrer");
    res.setHeader("Cross-Origin-Resource-Policy", "same-origin");
    res.setHeader(
      "Content-Security-Policy",
      "default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    );
    handle(req, res).catch((e) => {
      const status = e.status || 502;
      if (status >= 500) console.warn("Live graph unavailable", status);
      res.writeHead(status, { "Content-Type": "text/plain" });
      res.end(http.STATUS_CODES[status] || "Unavailable");
    });
  })
  .listen(10444, "0.0.0.0");
