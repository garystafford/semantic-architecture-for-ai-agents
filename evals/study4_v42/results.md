# Harbor Credit Study 4.2 · Offline qualification and practice attempts

The question for the scored study is whether an agent answers more accurately when it gains access to an ontology and then a semantic layer. **No scored study has run.** Read the agent attempts separately from the deterministic software checks below.

## Paid preflight rerun

The user authorized one new unscored conversation per architecture under the same $12 total budget, including the earlier attempts. The shared question covered **all 25,000 registered groups**.

> For the assigned year-end review portfolio, identify the controlled companies and show their funded balances and undrawn commitments separately. Reconcile foreign-currency derivative valuations and applicable guarantees to group usage in USD. Report the applicable group ceiling and headroom or excess. Identify any decisions that cannot be released and the evidence required to resolve them.

The runner now returns correctable MySQL date errors to the agent. A live check reproduced error 1525 in each architecture and then retrieved 58,936 guarantee rows in the same session. The conversation time and request limits were removed. The [other safeguards](README.md#release-boundary) remained in effect. Each row is one conversation, including any attempts to correct a submission.

| Architecture                               | Requests | Elapsed | Estimated cost | Submission attempts rejected | Outcome               |
| ------------------------------------------ | -------: | ------: | -------------: | ---------------------------: | --------------------- |
| Databases plus ontology                    |       41 | 378.6 s |     $0.5901079 |                            4 | Written answer only   |
| Databases only                             |       56 | 363.1 s |     $0.6510659 |                           10 | Written answer only   |
| Databases plus ontology and semantic layer |       49 | 284.3 s |     $0.5163989 |                            4 | Group tables accepted |

**Estimated rerun spend was $1.7575727 across 146 model requests.** Combined with the initial $0.3200968, this totals **$2.0776695 of $12**. All reservations reconciled at the rates linked below. Source fingerprints matched before and after the run. No scored tests ran.

### A submission issue affects all three agents

All three initially submitted a floating-point USD amount. The validator requires an integer column for dollar amounts. The tool description omitted this requirement, and its generic rejection message did not identify the failing field. Other rejected attempts included incorrectly named fields or unresolved identities attached to definitive results. These checks affect which responses the runner accepts. They cannot establish whether the financial decisions are right.

The semantic-layer agent eventually submitted 25,000 group findings, 25,000 coverage rows and 21,673 ownership exclusions. The accepted findings classified 7,294 groups with headroom, 616 with an excess and 17,090 requiring review. The summary refers to a rejected 614,183-row schedule. The accepted findings omit individual company rows and explicit dollar amounts for headroom or excess. The count of 616 includes only confirmed excesses. Another 948 rows flagged an excess while awaiting review. Comparing 616 directly to the other agents’ before-guarantee counts would be misleading.

### What the candidate results show

The database-only agent reported 1,621 groups over their ceiling before guarantees. The ontology agent reported 1,555. A one-to-one comparison of all 25,000 candidate rows located all 66 additional cases in the 1,145 groups the ontology agent set aside for identity review. The same distinction accounted for the 35 additional groups that would cross the ceiling if all guarantees qualified (624 versus 589). Within that review population the agents also calculated different margins. Outside it, no comparable margin differed by more than a cent. Both lacked margins for the same 117 groups.

An independent reviewer traced both agents’ calculations for two private cases to all five live synthetic databases. Both agents used a general traversal of ownership records. The ontology agent retrieved control proofs, but its proposed findings did not depend on those proofs. The observed difference in handling uncertain identities cannot be attributed to the ontology.

For the clear case, both agents’ conditional usage agreed with the reference to the nearest dollar. Both withheld a decision pending guarantee verification where the reference allowed release. For the disputed case, both flagged the identity problem, yet their provisional totals still included a disputed commitment. These two checks cannot establish portfolio accuracy.

The semantic-layer agent’s accepted rows drew on all five databases, ontology control proofs and governed gross usage and limit calculations. Direct evidence reached all five databases in 24,868 of 25,000 group findings. The facility measure fed only the earlier detailed proposal. The clear case matched the reference amounts exactly, but the agent withheld release pending guarantee verification. In the disputed case, it flagged the hold and reported matched amounts and a direction of comparison. The reference withheld a definitive margin.

**No accuracy ranking follows from this preflight.** Before scoring, make the amount format explicit, return specific validation errors and check completeness separately from correctness. The original attempts, agent responses, private reviews and artifacts remain separate.

## Local software checks

All 18 combinations completed on the five local database engines using the Phase 1.1 portfolio and its additive extension. Independent reviewers supplied the scenario plans and audited the operation journals. A common client passed requests to each architecture's permitted interface. Each combination ran twice, first after the five database services restarted and then in a fresh session against the same running services. The host disk cache was uncontrolled.

All 36 sessions covered the same 25,000 registered roots. All 134 retained result sets, excluding the roster, had identical content hashes across cold and warm runs of their own configuration. The [timing table](reports/qualification.csv) records seconds for tools before the separate evidence audit. These are scripted timings. The runner kept the same working limits across arms. No reference answer, query plan or solution script was exposed through analyst document search.

| Scenario              | What was checked                                                                                                                                  |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Default contagion     | Dated contracts, paths, and initial demand bounds. The semantic layer also supplied allocation across waves.                                      |
| Shared collateral     | Loan and trade links, individual capacity and exposure bounds. Joint allocations used the governed measure in E.                                  |
| Acquisitions          | Two reporting dates, control and acquisition events, limits, waivers, alerts and coverage. All 9,762,647 postings reconciled to 295,663 accounts. |
| Consolidated limits   | Individual and group comparisons. All three produced identical group decisions.                                                                   |
| Economic dependencies | Transaction-date ownership, external counterparty aliases and roles. Descriptive shares cannot establish a policy on substitutes.                 |
| Circular guarantees   | Eligible directed edges, cycles and independent alternatives. A structural cycle does not by itself authorize excluding protection.               |

For consolidated limits, 8,107 individual rows differed on review flags and 7,791 differed on the ceiling field. All discrepancies involved multiple applicable limit records. E withheld those ceilings, while the other plans kept a provisional value alongside an ambiguity flag. Recomputing and comparing both versions reproduced the original hashes. **None of the 92,717 individual decisions changed.**

These scripts supplied joins and arithmetic, including rounding assumptions the analyst text does not fully specify. They retained an unassessed roster, checked contributions on intermediate results and stopped at known policy gaps. They tested technical feasibility. They did not demonstrate that a model could discover the same steps, submit a complete answer or resolve every question. The synthetic portfolio also limits evidence on internal flows and cross-role dependencies.

A separate analyst checked one resolvable group and one case requiring identity review. Changing a single input from each of the five sources in memory changed the expected contribution and left the separate review case unchanged. The original native records remained intact. The six additional policy sensitivity examples use invented cases. The full business answer key and access adjudication remain separate requirements before scoring.

## Initial paid practice attempts

All three were assigned the same year-end question, with the entire bank in scope. A valid final submission required a summary and linked findings, coverage and exclusions. The model used the default service tier and medium reasoning. The harness allowed 24 requests and 300 seconds per attempt. These constraints affect completion. An unfinished answer cannot establish a wrong business conclusion.

| Order | Architecture                               | Model requests | Estimated API spend | What happened                                                     |
| ----- | ------------------------------------------ | -------------: | ------------------: | ----------------------------------------------------------------- |
| 1     | Databases plus ontology                    |             24 |          $0.2833226 | Reached the request limit after 162.7 seconds without submitting. |
| 2     | Databases only                             |              6 |          $0.0367742 | The runner stopped on a rejected MySQL date comparison.           |
| 3     | Databases plus ontology and semantic layer |              0 |                  $0 | The initial release stopped before this turn.                     |

**Initial total of $0.3200968** from recorded usage, with no unreconciled reservation. The independent reviewer checked all 30 requests. Rates follow the [model card](https://developers.openai.com/api/docs/models/gpt-6.2-sol) and [default 30-minute cache policy](https://developers.openai.com/api/docs/guides/prompt-caching). Actual invoiced spend may differ.

The ontology attempt retained an intermediate calculation for 25,000 roots with contributions from all five engines, including inferred control. On a private check case its usage with guarantees differed by four cents from the independent whole-dollar reference. The agent flagged the separate unresolved identity. Neither the intermediate amounts nor the flags were submitted as a final answer. The database-only agent read all five engines but had no comparable final calculation. The attempt logs omit the failing SQL literal. The MySQL digest and error counters point to a date comparison on guarantee expiry. A local read-only reproduction confirmed that error 1525 stopped the original runner and a valid comparison succeeded. All source fingerprints matched after the stop.

There is no basis here for ranking accuracy across architectures. The scored stage remains closed. Source versions, full traces, calibration, review files, and the reference and sensitivity records remain private under the ignored study output directory.
