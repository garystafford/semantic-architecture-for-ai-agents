# Harbor Credit v1.6 R5 targeted validation

22 December 2026 · GPT-6.2 Sol · Medium reasoning · REST and MCP

**All 16 checks met their expected outcomes.** The rerun covered the eight scenarios flagged in [R4](harbor-v16-r4-results.md). Fourteen sessions returned correct answers. Two deliberate interruptions returned visible failures with no published results. The remaining 223 scenarios were outside this rerun.

[Questions, actions and results](../output/v16/repair2/observations.csv) · [Independent results audit](../output/v16/repair2/review-results.md) · [Evidence receipt](../output/v16/repair2/receipt.json)

| Scenario | Both interfaces |
|---|---|
| G1.standalone | Standalone, root P, zero descendants, USD 0 local gross exposure |
| C2.boundary, C2.day365, C2.multiple_subjects, C2.replaced | BBB, investment grade, no issue reported |
| C2.downgrade | BB, below investment grade, no issue reported |
| C3.excluded | BBB confirmed, no issue reported |
| U4.interruption | Both jobs failed before verified completion. Neither published a page. |

## Changes and limits

The analyst requests compact JSON with no padding. The standalone responses used 80 and 82 output tokens. The 1,200-token ceiling and rejection of incomplete actions remain in force. These two successes cannot guarantee that future generations will fit.

The browser now identifies direct issue fields from their source expressions. All twelve grade pages displayed “None reported” regardless of the generated alias. Missing ordinary values continue to show “Unknown”.

When a connection drops before the job ID arrives, the analyst can look up an existing receipt through the status operation. This checks authorization, role, session, interface, publication, request key, plan digest and expiry. It never resubmits the query. If confirmation is unavailable, the user sees that uncertainty. The two hosted interruption tests received the original tickets before the service stopped. [Live receipt checks](../output/v16/repair2/receipt-controls.json) recovered both preflight tickets and denied cross-interface lookups. Local tests separately simulated dropped acknowledgments. The hosted runs did not reproduce that exact timing.

The [independent review](../output/v16/repair2/review-fixes.md) identified an initial denial-display regression, which was corrected and rechecked before launch. [All 205 regression tests passed](../output/v16/repair2/regression-final.log). The [preflight](../output/v16/repair2/review-launch.md) used the two standalone questions already in scope. The fourteen completed jobs recorded 392 native operations across the five synthetic database services and 28 Fuseki operations. [Local deployment verification](../output/v16/repair2/post-deploy.json) confirmed the original permanent release, mounts, and availability of both interfaces.

## Cost

All 16 provider requests completed with no retries. Reported usage at the [frozen rates](../output/v16/repair2/protocol.md) adds $0.0368074 to the previous $3.7449434. The [cumulative estimate](../output/v16/repair2/usage-audit.json) is **$3.7817508 of $5**, leaving $1.2182492. No invoice was checked.
