# Harbor Credit v1.6 | Local validation

**December 22, 2026. Local engineering candidate.** The architecture and synthetic data addendum were adopted for implementation. The end-to-end coverage gate remains open. There was no scored study, hosted evaluation or paid model request.

See the [machine-readable receipt](harbor-v16-receipt.json) for source counts, release identifiers, file fingerprints and acceptance status by family and interface.

## What ran

The runtime queried the original five Docker database services through separate v1.6 readers. It read new native collections and tables, a pinned SQLite index, and Apache Jena Fuseki. The host used FastAPI over REST and streamable MCP. A separate trusted process used local Ollama. The agent did not receive a synthetic answer key, generation seed or database credential. The bank is a different release from the v1.4 full bank. These results support no comparison of model accuracy across releases.

| Item | Evidence |
|---|---|
| R2 manifest SHA-256 | `0da4d4f1dff64b43b833f42a4b627c574600ecb6bd8b1fc361526aa5f13bde23` |
| Graph input SHA-256 | `869a8cd25c3fcefee1af6decad923de92386155b68162f80eed77b281c1c780d` |
| Corporate, retail and diagnostic releases | `h16corp2`, `h16people2`, `h16diag2` |
| Source reconciliation | All 200 corporate partitions verified. Ordered key and content fingerprints cover 29 native tables or collections. Issuance used an earlier generation pass. Rebuilding with saved private inputs reproduced the stored fingerprints across all three populations. |
| Dated views | 14 month ends per population, December 2024 through January 2026. Each close is bound to the release, inventory, graph and identity index. |
| Population at December 2025 | 25,000 generated heads, 114,118 observed companies and 26,302 distinct inferred roots, including standalone companies. Maximum observed control depth 8. |
| Ledger | 9,698,419 entries by the anchor. The full release contains 9,952,540 through January 2026 and 114,428 companies, including 310 January entrants. |
| Identity index | 475,193 accepted and 10,213 unmatched local directory decisions across the complete corporate release. |
| Separate populations | 180 people and 9,391 entries in the retail release. 384 legal parties in the diagnostic release. |
| Classification | 221 country and activity pairs have positive confirmed roots on both sides of the investment-grade boundary. All 17 countries and 13 populated activity divisions have six usable grades. |

## Money and coverage

| December 31, 2025 | Whole USD |
|---|---:|
| Attributed corporate exposure | 5,636,993,439,805 |
| Measurable exposure without certified group attribution | 235,360,335,183 |
| Corporate book | 5,872,353,774,988 |

The first full-book query completed in 231.569 seconds. The final runtime reproduced the totals in 198.179 seconds. Its trace names KYC, Core, Lending, Trading, Risk and Fuseki. The two components reconcile exactly to the independently reconstructed book. This is a **partial group result**. 4,875 roots had a null projected field. Ratios depending on unassigned amounts were withheld. Operational completion alone says nothing about completeness of attribution.

The private independent source calculation found 700 subsidiaries under German-registered ultimate parents meeting the December decline and same-currency 90-day maturity conditions. Requiring shared collateral on a qualifying facility retained 436. The service matched ten independently derived currency and group comparisons on both ordinary and shared positions. The final full-book MCP query ran across all 200 partitions and reproduced both distinct-customer counts, 700 and 436. An operator supplied the query plan. The full-population diagnostic counts below were computed independently. The independent source audit found 19 sign reversals from improperly limiting movement to maturing legs and three from limiting it to qualifying shared legs. It also found 39 wrong-currency-only cases, 33 day-90 cases, 26 day-91 controls and 58 cases where sharing belonged to a different leg.

## Tests and browser evidence

