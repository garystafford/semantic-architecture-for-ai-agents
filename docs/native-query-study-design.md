# Study 4 · What do an ontology and a semantic layer add to a financial AI agent?

**Draft 3 · Revision 3.1 · December 19, 2026 · For review only**

**Change from [the original Draft 3](native-query-study-design-draft-3.md).** A uses SQL. B and E add two distinct capabilities. Runtime Ontology Access lets the agent inspect the ontology during a conversation. OWL Reasoning lets a local rule engine infer new facts from the retrieved records. E also adds a Semantic Layer for executable financial measures. This revision is a proposal. No implementation or testing has started.

**Decision.** Which capabilities justify adding to an agent that can already write native queries across five independent databases? Compare A, B, and E using the same query interfaces. [SPARQL and virtual knowledge graphs](sparql-follow-up.md) are reserved for a separate experiment with no work or cost allocated here.

**Proposed workload** — 270 scored conversations and three unscored demonstrations. **Estimated API cost including demonstrations** — about **$1.48** under planning assumptions or **$3.69** with longer traces. No implementation, preflight, execution, or spend is authorized.

The original letters allow comparison with [Draft 2](five-way-production-design.md). [Draft 1](three-way-production-design.md) also remains unchanged. Studies 1–3 used prepared data. Their scores cannot serve as a native five-source baseline.

## Three configurations

“SQL” is shorthand for each SQL engine's own dialect plus MongoDB's native query interface. All three agents can discover schemas, issue read-only queries, inspect results, correct mistakes, combine returned records, and perform calculations.

| ID  | Configuration                                                  | What the agent receives                                                                             |
| --- | -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| A   | SQL                                                            | Native source documentation, the existing company-ID lookup, and general query and arithmetic tools |
| B   | SQL + Runtime Ontology Access + OWL Reasoning                  | A plus dynamic ontology lookup, source mappings, and OWL 2 RL reasoning on retrieved facts          |
| E   | SQL + Runtime Ontology Access + OWL Reasoning + Semantic Layer | Everything in B, plus a versioned library of callable financial measures                            |

## Runtime Ontology Access and OWL Reasoning in B and E

**Current implementation.** The [financial ontology](../esi/finance.ttl) declares the vocabulary and axioms. The [local FIBO alignment](../esi/fibo.ttl) adds four subclass mappings. The [demo](../esi/semantic.py) currently implements selected inferences in Python. Its existing traversal cannot stand in for an OWL reasoner in this experiment.

