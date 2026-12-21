# ER6–ER8 results

**The 25,000-group bank reached 23.51% manual review with the same evidence as the previous supplemented ER5 run.** A separate expanded scenario with new simulated evidence reached **11.79%**, 448 groups short of the strict target. Using only the five existing databases gave 45.83%. No stage produced an observed false link or an incorrect released exposure report.

The original [ER0–ER5 results](er-results.md) and default resolver remain intact. Every baseline group report and promotion trace was reproduced byte for byte for the three original cohorts. All 60 prior artifact hashes matched after scoring. The [protocol](er-protocol-v2.md) fixes evidence, comparison rules, independent training and evaluation seeds, and stopping criteria.

## How much each stage contributed

Each cell is the count and percentage of corporate groups with at least one open identity concern. The last two columns start with the same ER5 assignments.

| Stage                       | Five sources only | Prior simulated feeds | Expanded simulation |
| --------------------------- | ----------------: | --------------------: | ------------------: |
| ER5 · Preserved baseline    |   16,098 (64.39%) |       13,513 (54.05%) |     13,513 (54.05%) |
| ER6 · Registry adjudication |   16,098 (64.39%) |       11,070 (44.28%) |      7,995 (31.98%) |
| ER7 · Identity history      |   16,073 (64.29%) |        8,728 (34.91%) |      4,095 (16.38%) |
| ER8 · Source corroboration  |   11,458 (45.83%) |        5,877 (23.51%) |      2,947 (11.79%) |

| Increment | New links, prior feeds | Groups cleared, prior feeds | New links, expanded | Groups cleared, expanded |
| --------- | ---------------------: | --------------------------: | ------------------: | -----------------------: |
| ER6       |                  7,339 |                       2,443 |              14,921 |                    5,518 |
| ER7       |                  5,740 |                       2,342 |               6,611 |                    3,900 |
| ER8       |                  5,157 |                       2,851 |               1,459 |                    1,148 |
| Total     |                 18,236 |                       7,636 |              22,991 |                   10,566 |

- **ER6** checked a surviving unique identifier against jurisdiction, exact name or alias, incorporation date, city, and dated evidence. A public filing alone could not resolve two assigned identifiers pointing to different entities. The five sources lack the required credential, so ER6 made zero changes there.
- **ER7** checked verified onboarding records, archived registrations and name changes, and subsequent KYC reviews. Reassignments, successors, expired records, and contradictory histories failed the continuity test. Only 113 additional profiles qualified in the five-source run.
- **ER8** used directory-specific field reliability learned on 4,000 separate synthetic families. It required other directories to support the decision using ER0 identifier anchors. It added 13,601 links in the five-source run. The score is a heuristic. The contribution of the learned weights alone was not isolated from the corroboration rules.

The prior feeds contain the v1 certificates and onboarding history. The expanded simulation added 110,218 filings and 32,889 archives, including 657 deliberately misfiled archives. Filing availability was modeled at 95% per company and archive availability at 60% per profile, with only ER0 review histories materialized. The replay uses the same generator as the bank. The evidence is therefore more closely related to the master records than a real third-party feed may be. No new evidence was applied to the ER5 baseline.

## Identity quality and financial reporting

| Bank metric                         | ER5 prior feeds | ER8 five sources | ER8 prior feeds |  ER8 expanded |
| ----------------------------------- | --------------: | ---------------: | --------------: | ------------: |
| Linked profiles of 423,151          |         393,031 |          398,181 |         411,267 |       416,022 |
| Recall of 419,579 linkable profiles |          93.67% |           94.90% |          98.02% |        99.15% |
| Profiles in review                  |          26,548 |           21,398 |           8,312 |         3,557 |
| False links observed                |               0 |                0 |               0 |             0 |
| Blocked exposure reports            | 11,644 (46.58%) |   9,328 (37.31%) |  4,541 (18.16%) | 2,270 (9.08%) |
| Incorrect / released reports        |      0 / 13,356 |       0 / 15,672 |      0 / 20,459 |    0 / 22,730 |

The ER5 exposure policy stayed fixed. In the expanded run, 677 groups still had identity concerns while their exposure reports could be released. The 9.08% blocking rate therefore measures a different outcome from the 11.79% manual review rate. All 3,572 unmatched profiles remained unmatched. Meridian Global Holdings retained $322 million gross exposure, a $250 million limit, and $72 million in excess.

## Generalization and limitations

| Cohort                    | ER8 five sources | ER8 prior feeds | ER8 expanded | Expanded groups with multiple candidates still open |
| ------------------------- | ---------------: | --------------: | -----------: | --------------------------------------------------: |
| Bank, 25,000              |           45.83% |          23.51% |       11.79% |                                       1,614 (6.46%) |
| Prior holdout, 500        |           43.00% |          21.20% |        8.60% |                                          16 (3.20%) |
| Prior fresh sample, 2,000 |           45.85% |          21.75% |        8.90% |                                          54 (2.70%) |
| New replication, 2,000    |           46.90% |          21.80% |        9.45% |                                          67 (3.35%) |

Only the new replication was unseen during design. In the expanded scenario, it cleared the target with 189 groups in review. A larger fraction of bank groups had competing candidates. Size and seed vary together, so the cause of the difference remains uncertain.

All 48 stage, cohort, and evidence combinations had zero observed false links and zero wrong released reports. The new replication produced 1,913 additional links in the expanded run. Under an independence assumption, zero observed errors gives an illustrative one-sided 95% upper error bound of 0.157% on those additions. Correlated profiles, shared generator assumptions, and source dependence make this optimistic. No real-world error guarantee follows. Repeated stages and evidence scenarios overlap and must not be pooled.

## The remaining 448-group gap

A post-scoring audit of the expanded bank found 2,536 groups with just one open profile and 411 with more. Of the 2,536, 895 had insufficient evidence, 869 had identifier conflicts, 471 had stale profiles, and 301 were ambiguous. All 895 insufficient-evidence cases had a single candidate. Of those, 836 matched only on name or alias and city, and 59 on registration and city.

A useful next test would obtain independently verified onboarding documents for the 895 cases, starting with the 562 blocking exposure reports. Correctly resolving 448 of the 895 would leave 2,499 groups in review (9.996%) if all other outcomes held. This is a requirement for that strategy, not a measured gain. Keep current thresholds and verify any approach on a new bank-sized sample.

## Reproduction and audit

The [implementation](../esi/linkage/continuation.py) runs as an opt-in batch comparison. From the project root with the original v1 results and the same bank and holdout databases running, use a new output directory.

```bash
.venv/bin/python -m esi.linkage.continuation output/er-study/v2-repeat
.venv/bin/python scripts/er8_review.py output/er-study/v2-repeat/bank --export output/er-study/v2-repeat/bank-single.csv
```

The formal run completed in 67.56 seconds, including training, replay, and grading. There were no paid API calls. All 53 tests passed with database integration enabled. The separate pilot was used for harness checks only. No formal run required a retry.

- `output/er-study/v2/comparison.csv` contains the full 48-row comparison. The run manifest, weights, and completion record include input hashes, fitted field reliability, and integrity checks.
- Each cohort retains `replay/`, `records.jsonl`, and `summary.json`. Each scenario has ER6–ER8 reports, incremental assignments with reasons in `changes.jsonl`, and a failure log. Expanded inherits the supplemented replay.
- `output/er-study/v2-analysis/bank-single.csv` lists the 2,536 groups with one open profile for the expanded scenario. Filter `reason` to `insufficient_support` for the 895 cases. The [post-scoring script](../scripts/er8_review.py) checks review counts against saved group reports. It uses withheld control membership only for diagnostics.
