# Evaluation design

The study must not assume an ontology wins. Baselines should be given adequate schema documentation, identity information and equivalent access to the relevant source facts. Evaluate the effect of each abstraction, not an artificially weak baseline.

| Variant | Access pattern                                                                  |
| ------- | ------------------------------------------------------------------------------- |
| V0      | Direct read-only access to source databases, documented schemas and keys        |
| V1      | Conventional semantic layer, centralized mappings and shared metric definitions |
| V2      | Same mappings and metrics, plus ontology-backed graph navigation                |
| V3      | Same graph and metrics, plus explicit inference and reusable domain rule tools  |

Control the model, inference effort, dataset snapshot, questions, token budget, tool permissions and repetitions. Give all variants access to equivalent deterministic arithmetic; track differences in tool affordances explicitly. Use a separate canonical generator and oracle for correctness. Report failures, timeouts, and ambiguous questions, not just successful responses. Avoid leakage of oracle data into the tools.

Target: 100 held-out business questions, four variants, five repeated runs = 2,000 attempted executions. Include simple retrieval, cross-source resolution, multi-hop ownership/control, aggregation, rule checks, scenario analysis, incomplete data and schema-change robustness. Measure exact numeric correctness with documented tolerances, completeness of entity sets, evidence accuracy, unsupported claims, latency, token usage, cost per correct answer and variability. Preserve traces and raw outputs. Report uncertainty and cost tradeoffs rather than only averages.

## Enterprise identity evaluation

See the [enterprise guide](enterprise.md) for all-profile label checks, corporate group review coverage, and the limits of synthetic testing. Use `python -m esi.enterprise verify` after resolving a snapshot.

## Original baseline test case

Meridian's control graph includes two controlled subsidiaries and excludes a minority interest. Expected gross exposure is $322M, limit breach $72M, unique collateral $100M, stressed collateral $70M after a 30% haircut.

## Baseline verification coverage

The fixture checks include a fixed Meridian assertion and 30 generated group reports. Mutation tests change a control edge, corrupt amounts, duplicate a position, and remove collateral. An offline scripted model exercises tool dispatch and provenance. Run the opt-in database tests for live tool parity across all four Meridian companies.

The read-only `--verify-db` command performs three checks.

1. Regenerate projections and compare every stored snapshot row by primary key. This tests storage fidelity and catches omissions, extras, duplicates, and altered values. It uses the same projection code as seeding.
2. Aggregate PostgreSQL history by account. Check sequence bounds, row counts, date bounds, and signed totals against the closing balances. Offsetting edits can pass these aggregate checks.
3. Load the first two, middle, and last group when available. Validate each RDF graph with SHACL and compare members, exposure components, totals, limits, and stressed collateral at 30% with the canonical ledger. The expected calculation uses original undrawn amounts and control flags, independently of the graph and source joins. It shares the synthetic input with the projector. The sample does not measure model accuracy or certify all 25,000 semantic reports.