**Proposed intervention.** Use an RDFLib graph and a local [OWL-RL rule engine](https://owl-rl.readthedocs.io/en/latest/owlrl.html) for the [OWL 2 RL rules](https://www.w3.org/TR/owl2-profiles/) relevant to the bank. This is a proposal for a rule-based OWL profile. Full OWL 2 DL reasoning is outside scope. Validate compatibility and pin the exact engine, rule configuration, ontology files, and mappings before evaluation. No additional model or network service is proposed.

| Stage                      | Required behavior in B and E                                                                                                                                                                                                                                                               | Evidence to retain                                                                                                                                                                                     |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1. Runtime Ontology Access | Load the versioned OWL files into a local graph isolated to this conversation. Keep the files out of the starting prompt. The agent can list terms and dynamically inspect classes, property direction, domain, range, superclasses, and axioms. It can request field mappings separately. | Record actual lookup requests, the returned axioms, file hashes, and mapping version. A static prompt summary cannot satisfy this requirement.                                                         |
| 2. Retrieve source facts   | The agent writes native read-only queries. It obtains authorized, dated records with stable source IDs and can follow up when a link or financial record is missing.                                                                                                                       | Record native requests, parameters, source operations, and returned record IDs, with sensitive data redacted.                                                                                          |
| 3. Map eligible evidence   | Map only verified rows from this conversation to direct RDF assertions. Keep source IDs and effective dates. Apply the common as-of policy before inference. Never accept invented model triples, precomputed descendants, or a prior report as evidence.                                  | Link each assertion to a native result, its row IDs, the mapping used, and the date filter. Keep unmatched or ambiguous identities visible.                                                            |
| 4. OWL Reasoning           | Automatically run the same rule engine in B and E when eligible evidence changes. Rebuild from the current asserted facts if a correction removes or replaces evidence. Return relevant inferred facts to the agent and allow follow-up inspection.                                        | Record the reasoner invocation, version, elapsed time, and asserted versus newly inferred facts. For each business inference used, retain a checkable derivation linking axioms and source assertions. |
| 5. Use the result          | The agent can take inferred IDs into further native reads or cite them in its answer. E can also pass supported records to the metric library.                                                                                                                                             | Link inferred facts to subsequent queries, metric inputs, and the submitted evidence. Report separately what was inferred, returned, and actually used.                                                |

The runtime should expose ontology inspection and inference results through tools. For each authorized B/E query returning mappable records, the integration must read the relevant OWL declarations and execute inference, even when the agent requests no extra explanation. Record automatic processing separately from agent-initiated lookups. A denial, empty result, or unrelated task may yield no eligible facts. Never manufacture reads or require a novel inference on every question. If the agent skips needed reads or ignores valid inferences, keep that outcome. If the runtime skips required processing, classify it as a harness fault and stop for review.

**A concrete example.** Suppose two active KYC rows say that Meridian directly controls Company X and X directly controls Company Y. The mapper asserts only those direct links. The ontology declares `controlsDirectly` a subproperty of `controls`, and `controls` transitive. The reasoner should infer that Meridian controls Y. The agent can then look up Y's local borrower ID and retrieve its facilities. E can apply the unused-commitment measure to those facilities. A can reach the same answer using ordinary queries and its own reasoning.

**Boundaries.** Inference can only use supplied evidence. An absent control link does not prove lack of control. Check source coverage before asserting a complete group total. Distinguish incomplete evidence from a verified zero. Minority ownership alone supplies no control inference. The shared identity service handles matching. Date selection, record completeness, duplicate handling, and financial aggregation are separate from OWL entailment. Keep B and E identical through the reasoning stage. Neither the mapper nor the reasoner may issue hidden database reads, classify companies from a question, or compute financial answers.

### Comparisons and hypotheses

| Comparison | Prediction                                                                                       | What the comparison can establish                                                                 |
| ---------- | ------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| **B − A**  | Fewer wrong relationships, missing companies, and incorrect joins produce more supported answers | Combined effect of Runtime Ontology Access, source mappings, and OWL Reasoning                    |
| **E − B**  | Fewer calculation, duplication, and currency errors produce more supported answers               | Effect of adding the Semantic Layer while keeping Runtime Ontology Access and OWL Reasoning fixed |
| **E − A**  | The two additions together improve end-to-end accuracy                                           | Overall effect of the complete configuration relative to A                                        |

The first two comparisons are primary. The third summarizes the total effect. Report regressions, ties, extra cost, and uncertainty. No configuration tests a semantic layer in isolation, isolates the reasoner from ontology access and mappings, or compares query languages. Because the proposed baseline retains the app's ID lookup, conclusions apply after identity matching.

## Reference architecture and proposed changes

The reference is the [live enterprise demo](../demo/agent.py) using the synthetic bank. No external production deployment has been verified. Its [agent](../esi/agent.py) calls predefined tools. The [application](../esi/enterprise/report.py) looks up company identities, retrieves records on demand, builds a group-specific graph, and [calculates the report](../esi/semantic.py).

```mermaid
flowchart TB
    R["Reference · live app"] --> RT["Predefined report tools"] --> S
    A["A · SQL"] --> N["Agent writes SQL or MongoDB queries"]
    B["B · SQL<br/>+ Runtime Ontology Access<br/>+ OWL Reasoning"] --> O["Runtime Ontology Access<br/>Inspect axioms and source mappings"]
    E["E · SQL<br/>+ Runtime Ontology Access<br/>+ OWL Reasoning<br/>+ Semantic Layer"] --> O
    O --> N --> S["Independent connectors and common ID lookup"]
    S --> K[("KYC · MongoDB")]
    S --> P[("Core · PostgreSQL")]
    S --> L[("Lending · MySQL")]
    S --> T[("Trading · ClickHouse")]
    S --> F[("Risk · separate PostgreSQL")]
    K & P & L & T & F --> X["Authorized results for this conversation"]
    X --> RR["Reference · group graph and report"]
    X --> AA["A · agent calculations"]
    X --> M["B and E · map rows to direct assertions"]
    M --> W["OWL Reasoning<br/>Local OWL 2 RL engine"]
    O -->|axioms| W
    W --> Y["Agent sees evidence and inferred facts"]
    Y -->|"follow-up query"| N
    Y --> BB["B · agent calculations"]
    Y --> EE["E · agent calculations<br/>and optional Semantic Layer measures"]
```

The [connectors](../esi/enterprise/store.py) read from five separate stores. The existing [SQLite identity index](../esi/enterprise/resolve.py) records which local IDs refer to the same company. Keep the index separate from financial data. Preserve the seeded December 31, 2025 state, permissions, timestamps, local identifiers, and native schemas. Verify source versions before and after the study.

Use only records retrieved for the current conversation. Allow transient joins for all three and a conversation-local RDF graph for B and E. Discard the graph at conversation end, retaining only the required audit evidence. Prohibit merged financial databases, preloaded financial graphs, precomputed group memberships, cached answers across runs, and fixture fallbacks. No customer systems are in scope.

### Decisions awaiting review

| Proposed choice                                                                                             | Reason, alternative, and effect                                                                                                                                                                                                        |
| ----------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Retain the same identity lookup for A, B, and E                                                             | Preserves the application's matching behavior. Removing it from all three would also test raw identity reconciliation. The lookup must expose no financial aggregates or ownership paths.                                              |
| Replace the predefined exposure and projection tools with agent-written queries in the experimental harness | Tests questions beyond a fixed report. Keeping those tools would measure report selection. Preserve the real Responses API loop and access policies. The live demo itself remains unchanged.                                           |
| Provide Runtime Ontology Access and source mappings only to B and E                                         | A retains complete native documentation, general computation, and the common policy assumptions. Giving A the mapping guide would remove part of the intended comparison.                                                              |
| Use a local OWL 2 RL engine for OWL Reasoning on request-specific facts in B and E                          | Tests actual machine inference. The app's Python traversal and the earlier prompt guidance test different mechanisms. Runtime inference introduces CPU, memory, trace, and context costs. No silent fallback to either alternative.    |
| Offer the Semantic Layer and its executable measures only to E                                              | E can calculate over records already retrieved. Its metric library cannot read the databases independently, choose companies from the question, or return a complete report. A and B retain general arithmetic and native aggregation. |
| Increase the demo's eight model responses to 24 in each configuration                                       | Allows discovery and correction across multiple systems. Keeping eight would test the existing loop limit. Log actual use and any limit reached.                                                                                       |

**Example.** For a question about unused borrowing capacity across controlled subsidiaries, all three agents must identify the group, find eligible facilities, and retrieve matching balances. B and E can use inferred control relationships to select subsidiaries. E can also invoke a governed calculation that subtracts drawn balances from commitments at the facility level. It must still supply evidence for the facilities it included.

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

Include relationship traversal, cross-domain discovery, and calculations involving overlapping records, currencies, or reporting dates. Before scoring, label which tasks require multistep relationships, class inheritance, or governed calculations. Include cases where a second-level subsidiary changes the answer, cases involving minority ownership, and cases with no indirect control. Verify that both direct and derived facts affect the selected instruments where expected. Require the independent evaluator to derive membership from raw, dated source links without calling the reasoner or the demo traversal. Include scored questions that genuinely require all five sources. Allow narrower questions to use fewer. Keep source expectations and reference answers private.

**Proposed execution limits.** Allow batched reads, 100-row pages with continuation, 30 seconds per native statement, and five minutes per conversation. No silent truncation. Allow native SQL joins, aggregates, and recursion where supported, plus MongoDB find and aggregation. Block writes and external endpoints. Local ontology processing must fit the same overall deadline. Log its time separately. Do not charge automatic local processing as a model response. Model corrections count toward the 24 responses. No automatic paid retries.

**Primary outcome.** For each configuration, report the share of 54 cross-domain attempts with a correct answer, correct underlying entities and instruments, and supporting source evidence. Require equivalent evidence for native aggregates and library calculations. Accept equivalent valid query paths. Retain timeouts and model errors in the denominator. Report controls separately.

- Pair by question and repetition. Report percentage-point differences, wins, losses, ties, and exploratory 95% intervals resampling the 18 distinct questions with all their repetitions and configurations together. A small pilot cannot establish equivalence.
- Report ontology inspection, eligible queries, engine invocations, correct and spurious entailments, missed expected links, and evidence actually used. Distinguish a missing input row from an incorrect mapping, failed inference, or an ignored result. Report end-to-end accuracy on the predefined indirect-control subset as well as all tasks. A trace can establish that the agent used a result. It cannot establish the cause of a performance difference.
- Report relationship and calculation errors separately. Include every assigned E run even when it skips the metric library. Report actual usage, missed opportunities, and misuse separately.
- Measure latency from question receipt through final submission, including retries within the loop. Record source reads, model requests, query and tool calls, tokens, and cost per successful answer including failed work. Separate setup, preflight, and scoring costs.

## Model cost estimates

Use [OpenAI standard short-context prices](https://developers.openai.com/api/docs/pricing/) for GPT-6 Luna, $0.10 per million uncached input tokens and $0.50 per million output tokens. Apply those rates to the sum of tokens across all model requests in each conversation, including repeat context, tool responses, and billable reasoning tokens. Assume no cache savings.

**Planning assumptions.** Preserve A's original estimate. For B, allow two additional model exchanges for Runtime Ontology Access and follow-up on facts inferred through OWL Reasoning. Budget an extra 15,000 input and 600 output tokens in total across the conversation. For E, add another 5,000 input and 400 output tokens for Semantic Layer measure selection and evidence. In the longer scenario the corresponding increments over A for B are 35,000 and 1,500, then another 15,000 and 1,000 for E. These provisional allowances have yet to be measured and impose no new limits. Local inference adds no direct model fee. Returning evidence to the model can increase tokens, while better queries may save calls.

| Configuration                                                      | Planning input / output | Longer input / output | Planning per conversation | Longer per conversation |
| ------------------------------------------------------------------ | ----------------------: | --------------------: | ------------------------: | ----------------------: |
| A · SQL                                                            |          30,000 / 2,000 |        75,000 / 5,000 |                  $0.00400 |                $0.01000 |
| B · SQL + Runtime Ontology Access + OWL Reasoning                  |          45,000 / 2,600 |       110,000 / 6,500 |                  $0.00580 |                $0.01425 |
| E · SQL + Runtime Ontology Access + OWL Reasoning + Semantic Layer |          50,000 / 3,000 |       125,000 / 7,500 |                  $0.00650 |                $0.01625 |

| Configuration or phase                                             | Conversations |    Planning | Longer traces |
| ------------------------------------------------------------------ | ------------: | ----------: | ------------: |
| A · SQL                                                            |            90 |     $0.3600 |       $0.9000 |
| B · SQL + Runtime Ontology Access + OWL Reasoning                  |            90 |     $0.5220 |       $1.2825 |
| E · SQL + Runtime Ontology Access + OWL Reasoning + Semantic Layer |            90 |     $0.5850 |       $1.4625 |
| **Scoring**                                                        |       **270** | **$1.4670** |   **$3.6450** |
| Demonstrations, one per configuration                              |             3 |     $0.0163 |       $0.0405 |
| **Total**                                                          |       **273** | **$1.4833** |   **$3.6855** |

Compared with the original Draft 3 totals of $1.092 and $2.730, these model budgets increase by $0.3913 and $0.9555. This change includes a separate allowance for E's metric calls that the original estimate treated uniformly across configurations.

Separate spending caps still require approval. They exclude engineering time, local CPU and memory costs, infrastructure, extra runs, and rate changes. No paid model use is planned for development, grading, fixtures, negative checks, or independent review. Recheck rates before each paid phase. Update the projections with actual usage before scoring, recognizing that three demonstrations cannot establish typical usage. Obtain distinct spending caps, reserve the maximum request charge before sending, reconcile costs including incomplete calls, and pause before exceeding authorization.

## How to prove the ontology was used

These are planned checks for the implementation review. None has run. Use isolated test copies for the checks. Keep the scored ontology and all five stores unchanged.

| Check                                   | Expected observation                                                                                                                                                                                                                                                            |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Live ontology lookup                    | Request the declaration of `controls` and its relationship to `controlsDirectly`. Match the returned axioms to the actual loaded file. A cannot use the OWL tools or see their outputs.                                                                                         |
| Two-hop control                         | For a test chain P → X → Y with no other path, assert only the two direct links. Record the inferred P → Y fact under `controls`, its two source IDs, the subproperty axiom, and the transitivity axiom.                                                                        |
| Remove the axiom                        | Start with a clean graph, same rows, and a test copy lacking only the transitive declaration. The lookup must reflect the change. Both direct links still imply control. The indirect P → Y entailment must disappear. Restore the axiom in a fresh copy and verify it returns. |
| Minority, inheritance, and isolation    | Replacing X's control link with a minority stake must prevent the two-hop inference. A credit facility must inherit the financial-instrument type. A fresh conversation must see no facts from prior runs.                                                                      |
| Missing or stale input                  | Withhold a required row, expire a link, or change its as-of eligibility. Verify the tool cannot infer through missing or ineligible links and cannot present incomplete coverage as a verified total.                                                                           |
| Failed reasoner or substituted evidence | Disable the engine for an eligible input. The harness must stop and disclose the fault. Reject hard-coded membership, preloaded graphs, fabricated assertions, and missing derivations.                                                                                         |

The reasoner may return facts without proof objects. Require a separate evidence check that reconstructs and verifies the support for each cited inference using the actual axioms and rows. It may only validate inferences the engine produced. If provenance or profile compatibility cannot be demonstrated, stop before scoring and bring the gap back for review.

## Approval and evidence requirements

1. **Design review pending.** Record explicit approval for Draft 3, revision 3.1, and its differences from the reference before implementation. Preserve earlier drafts and all existing study artifacts.
2. **After approved implementation**, obtain independent review of baseline fairness, answer keys, feasible query paths, ontology coverage, assertion mapping, permissions, tool boundaries, and data leakage. Confirm B and E use identical reasoning logic and verify the negative checks before any paid preflight. Use an authorized reviewer or seek approval for an alternative.
3. **After separate preflight spending approval**, demonstrate the same unscored question in A, B, and E. Ask which Meridian entities contribute to group credit usage, the drawn and unused breakdown, and whether the group exceeds its limit. The breakdown requires core balances even if commitments alone could establish the total.
4. **Show expected versus observed evidence.** Include actual queries, redacted results, KYC control paths, core balances, lending facilities and guarantees, trading marks and FX, and risk limits. Show how each source contributes. For B and E trace at least one indirect subsidiary from native KYC rows through actual OWL lookup and inference to its inclusion in downstream reads and the answer. If that path is absent, show the miss and pause for review. Never rerun a demonstration merely to obtain a success. Show measure inputs, outputs, and IDs for E. If E skips the library, show that outcome and verify the component offline.
5. **Test enforcement.** Simulate a missing connector without changing the stores. Verify the checks reject substituted data, a missing required read, a forbidden tool, and untraceable measures. A connection or unused query cannot prove contribution.
6. **Before scoring**, present findings, discrepancies, updated estimates, and fingerprints of code, data, prompts, ontology files, reasoner version and settings, mappings, metrics, cases, tools, permissions, limits, and graders. Obtain separate execution and spending decisions. No prior study approvals carry over.
7. **Stop on drift**, unauthorized access, transport faults, evidence loss, or unreconciled usage. Notify the user immediately, retain failed attempts and costs, and obtain approval for any amendments. Revalidate before a revised run. Independently audit traces and results before reporting. Keep redacted evidence in fresh versioned directories.

**Current status** — design review only. No build, paid calls, demonstrations, or scored runs have been approved or performed for this draft.
