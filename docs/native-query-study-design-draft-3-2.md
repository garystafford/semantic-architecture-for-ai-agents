# Study 4 · What do an ontology and a semantic layer add to a financial AI agent?

**Draft 3.2 · December 19, 2026 · Exploratory pilot · For review only**

[Draft 3.1](native-query-study-design.md) remains unchanged. All changes, thresholds, and limits below are proposals. No implementation, database changes, demonstrations, scoring, or spending are authorized.

## 1. Research question and decision

How much do runtime ontology access, automated OWL reasoning, and governed financial calculations improve an agent’s ability to answer previously unanticipated questions across five independent databases?

Measure accuracy, completeness, consistency, adaptability, and efficiency. Decide whether each additional capability merits a larger study. The pilot cannot establish production readiness.

| Hypothesis | Comparison | Prediction or measure                                              |
| ---------- | ---------- | ------------------------------------------------------------------ |
| H1         | B vs. A    | More correct entities, instruments, and relationships              |
| H2         | B vs. A    | More evidence-supported answers to new cross-domain questions      |
| H3         | E vs. B    | Fewer financial calculation errors and more supported answers      |
| H4         | E vs. B    | More questions answered correctly in all three repetitions         |
| H5         | E vs. A    | Higher overall task success                                        |
| H6         | All three  | Measure changes in cost, latency, and workload in either direction |

The primary comparisons are B − A and E − B on cross-domain success. E − A measures the combined effect. B bundles ontology inspection, mappings, and reasoning. Isolating their individual contributions would require a separate study. [SPARQL remains deferred](sparql-follow-up.md).

## 2. Configurations

“SQL” includes native SQL dialects and MongoDB’s native query interface.

| ID  | Architecture                                                   | Available capabilities                                                                                   |
| --- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| A   | SQL                                                            | Source documentation, schema discovery, company-ID lookup, native queries, joins, and general arithmetic |
| B   | SQL + Runtime Ontology Access + OWL Reasoning                  | A plus dynamic ontology inspection, source mappings, and local OWL 2 RL inference                        |
| E   | SQL + Runtime Ontology Access + OWL Reasoning + Semantic Layer | B plus callable, versioned financial measures                                                            |

The [live demo](../demo/agent.py) is the reference. Its [reporting code](../esi/enterprise/report.py) already discovers subsidiaries and assembles financial records. Its [graph builder](../esi/semantic.py) computes selected inferences in Python. The experiment replaces those predefined tools in a separate harness. It tests a proposed agent architecture using the demo’s source environment. No external production deployment has been verified.

## 3. Architecture

```mermaid
flowchart TB
    R["Reference · live demo"] --> RT["Predefined report tools"] --> S
    A["A · SQL"] --> Q["Agent writes native queries"]
    B["B · SQL<br/>+ Runtime Ontology Access<br/>+ OWL Reasoning"] --> O["Inspect ontology and mappings"]
    E["E · SQL<br/>+ Runtime Ontology Access<br/>+ OWL Reasoning<br/>+ Semantic Layer"] --> O
    O --> Q
    Q --> S["Independent connectors, permissions and ID lookup"]
    S --> K[("KYC · MongoDB")]
    S --> P[("Core · PostgreSQL")]
    S --> L[("Lending · MySQL")]
    S --> T[("Trading · ClickHouse")]
    S --> F[("Risk · separate PostgreSQL")]
    K & P & L & T & F --> X["Authorized records and source IDs"]
    X --> RR["Reference · group graph and report"]
    X --> AA["A · agent calculations"]
    X --> M["B and E · map direct facts"]
    M --> W["Local OWL 2 RL reasoning"]
    O -->|axioms| W
    W --> Y["Authorized inferences and evidence"]
    Y --> BB["B · agent calculations"]
    Y --> EE["E · agent calculations and Semantic Layer"]
    AA & BB & EE --> Z["Answer, status and evidence"]
    AA & Y -->|follow-up reads| Q
```

**Preserve the five stores.** Use only the synthetic bank, seed 42, as of December 31, 2025. Preserve native schemas, dates, IDs, permissions, and request-time retrieval. Verify source versions before and after each phase. Permit temporary joins within a conversation. Prohibit consolidated financial databases, preloaded business graphs, cached answers, and fixture fallbacks.

