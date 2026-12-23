# Enterprise data and entity resolution

A bank has two customer files for Meridian Global Holdings. One says `MERIDIAN GLOBAL HLDGS PLC` and lacks both registration and tax identifiers. Another company in Ireland has almost the same name and the same registration number as the British parent. How much exposure belongs to the British group?

See [Phase 1 enterprise data](enterprise-phase1.md) for the expanded groups, 13 monthly valuations, and a comparison with the original bank.

See [Phase 1.1](enterprise-phase11.md) for the calibrated portfolio, identity histories, and validation results across all 25,000 groups.

## Inspect the existing bank

Run these commands from the project directory with Docker Desktop running. The first query shows source fields before normalization, the matching evidence, and competing candidates.

```bash
docker compose -f compose.data-sources.yaml up -d --wait
source .venv/bin/activate
python -m esi.enterprise inspect --entity "Meridian Global Holdings"
python -m esi --source enterprise --haircut 30 --validate --graph output/enterprise/bank/meridian.ttl
python -m esi.enterprise inspect --entity "Mariner Distribution Ltd"
python -m esi --source enterprise --entity "Meridian Global Holdings Ltd"
python -m esi.enterprise review --limit 10
python -m esi.enterprise verify
ESI_TEST_ENTERPRISE=1 python -m pytest -q
```

Use `--kyc-id K41C2E6C503760455` for the GB parent on seed 42 when a legal name is ambiguous. The optional model path uses the same bank via `--source enterprise --ask` and requires the AI extra, model, and API credentials. All commands above run locally.

## Build a separate snapshot

