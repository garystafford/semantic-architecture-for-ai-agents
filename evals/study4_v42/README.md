# Harbor Credit Study 4.2 · Draft 4

**December 21, 2026.** The three architectures share 25,000 registered groups, one identity directory and 13 analyst documents. [Validation and preflight findings](results.md) separate the offline software checks from actual agent attempts. The 54 scored conversations are not authorized.

The [approved design](../../../../ChatGPT/Ontology/Harbor-Credit-Study-4.2-research-design.md) and [18 assignments](../../../../ChatGPT/Ontology/Harbor-Credit-Study-4.2-draft-4-assignments.csv) live in the sibling article workspace. [Approval](approval.json) identifies the exact versions and permission. Earlier pilots remain separate.

## What is built

| Configuration                              | Available tools                                                                                                                                                          |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| A · Databases                              | Read-only native SQL and MongoDB queries, catalog, shared identity directory and business documents, joins, expressions, aggregation, traversal, evidence and submission |
| B · Databases and ontology                 | A plus dated control inference and relationship proofs across retrieved records                                                                                          |
| E · Databases, ontology and semantic layer | B plus governed facility, gross, limit, call, protection, net and dependency measures                                                                                    |

[Questions and schedule](contract.py) cover default contagion, shared collateral, acquisition attribution, consolidated limits, common dependencies and circular guarantees. Three repetitions give 54 scored attempts. The separate three unscored attempts share one question covering the whole bank. The implementation gives agents query access in place of the application's predefined reports, as specified in Draft 4.

[Analyst text](documents.py) consists of seven display passages and six simulated dictionary and product notes. Only document records enter search. The agent has no file browser, developer documentation, answer keys, example answers or reference plans. D2 is absent.

[Native sources](sources.py) retain MongoDB for KYC, separate PostgreSQL instances for Core and Risk, MySQL for Lending and ClickHouse for Trading. The original SQLite file supplies identity decisions only. The fixed extension adds 1,485,360 synthetic records in 14 separate tables and collections. The original 16,670,088 records remain in place. Do not rerun generation, initialization or reader provisioning on this installation. The generator and schema digests plus the seed are in the local generation record.

## Local evidence

Paths below are relative to the repository. The ignored output directory holds private evidence. Keep it out of the analyst corpus and Git.

| Check             | Evidence and interpretation                                                                                                                                                                                                                                                                                                                              |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Source integrity  | `output/native/study4-v42/before.json` and `after.json` are byte-identical for bank, Phase 1 and Phase 1.1. The additive dataset has separate insertion and source digests.                                                                                                                                                                              |
| Interface parity  | `interfaces-1797827074247541000/interfaces.jsonl` under that directory records all three configurations reaching 25,000 roots, 168,175 dated control paths and the same document digest. The E check materialized 197,259 collateral claims, of which 3,438 were marked for review. These are engineering counts, with no claim about model performance. |
| Metrics           | `native-1797826618341732000/checks.jsonl` records gross usage and limit processing at both closes plus dated dependency shares. Missing historical guarantee inception remains uncertain. The implementation withholds affected gross amounts.                                                                                                           |
| Practice question | `practice-check-1797827131098450000/checks.json` confirms a five-source example and a separate blocked example against live identity exceptions. Private witness identifiers are separate from the model input. The scan provides technical checks only.                                                                                                 |
| Regression checks | 56 passed, including 21 local transport cases with a stub that requests the catalog and stops. These verify routing and rejection of an incomplete response. They do not evaluate agent quality.                                                                                                                                                         |

The independent reviewer closed both reported practice-question defects after inspecting the corrections. This was a static review. The native checks and regression tests were run separately by the implementation team.

The first metric smoke check failed on the currency column mapping. An earlier interface test had a keyword collision and the practice selector initially compared Python dates to strings. Those code issues were corrected without regenerating the data. The review also identified residual capacity, eligibility, prior surety timing, practice scope and evidence gaps. Regression checks cover residual allocation, expired contracts, dated proof paths, identifier and FX provenance, a KYC-only amount and a missing unresolved member.

## Reproduce the unpaid checks

Use the project environment with [pinned dependencies](requirements.txt). Run from the repository root. The first two commands work without model credentials. The remaining commands read the existing local synthetic services using study accounts and write fresh private diagnostics. No command below invokes a model.

```sh
.venv/bin/python -B -m pytest -p no:cacheprovider -q evals/study4_v42
.venv/bin/python -B -m evals.study4_v42.run
env POLARS_MAX_THREADS=3 .venv/bin/python -B -m evals.study4_v42.integration
env POLARS_MAX_THREADS=3 .venv/bin/python -B -m evals.study4_v42.native_checks
env POLARS_MAX_THREADS=3 .venv/bin/python -B -m evals.study4_v42.check_practice
```

## Release boundary

[Runner](run.py) defaults to a status display. The approved hash registry is empty. Preflight and scoring have separate spend and execution gates. The revised runner has no conversation deadline or model-request count limit. It still applies a 30-second limit per native database statement, returns 100 preview rows, and disables automatic model retries. The budget reservation applies before every request. MySQL errors 1292 and 1525 return a correctable statement error. Authentication, connection, and unrecognized faults still suspend the release. Local limits include 512 statements, 64 operations per batch, 40 million rows per native result and 3 GB of request-local working storage. Qualification must confirm those settings and the remaining compute and retrieval limits for every configuration.

The independent reviewer examined all 18 offline pairs and the two private practice cases. The implementation team also generated the synthetic data. This overlap and uncertainty about how realistic the generated relationships are limit interpretation. The subsequent authorization covers the unscored practice stage alone. The [original decision](approval.json) remains the historical implementation authorization.

[Grading](grading.py) consumes a separately sealed business reference, per-configuration access decisions and independent submission adjudication. A supported policy referral earns judgment credit while the business decision remains incomplete. A referral for an actual missing fact may itself be complete. Independent analysts must produce the reference, assess the six held-out changes and sign off the access decisions. No implementation output is used as its own answer key. The score release also requires measured and audited preflight evidence, a new estimate and separate approval. The practice attempts provide no scored results.
