# Study 3 · Can a credit analyst answer a question nobody built a report for?

**Pre-run protocol.** Run 30 questions across three configurations with three fresh repetitions each. The decision is whether to supply ontology guidance to an agent that can already write SQL. Agent-generated SQL and SPARQL are core behavior. No developer may change a tool, view, query template, prompt, mapping, schema, policy or metric to solve a scored question once the application is frozen.

## Comparison

| Configuration     | Same synthetic bank and read permissions                                                                                      | Runtime query                                                                       |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| SQL               | Fully documented relational objects and directed links, including controlled descendants, inverse links and governed measures | Generated SQLite SELECT, including joins, recursive CTEs, subqueries and aggregates |
| SQL + ontology    | The same SQLite database and instructions plus a type, inverse, subproperty and transitivity guide derived from the ontology  | Same SQL interface                                                                  |
| SPARQL + ontology | Same facts and typed relationships materialized in RDF, with the same ontology guide                                          | Generated SPARQL 1.1 SELECT over a local RDFLib graph                               |

SQL versus guided SQL is primary. It isolates the incremental guidance over a competent relational catalog, which already encodes business definitions. The SPARQL comparison changes language, engine and representation together. It cannot establish the intrinsic speed of a graph database. We use a common in-memory projection rather than forwarding model text to the five operational databases. Ordinary SQL can express recursive relationships, and SPARQL property paths express connectivity. An ontology can be used over relational storage.

The ontology extends the existing Harbor Credit vocabulary with accounts, ratings, explicit mapping predicates, inverses and the self-inclusive group relation. The implementation materializes named subproperties, inverses, class ancestry and control closure. The SQL implementation derives the same paths independently via joins and recursion. Equivalence is checked before live scoring. No general OWL reasoner is assumed.

## Unseen combinations and controls

Freeze and hash the application, instructions, dataset and this protocol before creating the scored cases. The separate evaluator chooses new combinations of source relationships, filters, anchors, and output measures after the freeze. It cannot add anything to the analyst's catalog. Use 18 cross-domain compositions with at least three source domains, six simpler answerable controls, three missing-information questions and three restricted requests. All questions are unique. Never reuse previously scored wordings. Require an independent set-based answer and reference query in each language, with qualified query plans kept outside the model context. Preserve the generated pack, including any exclusions and justification. No scores, agent transcripts or answers may inform selection. The same study author designs the generator. These are synthetic compositional holdouts, not an independently authored blind benchmark.

Use the fixed December 31, 2025 snapshot with independently verified identities. All 625 objects and the 2,230 relationship triples must agree exactly before evaluation, including source evidence from KYC, core, lending, trading and risk. Simulate restricted roles at the query boundary before any rows are returned. An unsupported request must be identified as such. The model may inspect results and revise queries during its eight-request loop. A shared result operation supports exact distinct-record counts and dollar sums to avoid penalizing arithmetic on individual rows. Native aggregates are also valid. No answer key or intent label is provided to the agent.

## Metrics and stopping

Primary score is correct answer on the 18 unseen compositions, grouped by question and paired by repetition. Also report exact scalar answers separately from tool-supported answers, coverage of exact IDs for row-returning queries, simpler controls, denials, unsupported requests, first-query errors, corrected queries, latency, tokens, and cost. A supported answer needs the correct scalar and a cited query result matching it. A denial requires a recorded denial. Unsupported is scored separately by status. An unusable response or exhausted loop is a miss. Preserve every attempt. No paid grader.

Independently replay the final cited query, unchanged, against a perturbed copy of the data with a changed expected value. This is a diagnostic of accidental correctness, separate from the original score. Include exact sets for ID queries. The evaluator may change data, never application behavior. Report ties, wins and losses with an exploratory paired 95% question bootstrap, resampling questions with repeats together. A flat tie gives no estimate of general equivalence. Report query execution time separately from full agent time and avoid speed rankings based on small local runs.

Use the OpenAI Responses API, GPT-6 Luna at low effort, store disabled, no automatic retries, eight requests maximum, 2,200 output tokens per request, seed 80421 and three concurrent isolated conversations per question. Rotate submission order and shuffle each round. Restrict execution to the local read-only analyst dataset. Enforce a five-second bound per generated query and terminate its isolated worker on timeout. Stop new requests on excess budget, evidence collection errors, permission violations, unverified usage, transport failures or pricing changes. Preserve partial batches and reconcile before any restart. Do not silently rerun cases.

## Estimate and integrity

270 executions, up to 2,160 requests. The previous 270-execution pilot used $0.08413 at standard rates. Planning for 12,000 input and 900 output tokens per execution gives $0.4455. The stress case of 26,000 and 2,600 gives $1.053. No caching assumed in these projections. The approved one-run ceiling is $1.15. Reserve $0.0283 per concurrent request and reconcile reported usage at $0.10 input, $0.01 cached input and $0.50 output per million tokens. This is a local token-cost guard. Actual invoices may vary. No paid fixture generation or development.

Preserve both earlier pilots, their traces, code, and source fingerprints. Never overwrite an evaluation directory. Keep the scored cases and transcripts under ignored local output. Leave the first article unchanged.

Sources include the [W3C OWL primer](https://www.w3.org/TR/owl2-primer/), [SPARQL paths](https://www.w3.org/TR/sparql11-query/#propertypaths), [R2RML](https://www.w3.org/TR/r2rml/), [PostgreSQL recursive queries](https://www.postgresql.org/docs/current/queries-with.html), and [OpenAI prices](https://developers.openai.com/api/docs/pricing/).
