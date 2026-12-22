# Harbor Credit v1.4 · AI agent preflight

**December 22, 2026 · Evidence 1.1 · Unscored**

**Ready for an unscored demonstration.** GPT-6 Luna completed all six authorized interactions with the live FastAPI service. Across REST and MCP, the analyst obtained the same current and proposed exposures, the restricted caller received the same permitted summary, and the portfolio caller reconciled the book while withholding the definitive concentration. The two group questions use the original synthetic enterprise bank. The portfolio question uses the separate [25,000-group release](harbor-full-portfolio.md).

[Approved questions and limits](harbor-preflight-plan.md) · [Hosted run and costs](harbor-preflight-live.json) · [Local controls](harbor-preflight-local.json) · [First attempt and local portfolio checks](harbor-preflight-verification.json)

## What the agent did

The agent made 14 business tool calls in 20 completed Responses API requests. The service recorded 22 operations for these six interactions. The host added eight control operations by checking access and confirming the result over REST for each of the four group interactions. The separate rejected provider request and the local controls are excluded from those counts.

| Question and role | Model-selected sequence on each interface | REST | MCP |
|---|---|---:|---:|
| Meridian exposure, current limit and proposed increase · analyst | `find_entities` → `find_entities` → `analyze_exposure` → `project_credit` | 17.3 s | 12.6 s |
| Authorized group total and completeness · aggregate only | `find_entities` → `analyze_exposure` | 5.3 s | 5.2 s |
| European manufacturing parents rated below investment grade · portfolio | `analyze_portfolio` | 248.0 s | 235.8 s |

Times span the first model request event through the host answer, including the tool work between them. Setup and offline reconciliation fall outside that interval. Each cell represents one observation. These timings give a presenter a sense of the wait and cannot establish relative performance.

The [host adapter](../demo/harbor_agent.py) uses the existing group agent loop. It exchanges a selected group ID for the service analysis reference when requesting a projection. A separate portfolio loop offers one scoped operation. MCP business calls use the SDK over Streamable HTTP. The portfolio grant has no group access or confirmation operation. The service rechecks the grant before returning. FastAPI executes the business logic and issues the database and SPARQL queries. The model chooses domain tools. The host validates the tool results and renders the financial figures from them. Model prose is retained separately.

## Meridian at December 31, 2025

Both analyst runs first searched for “Meridian Global Holdings, UK” and received an empty list. The second search, “Meridian Global Holdings”, matched one GB parent. Each run then requested a zero-haircut analysis and projected a $50 million increase against a proposed $350 million limit.

**Both model answers and both host reports agreed.** Gross exposure was **$322 million**, $72 million above the approved $250 million limit. The proposal would raise usage to **$372 million**, exceeding the proposed limit by **$22 million**. Both model answers cited the active limit and four direct control records. The REST answer also cited five KYC records. The host reports included source references from all five systems.

| Expected contribution | Observed in each of the four group analyses |
|---|---|
| MongoDB KYC and Jena Fuseki establish scope | Publication loaded direct ownership. At request time each lookup read the scoped parent. The `controls` query returned four descendants. Three facts queries returned six ownership assertions, five parties and 22 identity links. The service checked mappings against the SQLite identity index and rechecked ownership against the source. |
| PostgreSQL Core and MySQL Lending establish commitments | The service matched the same 12 accounts by servicing reference and customer. Eight facilities contributed $184.2 million drawn and $72.6 million undrawn. Six guarantees contributed $26.8 million. Collateral stayed separate. |
| ClickHouse Trading supplies marks and FX | Eight rates and 56 marks supported $38.4 million of closing derivative exposure. |
| PostgreSQL Risk establishes the current limit | Two ceilings and ten reviews were read. One approved ceiling applied. The proposal stayed hypothetical. |

Each calculation used 42 distinct financial contributions. The parent contributed $137 million, Logistics $73 million and Treasury $35 million. Through Logistics, Components added $50 million and Freight Services $27 million. The two indirect subsidiaries account for **$77 million** of the total.

The aggregate-only path obtained an opaque entity selection, then only the $322 million total, `resolved_scope` status and an evidence reference. Its two tools excluded projection. The service used the same five sources, and the model received no names, company breakdown, limit or ownership records.

## Portfolio at December 31, 2025

The question asks for the exposure and share of the entire corporate book attributable to European manufacturing parents rated below investment grade, including their controlled subsidiaries worldwide. The expected evidence was a fresh full-book read, dated parent classification, graph-derived membership and independent instrument reconciliation on each interface.

Each interface read 22 native source populations across five stores, including 116,272 KYC parties and 91,272 ownership assertions. Seven graph queries checked the published facts and reference data. A separate membership query returned 114,786 inferred control pairs. Both traces reconciled 44,372 confirmed roots, 558,028 instruments and 269,401 account legs to the independent inventory and Phase 7 allocation digest. The 25,000 generated group heads differ from the final root count because another 19,372 parties have no qualifying controlling parent.

