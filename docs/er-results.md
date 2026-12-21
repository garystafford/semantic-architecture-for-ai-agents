# How far did ER1–ER5 reduce manual review?

The bank started with 18,511 of 25,000 groups in review. **Existing evidence cleared 2,413 groups.** Adding simulated registry and onboarding evidence cleared 4,998 groups in total. This left 13,513 groups (54.05%) in the more favorable scenario. Reaching fewer than 10% requires at most 2,499 open groups, a further reduction of 11,014.

The [protocol](er-protocol.md) counts a group once if any controlled member has an open identity concern. One ambiguous profile can affect more than one group. All stages inherit earlier decisions. The index, operational tables, and default enterprise resolver remain unchanged.

## Bank results

Each row adds one intervention. New links and groups cleared are changes from the immediately preceding row. ER1 and ER2 require feeds absent from the five databases, so those stages had no effect in the existing-data run.

| Stage                             | Existing data, groups in review | With simulated feeds, groups in review | New links with feeds | Groups cleared with feeds |
| --------------------------------- | ------------------------------: | -------------------------------------: | -------------------: | ------------------------: |
| ER0 · Frozen baseline             |                 18,511 (74.04%) |                        18,511 (74.04%) |                    — |                         — |
| ER1 · Registry credential         |                 18,511 (74.04%) |                        16,697 (66.79%) |               11,953 |                     1,814 |
| ER2 · Verified onboarding history |                 18,511 (74.04%) |                        14,972 (59.89%) |                8,826 |                     1,725 |
| ER3 · Fellegi–Sunter scoring      |                 16,935 (67.74%) |                        13,960 (55.84%) |                5,923 |                     1,012 |
| ER4 · Servicing contracts         |                 16,098 (64.39%) |                        13,513 (54.05%) |                1,624 |                       447 |
| ER5 · Exposure policy             |                 16,098 (64.39%) |                        13,513 (54.05%) |                    0 |                         0 |

With existing data, ER3 added 15,776 links and cleared 1,576 groups. ER4 added 3,986 links and cleared 837 more. The two runs overlap because a match accepted by ER1 or ER2 is no longer eligible for ER3 or ER4.

| Bank metric                            |             ER0 |    ER5 existing | ER5 with simulated feeds |
| -------------------------------------- | --------------: | --------------: | -----------------------: |
| Profiles linked out of 423,151         |         364,705 |         384,467 |                  393,031 |
| Recall among 419,579 linkable profiles |          86.92% |          91.63% |                   93.67% |
| Profiles awaiting review               |          54,874 |          35,112 |                   26,548 |
| Unmatched profiles                     |           3,572 |           3,572 |                    3,572 |
| False links observed                   |               0 |               0 |                        0 |
| Exposure reports blocked               | 18,511 (74.04%) | 14,224 (56.90%) |          11,644 (46.58%) |
| Incorrect reports / reports released   |       0 / 6,489 |      0 / 10,776 |               0 / 13,356 |

ER5 allows a current exposure report when the remaining identity concerns have no bearing on current financial products or limits and consistency checks pass. This released 1,874 additional reports using existing data and 1,869 with supplemental evidence. All open identity concerns remain in the queue. Meridian Global Holdings retained its $322M gross exposure and $72M excess over its $250M limit.

## What prevents a 10% result?

An independent audit reconstructed the ER5 queue from frozen ER0 candidates, controlled group membership, and the saved changes. The following categories are mutually exclusive.

| Remaining concern                       | Existing data | With simulated feeds |
| --------------------------------------- | ------------: | -------------------: |
| Identifier conflict only                |         6,817 |                9,187 |
| Identifier conflict and another concern |         4,654 |                2,284 |
| Other concern only                      |         4,627 |                2,042 |

Across both runs, 12,805 profiles had registration conflicts and 8,211 had tax conflicts. These touched 11,471 groups. Including ambiguous and competing candidates brings the number of groups protected by these rules to **11,770 (47.08%)**. Lowering the ER3 score threshold alone cannot clear them.

Even if every identifier conflict were correctly resolved while everything else stayed fixed, 4,326 groups (17.30%) would still be in the supplemented queue. This is a calculation from the overlap above, not a measured intervention. At least 1,827 of those groups would also need to clear. The next comparison should test independently verified, dated source corrections and additional evidence for the remaining profiles. Keep unresolved contradictions in review and include adversarial cases such as valid identifiers attached to the wrong company.

## Validation and limits

| Cohort                           | ER0 review | ER5 existing | ER5 with feeds | ER5 exposure blocked with feeds |
| -------------------------------- | ---------: | -----------: | -------------: | ------------------------------: |
| Bank, 25,000 groups              |     74.04% |       64.39% |         54.05% |                          46.58% |
| Previously inspected, 500 groups |     70.60% |       62.80% |         53.00% |                          46.80% |
| Fresh, 2,000 groups              |     74.75% |       64.50% |         53.80% |                          45.70% |

All 36 cohort, stage, and evidence combinations had zero observed false links and zero incorrect released reports. The grader checked withheld profile identities, control scope, exposure components, collateral, limits, and excess amounts. ER0 decisions and candidate lists matched the stored indexes. Their file digests were unchanged.

The synthetic registry and historical records use the same generator as the current sources. Expected availability was 40% and 50% respectively. The replay generated 168,159 credentials and 209,730 history records, of which 150,929 and 175,158 passed verification. These are scenario assumptions. The resolver never reads the evaluation labels. Scoring weights came from a separate 4,000-family training seed.

The supplemented fresh run added 2,366 links with zero observed errors. Assuming independent trials, the one-sided 95% upper error bound for those additions is about 0.127% (`1 - 0.05 ** (1 / 2366)`). Shared group characteristics and a common generator make that assumption optimistic. The experiment cannot establish zero real-world risk. The CSV's `zero_error_upper_95` covers all accepted links at each stage. Repeated stages share records and must not be pooled.

## Reproduction and evidence

Use the [enterprise setup](enterprise.md) and run from the repository root. The full comparison reads the previously seeded, resolved, and verified `bank` (25,000 groups, seed 42) and `holdout` (500 groups, seed 1199) snapshots. The fresh cohort is generated in memory. To use just that cohort without running the database services, append `--snapshots fresh` to the first command and substitute `fresh` for `bank` in the second. Always pick a new output folder.

```bash
.venv/bin/python -m esi.linkage output/er-study/reproduction
.venv/bin/python scripts/er_residuals.py output/er-study/reproduction/bank
```

Local evidence lives in `output/er-study/v1/`. The run took about 54 seconds with no hosted API calls. The earlier pilot setup stopped on a missing count in an older verification file. Its output remains in `output/er-study/setup/`. The corrected pilot passed in `output/er-study/qualification/` before formal scoring.

- `comparison.csv` contains the 36 results. `run.json`, `model.json`, and `complete.json` retain source fingerprints, fitted weights, and the comparison digest.
- Each cohort has `summary.json` and `evidence.sqlite`. The fresh folder also holds its baseline and labels.
- Each evidence condition contains `ER0.csv` through `ER5.csv`, one row per group. Blocked groups have blank amounts. `changes.jsonl` stores each newly accepted local ID, KYC ID, stage, and reason. `failures.jsonl` records new errors.
