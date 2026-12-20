# Draft 4.0 · Can a credit analyst use business knowledge across five independent systems?

Approved for implementation in conversation December 19 US Eastern, 2026 (“revise Draft 4.0 based on this approach then run it”, “You own it”). Three unscored checks approved separately, up to $10. Scoring requires a separate decision. Prior runs remain unchanged.

```
Reference app → entity search, predefined exposure and projection reports → group graph and live stores
Study A       → model-written native reads + directory + documents + local joins and arithmetic
Study B       → A + runtime OWL definitions, source mappings and inference over retrieved facts
Study E       → B + executable financial measures on agent-selected source rows
All paths     → KYC MongoDB | core PostgreSQL | lending MySQL | trading ClickHouse | risk PostgreSQL
              + existing local SQLite identity index for crosswalks only
```

The intervention replaces report calls with agent-directed reads to isolate where group scope and calculations go wrong. The reference app remains unchanged. All arms can consult the same credit manual and operations dictionary on demand. The prompt gives the reporting schema and general instructions. No report tool, merged store, answer key, preselected group, scenario solver or SPARQL. B and E add the same runtime reasoning automatically and optional inspection. E adds only reusable measures. A can derive the same answers independently. The comparison tests those packages in this synthetic bank, not deployed performance, OWL in isolation or semantic layers in general.

Six independently selected held-out decisions as of 2025-12-31 require indirect group membership, drawn balances, lending commitments and guarantees, trade marks and FX, and risk limits. Require independent reference calculations, material contributions from each database and distinct scenario criteria before scoring. Exclude the public Meridian check. Two fresh conversations per question and arm, balanced randomized order, 36 attempts total. Keep all failures. Analyst role only, native read-only credentials. No reruns or tuning to held-out cases.

Primary outcome is complete current figures, correct scope, limit decision, supported evidence from all five sources and correct scenario analysis per independent rubric. Report these separately too. Audit contributing values and links, not just connections or citations. Distinguish proof generation, inspection, citation, and use of measure results. Compare paired outcomes by question, requests, tool calls, elapsed time and usage-based cost. Six questions give descriptive evidence only. Shared documentation, response format, reasoning overhead, model variability and caching can affect outcomes.

Sol medium, standard tier, no application token ceiling. Existing 24 requests, 300 seconds per conversation, 30 seconds per statement, pages of 100, no API retries. Correctable tool feedback stays in the trace. Halt on service, integrity, budget or execution failure. Preserve the attempt. Check the frozen bank before and after, versions per connection. Retain private hash-linked traces, redact review exports. Estimate scoring from observed preflight, reserve $6.53 before each request, reconcile against usage. Independent review before scoring and before reporting.