| Allocation | USD |
|---|---:|
| Known eligible · 2,962 confirmed roots | $679,038,712,562 |
| Known ineligible · 36,934 confirmed roots | $8,560,826,233,204 |
| Unallocated · classification unknown for 4,476 confirmed roots | $989,348,648,834 |
| Unallocated · identity or ancestry unresolved | $2,785,720,405,400 |
| **Complete corporate book** | **$13,014,934,000,000** |

Every monetary amount reconciled. Unallocated exposure totaled **$3,775,069,054,234**. Treating the known eligible subtotal as the definitive numerator would assume that none of those unresolved exposures could qualify. Both service responses therefore returned `status=incomplete`, `eligible_usd=null` and `share_pct=null`. Both model answers and both host reports explicitly withheld the definitive amount and share. The REST model rounded the two reasons for uncertainty to tenths of a billion USD. MCP and both host reports gave exact dollar amounts.

## Authorization and exceptions

- **Local negative controls.** Before paid calls, 22 local group and denial events included four rejected attempts across REST and MCP. Neither denied callers nor analysts requesting portfolio access reached native or graph reads. One MCP request failed at authentication. Two additional direct portfolio checks took 242.8 and 242.3 seconds. All local checks ran without a model.
- **Prior credit rejection.** After the user authorized the synthetic payloads and destination, the first request returned HTTP 429, `credit_balance_exhausted`. Only an access check ran locally. No tool result went to the provider. The user renewed authorization with the same prior experiment credential and shared $0.10 ceiling. The [first receipt](harbor-preflight-verification.json) retains that attempt and its missing usage.
- **Lookup verification.** The frozen verifier expected exactly one analyst lookup. It stopped after the completed REST interaction. Independent review found the plan permitted correction of a zero-hit search. The [offline supplement](../scripts/phase8_reconcile.py) verifies each query, scoped KYC read, permission, call ID, returned result and next model input before applying the frozen financial and confirmation checks. A [continuation](../scripts/phase8_finish.py) ran only the five untouched cases and recorded the identical MCP lookup diagnostic. Both misses and all results remain in the traces. No completed interaction was replayed. The frozen questions, tools, model, release and spending ceiling stayed unchanged.

## Usage and cost

The estimate before execution was $0.01–$0.02 against the approved $0.10 ceiling. The 20 completed requests used 21,543 input tokens, including 6,714 cached tokens, and 1,860 output tokens. At the [standard short-context rates](https://developers.openai.com/api/docs/pricing/) of $0.10 per million input tokens, $0.01 per million cached input tokens and $0.50 per million output tokens, the estimate is **$0.00248004**. Billing was not independently confirmed.

The [meter](../scripts/phase8.py) reserved a full short-context allowance and 2,200 output tokens before each call and disabled automatic retries. Counting all input at the uncached rate gives $0.00308430 for completed calls. The first rejected request returned no usage. Carrying its entire $0.0283 reservation brings the conservative total to **$0.03138430**, within the shared ceiling. The reservation is a local safeguard and does not establish a charge.

## Review and reproducibility

The independent reviewer cleared all six hosted interactions for an unscored demonstration. The review covered the six frozen files, 74 deployed implementation hashes, local controls, both lookup recoveries, model prose, host output, source traces, graph membership, portfolio allocations, permissions and the combined usage ledger. The reviewer matched the public receipt to the private evidence. The offline exporter also reproduced the receipt byte for byte.

The regression suite passed 222 tests with six opt-in integration tests skipped and 13 deprecation warnings. All 22 Phase 8 tests passed locally. The live service and hosted interactions ran separately. Ruff lint passed. Its formatter suggested one layout change in the frozen host adapter, which was left untouched to preserve the reviewed hash.

The [hosted evidence exporter](../scripts/phase8_live_receipt.py) reads saved evidence offline. From the reviewed worktree, `.venv/bin/python -m scripts.phase8_live_receipt` reproduces the public JSON when the private traces are available. The [initial exporter](../scripts/phase8_partial.py) reproduces the earlier rejected attempt and local controls. The public receipts omit credentials, raw rows, individual source IDs, private review records and provider identifiers.

| Binding | Value |
|---|---|
| Frozen contract | `07962033c681bd23e5bb8e9118e7ebd6f81f3f89aa4d2a684f44f44e6cb7324d` |
| Phase 7 release | `2ffc10e58aa266c3d3284f03dfa8a27dd18a3afd5854a74453cf86b12ab71724` |
| Private evidence under `output/phase8/` | `local-18554/`, `local-portfolio-34069/`, `preflight-1/`, `preflight-2/`, `finish-2/` |

This preflight supports a demonstration of these three questions and the tested permissions on synthetic data. It cannot establish general agent accuracy, comparative advantage, production throughput or regulatory suitability. Any scored comparison requires its own approved design, execution decision and budget.
