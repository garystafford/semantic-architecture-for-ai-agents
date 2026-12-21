# Phase 1.1 enterprise data

Use the `phase11` snapshot to explore credit limits, shared collateral, and identity review across the five independent services. This is the user-approved Phase 1.1 synthetic data revision (December 19, 2026 local time, seed 42). The existing `bank` default and [Phase 1](enterprise-phase1.md) are separate. The reference date remains December 31, 2025.

```bash
python -m esi --source enterprise --snapshot phase11 --kyc-id K9AA428194BA4693E --validate
python -m esi --source enterprise --snapshot phase11 --entity "Meridian Global Holdings" --validate
python -m esi.enterprise review --snapshot phase11 --limit 10
```

Rockford Mining Holdings Limited has 250 linked companies. Its 104 currently controlled companies, including the parent, have $3,420,165,559 of gross exposure against a $3,715,350,000 group limit. Meridian retains its original $322 million of exposure and $72 million breach.

## What was calibrated

[The Collateral Channel and Bank Credit, Table 1A](https://www.federalreserve.gov/econres/feds/files/2022024r1pap.pdf#page=10) describes US nonfinancial corporate borrowers from 2013–2019. It provides historical reference points for the synthetic portfolio. The study and this multinational demo have different populations and product mixes. The table compares selected measures across 108,215 synthetic legal borrowers with facilities. Ten borrowers in two fixed example families lack simulated financial statements and are excluded from this calibration table only.

| Borrower measure                                | Published reference |                 Phase 1.1 |
| ----------------------------------------------- | ------------------: | ------------------------: |
| Median assets                                   |                $21M |                   $20.89M |
| Mean debt to assets                             |                 64% |                    63.50% |
| Committed credit, 25th / 50th / 75th percentile |    $2M / $4M / $16M | $1.90M / $4.09M / $16.56M |
| Mean utilization                                |                 46% |                    45.31% |
| Utilization, 25th / 50th / 75th percentile      |      2% / 47% / 81% |   1.99% / 46.65% / 80.82% |

The source reports credit-line utilization. The synthetic proxy averages each legal borrower's drawn balance divided by total facility commitments, counting each borrower once. Comparisons are approximate. Tail values, dependence between borrowers, and business assumptions remain synthetic.

[Basel credit risk principles, Principle 5](https://www.bis.org/committees/bcbs/basel-consolidated-guidelines/module/cri/10) inform aggregation across counterparties and product types. The application uses its existing active-control scope and gross commitment measure, which does not implement regulatory exposure or every form of economic interdependence. Draws change the split between drawn and undrawn balances. Gross exposure changes with committed amounts, market values, and guarantees.

The [generator](../esi/enterprise/phase11.py) uses borrower scale, leverage, planned product mix, dated control, and credit quality. The July 2025 limit uses information available at approval. Limits are computed before year-end activity. Credit demand, ratings, and price movements vary afterward. The earlier limit uses a synthetic forecast of the same underlying business. This is a cross-sectional demo with 13 monthly valuations, unsuitable for historical credit backtesting.

## Identity and reporting controls

The five services remain MongoDB for KYC, two separate PostgreSQL instances for core and risk, MySQL for lending, and ClickHouse for trading. Phase 1.1 adds financial attributes to KYC parties and 465,521 dated case files in `e3_phase11_identity_history` in MongoDB. Source profiles retain their local IDs. The SQLite index holds identity decisions. Financial amounts still come from native sources during each report.

The [FFIEC examination procedures](https://bsaaml.ffiec.gov/manual/AssessingComplianceWithBSARegulatoryRequirements/01_ep) inform the treatment of verification evidence and discrepancies. The synthetic backlog and review probabilities are scenario assumptions. They do not estimate industry review rates.

- The generator simulates different remediation backlogs by group and source. It uses synthetic identities to create records and documents from the same master, including 34,041 upstream corrections. Historic defect tags describe original inputs. The original Phase 1 data remains available for comparison.
- The [resolver](../esi/enterprise/review11.py) reads source evidence without answer keys. It requires continuity from onboarding to a recent document check, two unique identifiers, compatible dates, and an exact name or alias on the documentation. Servicing contracts provide additional corroboration when available. Contradictions, close rivals, and unresolved ambiguity remain reviewable.
- A weak possible rename can only be set aside with an exact name, city, and incorporation date on the leading candidate, a sufficient score margin, and the same strict documentation. No stronger competing identifier is overridden.
- Unlinked profiles without current financial or rating references stay in the review queue and can appear as advisories. Unresolved financial references block release. A missing linked limit can also cause strict graph validation to reject the report. The checker records that failure separately and returns no figures. Other graph violations stop validation.

## Population checks

The [report runner](../scripts/report_phase11.py) enumerates roots from MongoDB and executes the actual enterprise reporting function, including RDF graph construction, SHACL validation, and the agent's deterministic breakdown. The final run used eight local processes with independent native connections. The [verifier](../scripts/verify_phase11.py) uses the private answer keys separately to reconcile all controls, accounts, commitment balances, guarantees, valuations, unique collateral, and group limits, then checks every released amount. No model or scored agent experiment runs.

Phase 1.1 contains 16,670,088 source records. The original bank and Phase 1 had matching before-and-after checksums on all 30 source collections and tables and their local files.

| Check                                                                |                   Result |
| -------------------------------------------------------------------- | -----------------------: |
| Groups reconciled against the five sources using held-out identities |          25,000 / 25,000 |
| Groups with open identity reviews                                    |   1,262 / 25,000 (5.05%) |
| Observed false links                                                 |              0 / 463,314 |
| Reports released, including 32 with advisory reviews                 | 23,770 / 25,000 (95.08%) |
| Incorrect released reports                                           |               0 / 23,770 |
| Incomplete reports with no breach decision                           |                    1,113 |
| Graph rejections for a missing linked limit                          |                      117 |
| Expanded families with complete reports                              |        116 / 125 (92.8%) |

Every report attempt followed the five-source path. Of the 23,770 complete reports, 20,290 included explicit record references from all five sources. Some companies have no derivatives. FX rates still come from trading, but the report evidence list does not include FX IDs. A source read alone does not establish that a particular financial answer needed all five.

| Gross exposure relative to limit | All groups using known identities | Expanded groups using known identities | Released reports only |
| -------------------------------- | --------------------------------: | -------------------------------------: | --------------------: |
| Below 90%                        |                            20,125 |                                     84 |                19,154 |
| 90% through 100%                 |                             2,557 |                                     13 |                 2,437 |
| Above 100%                       |                             2,318 |                                     28 |                 2,179 |

Median gross exposure was 75.76% of the limit for the whole synthetic portfolio and 78.53% for the expanded groups. The 90% boundary is an analysis convention. The simulation imposes no industry breach-rate target. Actual distribution and review rates reflect this generator, with shared master data and simulated remediation. Of 469,158 source profiles, 2,254 remained under review and 3,590 had no supported candidate. No linkable profiles were missing from both the accepted links and review candidates.

The first attempt stopped after writing 200 reports when an unlinked risk limit failed SHACL validation for `K02614D056FEAFB7F`. The initial index, code, verification, and partial results are preserved under `output/enterprise/phase11/validation/`. Revision 2 added the weak-rename check and recorded missing-limit rejections. It verified 84 additional links but left their alternate candidates in the queue, overstating the count by 48 groups. Its results in `output/enterprise/phase11/full_validation/` are superseded. Revision 3 removes all candidates of each promoted profile from the queue, preserves them in the decision trace, and compares the entire queue to every unresolved candidate before installing the index. All 25,000 application reports were regenerated. These are development checks on one synthetic population. They provide no independent estimate of real-world matching accuracy.

## Reproduce without overwriting a snapshot

Run from the project root in the Python environment with the five [services provisioned](enterprise.md). Use a fresh snapshot name and output directory. These commands create a full additional dataset. For the existing snapshot, read the reports in `output/enterprise/phase11/validated/`.

```bash
umask 077
mkdir -p output
python -m scripts.fingerprint_baselines > output/before.json
python -m esi.enterprise.phase11 --snapshot phase11_replay --seed 42
python -m esi.enterprise resolve --snapshot phase11_replay
python -m esi.enterprise verify --snapshot phase11_replay
python -m scripts.report_phase11 --workers 8 --snapshot phase11_replay --out output/enterprise/phase11_replay/validated
python -m scripts.verify_phase11 --snapshot phase11_replay --out output/enterprise/phase11_replay/validated
python -m scripts.fingerprint_baselines > output/after.json
cmp output/before.json output/after.json
```
