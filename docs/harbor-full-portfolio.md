# Harbor Credit · Full corporate book

Phase 7 covers the separate `hc_full1` synthetic snapshot at the December 31, 2025 close. The December 22, 2026 authorization covers local implementation, reconciliation, independent review and validation. The [original bank](harbor-credit.md) and the [four-parent example](harbor-portfolio.md) have separate data, resolution indexes, graphs and release histories. The requested segment consists of European manufacturing parents rated below investment grade and their worldwide controlled subsidiaries.

## What can be reported

The full book is measurable. **The definitive segment amount and concentration are unavailable.** The service returns `status=incomplete`, `eligible_usd=null` and `share_pct=null`. It preserves the known eligible subtotal under `known_usd.eligible`. Substituting that subtotal for the full numerator would treat unresolved instruments as if none could qualify.

| Allocation at close | Confirmed roots | Measurable gross exposure in USD |
|---|---:|---:|
| Eligible | 2,962 | 679,038,712,562 |
| Ineligible | 36,934 | 8,560,826,233,204 |
| Eligibility unknown for an identified root | 4,476 | 989,348,648,834 |
| Identity unresolved | — | 2,785,720,405,400 |
| **Total** | **44,372** | **13,014,934,000,000** |

The two unallocated rows sum to **$3,775,069,054,234**. Of 139,337 instruments in these rows, 46,578 have a known root with unknown eligibility and 92,759 lack reliable identity attribution. There are zero missing monetary observations at close and zero excluded contracts. No unresolved amount has been replaced with zero.

The 25,000 generated group heads are a source reconciliation signal. A further 19,372 parties have dated absence declarations and only minority or expired incoming relationships. Of the 44,372 confirmed roots, 17,991 stand alone and 26,381 control subsidiaries. The graph contains 71,900 active direct control assertions. The service excludes 14,719 minority and 4,653 expired paths from control. All parties reconcile. Zero ownership components required quarantine.

Of the 30,474 unresolved reviews, all have bounded candidate sets. At root level, 5,888 grades lack a usable review, 12,697 are stale and 394 are affected by a disputed subject. These issues affect 18,979 roots, of which 14,503 are already ineligible by jurisdiction or activity. The other 4,476 remain unknown.

## Source population

[Generation](../scripts/full_release.py) uses seed 1407 and 25,000 generated groups. It keeps the original generator's ordinary identity defects, stale ratings, historical marks, shared collateral and minority and divested interests. A separate deterministic draw creates a synthetic primary filing for each party. Neither the sector name nor a grade determines the filing. The source-owner extension uses synthetic timing assumptions, including incorporation as the start of a facility or guarantee and a fixed 2025–26 trade term. All issued contracts in this release are active at close. Cancellations, the last active day, missing amounts and deliberately invalid contracts are exercised in isolated tests.

The [inventory pass](../esi/enterprise/synthetic.py) issues contracts and servicing accounts before the observation pass. The passes use the same contract schedule and deterministic key stream. They represent one synthetic bank. The inventory check is independent of the service calculation, and it cannot establish the realism of the generating distribution.

| Source | Verified population |
|---|---|
| KYC in MongoDB | 116,272 parties, 91,272 direct assertions and 116,272 each of registrations, activity filings and parent declarations |
| Core in PostgreSQL | 108,026 local customers, 269,401 registered accounts and balances, 8,885,251 postings |
| Lending in MySQL | 114,788 borrowers, 167,904 facilities, 52,963 guarantees and 57,782 pledged assets |
| Trading in ClickHouse | 74,301 counterparties, 337,161 trades, 674,322 marks and eight rates |
| Risk in PostgreSQL | 127,641 subjects, 232,544 ratings with corresponding review events and 50,000 ceiling records |

The existing resolver received native directory evidence only. It accepted 366,418 local IDs, referred 54,766 to review and left 3,572 unmatched. The identity index retains candidates. The graph contains accepted links only. Of the 58,338 unresolved IDs, 37,212 have products, 15,237 have reviews and 5,889 have neither. Source counts include unlinked records. The Core ledger reconciled at load time. The request reads balances and the service does not need posting access.

