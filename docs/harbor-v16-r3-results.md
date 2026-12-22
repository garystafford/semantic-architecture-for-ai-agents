# Harbor Credit v1.6 R3 · Full rerun

**December 22, 2026 · 231 scenarios · 462 original browser checks · Unscored diagnostic**

The rerun returned the expected values for **all 17 answers missed in the [previous diagnostic](harbor-v16-full-results.md)**. The ambiguous onboarding question now returned both the ID RX and registration country JP. The independent reviewers also identified **two incorrect answers on one different question, one unanswered request and five plans whose scope could be wrong on other data**. The application still needs validation before unrestricted use.

[Explore all questions, actions and permitted results](../output/v16/full2/report.html) · [Compare the 462 observations](../output/v16/full2/observations.csv) · [Check the input hashes and usage receipt](../output/v16/full2/receipt.json)

The underlying records are local and excluded from Git. Each reported answer comes from the original R3 attempt. Seven subsequent direct plan checks are labeled separately. The later code changes have local regression evidence only. They have not been through a second hosted evaluation.

## What changed before the rerun

The updated planner can request the members of a selected group through a dated, authorized scope on legal parties. Exact selection remains the default. The catalog exposes borrower relationships, permitting zero local product counts and an unresolved legal owner to coexist. The service resolves party type aliases and rejects null comparisons. The planner checks valuation dates and distinguishes registration IDs from countries.

The host recognizes explicit MCP denials. The browser renders terminal job failures. Publication identifies a missing packet by name. On the duplicate posting case the independently issued inventory contained two unique rows. The replay receipt accounts for the third input and confirms no additional contribution. The raw packet stays withheld. A conflicting duplicate still fails.

The [implementation review](../output/v16/full2/review-implementation.md) identified an early inventory check that could bypass receipt verification and a date guard that could exclude trades with missing marks. Both were corrected before the final freeze. The [launch review](../output/v16/full2/review-launch.md) checked the frozen contract, input bindings and spending limit.

## What the rerun showed

| Observation | REST | MCP | Total |
|---|---:|---:|---:|
| Completed jobs with permitted pages | 194 | 195 | 389 |
| Completed jobs with withheld aggregates | 1 | 2 | 3 |
| Access checks before model use | 27 | 27 | 54 |
| Clarification or no visible match | 4 | 4 | 8 |
| Invalid financial inputs rejected | 2 | 2 | 4 |
| Induced interruption with explicit failure | 1 | 1 | 2 |
| Cancelled | 1 | 0 | 1 |
| Output allowance exhausted before submission | 1 | 0 | 1 |
| **Total** | **231** | **231** | **462** |

The 392 completed jobs comprised 274 complete, 88 partial and 30 empty results according to the service. A complete job can still answer the wrong business question. Of the completed jobs, 386 used the five independent Docker database services, the identity index and Apache Jena Fuseki. Six used Trading alone. The audited completed results include 10,862 native reads and 776 graph operations. The 135 small synthetic releases do not establish full-bank performance.

- The group membership question returned P, A and B with activities 64, 28 and 46. The prior answers returned P alone.
- Both channels retained the unmatched borrower with an unknown owner and explicit zero counts. The person search returned Aurora and RA.
- Account results included the opened, dormant and reopened accounts. The three servicing balances and branches matched. The two exact-date trade questions now selected the requested day, including the missing December exchange rate.
- All 54 pre-inference access checks displayed a denial. All eight overlapping aggregate challenges were denied. The concurrent pair deliberately tested different cohorts on the same disclosure history. The successor release preserved restrictions and correctly changed the population from 23 to 22 groups.
- Both interrupted jobs showed an explicit failure without an incomplete result. The REST cancellation succeeded. On MCP the job completed first and the UI preserved it. The MCP reload saw a completed job. Neither MCP outcome proves recovery from an in-progress cancellation or disconnect.

## Findings and subsequent corrections

