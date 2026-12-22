# Harbor Credit v1.6 validation cost estimate

**December 22, 2026 · Estimate only · No paid execution authorized by this document**

Allow **$0.66–$1.92** for one full validation pass, including follow-ups and targeted retests. A high-usage illustration reaches **$5.60**. The recommended separate spending ceiling is **$6.00**. A spending ceiling stops work if depleted. It cannot guarantee successful completion.

## Basis

- Use the [Phase 8 model](harbor-preflight-live.json) `gpt-6-luna` on the OpenAI Responses API at `https://api.openai.com/v1`. Reuse the [Phase 8 credential loader and file selection](../scripts/phase8.py#L288), ignoring inherited key and endpoint overrides. The loader found a configured credential locally. No network authentication, key comparison or account balance check was performed.
- [OpenAI standard short-context pricing](https://developers.openai.com/api/docs/pricing/) is $0.10 per million input tokens and $0.50 per million output tokens. Count all inputs as uncached. No batch, caching or background discounts assumed. This estimate covers API usage only. Local Docker, browser, data reconciliation, implementation and independent review require no additional hosted model in this estimate.
- [Phase 8](harbor-preflight.md) used 20 completed requests across six interactions. Estimated token cost was $0.00248004. The new host supplies a much larger catalog and creates plans directly. Offline sizing of 18 saved host interactions using the current prompt and recorded tool responses gave 8,747–8,982 bytes for the initial message content. Bytes are not billed tokens. The token forecasts below allow for conversation growth and larger plans. No customer data was transmitted for this estimate.
- The [case inventory](harbor-v16-cases.json) contains 231 variants in 30 families. Budget for both REST and MCP on every case, or 462 initial user turns. Some expected denials and data integrity checks may complete locally before any model call. Keep these cases in the denominator.
- Reserve eight turns for the two prior reviewer questions and their follow-ups on both channels. Allow ten more for fresh independent preflight questions on both interfaces. Allow 120–320 further turns for multi-step work, clarification, and targeted retests. A turn is one user request. It can involve several paid model requests and multiple local service calls. No paid grading model is assumed.

## Calculation

Cost in dollars equals requests × (input tokens × 0.10 + output tokens × 0.50) ÷ 1,000,000.

| Assumption | Lower | Higher | High usage |
|---|---:|---:|---:|
| User turns | 600 | 800 | 800 |
| Model requests per turn | 2 | 3 | 5 |
| Total paid requests | 1,200 | 2,400 | 4,000 |
| Average input tokens per request | 3,500 | 5,000 | 8,000 |
| Average output tokens per request | 400 | 600 | 1,200 |
| 462 initial turns | $0.5082 | $1.1088 | $3.2340 |
| 18 reviewer and preflight turns | $0.0198 | $0.0432 | $0.1260 |
| Follow-ups and retests | $0.1320 | $0.7680 | $2.2400 |
| **Total** | **$0.66** | **$1.92** | **$5.60** |

The [current host](../demo/analyst.py) permits five model requests per turn and 1,200 output tokens per request. Average input length and further retest needs are estimates. The high-usage illustration is not a mathematical upper bound. Another full validation cycle after a redesign is outside this estimate.

## Before any spend

The [validation report](harbor-v16-validation.md) identifies open per-interface evidence. Complete the offline case runner, independent expected outcomes and scope controls first. Enforce the approved cumulative dollar ceiling before each request, including concurrent calls, unresolved reservations and follow-ups. Keep automatic retries off. Preserve all first attempts. Use only authorized synthetic data and role-permitted context. Keep credentials, hidden answer keys, verification traces and restricted records local. Re-estimate from actual returned usage during the representative preflight and stop on unexpected drift. The Phase 8 spending approval was specific to that run.