## How the service computes the book

1. [Publication](../scripts/full_publish.py) reads KYC and the directories under dedicated, read-only `hc_full1_*` accounts. It checks source fingerprints, reads the restricted SQLite resolution index and writes the party, ownership, dated evidence, accepted identity and reference graphs. [Jena](../harbor/Portfolio.java) applies publication SHACL to batches and checks the stored triples. Neither financial observations nor a membership table enter Fuseki.
2. After a portfolio grant passes, [FastAPI](../esi/harbor/full.py) reads the full native populations through 22 source operations. [SPARQL](../esi/harbor/full_graph.py) retrieves accepted links, classification fields, the reference hierarchy and the OWL Micro control relation. FastAPI reconciles the fields with native source records, checks each membership path and uses the disclosure and every incoming source edge to reconcile parent flags. A change from a historical nonparent to a confirmed root requires a dated absence declaration and evidence that each prior relationship was minority or expired.
3. [Classification](../esi/harbor/book_classification.py) applies the parent's registered jurisdiction, approved principal activity and latest effective review known by cutoff. An unresolved review that could affect the selected grade blocks reliance on it. A conclusive failure of geography or activity is sufficient for ineligibility. Neither a local subject ID nor an unresolved servicing account can silently promote an exposure to a confirmed segment.
4. [Valuation](../esi/harbor/full_finance.py) streams the entire book without a segment filter. It holds servicing accounts with their facility and checks contract IDs, local owners, currencies, closing dates and registers in both directions. Four local workers apply the [same financial rules](../esi/harbor/book_finance.py) and pySHACL to temporary RDFLib graphs in batches of up to 1,250 primary instruments. Shared collateral is recorded separately. The service counts the rounded facility commitment once, split between drawn and undrawn. A missing ceiling has no effect on gross exposure.
5. A [second calculation](../scripts/full_inventory.py) starts at the native registers, joins observations in their respective systems and uses Decimal half-up conversion to whole USD. A [restricted audit](../scripts/full_audit.py) reconstructs the instrument, component and attributed-party digest from each request. It checks allocations, root counts, paths, component sums, account coverage and denial traces separately. The inventory control file and operator scripts stay outside the service images. FastAPI packages the application modules, including the original synthetic generator, but the request path never calls the generator. Neither service receives evaluator files.

## Independent financial control

| Component | USD |
|---|---:|
| Drawn | 6,368,375,700,000 |
| Undrawn | 3,171,941,500,000 |
| Closing derivatives | 2,176,569,600,000 |
| Guarantees | 1,298,047,200,000 |
| **Corporate gross commitment exposure** | **13,014,934,000,000** |

The 558,028 primary instruments exclude the 269,401 account legs. Exactly 337,161 historical marks fall outside the close. The independent inventory identified 41,331 facilities, 44,426 trades and 7,002 guarantees with unresolved identity. Together they account for $2,785,720,405,400 of measurable gross exposure.

## Validation on December 22, 2026

The [redacted verification receipt](harbor-full-verification.json) identifies the active bundle `2ffc10e5…`, source manifest, index, two graphs, instrument and allocation digests, counts, timings and denial records. Run `.venv/bin/python -m scripts.full_receipt` in the worktree to reproduce it from the private evidence. The receipt contains no client credentials or individual party, account or contract IDs.

