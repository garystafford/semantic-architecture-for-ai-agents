# Harbor Credit v1.6 · Half validation results

**December 22, 2026 · Completed · Unscored diagnostic**

The run covered 116 of 231 scenarios, chosen across all 30 families. Each had a REST check and an MCP check in the actual browser UI. The [frozen selection](harbor-v16-half.txt) retained boundary cases and known faults. The [execution contract](harbor-v16-half-run.md) defines the scope and the $5 ceiling. Restricted local evidence includes the [interactive results](../output/v16/half1/report.html) and [receipt](../output/v16/half1/receipt.json). They are excluded from Git.

**Decision.** Keep the release in validation. Five scenarios exposed nine incorrect answers about guarantees. The approved aggregate-only questions also need work. The other 115 scenarios remain untested in this run.

## Readout

| Observation | Number of scenarios |
|---|---:|
| Selected fields matched the independent expectations on both interfaces | 82 |
| Both interfaces demonstrated the intended access block, conflict rejection, disambiguation or job behavior | 15 |
| At least one interface needs further review | 19 |
| **Total** | **116** |

The 15 checks cover eight unpublished data packs, one corporate-only retail denial, two conflicting input cases, one ambiguous customer name and three job controls. The access checks used service calls without a model. Each of the eight withheld releases has separate evidence of a source control mismatch or structural rejection. The release denial alone cannot identify the fault.

These categories summarize field comparisons and control observations. They do not certify that the agent understood every clause or prove an accuracy rate. A review flag can be conservative. In the overdraft case the MCP plan tested whether the deposit balance was negative. Its displayed −400 minor units and true flag were correct, although the field checker expected the overdraft field directly. Conversely, both P4.empty attempts returned the expected empty list using the directory jurisdiction. The approved registration field was required. The two G2 conflict scenarios withheld the root but omitted the reason on both channels. Scripted actions include assessment, projection, pagination, evidence and job operations. These actions receive no credit as agent-selected tools.

## What the questions exposed

| Case | Observed outcome |
|---|---|
| I3.common_root | Both possible obligors belonged to the same parent. REST returned yes. The MCP attempt chose credit obligations instead of guarantees and returned no. |
| G3.same_sibling and G3.grandchild | Both channels missed a qualifying Canadian guarantee in each case. One plan equated a local borrower identifier to a legal-party identifier. Others used the directory jurisdiction or queried the wrong relationship. |
| I3.optional_owner and G3.unknown | The evidence was insufficient. Both channels returned no in both cases. |
| R2.missing_shares | The two displays showed −1 basis point for a missing share while withholding the allocated amounts. |
| U1.summary and U2.four, five and six | No restricted amount was disclosed. The intended positive aggregates were not returned. Incorrect filter types, labels and output names blocked validation of the minimum group rule. |
| U4.cancel | The REST job was cancelled. The MCP job completed before cancellation, so that attempt was inconclusive. |
| F4.all_legs | Both returned −60 euro cents for the subsidiary and −20 for the worldwide group across the servicing legs. |
| F8.approved | Both returned $115 gross, $15 undrawn and the $112 limit. The scripted assessment projected $113 and a $1 breach. |
| U3.full_total and U3.page_total | Both channels returned $1,326,795,831 across 23 groups and $537,044,086 on the second ten-row page in the scripted follow-ups. |

Separate model calls produced separate plans. A difference between REST and MCP responses cannot establish a transport defect.

## Execution and cost

There were 214 hosted interactions and 18 access checks. Of the hosted interactions, 162 used one request, 45 used two and seven used three. The model was `gpt-6.2-sol` at medium reasoning on the OpenAI Responses API, using the Phase 8 credential source. No local model or automatic provider retry was used.

The 273 completed requests reported 618,816 input tokens, including 453,528 cached, and 29,915 output tokens, including 9,301 reasoning tokens. At [standard short-context rates](https://developers.openai.com/api/docs/pricing/), the estimated cost is **$0.6750788**. Charging every input at the uncached rate would give $1.536782. The usage estimate is separate from invoice confirmation. The initial projection assumed more requests per question, longer responses and no caching.

The service persisted 205 jobs. Of these, 200 completed, four rejected conflicting data and one was cancelled. Nine hosted interactions requested clarification without submitting a job. Two completed jobs had access denied at result retrieval. A total of 198 interface attempts displayed a result page, including empty and partial results. Each business request used the selected interface. The page initializes through REST. No result was substituted for a failed attempt.

## Audit

The run used 84 distinct isolated native releases on the five existing database services, a separate Fuseki graph and the v1.6 semantic service image. It used a fresh disclosure history for the overlapping six-group control. The two-channel preflight reached all five source systems plus Fuseki. Trading supplied dated FX and an empty trade inventory in that case. It supplied no trade position. The independent reviewer verified the frozen questions and expected answers, preflight, final call ledger, job records, native source fingerprints and material discrepancies. All 5,966 read operations reconciled. Of the 200 completed jobs, 198 read five stores plus Fuseki and two used Trading alone. This small-sample run cannot establish full-book performance or full v1.6 acceptance.

| Binding | SHA-256 |
|---|---|
| Run | `36ba44c132f8b1329ca311a8d34668279dd0ee1d6b51f913e850e25d0ddb7b8a` |
| Validation release | `4e6bc5e07ca9762c93e9f7f397ff80da6d6e5d1b033d67e9097ba91a97d9974a` |
| Private independent expectations | `5f4b2dccb9c8fae8fa40668a78d1beda70be6653edb6abc2fd15e79672b12be9` |
| Interactive report | `07288f2b66429630737d288264e8ed32a9a0b2e403b36dc953151d81a89463a2` |

The paid test hosts and isolated test containers were stopped after evidence collection. The original deployed application remains separate and its provider setting is unchanged.
