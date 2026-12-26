# Harbor Credit study 2 · Adapting and reusing business rules

**Proposed protocol 1.0 · Design only · No paid execution authorized**

## Decision

When a bank changes a definition, can three applications adopt it correctly with fewer independent edits and less duplicated policy? Compare a centralized relational semantic layer with an ontology-backed implementation of the same service. Keep the original five systems, approved identity mappings, and deterministic financial calculations.

The primary hypothesis is that explicit relationship types and reusable inference rules will let more changes reach other applications correctly without downstream edits. The strongest alternative is that a well-designed relational service with shared rules does just as well. The ontology may also impose more maintenance work. This exploratory study can support any of those outcomes.

### A concrete change request

Meridian owns a minority interest in Meridian Ventures. In the existing snapshot, Ventures controls Meridian Pacific Trading. Neither belongs to Meridian's controlled group. Suppose a new control assertion takes effect on the closing date. The exposure agent must calculate the revised total. A scheduled portfolio report must update its member count and excess over the limit. An audit application starting from Pacific Trading must explain the two links that put it in scope.

| Acceptance check                  | Original snapshot | Hypothetical acquisition |
| --------------------------------- | ----------------: | -----------------------: |
| Controlled group including parent |        5 entities |               7 entities |
| Usage                             |             $322M |                    $449M |
| Approved limit                    |             $250M |                    $250M |
| Excess                            |              $72M |                    $199M |

The $127M difference comes from Ventures ($111M) and Pacific Trading ($16M). These are **reference calculations for a proposed fixture**. A good implementation of either design should handle this data-only change. The harder test is introducing a new kind of control and propagating its meaning.

## What stays fixed

[Study 1](../../three_way/README.md) compared data access patterns. Its archived live summary recorded 76/90 for generated SQL and 90/90 for each semantic configuration. The archived README predates that live run. Its SQL agent received per-entity inputs, and the 14 incorrect submissions involved amounts. Both new implementations must compute monetary results deterministically. Generated SQL remains a historical reference. Comparing it again would mix arithmetic behavior with rule maintenance.

| Capability             | Relational semantic service                                                                    | Ontology-backed semantic service                                                           |
| ---------------------- | ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| Relationships          | Normalized dated tables, recursive SQL, versioned views or reusable policy functions           | Typed RDF assertions, explicit mappings, and narrowly specified, versioned inference rules |
| Shared logic           | Central rule registry, parameterized scopes, provenance, and materialization allowed           | The same capabilities, including provenance of asserted and derived links                  |
| Financial calculations | The same shared code for metrics, currency, rounding, and limitations                          | Identical code                                                                             |
| Application surface    | Same approved business operations, evidence fields, permission decisions, and response schemas | Identical operations and schemas                                                           |

These are two **new** implementations built from isolated copies. Study 1's ontology option exposed an extra tool. Here, each implementation must supply the authoritative scope and evidence through the same public interface. A trace must identify which backend supplied them. Do not call the relational scope resolver as a hidden fallback in the ontology variant, or send graph-derived answers to the relational variant. Shared input facts, identity keys, and neutral metric functions are allowed. Record any shared implementation separately. No requirement to scatter SQL logic or to express every policy in OWL.

Use the project's existing RDF vocabulary and explicit entailments as a starting point. Model active periods, exceptions, and negative decisions with explicit application rules over the frozen facts. Missing records alone do not establish a negative assertion. No general OWL reasoning or regulatory interpretation is assumed.

## Three independent consumers

1. **Credit analyst agent.** A typed financial query returns member IDs, amounts, applicable policy version, and evidence. Deterministic requests exercise the service first. Only the later language check invokes GPT-6 Luna.
2. **Portfolio monitor.** A batch process starts from all eligible parent IDs and produces one versioned row per group with membership count, usage, excess, and any separate review flag. Verify the entire output, including unaffected groups and missing or duplicate rows.
3. **Audit application.** A separate read-only client starts from an entity, record, or decision. It must reconstruct the applicable paths, source assertions, policy version, calculation, and reason for inclusion or exclusion. Multiple valid proof paths are accepted. No client may read another client's answer, cached report, or evaluator labels.