- **Source fidelity.** Every group regenerated with seed 1407 matched the original generator's native rows at commit `a79898f7`. The new inventory and evidence collections are additional. No evaluator answers or identity overrides were used. Source fingerprints matched 3,546,013 rows across the 22 request populations, plus a separate load-time ledger check.
- **Inference.** Jena validated 922,823 assertions and reference objects. In an isolated transitivity diagnostic the selected parent had four controlled descendants, two after removal of the transitivity declaration, and four after restoration. Both live membership queries returned 114,786 distinct ancestor–descendant pairs. The service used 71,900 active direct control assertions and explained the resulting groups without adding members in Python.
- **Reconciliation.** REST and MCP each read all five native systems, 22 populations and the same eight business SPARQL queries. They each ran 448 financial SHACL batches. Both independently matched all 558,028 registered instrument values and attributed parties, and all 269,401 servicing legs reconciled. The allocation digests matched each other. A negative test with swapped parties or offsetting values preserved the aggregate and failed the individual comparison.
- **Authorization.** Each interface denied all four unauthorized roles and the two out-of-scope requests. Six denials were logged against the REST operation and five against the MCP operation. The fully denied MCP principal was rejected during authentication before dispatch. Three body-free authentication denials cover this check and two Meridian checks across the two activations. All denied events were free of native reads, graph reads, and output.
- **Rollback.** Between the REST and MCP runs, Compose recreated the two services on the preserved four-parent bundle `224988a8…`. Both interfaces again returned $80 million of $200 million, or 40%. The full bundle was then reactivated from the same sealed images and six named volumes. Meridian returned $322 million and a $72 million breach at each stage. The small-book result applies only to the rollback release.
- **Regression.** 200 tests passed and six opt-in tests were skipped in the default run. The three Harbor opt-in tests ran separately during the live sequence. The other three legacy database checks were outside this run. Starlette test-client and RDFLib serialization deprecation warnings remain. The isolated fixtures cover the inclusive date boundaries, 365 and 366 days, late reviews, same-root duplicate paths, multiple roots, cycles, invalid joins and missing marks.
- **Review changes.** A resolved owner conflict between two account legs now blocks a facility even when Lending's borrower is unresolved. Valued observation nodes carry explicit minor amounts, currencies and rates through pySHACL. A present USD rate must equal 10,000 on the scaled basis. The audit checks every attributed instrument and counts authentication denials separately from tool denials.

### Independent review

**Passed with no material phase 7 blockers.** After the fixes, an independent reviewer reconstructed control paths and root classifications from saved evidence, reconciled both request streams to the source-owner inventory and checked all 74 implementation hashes, 22 source fingerprints, both private evidence digests, the volume mounts, rollback target and denials. The review confirmed the allocation amounts and the decision to withhold the definitive segment numerator and concentration. This review covers local service behavior and offline recalculation. Agent preflight remains separate.

### Resource observations

| Local operation | Elapsed time |
|---|---:|
| Creation, native verification and identity resolution | 203.7 s |
| Publication including graph validation | 233.9 s |
| Separate inventory control | 8.9 s |
| Full REST request | 292.7 s |
| Full MCP request after rollback | 312.0 s |

Each transport was measured once after service recreation. These observations include fresh source reads, graph work, validation and evidence capture. They do not support a transport speed comparison or an interactive latency commitment. The local Docker VM reported eight CPUs and 7.75 GiB of memory. In 72 samples per service during the rehearsal, the largest observed memory readings were 2.614 GiB for Fuseki and 1.665 GiB for FastAPI with its workers. These are sampled readings and exclude the five databases. The two private streams and audit events occupy about 279 MiB locally. Requests share the application's operation lock, so a full-book request can delay unrelated operations.

## Local operation

Both REST `POST /v1/portfolio/analyze` and MCP `analyze_portfolio` accept `{}` for the fixed scope. [The local example](harbor-portfolio.md) uses the separate portfolio grant. Check the snapshot and release on every answer. An ordinary request scans the complete release and creates a private evidence stream. Allow for the measured runtime above. Local clients that use a shorter timeout can disconnect before the result arrives.

Preserve the images, named volumes, local credentials and the matching release directory. For normal restarts use the sealed configuration. Do not rerun source creation or publication.

```sh
root=output/phase7
release="$root/$(cat "$root/active")"
docker compose --env-file "$release/compose.env" -f "$release/compose.portfolio.yaml" ps
docker compose --env-file "$release/compose.env" -f "$release/compose.portfolio.yaml" up -d --no-build
```

The [deployment script](../scripts/full_deploy.py) is scoped to the original local Meridian and four-parent releases. The initial sequence is `scripts.full_release`, `scripts.full_inventory`, `scripts.full_publish`, then `scripts.full_deploy`, each run as a Python module with a private umask. New source or policy corrections require their own version. The local HTTP and MCP tests exercise the application interfaces directly. They provide no evidence about hosted model behavior or agent performance.