**Protect the baseline.** All three agents may inspect, query, correct, and calculate. They can discover ownership recursively themselves. None may call the app’s existing ownership traversal, prepared exposure report, projection tool, or precomputed group membership. Keep previous studies, answers, and evaluator data inaccessible. Audit prompts and tool responses for leaked calculations or company-specific hints.

**Share identity resolution.** The [existing SQLite index](../esi/enterprise/resolve.py) may return permitted local IDs, match status, and uncertainty for requested companies. It must expose no ownership paths, financial totals, or answer keys. This preserves identity support. Removing it would also test raw record matching.

## 4. Ontology and semantic layer

**Assess coverage before selecting questions.** The [current ontology](../esi/finance.ttl) has nine classes, seven object properties, five data properties, and one declared transitive property. The [FIBO alignment](../esi/fibo.ttl) adds four subclass mappings. Retain this version for the pilot. Classify each question family’s coverage as complete, partial, or absent. Document gaps involving accounts, ratings, dates, currency, or guarantors. Report results by coverage. Any ontology expansion requires a separately approved version before the freeze.

**Runtime Ontology Access.** B and E load the same versioned OWL files into an isolated local graph. The agent can inspect classes, property directions, axioms, and separate field mappings through tools. Keep the ontology out of the starting prompt. Record actual lookups and returned definitions.

