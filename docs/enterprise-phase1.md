# Phase 1 enterprise data

The `phase1` snapshot (profile `phase1-v1`, seed 42) uses the [same five independent databases](enterprise.md#where-to-look), with the prefix `e3_phase1_`. The default snapshot remains `bank`. Both use December 31, 2025 as the reporting date. The scale and distributions below are synthetic design choices.

## Inspect two groups

From the project root with the virtual environment active and the five services running, use the local reporting path.

```bash
python -m esi --source enterprise --snapshot phase1 --kyc-id K9AA428194BA4693E --validate
python -m esi --source enterprise --snapshot phase1 --entity "Meridian Global Holdings" --haircut 30 --validate
```

Rockford Mining Holdings Limited has 250 linked companies. Only 104, including the parent, fall within its current control perimeter. Unresolved identities prevent a final credit decision. Meridian remains a resolved comparison with $322 million in gross exposure, $100 million in collateral before the haircut, and a $72 million breach.

## Measured changes

| Measure                                             |    Original bank |          Phase 1 |
| --------------------------------------------------- | ---------------: | ---------------: |
| Corporate group roots                               |           25,000 |           25,000 |
| Legal entities                                      |          115,916 |          128,917 |
| Groups with 50–250 linked companies                 |                0 |              125 |
| Longest active chain of control, in ownership links |                9 |               16 |
| Distinct ownership start dates                      |                1 |            9,490 |
| Assets pledged by multiple legal companies          | 38,114 of 57,652 | 53,269 of 63,875 |
| Valuations per trade                                |                2 |               13 |
| Trade valuation records                             |          668,540 |        4,829,032 |
| Total source records                                |       10,942,531 |       16,204,567 |

The [generator](../esi/enterprise/phase1.py) expands one group in 200. Group size includes minority and former holdings. Active control covers 27–151 companies in each expanded family. Existing ownership rights retain their reporting-date eligibility. Some facilities change collateral assignments to increase sharing while preserving the count-once appraisal total for existing portfolios.

All 371,464 trades have marks at the last weekday of each month from December 2024 through December 2025. The original November and December 2025 marks remain intact. Earlier marks and exchange rates are synthetic. The reporting engine still answers as of December 31, 2025. Historical valuations alone cannot reconstruct past portfolios.

## Limits on use

All 125 expanded groups returned `incomplete_review_required`. The resolver and review policy are unchanged. Across the entire population, 18,555 of 25,000 groups have review candidates. Of 404,671 automatically linked profiles, zero contradicted the synthetic identity labels.

The original group limits stayed fixed as portfolios grew. Using the evaluator's known identities, all 125 expanded groups exceed those limits, with median exposure of 62.73 times the limit. The application withheld all 125 breach decisions. These groups support testing hierarchy traversal, shared collateral, and abstention. A credit decision benchmark would also need resolved groups and a range of exposure-to-limit ratios.

## Verify or reproduce

Run `python -m scripts.verify_phase1 --snapshot phase1` to compare the existing sources with the full seed-42 bank. The [validator](../scripts/verify_phase1.py) uses private synthetic labels for data checks only. With these identities, the four exposure components, distinct collateral values, and current limits reconciled for all 25,000 groups in each snapshot. The application resolves identities through its usual index. Local reports are under `output/enterprise/phase1/`.

To rebuild separately, use a fresh name. The following commands create another full copy across the five services.

```bash
python -m esi.enterprise.phase1 --snapshot phase1_replay --seed 42
python -m esi.enterprise resolve --snapshot phase1_replay
python -m esi.enterprise verify --snapshot phase1_replay
python -m scripts.verify_phase1 --snapshot phase1_replay
```
