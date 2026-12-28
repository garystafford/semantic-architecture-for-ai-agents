# Harbor Credit 2.0 | Verification grid for policy edition 4

**40 of 40 implementation findings passed independent review.** The reviewer inspected the revised paths, checked the saved service evidence and independently reran the [58 focused regressions](../tests/test_governed_rules.py). The verdict concerns how Harbor implements the approved conventions. It does not certify banking policy or every possible combination of inputs.

The candidate ran in separate semantic and Fuseki containers using read-only access to KYC, core banking, lending, risk and trading. The source inventory for h16v5port2 matched the prior release byte for byte. The December 31, 2025 portfolio matched all 258 group totals, including the $54,938,327,539 sum. The original installation was left running.

## Reading the evidence

Every row passed source review. The last column names a relevant test, observed output or implementation detail. The 20 live service checks cover selected business cases. The 14-close comparison follows one borrower’s name, rating, draw and utilization at each close. The tests overlap. No new AI accuracy scores are implied.

| ID  | Finding                                                    | Review | What was verified                                                                                                                            |
| --- | ---------------------------------------------------------- | ------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| 01  | [Closing dates](../harbor/contract.py#L278)                | Pass   | Last-day eligibility is published. Switching one policy field changed MapleLake exposure by $8,118,799.82.                                   |
| 02  | [Cutoffs and versions](../harbor/edition.py#L554)          | Pass   | Later corrections remain invisible before their recording date. Conflicting ties stop selection.                                             |
| 03  | [Identity matching](../esi/enterprise/resolve.py#L53)      | Pass   | Historical matching uses the supplied date. A stricter evidence threshold changes the result.                                                |
| 04  | [Identity selection](../harbor/credit.py#L99)              | Pass   | Historical, selected and group reads use the shared selection rule. A missing borrower can have several candidates.                          |
| 05  | [Partition coverage](../harbor/native.py#L151)             | Pass   | Both verified credit packets contribute to one logical scope. The test separates parent and child.                                           |
| 06  | [Corporate control](../harbor/semantics.py#L158)           | Pass   | Control is distinct from support relationships. Cycle, dispute and declaration checks remain enforced.                                       |
| 07  | [Prior membership](../harbor/edition.py#L545)              | Pass   | Changing the comparison interval changes the eligible earlier close. Current values remain the basis.                                        |
| 08  | [Economic dependence](../harbor/credit.py#L743)            | Pass   | Denominator threshold and connection scope are explicit. Dependence alone does not establish control.                                        |
| 09  | [Reviews and locations](../harbor/semantics.py#L88)        | Pass   | Tests exercise tied reviews, recorded-time priority, withdrawal, age and corrected filings.                                                  |
| 10  | [Ledger reconciliation](../harbor/semantics.py#L231)       | Pass   | Reconstruction can be withheld while retaining the observed amount. Conflicting statements are rejected.                                     |
| 11  | [Bridge and branch amounts](../harbor/semantics.py#L52)    | Pass   | Conversion order, tie direction and reconciliation are explicit. Branch totals conserve the allocated amount.                                |
| 12  | [Obligation allocation](../harbor/credit_rules.py#L14)     | Pass   | A one-cent residual changes recipient when tie order changes. Total remains conserved.                                                       |
| 13  | [Borrower attribution](../harbor/semantics.py#L1057)       | Pass   | Bennett’s 11 members had $268,383,620 primary and $295,989,485 liable drawn amounts.                                                         |
| 14  | [Available capacity](../harbor/credit_rules.py#L40)        | Pass   | The test changes chargeable uses and checks available and excess amounts independently. Unsupported pools remain blocked.                    |
| 15  | [Lender participation](../harbor/credit_rules.py#L60)      | Pass   | Share rounding changes both lender amounts. Inconsistent rounding and unsupported expressions are rejected.                                  |
| 16  | [FX conversion](../harbor/contract.py#L270)                | Pass   | The quote scale and native minor units reconcile. The live HKD facility reproduces the expected USD amount.                                  |
| 17  | [Gross exposure](../harbor/semantics.py#L645)              | Pass   | Component values, incomplete reporting and book attribution have separate rules. All group totals matched.                                   |
| 18  | [Utilization](../harbor/semantics.py#L1057)                | Pass   | FernCoast returned 38.93% primary and 43.48% liable utilization.                                                                             |
| 19  | [Applicable limits](../harbor/credit.py#L806)              | Pass   | Missing parents, cycles and inactive signed members block assessment. An active group with no exposure can report zero.                      |
| 20  | [Membership and overlap](../harbor/credit.py#L806)         | Pass   | All 767 limit records yielded the expected four companies with one assessable limit.                                                         |
| 21  | [Breach and waiver](../harbor/credit_rules.py#L116)        | Pass   | Equality, excess, absent authority and expiry on the assessment date are separate cases.                                                     |
| 22  | [Scenarios](../harbor/service.py#L53)                      | Pass   | An explicit credit scenario cannot silently substitute a missing balance. Zero reduction preserves gross.                                    |
| 23  | [Collateral eligibility](../harbor/credit.py#L298)         | Pass   | Required appraisal evidence, priority ties and haircut limits are enforced.                                                                  |
| 24  | [Collateral allocation](../harbor/credit_rules.py#L104)    | Pass   | Allocations respect remaining asset value, claim ceiling and uncovered principal.                                                            |
| 25  | [Guarantee recognition](../harbor/credit.py#L448)          | Pass   | Contractual amounts and eligible protection are distinct. Provider, beneficiary and legal eligibility checks remain mandatory.               |
| 26  | [Cap movements](../harbor/credit_rules.py#L85)             | Pass   | Movement order, event signs and coverage fractions are declared. Invalid balances are withheld.                                              |
| 27  | [Guarantee network](../harbor/credit.py#L568)              | Pass   | The path search retains parallel agreement IDs and returns a deterministic shortest cycle witness.                                           |
| 28  | [Legal netting](../harbor/credit_rules.py#L152)            | Pass   | Missing marks, agreements, opinions or margin prevent legal offset.                                                                          |
| 29  | [Derivative amounts](../harbor/credit.py#L642)             | Pass   | Negative net values floor at zero. Variation is separate. Unknown inputs remain unknown.                                                     |
| 30  | [Input version](../harbor/credit_rules.py#L133)            | Pass   | Reordering rows preserves the version. Changing margin changes the version.                                                                  |
| 31  | [Risk coverage](../harbor/credit.py#L1102)                 | Pass   | 546 of 627 sets were reportable, or 87.08%. There were 33 unverified offsets and 48 other unavailable results.                               |
| 32  | [Aggregation](../harbor/planner.py#L718)                   | Pass   | Streaming and batch results agree for empty, missing and populated sums.                                                                     |
| 33  | [Units and result type](../harbor/knowledge/bindings.json) | Pass   | Declared currency fields replace suffix inference in calculations. Source observations are distinguished from governed amounts.              |
| 34  | [Explanations](../harbor/runtime.py#L376)                  | Pass   | A local register query returned the calendar rule. A derived group total retained both gross and aggregate definitions.                      |
| 35  | [Vocabulary and roles](../harbor/vocabulary.py)            | Pass   | Reference dimensions round-trip. Graph checks reject missing roles, relationships and measure coverage.                                      |
| 36  | [Policy validation](../harbor/edition.py#L445)             | Pass   | Missing sections, unsupported formulas, missing dependencies and contradictory rounding descriptions fail validation.                        |
| 37  | [Historical replay](../harbor/edition.py#L119)             | Pass   | One immutable edition is pinned per release. The historical borrower comparison matched the stored 14-close digest.                          |
| 38  | [Republication](../scripts/publish_policy.py#L45)          | Pass   | A policy-only update checks the cover version, source bindings, reference data, ontology, identity and control dependencies.                 |
| 39  | [Restricted discovery](../harbor/service.py#L411)          | Pass   | Narrowed roles see only authorized dimensions and member scopes. Four members fail the minimum. A conflicting overlapping release is denied. |
| 40  | [Question routing](../demo/credit_questions.py#L65)        | Pass   | Reports use published projections. An ambiguous breach request returns a clarification before a query is submitted.                          |

## Limits

The global credit scope combines verified native packets in request memory. Larger releases require memory and latency testing. The approved policy format supports a bounded set of operations. Evidence requirements, currency compatibility, permission ceilings and conservation checks remain enforced in code. A new source field or financial operation may still require an adapter change. Neither an AI comparison nor a complete 231-scenario replay was performed as part of this implementation review.