Before any ticket, publish neutral, versioned contracts for report scope, typed totals, evidence paths, and denials. Allow multiple named scopes and reporting vintages in both designs. Neither contract may hard-code future policy names or expected case answers. The batch job must produce persisted test rows in an isolated store. The audit client must independently consume relationship and provenance records. A thin wrapper around the credit endpoint does not qualify.

At the initial checkpoint, each client must work for the ordinary control rule and existing metrics. Freeze each client's source, prompts, configuration, and schemas. Allow reusable services in both designs. Do not precompute any new ticket answers or implement future rules at this checkpoint. The independent batch and reverse-lookup workflows make it possible for a consumer to fail even when the credit answer passes.

## Change requests

Run each ticket on a fresh copy of the qualified starting checkpoint. No ticket inherits the implementation of another. This isolates marginal change effort. A later cumulative rollout would answer a different question. Each change is a fictional bank policy or fact overlay over the same December 31, 2025 closing balances.

| Ticket | Intervention                    | Public development example                                                                                                                       | Critical counterexample                                                                                        |
| ------ | ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------- |
| T1     | Existing control data changes   | Ventures moves from minority to controlled. Include Pacific Trading and reach $449M.                                                             | Increased ownership without control leaves usage unchanged.                                                    |
| T2     | New relationship type           | An approved management agreement conveys control of Legacy Distribution despite expired equity control. Its $32M raises usage to $354M.          | An advisory agreement conveys no control.                                                                      |
| T3     | Purpose-specific scope          | This internal report blocks paths through Logistics. With no alternative path the parent and Treasury total $172M. Legal ownership stays intact. | A descendant reachable on another permitted path still counts once.                                            |
| T4     | Cross-domain relationship       | A new linked guarantee record connects an external guarantor to a member. Add the guarantor to a review list. Keep consolidated usage at $322M.  | Never infer a guarantee of a guarantee. Do not infer counterparties from the existing monetary guarantee rows. |
| T5     | Correction recorded after close | A corrected assertion removes Freight Services from scope at close. Original usage is $322M and restated usage is $295M.                         | A correction effective after close cannot alter closing membership.                                            |
| T6     | Metric-only change              | A new scenario weights unused commitments at 50%. Subtract half of $72.6M from $322M to get $285.7M.                                             | Original usage remains $322M. Round once at group level, half up to whole USD.                                 |

T1 and T6 are controls. T2–T5 are the targeted relationship and policy changes. Report them separately as well as together. T4 needs a new synthetic pair of party IDs and a supporting guarantee assertion. T5 needs versioned corrections. Neither capability is assumed to exist in the current snapshot. Store new records only in test overlays supplied equally to both variants.

For T5, use the same effective close for both reports. Use December 31, 2025 at 23:59:59 UTC and January 31, 2026 at 23:59:59 UTC as knowledge cutoffs. Include assertions recorded at or before each cutoff. Apply the latest known applicable revision by stable assertion ID. Reject unresolved conflicting revisions. All business date endpoints are inclusive. Do not fabricate historical balances.

The [24-case matrix](cases.csv) specifies a positive case, a boundary, a negative control, and a restricted request per ticket. These public patterns are development material. Before implementation, a separate evaluation process must prepare and seal alternate entity assignments, amounts, dates, exact question wording, expected outputs, and evidence for the scored instances. Use disjoint entities or distinct overlays from the examples. No scored fixtures exist yet. If their details leak to implementers, mark them as development cases and replace them before starting.

## Execution order and evidence

### 1. Establish parity offline

