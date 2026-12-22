# Harbor Credit v1.6 validation across REST and MCP

**December 22, 2026 · All 231 scenarios exercised · Acceptance remains open**

The run covered every [scenario ID](harbor-v16-cases.json) in all 30 families on both interfaces. Reviewers found **17 incorrect or incomplete answers across 10 scenarios**, plus one ambiguous request. A plan could run successfully and still omit customers or answer for the wrong date. The five jobs interrupted by the KYC outage returned the expected fields on separate rechecks.

[Browse questions, actions and results](../output/v16/full1/report.html) · [Download all 467 observations](../output/v16/full1/observations.csv) · [Inspect the local run protocol](../output/v16/full1/protocol.md) · [Check the reconciled receipt](../output/v16/full1/receipt.json)

These links point to private local evidence excluded from Git. This was an unscored diagnostic. The counts include boundary cases, deliberate faults, repeated questions with different data, access controls and lifecycle tests. They are unsuitable for estimating accuracy on arbitrary banking questions.

## What ran

The browser opened a separate session for each scenario and interface. The first 116 questions came from the earlier half run. The other 115 were prepared and independently reviewed before use. All original checks were run afresh on the repaired application. Of 231 scenarios, 21 had no publishable release. The other 210 mapped to 135 small synthetic releases. Six of those 210 tested access restrictions before model admission.

| Primary outcome | REST | MCP | Total |
|---|---:|---:|---:|
| Completed with a permitted result page, including empty pages | 193 | 191 | 384 |
| Completed with the aggregate withheld | 1 | 2 | 3 |
| Access checked before inference | 27 | 27 | 54 |
| Clarification or no visible match | 4 | 4 | 8 |
| Deliberate servicing or allocation conflicts rejected | 2 | 2 | 4 |
| Deliberate interruption with failed job after restart | 1 | 1 | 2 |
| Cancellation | 1 | 1 | 2 |
| KYC outage | 2 | 3 | 5 |
| **Original checks** | **231** | **231** | **462** |
| Separate authorized rechecks | 2 | 3 | 5 |

The 387 completed jobs reported 262 complete, 89 partial and 36 empty results. Those are the service’s data coverage labels. For example, both interfaces reported complete coverage for `C1.mixed_business` even though the plan selected only the parent. Of 30 preliminary field comparison flags, reviewers accepted 12 equivalent expressions and retained 17 substantive issues plus the ambiguous registration request. Both interfaces had a clear miss in seven scenarios. Three other scenarios had a clear miss on one interface. Plans were generated independently, so a one-sided miss does not establish a transport defect.

## Business answers requiring attention

| Scenario | Interface | What the user would miss |
|---|---|---|
| `C1.mixed_business` | Both | The result included P at activity 64. It omitted group members A at 28 and B at 46. |
| `I1.unmatched_empty` and `P4.source_only` | Both | Starting from the product table removed borrower BU. Both answers needed to preserve the unknown owner and show zero guarantees or zero facilities. |
| `R1.alias` | Both | Search resolved Harbor A, then an unsupported person-type filter removed Aurora and registration RA. |
| `F2.opened` | MCP | The answer missed AC1 and its balance of 10,120 USD minor units. |
| `F2.dormant` | Both | The answer missed dormant L0 and its 10,000 USD minor units. |
| `F2.reopened` | REST | The answer missed the new AC2 and its 120 USD minor units. |
| `F5.branches` | Both | The answer omitted three active servicing accounts across branches A and B. |
| `F6.nov30` | REST | The query returned 13 marks. The first page omitted the requested November 30 mark of 11,200 EUR minor units. |
| `F6.stale` | Both | The query returned 14 marks. The first page omitted the December 31 mark of 11,300 EUR minor units and the unavailable USD conversion. |

The six account and servicing misses shared a predicate that compared the closing date with null. It evaluated to unknown for open accounts and left the pages empty. The three valuation misses shared a failure to select the requested date. These two patterns account for nine of the 17 clear misses.

**Ambiguous wording.** In `G2.onboarding`, MCP supplied the supported registration country JP and USD 1,000 gross. The reference expected registration ID RX, which REST returned. The question said “registration” without specifying which field. This case is separate from the 17 clear misses.

