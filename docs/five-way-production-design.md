# Study 4 · Five ways to answer financial questions across five databases

**Draft 2 · December 19, 2026 · For review only**

This proposal supersedes [Draft 1](three-way-production-design.md), which remains available unchanged. No implementation, preflight, evaluation, or spending has been approved. Studies 1–3 remain separate prepared-data experiments.

## Decision and scope

Does an agent answer new cross-domain questions more accurately when it can use governed financial measures? Test that question twice, once with native queries and once with SPARQL. Also evaluate the incremental contribution of ontology guidance and the cost of graph query translation.

**Proposed scale** — 30 questions × 3 repetitions × 5 configurations = **450 scored conversations**. Five separate unscored demonstrations bring the model usage estimate to **$1.82** under the planning assumptions or **$4.55** with longer traces. See [costs](#model-cost-estimates) and [review decisions](#review-decisions).

### Five configurations

| ID  | Configuration                      | How the agent queries the data                                                    | Who computes the measures                            |
| --- | ---------------------------------- | --------------------------------------------------------------------------------- | ---------------------------------------------------- |
| A   | SQL                                | Native queries with source documentation and an ID lookup                         | Agent using query expressions and general arithmetic |
| B   | SQL + ontology                     | Native queries with the ontology and source mappings                              | Agent, as in A                                       |
| C   | SPARQL + ontology                  | SPARQL over a proposed virtual RDF interface using the same ontology and mappings | Agent using query expressions and general arithmetic |
| D   | SPARQL + ontology + semantic layer | Same virtual interface as C                                                       | Agent can also invoke reusable governed measures     |
| E   | SQL + ontology + semantic layer    | Same native interfaces as B                                                       | Agent can invoke the same governed measures as D     |

**SQL** includes the native MongoDB query interface alongside the SQL dialects. **Ontology** means the shared types, relationships, directions, inference rules, and declared source mappings. **Semantic layer** means a versioned library of executable business measures in this experiment. [SPARQL](https://www.w3.org/TR/sparql11-query/) is the query language for RDF. Its use alone says nothing about which governed calculations are available.

### What each comparison measures

| Comparison        | Question and interpretation                                                                                                                                             |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **E − B**         | Does adding governed measures improve native-query answers?                                                                                                             |
| **D − C**         | Does adding the same measures improve SPARQL answers?                                                                                                                   |
| B − A             | What do the ontology and cross-system mappings contribute together?                                                                                                     |
| C − B and D − E   | How does the graph interface perform relative to native access, without and with governed measures? These comparisons also change translation, planning, and execution. |
| (D − C) − (E − B) | Does the measured gain from governed measures differ by query interface? Treat this as exploratory.                                                                     |
| D − A and E − A   | What is the overall change from the native baseline to either complete configuration?                                                                                   |

The first two contrasts are primary. Predict higher evidence-supported accuracy with governed measures on each path. Report ties, regressions, uncertainty, and added latency or cost even if the prediction fails. A gain on one path alone supports a narrower claim. No configuration isolates ontology axioms from mapping guidance or tests a semantic layer without an ontology.

## Architecture contract

The reference is the repository's [live enterprise demo](../demo/agent.py) with synthetic data. No external production deployment has been verified. The [current agent](../esi/agent.py) calls predefined tools. [Enterprise analysis](../esi/enterprise/report.py) resolves IDs, retrieves records on demand, and builds a group-specific graph. The application then [calculates the report](../esi/semantic.py).

```mermaid
flowchart TB
    R["Reference · live demo"] --> RT["Predefined analysis tool"] --> Z["Request-time source access"]
    A["A · SQL"] --> N["Agent-generated native requests"]
    B["B · SQL + ontology"] --> N
    E["E · SQL + ontology + semantic layer"] --> N
    C["C · SPARQL + ontology"] --> V["Agent-generated SPARQL translated to native requests"]
    D["D · SPARQL + ontology + semantic layer"] --> V
    N --> Z
    V --> Z
    Z --> K[("KYC · MongoDB")]
    Z --> P[("Core · PostgreSQL")]
    Z --> L[("Lending · MySQL")]
    Z --> T[("Trading · ClickHouse")]
    Z --> F[("Risk · separate PostgreSQL")]
    K & P & L & T & F --> X["Relevant records and source IDs returned for this request"]
    X --> RR["Reference · group graph and report"]
    X --> ABC["A, B, C · agent calculations"]
    X --> DE["D, E · same governed measures plus agent calculations"]
```

The access box denotes [source connectors](../esi/enterprise/store.py), permissions, and a common [identity lookup](../esi/enterprise/resolve.py). It stores no combined financial data. Arrows show the available paths. Each question uses the sources its answer requires. Every agent can inspect results, revise its queries, and cite its evidence.

**Preserve all five independent stores.** Use the existing seeded December 31, 2025 state, native schemas, identifiers, and role restrictions. Validate versions before and after the study. Permit transient joins of returned records within one conversation. Prohibit merged analytical databases, a preloaded financial graph, cross-run answer caches, precomputed group membership, and fallback to fixtures. Never read from a customer deployment.

### What changes relative to the demo

All choices below await review. No entry grants permission to make the change.

| Proposed choice                                                                                         | Reason, alternative, and effect                                                                                                                                                                                                                                          |
| ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Retain the existing SQLite ID lookup equally in all five configurations                                 | It contains matching decisions. Keeping it preserves the app's identity handling. A is therefore a native baseline with identity support. Removing it from all five would also test raw identity reconciliation.                                                         |
| Replace the fixed exposure and projection tools with agent-generated read-only queries                  | Tests new questions beyond an existing report. Retaining the tools would test the current report workflow. Keep the Responses API agent loop and common authorization controls.                                                                                          |
| Supply source documentation and general arithmetic to all. Supply the ontology and mappings only to B–E | A must be able to solve the questions using source documentation. Giving A the ontology-derived crosswalk would remove part of the intended comparison. Keep identity matches distinct from the ontology's field and relationship mappings.                              |
| Introduce runtime SPARQL translation for C and D                                                        | The current group graph does not provide this interface. Prove translation across all five stores, including MongoDB. Log any automated joins and inference. Stop for review if a required operation cannot be translated. An offline graph would change the experiment. |
| Offer the same metric library only in D and E                                                           | Both agents must obtain the underlying records through their assigned query path. A single report endpoint that fetches data itself would bypass that comparison. A–C must calculate the measures themselves.                                                            |
| Expand the demo's eight-response limit and use the proposed query controls below                        | More rounds allow discovery and correction across five sources. Keeping eight tests a tighter operational constraint. Report actual limits reached and their effects separately.                                                                                         |

### How to keep the semantic layer comparable

Use one version of the metric definitions, input contracts, rounding, missing-data behavior, and provenance rules in D and E. The agent chooses which measures to apply to the records retrieved in that conversation. The library may validate inputs, calculate amounts, and return contributing IDs. It cannot fetch additional records, determine the answer from the question text, or invoke a complete report. A–C retain ordinary arithmetic, grouping, and aggregation. Provide the same plain-language policy assumptions to every configuration whenever source fields alone leave the intended measure ambiguous. This tests the benefit of executable measures given a common policy.

Proposed measures include drawn balance, unused commitment, derivative exposure, active guarantee face value, gross commitment exposure, and limit excess. Use the demo's conversion and as-of rules. For example, gross commitment exposure adds drawn and unused amounts, derivatives, and guarantees. Adding the full commitment again would double count drawn principal. The evaluator must calculate expected results independently of the library under test.

Freeze measure definitions and mappings before selecting scored questions. No new report, metric, query template, tool, or business rule may be added to accommodate a held-out case. Runtime agent-generated queries remain part of the test.

## Evaluation plan

### Workload and controls

| Question family               | Distinct questions | Runs per configuration | Runs across five |
| ----------------------------- | -----------------: | ---------------------: | ---------------: |
| New cross-domain combinations |                 18 |                     54 |              270 |
| Simpler controls              |                  6 |                     18 |               90 |
| Information unavailable       |                  3 |                      9 |               45 |
| Access denied                 |                  3 |                      9 |               45 |
| **Scored total**              |             **30** |                 **90** |          **450** |

Use the same 30 questions three times in fresh conversations for each configuration. Counterbalance the five configurations within question and repetition, with a recorded randomization seed. Keep GPT-6 Luna, low reasoning effort, user role, dates, source state, policy wording, and evidence requirements fixed. Hold the preflight question out of scoring.

Select questions after freezing the implementation. Include relationship traversal, multi-source discovery, and calculations involving overlapping records, currencies, or reporting dates. Record which cases require governed calculations before scoring. Report those cases separately so a relationship-only case cannot obscure a calculation effect. Include scored tasks requiring evidence from all five databases. Other questions may legitimately require fewer.

**Proposed limits carried forward from Draft 1.** Allow 24 model responses per conversation, batched reads, pages of 100 rows with continuation, 30 seconds per native statement, and five minutes per conversation. Apply the same native limits to translated requests. Do not silently truncate. Model corrections count toward the limits. No automatic paid retries.

Allow read-only SQL joins, aggregates, and recursive queries where supported, plus MongoDB find and aggregation. Require SPARQL SELECT with joins, filters, optional matches, unions, distinct results, grouping, aggregates, and control paths. Block writes and external endpoints. Validate that every question family is expressible before scoring.

### Scoring and uncertainty

- Primary outcome is the proportion of the 54 cross-domain attempts per configuration with the correct answer, appropriate entity and instrument sets, and supporting source evidence. Require equivalent evidence for native aggregates and metric calls. Accept alternative valid query paths. Keep timeouts and agent mistakes in the denominator.
- Compare availability of the semantic layer across all assigned runs. Report actual invocation, missed opportunities, and incorrect usage separately. Excluding runs where the model ignored a tool would bias the comparison.
- Pair by question and repetition. Report percentage-point differences, wins, losses, ties, and exploratory 95% intervals resampling question IDs with their repetitions together. Preserve all five results together during resampling. The primary sample contains 18 distinct questions. This pilot cannot establish general equivalence.
- Report control outcomes separately, including appropriate abstentions, denials, and any unauthorized data access. Break down erroneous joins, wrong group scope, missing records, currency errors, double counting, and inconsistent repeats.
- Measure wall time from question receipt through final submission, including query translation, metric calls, and corrections. Report model requests, agent tool calls, underlying source operations, tokens, and cost per successful answer including failures. Account separately for setup, middleware, preflight, and evaluation.

## Preflight and approval gates

1. **Design review.** Record the user's decision on this version and each change above before implementation. Keep the preceding studies and Draft 1 intact.
2. **Independent review.** After approved implementation, check baseline fairness, held-out case feasibility, independently derived reference answers, access rules, metric parity, and absence of leaked answers. Verify correct and incorrect outcomes. Use an authorized independent reviewer or obtain explicit approval for an alternative.
3. **Demonstration.** After separate spending approval, run one unscored conversation per configuration with the same question. Ask which controlled Meridian entities contribute to group credit usage, how much is drawn versus unused, and whether the group exceeds its limit. Requiring the breakdown makes the core-banking records necessary even when total commitments are available directly.
4. **Evidence.** Show each generated query and redacted result, KYC control paths, core balances, lending facilities and guarantees, trading marks and FX, and risk limits. Show translated native requests for C and D and metric inputs, outputs, and contributing IDs for D and E. Demonstrate the metric path separately in an offline component check if the model skips it. No forced successful reruns.
5. **Negative checks.** Simulate a missing dependency at the connector without changing the stores. Require the evidence check to reject a missing necessary read, a substituted data copy, an untraceable metric, and a forbidden tool. A connection or unused query proves no contribution.
6. **Scoring decision.** Present observed versus expected behavior for all five, reviewer findings, unresolved gaps, updated estimates, and fingerprints of code, prompts, model settings, tools, mappings, metrics, data, cases, permissions, and graders. Obtain explicit execution and spending decisions before scoring.
7. **On drift or lost evidence**, suspend affected work immediately, preserve attempts and costs, and report the impact. Stop on unauthorized access, transport faults, or unreconciled usage. Obtain approval for changes and revalidate before a revised run. Independently audit the saved traces and results before reporting. Keep redacted evidence under separate versioned local paths.

## Model cost estimates

Use [OpenAI standard short-context pricing](https://developers.openai.com/api/docs/pricing/) for GPT-6 Luna. Budget $0.10 per million uncached input tokens and $0.50 per million output tokens. Include repeated context, tool results, and billable reasoning tokens across the full conversation. These are planning scenarios without cache savings. The high-use scenario is neither a ceiling nor a confidence bound.

| Assumption per conversation | Aggregate input | Aggregate output |   Cost |
| --------------------------- | --------------: | ---------------: | -----: |
| Planning                    |          30,000 |            2,000 | $0.004 |
| Longer traces               |          75,000 |            5,000 | $0.010 |

Apply the same assumptions to each configuration until preflight provides evidence about differences. Ontology text, returned rows, and metric calls may change token usage in either direction. The estimates do not predict equal measured cost.

| Configuration                          | Scored runs | Scoring · planning | Scoring · longer | Preflight runs | Combined · planning | Combined · longer |
| -------------------------------------- | ----------: | -----------------: | ---------------: | -------------: | ------------------: | ----------------: |
| A · SQL                                |          90 |              $0.36 |            $0.90 |              1 |              $0.364 |            $0.910 |
| B · SQL + ontology                     |          90 |              $0.36 |            $0.90 |              1 |              $0.364 |            $0.910 |
| C · SPARQL + ontology                  |          90 |              $0.36 |            $0.90 |              1 |              $0.364 |            $0.910 |
| D · SPARQL + ontology + semantic layer |          90 |              $0.36 |            $0.90 |              1 |              $0.364 |            $0.910 |
| E · SQL + ontology + semantic layer    |          90 |              $0.36 |            $0.90 |              1 |              $0.364 |            $0.910 |
| **Total**                              |     **450** |          **$1.80** |        **$4.50** |          **5** |           **$1.82** |         **$4.55** |

The five preflight conversations alone cost an estimated **$0.02 or $0.05**. Compared with Draft 1, D and E add 180 scored and two unscored conversations, an estimated **$0.728 or $1.82** including those demonstrations.

No paid model use is planned for development, fixture generation, grading, or independent review. These estimates exclude engineering time, compute infrastructure, additional runs, and pricing changes. Recheck rates and per-configuration token assumptions before each paid phase. A single demonstration per configuration does not establish typical usage. Establish separate approved caps, reserve the maximum charge before each request, reconcile actual usage including incomplete calls, and pause before exceeding authorization.

## Review decisions

| Decision                                                                                                                     | Status                                |
| ---------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- |
| Draft 2 design, five-source reference, shared identity lookup, metric boundary, translation feasibility, and proposed limits | Pending user review                   |
| Implementation                                                                                                               | Awaiting explicit design approval     |
| Preflight and spending limit                                                                                                 | No authorization                      |
| Independent review and preflight findings                                                                                    | No implementation or checks performed |
| Scored execution and spending limit                                                                                          | No authorization                      |
