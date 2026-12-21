# Can an ontology help an agent answer new questions across five operational databases?

**Draft 1 · Awaiting design approval.** No implementation, preflight, scoring, or spending is authorized by this document. Preserve Studies 1–3. This proposed comparison changes the live demo's agent tools. It cannot be presented as a benchmark of the unchanged app.

## Reference and proposed paths

The verified reference is the [live enterprise demo](../demo/agent.py), using synthetic data. No external production deployment has been verified. The app resolves the user's question through predefined tools. The [analysis code](../esi/enterprise/report.py) looks up company IDs in an existing SQLite identity index, reads the relevant records at request time, builds a group-specific graph, and calculates the report. The index stores matching decisions, separate from financial records.

Each branch below leads to the same five independent source systems. The model chooses the queries in the proposed arms. SQL is shorthand for native SQL plus MongoDB's own query interface.

```mermaid
flowchart TB
    R["Live demo"] --> T["Predefined exposure tool"]
    T --> H["Application selects records"]
    A["A · SQL"] --> N["Agent writes native queries"]
    B["B · SQL + ontology"] --> O["Read ontology and mappings"]
    O --> N
    C["C · SPARQL + ontology"] --> G["Agent writes SPARQL using the same ontology and mappings"]
    G --> V["Translate graph patterns to native requests"]
    H --> S["Source access and identity lookup"]
    N --> S
    V --> S
    S --> K[("KYC · MongoDB")]
    S --> P[("Core · PostgreSQL")]
    S --> L[("Lending · MySQL")]
    S --> D[("Trading · ClickHouse")]
    S --> F[("Risk · PostgreSQL")]
```

The shared access box represents permissions, connectors, and the identity lookup. Each source retains its own schema, identifiers, and records. Trace source results through joins and calculations back to the answer.

| Arm                   | What the agent can use                                                                         | How the answer is produced                                                                                                                  |
| --------------------- | ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| A · SQL               | Source schemas, native documentation, identity lookup, and generic query and calculation tools | Agent writes native queries, combines returned records, and calculates the answer                                                           |
| B · SQL + ontology    | A plus explicit domain concepts, relationship directions, inference rules, and source mappings | Agent consults those definitions and writes native queries using the same tools as A                                                        |
| C · SPARQL + ontology | The same domain knowledge and mappings as B, exposed through a proposed virtual RDF interface  | Agent writes SPARQL. Middleware translates patterns into source reads and joins the returned data at request time. Record both query levels |

