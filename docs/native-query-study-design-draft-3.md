# Study 4 · What do an ontology and a semantic layer add to a financial AI agent?

**Draft 3 · December 19, 2026 · For review only**

**Decision.** Which capabilities justify adding to an agent that can already write native queries across five independent databases? Compare A, B, and E using the same query interfaces. [SPARQL and virtual knowledge graphs](sparql-follow-up.md) are reserved for a separate experiment with no work or cost allocated here.

**Proposed workload** — 270 scored conversations and three unscored demonstrations. **Estimated API cost including demonstrations** — $1.092 under planning assumptions or $2.73 with longer traces. No implementation, preflight, execution, or spend is authorized.

The original letters allow comparison with [Draft 2](five-way-production-design.md). [Draft 1](three-way-production-design.md) also remains unchanged. Studies 1–3 used prepared data. Their scores cannot serve as a native five-source baseline.

## Three configurations

“SQL” is shorthand for each SQL engine's own dialect plus MongoDB's native query interface. All three agents can discover schemas, issue read-only queries, inspect results, correct mistakes, combine returned records, and perform calculations.

| ID  | Configuration                   | What the agent receives                                                                                                              |
| --- | ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| A   | SQL                             | Native source documentation, the existing company-ID lookup, and general query and arithmetic tools                                  |
| B   | SQL + ontology                  | Everything in A, plus business concepts, relationship directions, inference rules, and mappings from those concepts to source fields |
| E   | SQL + ontology + semantic layer | Everything in B, plus a versioned library of callable financial measures                                                             |

### Where OWL fits

The current app uses the Web Ontology Language (OWL). Its [financial ontology](../esi/finance.ttl) declares classes and relationships, including the rule that control is transitive. If Meridian controls a subsidiary and that subsidiary controls another company, the rule puts the second company within Meridian's control. The [graph builder](../esi/semantic.py) applies selected rules in Python with RDFLib, including indirect control and class inheritance. It does not run a general-purpose OWL reasoner.

For B and E, the proposal is to derive the same relationship guidance from the existing OWL definitions and supply the same separately documented source mappings. Show the agent the rules and require it to retrieve the supporting records through native queries. A receives no ontology guidance. Freeze and audit the exact definitions and mappings exposed to each configuration. This tests the value of OWL-derived guidance plus mappings. It does not test an automated OWL reasoner. E alone also gets executable financial measures.

### Comparisons and hypotheses

| Comparison | Prediction                                                                                       | What the comparison can establish                                                         |
| ---------- | ------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------- |
| **B − A**  | Fewer wrong relationships, missing companies, and incorrect joins produce more supported answers | Incremental effect of the ontology **and source mappings together**                       |
| **E − B**  | Fewer calculation, duplication, and currency errors produce more supported answers               | Incremental effect of access to governed calculations when ontology guidance is available |
| **E − A**  | The two additions together improve end-to-end accuracy                                           | Overall effect of the complete configuration relative to A                                |

The first two comparisons are primary. The third summarizes the total effect. Report regressions, ties, extra cost, and uncertainty. No configuration tests a semantic layer in isolation, separates the ontology from its mappings, or compares query languages. Because the proposed baseline retains the app's ID lookup, conclusions apply after identity matching.

## Reference architecture and proposed changes

The reference is the [live enterprise demo](../demo/agent.py) using the synthetic bank. No external production deployment has been verified. Its [agent](../esi/agent.py) calls predefined tools. The [application](../esi/enterprise/report.py) looks up company identities, retrieves records on demand, builds a group-specific graph, and [calculates the report](../esi/semantic.py).

```mermaid
flowchart TB
    R["Reference · live demo"] --> RT["Application selects records for a predefined report"]
    A["A · source documentation"] --> N["Agent writes native queries"]
    B["B · A plus ontology and mappings"] --> N
    E["E · B plus governed measures"] --> N
    RT --> S["Source connectors, permissions and ID lookup"]
    N --> S
    S --> K[("KYC · MongoDB")]
    S --> P[("Core · PostgreSQL")]
    S --> L[("Lending · MySQL")]
    S --> T[("Trading · ClickHouse")]
    S --> F[("Risk · separate PostgreSQL")]
    K & P & L & T & F --> X["Records and source IDs for this request"]
    X --> RR["Reference · group graph and report"]
    X --> AB["A and B · agent calculations"]
    X --> EE["E · agent calculations and optional governed measures"]
```

