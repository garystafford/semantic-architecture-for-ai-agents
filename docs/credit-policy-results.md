# Harbor Credit 2.0 policy verification

**All six banking questions passed.** Harbor returned the expected amounts through the semantic service against the December 31, 2025 close. All 258 group amounts matched the frozen comparison, with total gross exposure of **$54,938,327,539**. The isolated candidate used the existing five read-only source connections, the original identity indexes and its own Fuseki and semantic containers.

| Banking question                           | Expected                                       | Observed                                                                                    | Result |
| ------------------------------------------ | ---------------------------------------------- | ------------------------------------------------------------------------------------------- | ------ |
| 1. FernCoast utilization                   | 38.93% primary, 43.48% joint                   | 38.93% primary, 43.48% joint                                                                | Pass   |
| 2. Spanish borrowers with negative outlook | Two borrowers, $42,835,439 undrawn             | BayDelta and LakeStone, $42,835,439                                                         | Pass   |
| 3. Bennett acquisition                     | Three new members, $60,813,974 of $268,383,620 | Three from December 15, 22.66%                                                              | Pass   |
| 4. Common control                          | Two companies under FernCoast                  | Both complete paths matched. Facility $101,247,280, guarantee $1,303,336, trade $23,498     | Pass   |
| 5. Limit crossing                          | One crossing, $3,933,754.10 over limit         | OakLarch rose from $26,247,069.28 to $33,933,754.10 against $30 million. Credit Risk review | Pass   |
| 6. Future exposure coverage                | 546 of 627, 87.08%                             | 546 reportable, 33 unverified offsets and 48 other unavailable results                      | Pass   |

A technically approved run existed for 31 of the 33 sets with an unverified offset. Counting approvals alone would have overstated coverage. Five group-limit decisions remained explicitly under review.

## Changing policy without code changes

The same semantic image and analyst code ran all five stages. The three alternative publications each changed a single field relative to the primary edition. Their private graph assertions, source inventories and identity indexes matched the base.

| Edition digest prefix | Change                                | Observed effect                                                                                                                                                                                                                          |
| --------------------- | ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 629a172bf5c5          | Primary borrowing                     | Two facilities, $75,036,576 committed and $29,209,795 drawn. Working capital was busiest at 40.41%.                                                                                                                                      |
| ae151adc4a56          | Include full joint liability          | Three facilities, $113,448,389 committed and $49,327,829 drawn. Trade finance was busiest at 52.37%. Bennett’s acquired share became $61,153,780 of $295,989,485, or 20.66%. All 767 limit rows and 627 derivatives rows were unchanged. |
| 319b34dc3977          | Same-day rating reviews only          | The older BBB+ rating became unavailable with reason “stale”. The balance and utilization stayed the same.                                                                                                                               |
| 6ce739f4031a          | Require the stress scenario           | Zero eligible results among the same 627 sets. None of the missing amounts was reported as zero.                                                                                                                                         |
| 629a172bf5c5          | Restore the original approved package | The borrower report, rating, acquisition share, limit decisions and coverage returned to the original results.                                                                                                                           |

A second negative check removed the joint borrower mapping and recomputed the manifest digest. The service refused to start with the invalid mapping.

## Verification scope

- The independent review reconciled all five stages, including rollback. All 344 required tests passed locally with zero skips. The broader repository suite passed 709 tests with 60 skipped for separate installations, study opt-ins and unavailable historical fixtures. These counts overlap.

- [Live acceptance checks](../scripts/check_policy.py) recorded 56 passing assertions across five stages, including repeated controls. The analyst workspace displayed the expected facility utilization, membership and trading reports in a local browser. REST and MCP returned the same selected borrower result and edition.
- One borrower report ran at each of the 14 supported closes. A separate comparison of 836 protection records found 16 provider changes when later corrections were included.
- The [policy tests](../tests/test_policy_release.py) include role and mapping rejection, unsupported conditions, missing evidence, a rating cutoff, duplicate liability, contractual versus retained risk, signed-waiver requirements and legacy isolation.
- The candidate was tested locally. No hosted AI requests, scored agent comparisons, or changes to the installed bank were made. These results cover deterministic reports. Natural language planning remains unverified for this revision.

| Evidence                        | SHA-256                                                            |
| ------------------------------- | ------------------------------------------------------------------ |
| Candidate semantic image        | `3c62e92c645129125b2efe2eea9fa6f3cad861261d5e0d20bd5cfc71e017b08c` |
| Original released manifest      | `b38f7f4ade0b58eb3a851623c92102a91acd1a18a72fc65ba984cab67f452798` |
| Corporate inventory             | `63f0bb6780e67707d5f83c7ae3b283e0b05f82b4d168eae988bd7675a4d3c028` |
| Group balances before and after | `1d971717bf618ca656dd30c5060c731204ddde67535be73818b6f519c2f8cd12` |
