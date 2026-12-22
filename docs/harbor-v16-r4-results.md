# Harbor Credit v1.6 R4 validation

22 December 2026 · GPT-6.2 Sol · Medium reasoning · Unscored diagnostic

**The latest build resolved all eight findings from [R3](harbor-v16-r3-results.md) on this run.** Both interfaces returned the correct subsidiary count flag, REST answered the replacement-limit question and all five plans with scope risks used the intended record population or dates. The reviewers found no incorrect business values on the pages returned. One different MCP question went unanswered, one interrupted MCP request lost its acknowledgment, and six grade displays were ambiguous.

[Explore the 231 questions, model actions and answers](../output/v16/full3/report.html) · [All 462 observations](../output/v16/full3/observations.csv) · [Changes since R3](../output/v16/full3/changes.csv)

## Findings to follow up

| Case | What happened |
|---|---|
| [Standalone customer](../output/v16/full3/report.html#G1.standalone) | Sol exhausted 1,200 output tokens on MCP. The host warned the user and discarded the incomplete action. REST correctly showed a standalone party with root P, zero descendants and USD 0 gross exposure. |
| [Service interruption](../output/v16/full3/report.html#U4.interruption) | REST displayed the interrupted state. MCP lost the acknowledgment after the service queued the job. The user saw a generic error. The initial audit collector encountered the stopped test service. Following the planned restart of the same replica, the original record confirmed failure with no pages or result file. No question was repeated. |
| [Grade reasons](../output/v16/full3/identity-review-display.json) | Two REST and four MCP results displayed “Unknown” for a blank reason alongside a correct grade. The browser formats that value differently depending on the field name chosen by Sol. These labels were also a risk in R3. |

The [frozen summary](../output/v16/full3/verification.json) assigns both missing tickets to “no job”. The [separate interruption record](../output/v16/full3/interruption-recovered.json) establishes that the second request reached the service. There were 399 durable jobs and 398 tickets received by the browser. The original traces are intact.

## What was exercised

| Outcome | REST | MCP | Total |
|---|---:|---:|---:|
| Completed with a permitted page | 195 | 194 | 389 |
| Completed with a withheld aggregate | 1 | 2 | 3 |
| Access denied before model use | 27 | 27 | 54 |
| Clarification or no visible match | 4 | 4 | 8 |
| Conflicting financial inputs rejected | 2 | 2 | 4 |
| Planned interruption, failed safely | 1 | 1 | 2 |
| Cancelled | 1 | 0 | 1 |
| Output limit, no submission | 0 | 1 | 1 |
| **Total** | **231** | **231** | **462** |

The [launch review](../output/v16/full3/review-launch.md) verified the unchanged questions, roles, data and references. The hosted preflight used all five databases and Fuseki on each interface. Sol chose actions in 408 independent browser sessions. The host bound the authorized context and submitted plans over REST or MCP. Scripted steps exercised pages, financial assessments and lifecycle controls. All 185 local regression tests also passed.

Of 392 completed jobs, 386 used the five native Docker databases, the identity index and Fuseki. Six used Trading alone. The traces show 10,862 native reads and 776 graph operations. The tests use 135 small synthetic releases. They cannot establish full-bank performance or accuracy on unseen questions. MCP finished before cancellation took effect and returned an already completed job after reload. Those checks leave active cancellation and mid-job recovery on MCP unverified.

## Independent checks and cost

The [finance review](../output/v16/full3/review-results-finance.md) covers 156 checks. The [customer and hierarchy review](../output/v16/full3/review-results-identity.md) covers 212. The [controls review](../output/v16/full3/review-results-controls.md) covers the other 94 and reconciles usage, permissions, job receipts and disclosure checks across the run.

The [usage audit](../output/v16/full3/usage-audit.json) reconciles 449 new provider responses including the incomplete response and both preflight sessions. The new estimate is $0.9400841. Earlier usage of $2.8048593 brings the cumulative estimate to **$3.7449434 of $5**, leaving $1.2550566. These figures use reported token counts and the [protocol rates](../output/v16/full3/protocol.md). No billing invoice was checked.

[Evidence receipt](../output/v16/full3/receipt.json) · [R4 protocol](../output/v16/full3/protocol.md)