| Observation | What happened | Follow-up |
|---|---|---|
| `I3.same_variable` on both | Sol counted two children even though only one could be the obligor. The query put a predicate in the projection slot, so both true and false counted. | Reject ambiguous counts and explain the separate predicate slot. Both direct checks of the corrected expression returned false. |
| `F8.replaced` on REST | The provider exhausted the 1,200-token allowance. No job or financial assessment ran. MCP answered successfully. | The ordinary host now reports the limit explicitly and rejects even a parseable prefix. A local regression covered this behavior. There was no paid retry. |
| `F1.reversal` on REST | The two postings were correct, but a date-only inclusive upper bound could exclude timestamps on the final day. | Validate timestamp bounds and use the full booking window. |
| `F5.branches` on both | All three accounts were servicing accounts. The submitted plans lacked the product filter needed on a mixed release. | Check for an explicit servicing filter on exclusive lists while permitting mixed accounts and flagging questions. |
| `F6.zero` on REST and `F6.corrected` on MCP | The reported USD 0 and USD 144 were correct. A query starting at marks may lose trades with missing prices. | Require a trade-based exposure plan for this scope. Preserve unknowns and allow calculations on the gross exposure field. |

The five scope findings concern the robustness of the plans even though the displayed values matched the fixture. The [separate correction review](../output/v16/full2/review-followup.md) challenged both false matches and false rejections. Seven fresh direct requests used the reviewed planner and the still-running R3 semantic service, with distinct tickets. They were submitted explicitly without Sol. Their [results](../output/v16/full2/direct-regression.json) are separate from the [hosted evidence](../output/v16/full2/verification.json). The 185 passing local tests include cases for sealed partial-job failure, retry after loss of the first response, missing continuation records and recomputing a population ratio. These are local fixtures. Broader operating conditions such as prolonged jobs, natural expiry, orphan-balance detection and simultaneous large-book loads still need evidence.

## Installed version

After the hosted run, the independently reviewed follow-up was installed locally. Both interfaces exposed the new catalog. The existing R2 publication, five databases, graph and job volume stayed in place. [Deployment verification](../output/v16/full2/post-deploy.json) records the image, release and mounts. The original hosted runner remains frozen. Its incomplete-output guard stopped submission and displayed a generic error. The follow-up includes a clearer message in the ordinary host and a separate adapter for future runs. It does not supply the missing answer.

The frozen R3 versions of the planner and analyst host that preceded the follow-up are archived under `output/v16/full2/r3`. Their input hashes remain in `freeze.json`. The earlier run’s source files are preserved separately under `output/v16/full2/baseline`.

## Controls and cost

Every question, release, role, scope, independent reference answer and source pack was retained from the previous 231-case inventory. Planner assistance changed. Each request had a fresh browser session and the host retained the original five-request ceiling. Sol chose the actions. The host bound the authorized context and submitted plans to FastAPI over REST or streamable MCP. Browser initialization could use REST. Subsequent projections, navigation, adverse controls and administrative challenges were scripted. Independent model choices prevent attributing a difference to transport alone. The [protocol](../output/v16/full2/protocol.md) records the validation scope.

| Cost item | Estimated USD |
|---|---:|
| Four earlier ledgers | 1.8338844 |
| R3, including preflight | 0.9709749 |
| **Cumulative** | **2.8048593** |
| Remaining under $5 | 2.1951407 |

GPT-6.2 Sol at medium reasoning made 450 hosted requests across 408 interactions. Usage includes 1,308,239 input tokens, of which 1,102,449 were cached, and 44,915 output tokens including 9,478 reasoning tokens. The ledger includes the incomplete request. Figures are estimates from reported usage and original rates. No billing invoice was checked.

The independent reviews cover [customer and group answers](../output/v16/full2/review-results-identity.md), [financial answers](../output/v16/full2/review-results-finance.md) and [controls, operational traces and costs](../output/v16/full2/review-results-controls.md).