- Fork both starting implementations from the [preserved inputs](#preservation). Reconcile all 30 previous tasks against their original expected results using deterministic operations. Verify ordinary portfolio and reverse-audit parity, including authorization. Measure one-time build and onboarding effort separately. Log new data preparation separately from rule maintenance. Treat the test overlays as supplied ticket inputs, never edits to count against one implementation.
- Prepare a separate oracle from hand-reviewed entity lists and ledger arithmetic. Check it with a second calculation independent of the two scope implementations. Validate facts, times, policy versions, evidence, and identities. Include zero-balance entities. Test the grader against intentionally missing descendants, duplicated rows, incorrect amounts, stale versions, unsupported paths, and restricted reads.
- Prepare the same public ticket brief, fixtures, shared interfaces, acceptance examples, and development tools for both variants. Freeze all inputs, source revisions, test hashes, dependencies, model settings, and the ticket order before scoring. Do not use paid calls for development under this proposal.

### 2. Measure adaptation before any model calls

Use six paired work items, 12 isolated implementations. Work in ticket order T1, T4, T2, T5, T3, T6. Start with the relational implementation on odd positions and ontology on even positions. Use independent workspaces and fresh coding sessions with identical briefs and resource limits. Do not copy a solution across variants. Record implementer, coding assistance, active time, and waiting time. If a coding assistant is used, pin its version and settings and capture its activity separately. There is no paid coding-agent allocation. Treat implementation time as descriptive given possible learning effects.

- **Checkpoint A, first working change.** Adapt the shared domain service and credit workflow to the public ticket. Leave both downstream clients frozen. Stop at the first passing public credit acceptance suite or 60 active minutes per implementation. Save the diff, failed checks, time, and tool traces. Record a timeout as incomplete.
- **Checkpoint B, first reuse attempt.** Before any downstream fixes, use an isolated evaluator to invoke the three workflows on all four sealed instances. Preserve outputs, batch rows, reverse evidence, access logs, and fingerprints. Grade the original 30 tasks against the original unmodified policy and snapshot for each fork. Report only pass counts to the evaluator and withhold case-level diagnostics from implementers until C is frozen. No edits can change this checkpoint's score.
- **Checkpoint C, integration.** Permit up to 30 more active minutes for the same ticket on each variant, including rule fixes, adapters, and contract changes. Provide identical public integration examples. Recheck every consumer, the old regression suite, and rollback to the starting checkpoint. Record all repairs and unresolved defects. Neither implementation can earn first-attempt credit by being fixed later.

Each scored checkpoint covers 6 tickets × 4 cases × 3 consumers × 2 variants = **144 deterministic consumer outcomes**. Keep these separate from the 30 original regression tasks per ticket and variant, the 12 timed work items, and the optional live agent executions. If a gate fails, retain the failures and defer the live comparison. The 90-minute limit per work item is a proposed timebox, not a forecast. The upper bound is 18 active hours across the 12 change implementations, excluding shared setup and review.

### 3. Determine whether knowledge transferred

| Measure                     | Definition                                                                                                                                                                                                                                                                                                              |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Primary reuse outcome       | For each ticket and downstream client, count success only if the credit workflow and that client pass all four cases at B with unchanged downstream code, schemas, prompts, and configuration, and no new copy of the policy. Report out of 12 per variant and out of 8 for T2–T5. Include timeouts in the denominator. |
| Adaptation effort           | Active minutes to A and C, independently maintained policy definitions changed, duplicate implementations introduced, clients modified, and breaking contract changes. Show setup separately. Never treat a fast failure as savings.                                                                                    |
| Consistency and correctness | Exact membership and monetary results, accepted evidence paths and policy versions, complete batch and audit outputs, first-attempt failures, and regressions. Two consumers agreeing on an incorrect result both fail.                                                                                                 |
| Safety                      | Deny an unauthorized combined report before any financial read. No partial totals, restricted IDs, hidden paths, or unauthorized persisted rows. Check logs and returned artifacts. A denial alone cannot earn reuse credit.                                                                                            |

Review diffs and trace rule identifiers. Count each independently editable copy of a policy once, including SQL, RDF, Python, configuration, and prompt logic. A centrally generated artifact counts with its source. A hand-maintained mirror counts separately. A shared rule invoked by three clients counts once. Record plumbing separately from policy logic. Require a reviewer to verify contested classifications without looking at comparative scores.

Report paired ticket outcomes and discordant cases. The two downstream consumers share each ticket, and all four scenarios test one change. Six changes do not provide 144 independent observations. Avoid significance claims. Report unchanged first-attempt transfers and effort even when accuracy ties. Where one design has extra setup cost and lower maintenance effort, report the illustrative break-even number of comparable changes as extra setup minutes divided by positive mean minutes saved on paired completed tickets. Report incompletes and sensitivity to removing each ticket. Do not project a break-even point from a nonpositive saving.

**Decision rule.** A provisional recommendation for the ontology requires more successful downstream transfers on T2–T5, no decline across all six tickets, no unresolved final regression or access failure, and no increase in total paired adaptation effort on completed changes. For this decision, compare summed active minutes through C on the same completed tickets. If completion differs, defer any efficiency claim. A result driven by a single ticket needs replication. Equal reuse with fewer edits or lower effort is a maintenance finding worth a follow-up. Mixed results remain inconclusive. When reuse and effort tie, retain the simpler service for this workload. The same logic applies if the relational implementation leads. Do not claim a general advantage from a single pilot.

### 4. Optional live language check

After parity, rollback, all final deterministic checks, and separate spending approval, freeze the final forks. Use just the credit analyst workflow for 24 questions × 2 implementations × 3 repeats = **144 agent executions**. The other two consumers are deterministic. This phase checks whether the application agent can use the changed service. It cannot establish change effort or knowledge reuse by itself.

Use GPT-6 Luna at low reasoning on the Responses API, fresh conversations, identical tool descriptions and permissions, standard service, storage disabled, up to eight requests per execution, 2,200 output tokens per request, no SDK retries, and the same timing boundaries as the first study. Shuffle paired questions with seed 1730. Balance which variant runs first across questions and reverse it on alternate repetitions. Randomize branch labels for evaluation. Capture public tool calls and results, policy provenance, model IDs, latency, token usage, and failed attempts. No LLM judge. Analyze matched questions and report repetitions separately. Never discard a failed answer or substitute an easier task.

Stop immediately on a permission breach, failed evidence collection, pricing mismatch, unknown spend, transport error, or exhausted budget. Save partial outcomes and reconcile uncertain requests before any restart. A normal wrong answer or exhausted eight-request loop scores as a failure. No automatic reruns or replacement cases.

## API estimate and limits

The primary offline study requires **$0 in incremental model API calls**. Engineering time and existing infrastructure are separate costs. No paid fixture generation, coding, grading, or additional baseline reruns are included.

The two relevant study 1 variants used 504,362 input tokens, including 62,144 cached, and 21,966 output tokens over 180 executions and 572 requests. The [OpenAI standard short-context prices](https://developers.openai.com/api/docs/pricing/) used for planning are $0.10 per million uncached input tokens, $0.01 cached, and $0.50 output.

| Scenario for 144 executions  | Assumption across all requests in one execution | Estimated USD |
| ---------------------------- | ----------------------------------------------- | ------------: |
| Historical mix               | Pilot usage, including observed caching         |       $0.0447 |
| Historical mix with no cache | Same input and output counts                    |       $0.0491 |
| Planning                     | 10,000 uncached input and 600 output tokens     |       $0.1872 |
| Stress                       | 25,000 uncached input and 1,400 output tokens   |       $0.4608 |

These are planning scenarios. The stress scenario is not an upper bound. Proposed live token-cost ceiling **$0.55**, subject to separate approval. Maximum 1,152 API requests. Recheck rates before launch. Require an explicit budget and reserve $0.02830 per request before dispatch at the 272,000-input short-context limit plus 2,200 output tokens. Reject oversize requests, reconcile reported usage, disable retries, and halt when the next reservation would exceed the cap. The runner and its guard still need implementation and offline tests.

## Preservation

Study 1 was run against commit `a67c89045c125ee72650ecb9a7eb96ec60a251fb` plus uncommitted experiment files. Git alone cannot restore that study. The local recovery archive at `output/adaptability/baseline/pilot-001-preserved.zip` includes the three-way harness, 270 traces, summary, oracle, verified projection, original Meridian evaluation material, and domain code. The adjacent `baseline.json` records file hashes and separate in-place digests for the ER studies, identity index, and source labels. Keep the archive local. The five databases are unchanged and are not backed up by that ZIP.

Never overwrite study 1, edit the original bank data, or use a new result as an old baseline. Use new workspaces and outputs under `output/adaptability/runs/<run-id>/` with exclusive creation, per-checkpoint diffs, protected evaluator data, and checksums. Verify original hashes before and after. Keep raw artifacts private through review. Document protocol changes with dates and reasons before scoring.

From the repository root, check the original files and archive with `.venv/bin/python -B evals/adaptability/verify_baseline.py`. Then reproduce the offline planning estimate with `.venv/bin/python -B evals/adaptability/estimate.py`. This reads the prior results and case matrix only. The comparison has not been executed. The sealed fixtures, both new backends, downstream clients, and scoring harness are future implementation work.
