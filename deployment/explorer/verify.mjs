// Local smoke test for the application viewer. Requires Node 20+.
import assert from "node:assert/strict";

const origin = "http://127.0.0.1:10444";
const ontology = "urn:hc16:ontology";
const finance = "https://example.org/esi/finance#";
const homepage = await (await fetch(origin + "/")).text();
assert.match(homepage, /href="\/">Entity model/);
assert.match(homepage, /<form id="picker" hidden/);
const catalog = await fetch(origin + "/graphs");
assert.equal(catalog.status, 200);
const { graphs, release } = await catalog.json();
assert.match(release, /^[a-f0-9]{64}$/);
assert.ok(graphs.includes(ontology));
const controls = graphs
  .filter((g) => /^urn:hc16:h16[a-z0-9]+:\d+:[a-f0-9]{64}$/.test(g))
  .sort();
assert.ok(controls.length);
console.log("Live graph release", release, "named graphs", graphs.length);

async function query(graph, body, status = 200, source = origin) {
  const response = await fetch(
    origin + "/sparql?graph=" + encodeURIComponent(graph),
    {
      method: "POST",
      body,
      headers: { "Content-Type": "application/sparql-query", Origin: source },
    }
  );
  assert.equal(response.status, status, body);
  assert.equal(response.headers.has("X-Graph-Key"), false);
  return response;
}

for (const graph of [ontology, controls[0]]) {
  const response = await query(
    graph,
    `SELECT (COUNT(*) AS ?total)
    (SUM(IF(?p=<${finance}controlsDirectly>,1,0)) AS ?edges)
    WHERE { ?s ?p ?o }`
  );
  const [{ total, edges }] = (await response.json()).results.bindings;
  assert.ok(Number(total.value) > 0);
  assert.equal(edges.value, graph === ontology ? "0" : total.value);
  console.log(graph, total.value, "triples");
}
const turtle = await query(
  ontology,
  `CONSTRUCT { ?s ?p ?o } WHERE {
  ?s ?p ?o . VALUES ?s { <${finance}CreditFacility> }
}`
);
assert.match(turtle.headers.get("Content-Type"), /^text\/turtle/);
assert.match(await turtle.text(), /CreditFacility/);
const simple = "SELECT * WHERE { ?s ?p ?o } LIMIT 1";
await query("urn:hc16:absent", simple, 404);
await query(ontology, simple, 403, "https://example.invalid");
for (const body of [
  "INSERT DATA {}",
  "SELECT * WHERE { SERVICE <urn:disabled> { ?s ?p ?o } }",
  "SELECT * FROM <urn:hc16:ontology> WHERE { ?s ?p ?o }",
  "SELECT * WHERE { GRAPH ?g { ?s ?p ?o } }",
])
  await query(ontology, body, 403);
console.log("Read-only and graph selection checks passed");