An **ontology** defines concepts and relationships. A **semantic layer** can supply reusable governed calculations such as credit usage, aggregation scope, and currency rules. **SPARQL** queries RDF. It can query a virtual graph backed by operational data. See the [W3C specification](https://www.w3.org/TR/sparql11-query/) and [an example of a metrics layer](https://docs.getdbt.com/docs/use-dbt-semantic-layer/dbt-sl). A comparison of governed metrics would need a separate intervention.

## Decisions requiring approval

| Proposed decision or difference from the app                                     | Reason, alternative, and effect                                                                                                                                                                                                                                                                                                   |
| -------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Retain the existing ID lookup equally in A, B, and C                             | Preserves application identity handling and isolates reasoning after matching. This makes A a native-query baseline with identity support. Removing the lookup from all three tests raw-source reconciliation too and changes the production path. Never silently give matches to one arm                                         |
| Replace the fixed report tool with agent-generated read-only queries in all arms | Tests unanticipated questions. Retaining the report would test a narrower workflow. Retain the real agent loop and permissions. No new question-specific tools, prompts, or templates after freeze                                                                                                                                |
| Exclude the existing ready-made exposure calculation from all arms               | Have the agent perform the business calculation using common generic arithmetic. Put any necessary policy assumptions in the same question for every arm. Keeping a common metrics service would test navigation with governed calculations instead                                                                               |
| Withhold the ontology and its cross-source mapping guide from A                  | A retains native field documentation. B versus A measures the combined contribution of ontology and mappings. It cannot isolate formal inference alone                                                                                                                                                                            |
| Introduce runtime SPARQL translation for C                                       | C versus B also changes the interface, planner, and execution engine. Validate feasibility over MongoDB and all SQL dialects before scoring. Document actual supported syntax, inference, and limits. If translation fails, stop and report the gap. No preloaded graph, merged database, offline export, or undisclosed fallback |
| Freeze a synthetic as-of date and use the existing seeded databases              | Recheck source versions and permissions while keeping the original engines. No access to customer systems. This tests the demo environment only                                                                                                                                                                                   |

## Proposed protocol

**Prediction.** B improves evidence-supported accuracy over A on new cross-domain questions. Compare C with B separately. A tie or loss challenges the prediction. The decision is whether to invest in ontology guidance or a virtual graph interface. No claim of general superiority from this pilot.

- Use the same model (GPT-6 Luna at low effort), user role, source state, questions, fresh conversations, and access policies. Keep native schema discovery and opportunities to inspect and correct results. Propose 30 questions with three fresh repetitions each, balanced across arms and randomized by question. Separate 18 new cross-domain tasks, six simpler controls, three unavailable-data tasks, and three access denials. Keep the preflight question outside scoring.
- **Proposed limits requiring approval.** Increase the demo's eight model responses to 24 per conversation for all arms to allow multi-source discovery and correction. Permit batched reads, paginate at 100 rows with continuation and no silent truncation, and allow 30 seconds per native statement and five minutes per conversation. Apply the same native limits beneath SPARQL. Model-directed corrections count against the same limits. No automatic paid retries. Stop on transport or instrumentation faults and reconcile usage before recovery. These choices can affect latency and completion. Retaining the eight-response limit would measure the current loop constraint instead.
- **Proposed query capabilities requiring approval.** Permit native read-only SQL including joins, aggregates, and recursive queries where supported, plus read-only MongoDB find and aggregation. For C require SPARQL SELECT with joins, filters, optional matches, unions, distinct results, grouping, aggregates, and control paths, with no external endpoints. This is a proposed subset of SPARQL 1.1. Demonstrate that every task family is expressible before scoring. Expose the same relationship definitions to B and C. Log any inference or query work that C automates. Block writes in every arm.
- Freeze the implementation before selecting the held-out questions. Keep answer keys, expected source paths, and evaluator-only calculations private. Require an independent reviewer to check task feasibility and reference answers. Accept equivalent valid paths. Score the correct amount or status, supporting evidence, and entity and instrument sets. Report wrong joins, missing records, double counting, unsupported claims, and unauthorized reads separately.
- Primary measure is the share of cross-domain runs with correct, supported answers. Report paired wins, losses, ties, and uncertainty resampled by question. Report all controls separately. Measure wall time from question receipt to final submission, model requests, query attempts, underlying source reads, tokens, and cost per successful answer including failed work. Separate preparation and middleware costs. Keep timeouts and model mistakes in denominators. Stop on access violations, protocol drift, or evidence loss and retain affected attempts.
- For preflight, ask which controlled Meridian entities contribute to group credit usage and whether the total exceeds the approved limit. Show KYC control paths, core balances, lending commitments and guarantees, trading exposure and FX, and risk limits. Verify that each result contributes to the answer. Show generated queries and redacted evidence, including the graph-to-source translation for C. A test with a disabled source must reveal the missing dependency. Reject unauthorized data copies and missing trace links. Require only relevant sources on other tasks.
- Present the independent implementation audit, per-arm preflight evidence, actual restrictions, frozen fingerprints, and updated cost estimate for approval before scoring. Independently check the results against those artifacts afterward. Keep code, protocol amendments, raw traces, and failed attempts under distinct versioned paths with sensitive artifacts excluded from Git.

## Preliminary cost and approval record

For planning only, 30,000 aggregate input tokens and 2,000 output tokens per conversation give $0.004 per run at [standard short-context rates](https://developers.openai.com/api/docs/pricing/) of $0.10 and $0.50 per million respectively. Three unscored conversations would cost about $0.012 and 270 scored runs about $1.08. At 75,000 input and 5,000 output tokens, those estimates become $0.03 and $2.70. These assumptions exclude discounts, paid development, infrastructure, and additional retries. They are neither measurements nor spending caps. Refresh rates and estimates before any paid call.

| Decision                                                                          | Status                                     |
| --------------------------------------------------------------------------------- | ------------------------------------------ |
| Production reference, identity choice, deviations, capability limits, and version | Pending user approval                      |
| Preflight spending                                                                | Pending separate authorization             |
| Independent implementation review and preflight evidence                          | Pending approved design                    |
| Scored execution and spending                                                     | Pending review and separate user decisions |