## What the traces establish

The trusted host supplied the permitted catalog, subject and date. GPT-6.2 Sol at medium reasoning chose actions in 408 primary interactions. The host validated plans and submitted them over the selected FastAPI REST or streamable MCP interface. Browser initialization could use REST. The host and service handled execution. Page navigation, projections, limit decisions, timeout injection and administrative challenges were scripted. A completed job does not imply that Sol wrote a final narrative answer.

The service used the native Docker databases, a separate SQLite identity index and Apache Jena Fuseki as needed. Of 387 completed original jobs, 381 recorded operations against KYC MongoDB, Core and Risk PostgreSQL, Lending MySQL, Trading ClickHouse and Fuseki. Six used Trading alone. Result audits include 10,722 native source checks and 766 graph operations. The five rechecks added 140 and 10 respectively. The small synthetic releases do not establish full-bank performance.

- Both interfaces distinguished the 23-group gross of $1,326,795,831 from the second page’s $537,044,086. On the successor release, both stored results covered 22 groups totaling $1,269,183,257. Old pages stayed inaccessible.
- All eight overlapping follow-up aggregates were denied. In the concurrent pair REST asked about Germany and MCP about Europe on purpose. Only Germany was disclosed. Replay preserved that outcome. Separate isolated tests checked both populations on each interface.
- Both four-root results stayed hidden. All 54 pre-inference checks blocked access. The revoked MCP browser session showed a generic error. Separate HTTP observations confirmed a 403 denial. Revoked MCP status and page requests also raised SDK exceptions. Only the underlying HTTP responses established those denials.
- Both deliberately interrupted jobs were queued with zero progress. On restart each failed explicitly without publishing rows. The browser timed out waiting for the failed status on both interfaces. These tests establish service behavior before work began. They leave the browser experience and recovery during partial execution open.
- In `P3.replay`, publication blocked the duplicate but did not supply the explicit idempotent receipt required by the adopted addendum. In `P1.absent_packet` the independent inventory caught the missing packet. A generic validator exception limited the diagnostic.
- Additional acceptance evidence is still needed for natural disclosure-history expiry, missing continuation tokens, recomputed ratios, lost initial submissions, prolonged jobs and large-scale traffic. An empty active-facility list alone does not verify detection of an orphaned balance.

## Incident and recovery

Docker exhausted memory and stopped KYC MongoDB. Execution paused. The original container restarted with its original volume, all 680 KYC fingerprints matched, and both preflight plans reproduced their values locally. Temporary services were then staggered. Five additional browser sessions had been gated before model admission. They received their first model attempts after recovery.

The five submitted jobs that failed were `C1.separate_roles` and `G3.same_sibling` on both interfaces and `G2.cycle` on MCP. The [originals](../output/v16/full1/verification.json) and [separate rechecks](../output/v16/full1/five/verification.json) remain available. The repeats correctly returned DE, JP and IT for the three country roles, a positive guarantee match on the same descendant, and an unknown ultimate root with a control-cycle explanation. The temporary services were stopped. All five permanent databases were healthy and the original v1.6 R2 endpoint reported ready.

## Cost and review

| Run | Hosted requests | Estimated USD |
|---|---:|---:|
| Earlier half | 273 | 0.6750788 |
| Earlier repairs | 42 | 0.1101331 |
| Full primary run | 457 | 1.0433021 |
| Five authorized repeats | 5 | 0.0053704 |
| **Cumulative** | **777** | **1.8338844** |

The full run and repeats added $1.0486725. Recorded usage includes cached inputs and billable reasoning. All requests settled. Pricing every input as uncached would bring the cumulative estimate to $4.650376, below the original $5 ceiling. These are usage-based estimates. No provider invoice was checked.

The independent reviewers reconciled the [customer and group cases](../output/v16/full1/review-results-identity.md), [financial cases](../output/v16/full1/review-results-finance.md) and [controls and spending](../output/v16/full1/review-results-controls.md). The [local validation](harbor-v16-validation.md), [earlier half](harbor-v16-half-results.md) and [targeted repairs](harbor-v16-repairs.md) remain separate historical records.