Python 3.11, Docker Compose, and the project's five services are sufficient. For a new checkout, replace `example` with `bank` to use the default name. Start with 100 groups for development, then choose a fresh snapshot name for 25,000 groups.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[databases,test]'
docker compose -f compose.data-sources.yaml up -d --wait
python -m scripts.provision_native bootstrap-kyc
python -m esi.enterprise seed --snapshot example --groups 100 --seed 42
python -m esi.enterprise resolve --snapshot example
python -m esi.enterprise verify --snapshot example
python -m esi --source enterprise --snapshot example --validate --haircut 30
```

Each seed creates new tables and collections. Existing snapshot names are refused. Writes commit in batches across five services. After an interruption, use a new name. Treat the source tables as fixed after seeding. Run resolution again after changing identity data, since the index is a local materialization. The legacy `--seed-db` command works only on the original baseline.

## Where to look

Every table or collection below has the prefix `e3_bank_` for the default snapshot. For example, use `SELECT * FROM e3_bank_customers LIMIT 5` in the core PostgreSQL database.

| Service             | Collections or tables               | Grain and sources of variation                                                                                                                   |
| ------------------- | ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| MongoDB, kyc        | parties, ownership                  | KYC master with addresses, aliases, incorporation dates, review dates, and industry. Dated control or minority rights and ownership percentages. |
| PostgreSQL, core    | customers, accounts, postings       | Independent CIFs, branch and currency, one or more accounts per credit line, and 12–54 irregular postings per account.                           |
| MySQL, lending      | borrowers, lines, sureties, pledges | Commitments, servicing references, maturities, spreads, guarantee forms, and dated shared collateral appraisals.                                 |
| ClickHouse, trading | counterparties, marks, fx           | Shortened trading names, derivatives by book and product, two valuation dates per trade, and eight synthetic FX rates.                           |
| PostgreSQL, risk    | subjects, ratings, ceilings         | Dated grade and outlook changes, stale credit reviews, and prior and current policy limits.                                                      |

The generator creates families of 1–18 companies in 12 jurisdictions. A family can contain a divested business and descendants of a minority investment. Only active control edges as of December 31, 2025 contribute to consolidation. The ontology materializes indirect control. No source party file outside KYC contains the KYC key. The servicing reference links a contract in lending to its accounts in core. Both customer identities must independently agree before the loan is counted.

In `output/enterprise/<snapshot>/`, `manifest.json` records source counts and seed, `resolution.sqlite` stores the identity decisions and review candidates, and `verification.json` holds the measured results. Only the evaluator reads `evaluation.jsonl`. It contains expected links, scope membership, and financial totals. Keep it out of agent inputs.

## How a match is made

1. Normalize case, accents, spaces, common abbreviations, and legal suffixes. Preserve leading zeros. Scope registrations to the jurisdiction of incorporation.
2. Retrieve possible KYC matches using registration, tax ID, legal name, aliases, and incorporation date. Compare spelling variants within the candidate set.
3. Score registration and tax matches at 60 points each. Exact normalized names or aliases earn 40, close spellings 33, truncated names 20, possible renames 10, incorporation dates 30, postcodes 15, and cities 7. Scores are rule weights, with no probability interpretation.
4. Send identifier conflicts, contradictory incorporation data, or a top-two gap below 15 points to review. A supported identifier requires at least 80 points. Without one, a name or near match also needs incorporation date, city or postal evidence, and at least 70 points. Profiles over 730 days old without a corroborated identifier require review. No supported candidate yields an unmatched record.
5. Keep each local ID and its evidence. Several IDs can represent one company. Multiple customer files do not create additional exposure by themselves. Only product records contribute amounts.

The `decisions` table holds one row per source profile. The `concerns` table links uncertain profiles to all plausible KYC candidates. A group with a review candidate or missing supporting data returns a matched subtotal and suppresses the breach calculation. An unmatched record with no candidate cannot be assigned to a group. A resolved report covers the records the engine could associate with it. Review is a queue for inspection. There is no automatic correction or write-back.

## Read the Meridian examples

- The British parent and the Irish look-alike both use registration `07482931`. Jurisdiction separates them. In core banking, CIF `CB5D777BF329FD5AC` has neither registration nor tax ID. Its alias, Leeds address, and incorporation date support the match to the British parent.
- The British parent controls Logistics and Treasury. Logistics controls Components and Freight Services. Ventures is a minority holding, Pacific Trading sits below Ventures, and Legacy Distribution has a terminated relationship. Five included companies preserve the $322M exposure and $72M breach. A 30% haircut leaves $70M in unique collateral.
- Two British companies use the alias Mariner Distribution and share a Bristol postcode. The risk profiles lack identifying numbers and incorporation dates. Both candidates score 62. The Irish group's report flags the ambiguity and withholds a breach decision.

## Validation and limits

The verifier checks every table count, each account's posting sequence and closing balance, source profile IDs, and all match decisions against synthetic labels. It samples up to 18 groups to check membership, independently calculated totals on resolved reports, and suppression of final decisions on incomplete reports. It does not independently recalculate every group's exposure. Coverage counts automatic links divided by all profiles. Recall divides correct links by profiles with a known counterpart. Precision divides correct links by automatic links.

Values use minor currency units and fixed synthetic closing rates, rounded to whole USD once per instrument. The trading calculation uses one current mark per trade. Facility balances combine account legs before rounding. The demonstration omits historical FX, legal netting, collateral allocation, and regulatory capital calculations. KYC is treated as an authoritative master. Company names, addresses, credit behavior, and defect frequencies come from generator rules. Results on another seed exercise the same assumptions and cannot establish real-bank matching accuracy.

## Measured local snapshots

| Measure                                   | bank, seed 42 | holdout, seed 1199 |
| ----------------------------------------- | ------------: | -----------------: |
| Corporate groups                          |        25,000 |                500 |
| Source records                            |    10,942,531 |            220,629 |
| Profiles checked against KYC              |       423,151 |              8,568 |
| Automatic links                           |       364,705 |              7,393 |
| Manual review                             |        54,874 |              1,103 |
| Unmatched                                 |         3,572 |                 72 |
| Incorrect automatic links observed        |             0 |                  0 |
| Recall among linkable profiles            |        86.92% |             87.02% |
| Groups with one or more review candidates |        18,511 |                353 |

The error scenarios deliberately stress the review queue. The group count includes uncertain records that may lack current financial products. It measures review workload under this policy. The 18,511 affected groups are 74.0% of the main snapshot. This rate is sensitive to the injected defect mix and the decision to flag every plausible candidate. The second seed was run after choosing matching rules and shares the same generator and two anchor scenarios.