The [connectors](../esi/enterprise/store.py) read from five separate stores. The existing [SQLite identity index](../esi/enterprise/resolve.py) records which local IDs refer to the same company. Keep the index separate from financial data. Preserve the seeded December 31, 2025 state, permissions, timestamps, local identifiers, and native schemas. Verify source versions before and after the study.

Use only records retrieved for the current conversation. Allow transient joins. Prohibit merged financial databases, preloaded financial graphs, precomputed group memberships, cached answers across runs, and fixture fallbacks. No customer systems are in scope.

### Decisions awaiting review

| Proposed choice                                                                                             | Reason, alternative, and effect                                                                                                                                                                                                                          |
| ----------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Retain the same identity lookup for A, B, and E                                                             | Preserves the application's matching behavior. Removing it from all three would also test raw identity reconciliation. The lookup must expose no financial aggregates or ownership paths.                                                                |
| Replace the predefined exposure and projection tools with agent-written queries in the experimental harness | Tests questions beyond a fixed report. Keeping those tools would measure report selection. Preserve the real Responses API loop and access policies. The live demo itself remains unchanged.                                                             |
| Give the ontology and source mappings to B and E only                                                       | A retains the information needed to solve each task from native documentation and common policy assumptions. Giving A the mapping guide would remove part of the intended comparison. B and E receive the same definitions, with no precomputed answers. |
| Offer executable measures only to E                                                                         | E can calculate over records already retrieved. Its metric library cannot read the databases independently, choose companies from the question, or return a complete report. A and B retain general arithmetic and native aggregation.                   |
| Increase the demo's eight model responses to 24 in each configuration                                       | Allows discovery and correction across multiple systems. Keeping eight would test the existing loop limit. Log actual use and any limit reached.                                                                                                         |

**Example.** For a question about unused borrowing capacity across controlled subsidiaries, all three agents must identify the group, find eligible facilities, and retrieve matching balances. B and E can consult the relationship and field mappings. E can also invoke a governed calculation that subtracts drawn balances from commitments at the facility level. It must still supply evidence for the facilities it included.

Proposed measures cover drawn balances, unused commitments, derivative exposure, active guarantees, gross commitment exposure, and limit excess. Use the demo's conversion, date, rounding, and missing-data rules. State any necessary policy assumptions equally in the question for all three. Independently compute the grading key. Freeze mappings, measures, and tools before selecting held-out cases. No question-specific reports, templates, business rules, or developer-written queries may be added after that freeze. The agent can generate and revise queries throughout the conversation.

## Workload and evaluation

| Question family               | Distinct questions | Runs per configuration | Runs across A, B, E |
| ----------------------------- | -----------------: | ---------------------: | ------------------: |
| New cross-domain combinations |                 18 |                     54 |                 162 |
| Simpler controls              |                  6 |                     18 |                  54 |
| Information unavailable       |                  3 |                      9 |                  27 |
| Access denied                 |                  3 |                      9 |                  27 |
| **Scored total**              |             **30** |                 **90** |             **270** |

Use GPT-6 Luna at low reasoning effort. Give each configuration three fresh conversations per question. Randomize question order with a recorded seed and rotate A, B, and E so each goes first once per question. Keep roles, source state, common instructions, and evidence requirements fixed. Exclude the demonstration question from scoring.

Include relationship traversal, cross-domain discovery, and calculations involving overlapping records, currencies, or reporting dates. Label the required capabilities before scoring. Include scored questions that genuinely require all five sources. Allow narrower questions to use fewer. Keep source expectations and reference answers private.

**Proposed execution limits.** Allow batched reads, 100-row pages with continuation, 30 seconds per native statement, and five minutes per conversation. No silent truncation. Allow native SQL joins, aggregates, and recursion where supported, plus MongoDB find and aggregation. Block writes and external endpoints. Model corrections count toward the 24 responses. No automatic paid retries.

**Primary outcome.** For each configuration, report the share of 54 cross-domain attempts with a correct answer, correct underlying entities and instruments, and supporting source evidence. Require equivalent evidence for native aggregates and library calculations. Accept equivalent valid query paths. Retain timeouts and model errors in the denominator. Report controls separately.