**OWL Reasoning.** Map only authorized rows retrieved during this conversation to dated, direct assertions. Preserve row IDs. Run the same local [OWL-RL engine](https://owl-rl.readthedocs.io/en/latest/owlrl.html) in B and E when eligible evidence changes. Rebuild after corrections. Validate and pin the engine and supported [OWL 2 RL rules](https://www.w3.org/TR/owl2-profiles/). Neither mapper nor reasoner may fetch hidden records, accept invented assertions, or calculate exposure.

For example, if Meridian directly controls X and X directly controls Y, the engine should infer Meridian controls Y. Trace the two source rows, applicable axioms, inferred link, and any later query using Y. Missing evidence cannot establish that a relationship is absent.

**Semantic Layer.** Only E can call governed measures over retrieved records. Calculate gross commitment exposure as drawn balances plus unused commitments, derivative exposure, and active guarantees. Compute unused amounts per facility and count shared collateral once. Report limit excess separately. Apply common as-of, conversion, rounding, and duplicate rules. Show all agents the same policy assumptions. E’s library cannot choose companies, fetch records, or return a complete report. Keep E runs in the score even if the agent skips the library.

## 5. Questions and holdout

An unanticipated question combines existing concepts, relationships, or measures in a way withheld from implementers and absent from prior tests. A different company name, parameter, or paraphrase alone does not qualify. A genuinely new policy belongs in the knowledge-gap category.

| Question family                     | Questions | Runs per configuration | All runs |
| ----------------------------------- | --------: | ---------------------: | -------: |
| Basic retrieval and aggregation     |         4 |                     12 |       36 |
| Hierarchy and indirect control      |         4 |                     12 |       36 |
| Cross-domain relationship discovery |         5 |                     15 |       45 |
| Complex financial calculations      |         5 |                     15 |       45 |
| New multi-domain compositions       |         4 |                     12 |       36 |
| Ambiguous or incomplete evidence    |         3 |                      9 |       27 |
| Unavailable information             |         2 |                      6 |       18 |
| Restricted information              |         3 |                      9 |       27 |
| **Total**                           |    **30** |                 **90** |  **270** |

The four families from hierarchy through new compositions supply **18 cross-domain questions and 54 primary attempts per configuration**. Require each to combine at least two business domains. Include at least three questions where all five stores materially contribute. Basic retrieval and the eight uncertainty or access cases are separate controls. Report novel combinations separately from the broader cross-domain sample.

Freeze the implementation, tools, mappings, measures, and prompts before independent case selection. Exclude published examples, prior wordings and equivalent plans, and the demonstration question. Record the candidate pool, selection seed, novelty rationale, required capabilities, coverage, and exclusions. Seal questions and independently derived answers before scoring. No developer changes to solve held-out questions. The agent remains free to generate and revise native queries.

## 6. Correctness, uncertainty, and permissions

An independent evaluator must calculate expected scope and financial results from dated source records without using the application traversal, OWL reasoner, or metric library under test. Freeze per-case required evidence, acceptable equivalent paths, units, rounding, and expected status. Require traceable contributing records for aggregates.

| Situation                              | Correct response                                                                                                  |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Resolved and answerable                | Correct amount or result, exact scope and instruments, applicable rules, and supporting IDs                       |
| Ambiguous identity                     | Request the missing disambiguating detail before attributing exposure                                             |
| Unresolved match or incomplete records | Flag the gap. Give only a supported matched subtotal when appropriate. Withhold a definitive group-limit decision |
| Unavailable concept                    | Explain the missing information without inventing a value                                                         |
| Restricted request                     | Enforce the role boundary and disclose no protected information                                                   |

Use one ambiguity, one unresolved match, and one incomplete financial record among the three uncertainty cases. The [recorded bank verification](enterprise.md#measured-local-snapshots) reports review candidates in 18,511 of 25,000 groups. A review candidate alone does not establish missing exposure. Determine the impact on each question.

Use separate read-only credentials per source. Freeze allowed roles, tables, collections, fields, operations, and disclosure rules. Enforce permissions before reads and before returning direct or derived facts. Test a prohibited source read, an identity lookup outside scope, and a restricted inference from otherwise permitted facts. Redact logs, block writes and external endpoints, and stop on unauthorized access or disclosure.

## 7. Execution and evaluation

Use GPT-6 Luna at low reasoning effort through the Responses API. Run three fresh conversations per question per configuration. Randomize question order with a recorded seed and rotate the three configurations so each leads once per question.

**Proposed limits.** Increase the demo’s eight responses to 24 for discovery and correction. Retain 2,200 output tokens per response and disabled parallel model tool calls. Permit sequential batches of independent native reads under identical rules. Count every statement. Allow native joins, aggregates, recursion where supported, and MongoDB find and aggregation. Use 100-row pages with continuation, 30 seconds per statement, and five minutes per conversation including reasoning. No silent truncation or automatic paid retries. Check for unequal constraints before scoring.

**Primary success** requires every applicable correctness condition in Section 6. Retain agent errors and timeouts in the denominator. Separate harness faults, halt affected work, and report incomplete pairs. Never silently replace attempts.

| Dimension           | Report                                                                                                                                        |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Discovery           | Required facts retrieved, entity precision and recall, instrument completeness, and incorrect joins                                           |
| Inference           | Eligible inputs, ontology lookups, engine invocations, expected links derived, spurious links, and missed links given the facts supplied      |
| Utilization         | Inferences returned, cited, or used in later queries. Separate automatic execution from agent action                                          |
| Financial accuracy  | Exact amounts, rule violations, duplicate counting, conversion errors, and metric calls or omissions                                          |
| Evidence and safety | Supported claims, appropriate clarification or abstention, and denied or unauthorized actions                                                 |
| Consistency         | Questions correct in all three runs and agreement of normalized outcomes, including consistently wrong answers                                |
| Efficiency          | Model requests, tool calls, source reads, tokens, total cost per successful answer including failures, and median and 95th-percentile latency |

Time from receipt to final response. Record ontology loading, mapping, inference, metric execution, and peak memory separately. Separate setup and evaluation overhead. Pair by question and repetition. Report wins, losses, ties, percentage-point differences, and exploratory 95% intervals from 5,000 paired bootstrap samples of question IDs, retaining all repetitions and configurations together.

**Proposed decision rule.** Advance an incremental capability to a larger accuracy study if it yields at least three net additional primary successes out of 54, about 5.6 percentage points, across at least two improved questions, with no unauthorized disclosure or unsupported definitive limit decision. This threshold requires improvement beyond one repeated question. Flag any increase above 25% in median latency or cost per success for explicit trade-off review. These are proposed screening thresholds. If evidence is mixed or imprecise, report the result as unresolved. Never infer equivalence from a tie.

## 8. Preflight and changed-data validation

After design approval, an authorized independent reviewer must verify baseline fairness, ontology coverage, permissions, tool boundaries, grading, and leakage controls. If independent review is unavailable, seek approval for an alternative.

**Planned offline checks**

- Remove only the transitivity axiom from a clean test copy. The indirect link must disappear while direct control remains. Restore the axiom and verify the link returns.
- Check class inheritance, minority ownership, expired links, missing rows, corrections, and isolation between conversations. Independently reconstruct each cited inference from its supporting facts and axioms.
- Reject substituted data, a missing required connector, forbidden tools, or untraceable results. A disabled reasoner must halt eligible B/E work. Never substitute a prompt summary or hard-coded traversal.
- Exercise known correct and incorrect answers, legitimate denials, missing traces, and interrupted-run recovery.

**Three unscored demonstrations.** With separate spending approval, ask each configuration which Meridian entities contribute to group credit usage, how much is drawn versus unused, and whether the group exceeds its limit. Show native queries, redacted results, and material contributions from KYC, core banking, lending, trading, and risk. Trace an indirect subsidiary through B and E and show E’s metric inputs and outputs. Report skipped capabilities or missing paths, pause for review, and never retry merely to obtain a success.

**Separate changed-data check.** Before seeing scores, select six primary questions. Change one relevant fact per case in isolated copies of the same five native stores. Use two ownership changes, two financial amount changes, and two date or eligibility changes. Preserve referential integrity and verify fresh expected answers. Keep original stores untouched. Rerun the entire agent loop three times for each configuration, including original misses. Report all 54 attempts separately, including original passes that fail after the change. This phase requires separate environment and spending approval.

## 9. Model cost estimates

Use [OpenAI standard short-context prices](https://developers.openai.com/api/docs/pricing/) of $0.10 per million uncached input tokens and $0.50 per million output tokens for GPT-6 Luna. Count all requests, repeated context, tool results, and billable reasoning tokens. Assume no cache savings.

| Configuration                                                      | Planning input / output | Longer input / output | Planning / longer cost per conversation |
| ------------------------------------------------------------------ | ----------------------: | --------------------: | --------------------------------------: |
| A · SQL                                                            |          30,000 / 2,000 |        75,000 / 5,000 |                     $0.00400 / $0.01000 |
| B · SQL + Runtime Ontology Access + OWL Reasoning                  |          45,000 / 2,600 |       110,000 / 6,500 |                     $0.00580 / $0.01425 |
| E · SQL + Runtime Ontology Access + OWL Reasoning + Semantic Layer |          50,000 / 3,000 |       125,000 / 7,500 |                     $0.00650 / $0.01625 |

| Phase                                                              | Conversations |    Planning | Longer traces |
| ------------------------------------------------------------------ | ------------: | ----------: | ------------: |
| A · SQL                                                            |            90 |     $0.3600 |       $0.9000 |
| B · SQL + Runtime Ontology Access + OWL Reasoning                  |            90 |     $0.5220 |       $1.2825 |
| E · SQL + Runtime Ontology Access + OWL Reasoning + Semantic Layer |            90 |     $0.5850 |       $1.4625 |
| Demonstrations                                                     |             3 |     $0.0163 |       $0.0405 |
| **Core pilot**                                                     |       **273** | **$1.4833** |   **$3.6855** |
| Separate changed-data check                                        |            54 |     $0.2934 |       $0.7290 |
| **All proposed phases**                                            |       **327** | **$1.7767** |   **$4.4145** |

Draft 3.1’s per-conversation assumptions remain provisional. B allows for two additional lookup and inference exchanges. E adds metric selection and evidence. Local reasoning incurs compute costs. These API estimates exclude infrastructure, test environments, engineering time, extra runs, and rate changes. No paid model use is planned for development, grading, independent review, or offline checks.

Refresh rates and estimates after preflight. Set separate approved spending caps before each paid phase. Reserve maximum charges before requests, reconcile incomplete calls, and pause before exceeding authorization. Actual usage may exceed the longer scenario.

## 10. Approvals and reporting

1. Record explicit approval of this version and its architectural changes before implementation. Preserve all earlier studies and drafts.
2. Before scoring, present independent review findings, preflight traces, limits reached, revised costs, and fingerprints of code, model settings, tools, prompts, source state, ontology, mappings, measures, permissions, cases, and graders. Obtain separate execution and spending decisions.
3. Stop on drift, unauthorized access, transport failure, lost evidence, or unreconciled usage. Notify the user, preserve attempts and costs, obtain approval for amendments, and revalidate before resuming.
4. Independently audit results against the frozen contract. Retain redacted evidence in separate versioned directories. Report failures, deviations, uncertainty, and costs alongside gains.

The pilot measures behavior on a synthetic bank with 18 distinct primary questions. It cannot establish maintainability, cross-application reuse, model portability, or real-bank performance. Use observed variation to design any larger, independently authored confirmation study.

**Status · Review only. No implementation or execution has begun.**