- The repository suite finished with 487 passes, 37 skips and 13 warnings in 53.86 seconds. Initial runs exposed missing Python dependencies, missing historical fixtures and restricted loopback database access. The rerun used the repository dependencies, copies of the historical fixtures and local access. The skipped tests supply no validation evidence.
- The normal analyst selected five arbitrary corporate customers. REST and MCP returned equivalent rows. A separate deposit query recovered 53 individual entries using Core alone. Corporate and retail access boundaries and cross-channel cancellation passed.
- A separate 23-root native bank supported direct REST and MCP checks. Pages of 10, 10 and 3 matched the ordered source keys. Page and all-result totals, idempotency, changed-request rejection, invalid cursors and scenario-only access passed. Four roots were suppressed. One of two overlapping five- and six-root requests was disclosed in a concurrent REST/MCP pair. The replay preserved that outcome. Both disclosure orders and persistence across service restart were also checked with isolated unit tests.
- The policy rerun exercised a group-only grant, denial outside the grant, restricted evidence, revocation and refusal of a prior handle after restoration. The browser repeated the basic customer and grade workflow on both transports after the planner changes.
- The independent reviewer selected two new questions and follow-ups. Customer selection and expected figures were frozen outside the application. Operator-entered plans matched the source-derived percentage, parent-only difference, servicing totals, group net and tied minimum booking dates. All four plans matched through each interface, including eight browser checks. These are assisted executions.
- The local model answered a company-name, registration and principal-activity question. In the first unseen ratio attempt it returned the component amounts while omitting the requested percentage. The initial browser follow-up also encountered a stalled local model and a malformed repeated plan. Both failures were retained. A later development change minimized prior context, stopped exact repeated actions and checked for omitted arithmetic. In a development repeat, the model still produced invalid actions for the percentage and servicing questions on both interfaces. The UI requested clarification for all four attempts. The follow-ups therefore did not run on that repeat. One proposed plan reused an output key, which could silently drop a field during JSON decoding. A subsequent change rejects duplicate keys before execution. All 96 v1.6 tests passed after that change. The restarted host passed a readiness check. No model success is inferred from those tests.

## Review and exceptions

The preliminary independent review found discovery, date, ledger, ancestry, release proof, grain and data-isolation issues. The first full build, R1, had invalid closure timing and branch assignments. Its evidence was preserved and the deployer refuses it. The early pilot also exposed a text/integer reversal mismatch. R2 has different source names. It verifies closing payoffs, dated weights, graph and source binding, and paired coverage.

Subsequent reviews prompted changes to posting-time identity and holder attribution, historic versus reporting ownership, complete statement history, nested membership uncertainty, shared pledge unions, declared missing observations, sequence watermarks, closing-date mark revision selection, withholding incomplete book totals, register completeness and independent per-channel evidence requirements. The independent reviewer confirmed four targeted fixes in source and flagged an omission in the regeneration checker. The checker now reapplies declared omissions before comparing fingerprints. R2 itself has no declared omissions.

[The case inventory](harbor-v16-cases.json) lists 231 variants in 30 families. The case-by-case inventory was made after the main bank load, before building the separate contrast packs. The addendum required an earlier inventory. Each isolated pack has a separate private manifest and source rows. Some authorization and lifecycle contrasts intentionally reuse the same data. The structural checker accepted 218 variants and rejected 13 malformed or conflicting copies. A structural result does not validate the expected business behavior. The strict gate rejected full acceptance. All 462 case and channel combinations still lack the complete set of independent receipts. The separate live checks above do not count toward that denominator. Some policy, rollover, retail and historical combinations have unit evidence only. There is no basis to claim unrestricted question answering or production readiness.

## Reproduction and evidence locations

See [the runbook](harbor-v16.md). The local directory `output/v16` is intentionally ignored by Git. It contains private query traces, principal records and source keys. Keep raw evidence local.

| Evidence | Private relative location |
|---|---|
| Pilot and quarantine | `pilot-exception.json`, `graph-build.log` |
| R2 publication | `bundles/r2/manifest.json`, `r2-proof.log`, `private/h16corp2/reconciliation.json` |
| Distribution and sign tests | `private/h16corp2/verification1/`, `distribution.log` |
| Scope and totals | `checks-77f27142/summary.json`, `checks-5937051e/summary.json`, `checks-ddee3bb4/summary.json`, `validation-candidate.log` |
| Authorization | `policy-17c91b7d/traces.json`, `policy-check.log`, `roles-retest.log` |
| Reviewer controls | `unseen1/`, `direct-review.log`, `plan-ui-9YUOp4/`, `plan-ui.log` |
| Model and display | `host/`, `ui-O6ydId/`, `reviewer-ui-s8QgZv/`, `ui-Lh7KKQ/`, `reviewer-ui-jkumS7/` |
| Case generation and verification | `private/contrasts2/`, `private/evidence1/pins.json`, `private/evidence3/coverage.json`, `coverage-gate.log` |
| Regression | `regression-final.log`, `host-regression.log` |