- Pair by question and repetition. Report percentage-point differences, wins, losses, ties, and exploratory 95% intervals resampling the 18 distinct questions with all their repetitions and configurations together. A small pilot cannot establish equivalence.
- Report relationship and calculation errors separately. Include every assigned E run even when it skips the metric library. Report actual usage, missed opportunities, and misuse separately.
- Measure latency from question receipt through final submission, including retries within the loop. Record source reads, model requests, query and tool calls, tokens, and cost per successful answer including failed work. Separate setup, preflight, and scoring costs.

## Model cost estimates

Use the [OpenAI standard short-context prices](https://developers.openai.com/api/docs/pricing/) for GPT-6 Luna, $0.10 per million uncached input tokens and $0.50 per million output tokens. Count aggregate usage over every request in a conversation, including repeated context, tool results, and billable reasoning tokens. Assume no cache savings.

| Scenario      | Input tokens | Output tokens | Per conversation |
| ------------- | -----------: | ------------: | ---------------: |
| Planning      |       30,000 |         2,000 |           $0.004 |
| Longer traces |       75,000 |         5,000 |           $0.010 |

| Configuration or phase              | Conversations |   Planning | Longer traces |
| ----------------------------------- | ------------: | ---------: | ------------: |
| A · SQL                             |            90 |      $0.36 |         $0.90 |
| B · SQL + ontology                  |            90 |      $0.36 |         $0.90 |
| E · SQL + ontology + semantic layer |            90 |      $0.36 |         $0.90 |
| **Scoring**                         |       **270** |  **$1.08** |     **$2.70** |
| Unscored demonstrations             |             3 |     $0.012 |        $0.030 |
| **Total including demonstrations**  |       **273** | **$1.092** |    **$2.730** |

Compared with Draft 2, deferring C and D removes 180 scored runs and two demonstrations, reducing projected model spend by **40%** under both scenarios. Cost per configuration including its demonstration is $0.364 or $0.910. Use equal assumptions until preflight gives evidence about differences in prompt length, query attempts, and results. Three demonstrations cannot establish typical usage.

These estimates are planning scenarios, not spending limits. They exclude engineering time, infrastructure, additional runs, and rate changes. No paid model use is planned for development, test data, grading, or independent review. Refresh prices and estimates before each paid phase. Obtain separate caps, reserve the maximum charge before each request, reconcile usage including incomplete calls, and pause before exceeding authorization.

## Approval and evidence requirements

1. **Design review pending.** Record explicit approval for Draft 3 and its differences from the reference before implementation. Preserve earlier drafts and all existing study artifacts.
2. **After approved implementation**, obtain independent review of baseline fairness, answer keys, feasible query paths, permissions, tool boundaries, and data leakage. Use an authorized reviewer or seek approval for an alternative.
3. **After separate preflight spending approval**, demonstrate the same unscored question in A, B, and E. Ask which Meridian entities contribute to group credit usage, the drawn and unused breakdown, and whether the group exceeds its limit. The breakdown requires core balances even if commitments alone could establish the total.
4. **Show expected versus observed evidence.** Include actual queries, redacted results, KYC control paths, core balances, lending facilities and guarantees, trading marks and FX, and risk limits. Show how each source contributes. Log ontology access for B and E and measure inputs, outputs, and IDs for E. If E skips the library, show that outcome and verify the component offline.
5. **Test enforcement.** Simulate a missing connector without changing the stores. Verify the checks reject substituted data, a missing required read, a forbidden tool, and untraceable measures. A connection or unused query cannot prove contribution.
6. **Before scoring**, present findings, discrepancies, updated estimates, and fingerprints of code, data, prompts, mappings, metrics, cases, tools, permissions, limits, and graders. Obtain separate execution and spending decisions. No prior study approvals carry over.
7. **Stop on drift**, unauthorized access, transport faults, evidence loss, or unreconciled usage. Notify the user immediately, retain failed attempts and costs, and obtain approval for any amendments. Revalidate before a revised run. Independently audit traces and results before reporting. Keep redacted evidence in fresh versioned directories.

**Current status** — design review only. No build, paid calls, demonstrations, or scored runs have been approved or performed for this draft.
