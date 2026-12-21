# Harbor Credit study 2 · Reuse across applications

**Decision.** Keep both implementations as references. For these six changes, a centralized relational service met the same transfer criteria as the ontology-backed service. There is no measured reason here to migrate a working relational implementation solely to improve downstream rule reuse. This result also gives no basis for removing the existing ontology.

## Observations

| Observation                                           | Relational semantic service | Ontology-backed semantic service |
| ----------------------------------------------------- | --------------------------: | -------------------------------: |
| First-attempt reuse across the two downstream clients |                       12/12 |                            12/12 |
| Reuse on T2–T5 alone                                  |                         8/8 |                              8/8 |
| Initial consumer observations                         |                       72/72 |                            72/72 |
| Final consumer observations                           |                       72/72 |                            72/72 |
| Original task regressions passed per checkpoint       |                     180/180 |                          180/180 |
| Successful rollbacks                                  |                         6/6 |                              6/6 |
| Changes requiring a backend edit                      |                         5/6 |                              5/6 |
| Downstream edits or integration repairs               |                           0 |                                0 |
| Live credit submissions passed                        |                       72/72 |                            72/72 |
| Restricted live transactions correctly denied         |                       18/18 |                            18/18 |
| API requests / business tool invocations              |                    144 / 72 |                         144 / 72 |
| Median submission time                                |                     1.448 s |                          1.432 s |
| Input / output tokens                                 |              69,018 / 8,007 |                   69,018 / 7,958 |
| Usage-priced cost                                     |                  $0.0109053 |                       $0.0108808 |

All 144 live executions used GPT-6 Luna with low reasoning. They completed in 288 Responses API requests. No cached input was reported. The 138,036 input tokens and 15,965 output tokens cost an estimated **$0.0217861** at [standard prices](https://developers.openai.com/api/docs/pricing/). The $0.55 limit covered this live study. No paid implementation or grading calls were made. The estimate excludes engineering time and infrastructure. It is not a billing statement.

### Change evidence

A transfer required four passing cases for the credit workflow and the downstream consumer with no edits to that consumer or duplicate consumer rule. Three cases exercised business behavior and one tested a restricted transaction. Each row below represents a separate fork of the baseline. Both downstream clients passed each row in both designs.

| Change                  | Relational edit (+/−) | Ontology edit (+/−) | What changed                                                                                                                 |
| ----------------------- | --------------------: | ------------------: | ---------------------------------------------------------------------------------------------------------------------------- |
| T1 Acquisition          |                 0 / 0 |               0 / 0 | Existing control facts changed.                                                                                              |
| T2 Contractual control  |                 1 / 1 |               2 / 0 | The relational predicate recognized a new type. RDF declared a subproperty of direct control and mapped the input predicate. |
| T3 Reporting exclusions |                 6 / 1 |              13 / 0 | Both variants screened links before traversal, retaining any alternative permitted path.                                     |
| T4 External guarantor   |                 9 / 1 |               9 / 1 | Both produced a distinct one-hop review list, without adding the guarantor's exposure.                                       |
| T5 Correction           |                12 / 1 |              21 / 0 | A window calculation and a versioned assertion selection each recovered the appropriate knowledge vintage.                   |
| T6 Weighted usage       |                 1 / 1 |               1 / 1 | A weight changed in each adapter, with shared exact arithmetic and rounding.                                                 |

The patches changed a single source module per edited ticket. There were five new or revised policy behaviors per variant and no independent copies in downstream consumers. Source checks confirmed identical client files across all forks. The relational patches added 29 lines and removed 5. The RDF patches added 46 and removed 2. These descriptive counts include plumbing. The difference cannot establish labor savings. Omitting any single ticket still leaves equal transfer counts of 10/10 per variant.

## Qualifications and limitations

Both variants passed 30 original cases and the ordinary three-consumer checks before adaptation. Eight negative controls were rejected. The 12 first public passes were frozen before the sealed tests. All first-attempt and final observations agreed with the independent expectations. Batch evidence came from committed SQLite rows. All restricted reports were denied before financial reads. Both adapters also rejected a same-time conflicting correction in a separate post-study check. A clean patch replay reproduced the B and C outputs and grades byte for byte. The live review replayed every tool exchange and reconciled unique request IDs, token totals, recorded charges, and grades.

The 24 scenarios were variations on known structures, with separate scored identifiers, amounts, and questions. One Codex conversation authored the implementations in separate workspaces. Fresh coding sessions, independent active-time observations, and a blinded reviewer were not part of this execution. We therefore omit engineering effort estimates, time-to-break-even, and significance claims. The recorded task and checkpoint timestamps include automation and cannot substitute for implementation labor.

The interfaces deliberately anticipated multiple scopes, vintages, evidence, and typed metrics. Both backends could represent every ticket behind that interface. The same deterministic metric code and analyst tools served both sides. The comparison tests whether either implementation forced client changes under those conditions. It cannot attribute reuse to RDF alone, estimate the value of centralizing rules against duplicated applications, or establish parity on other domains. The model selected and reported deterministic results. Its scores are secondary to the change-transfer evidence.

## Artifacts

See [reproduction instructions](REPRODUCE.md), [protocol](README.md), and [execution notes](kit/protocol-notes.md). The local run directory is `output/adaptability/runs/reuse-001/`. It retains sealed inputs, checkpoint sources, rule diffs, logs, golden outputs, application records, SQLite databases, individual traces, and a results directory with an interactive report and CSV exports. Preserve these files for audit. The underlying article and first pilot are unchanged.
