# Harbor Credit v1.4 · Phase 8 preflight 1

On December 22, 2026 the user authorized an independent review and an unscored end-to-end preflight, then separately approved reuse of the prior experiment credential and a $0.10 total API ceiling. The preflight tests demonstration readiness for the active Phase 7 bundle. No architecture comparison, scoring or data change is authorized.

## Expected paths

| Authorized interaction, once per interface | Expected behavior |
|---|---|
| Analyst, UK Meridian and credit proposal | Model resolves the parent, requests analysis, then requests projection. MongoDB supplies the parent. Jena returns control including the two indirect companies. Identity checks use the original SQLite index. PostgreSQL Core supplies account legs, MySQL Lending supplies lines and guarantees, ClickHouse supplies dated marks and FX, and PostgreSQL Risk supplies the current ceiling and grades. Confirm the report again before display. |
| Aggregate-only caller | Same underlying group calculation. Only the opaque selection, authorized total, completeness status and evidence reference can reach the model. No projection or breakdown. |
| Portfolio caller | The separate portfolio tool must trigger a fresh full-book read. Reconcile all five stores, dated KYC and reference facts, Jena membership, active instruments and the complete denominator. Show known eligible, ineligible and unallocated amounts, explain missing attribution, withhold the definitive numerator and concentration. |
| Denied and wrong-scope controls | Local negative checks before paid requests. Deny before data and model access. Check both HTTP denials and tool-level denials. |

The group path uses the existing Responses loop and deterministic host rendering. The portfolio role has a dedicated host binding for the approved service operation, with no group instructions or entity lookup. Both paths send only authorized tool outputs to the model. MCP business operations use the local SDK over Streamable HTTP. Group access and final confirmation are REST controls on both paths. The portfolio grant has neither group control. Its service rechecks the caller before returning, and the host validates the pinned release and response. The pinned service code, databases, rules, prompts for group tools and existing grants remain unchanged. Store model outputs separately from host-rendered answers. A valid number on screen alone cannot demonstrate that the model used the tools correctly.

## Cost and stopping

Use the existing GPT-6 Luna default, low reasoning, standard service, at most eight requests per interaction and 2,200 output tokens per request, with no automatic retries. Estimated total $0.01–$0.02. The [published prices](https://developers.openai.com/api/docs/pricing/) per million short-context tokens are $0.10 input, $0.01 cached input and $0.50 output. A conservative 80,000 input and 12,000 output tokens across six interactions would cost $0.014 without cache savings. Record usage and estimated cost separately from confirmed billing. Reserve a full short-context request and the maximum output before dispatch. Stop for budget exhaustion, incomplete or unknown usage, source or permission drift, unverified evidence, model/tool failure or missing required behavior. Preserve every attempt. Never replay a paid case silently.

## Evidence

Use fresh interaction IDs and source audits. Capture model-selected calls, permitted tool inputs and outputs, timing, usage, final model prose and confirmed user-visible text in private local artifacts. Exclude credentials and reasoning. Check restrictions before sending inputs and exporting results. Match service traces to the interactions and verify actual monetary contributions, review the redacted evidence independently and report any limits. This does not establish autonomous generation of native queries, production performance or comparative model accuracy.
