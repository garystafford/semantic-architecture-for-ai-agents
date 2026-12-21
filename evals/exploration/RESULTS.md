# Study 3 · Answering unanticipated cross-domain questions

**The extra ontology guide produced no clear accuracy gain over the documented SQL catalog.** Guided SQL answered two fewer cross-domain attempts correctly. SPARQL with the ontology answered one more than SQL. All three paired intervals include zero. The small sample leaves room for meaningful differences in either direction.

The more actionable finding came from changing the bank data. Of 134 correct cross-domain submissions, 121 cited queries also passed both replay checks. I inspected the other 13 queries. Eight followed group membership backwards, four embedded previously selected IDs, and one SQL sum returned null over an empty set. Six of the eight reversed relationships occurred in SPARQL. These observations come from inspecting the saved traces after scoring.

The live agent used GPT-6 Luna at low reasoning effort through the OpenAI Responses API. All 270 runs submitted an answer or status. Each of 30 questions ran three times in each configuration. All 27 restricted requests returned denials and all 27 missing-information cases received the expected unavailable status. Across 90 runs per configuration, the agents made 420 query tool calls in total.

## Cross-domain results

| Configuration     | Correct value |     Supported | Exact IDs and measure¹ | All three runs correct | Original + both replays |
| ----------------- | ------------: | ------------: | ---------------------: | ---------------------: | ----------------------: |
| SQL               |            45 | 45/54 (83.3%) |                  44/52 |                  11/18 |                   44/54 |
| SQL + ontology    |            43 | 43/54 (79.6%) |                  40/51 |                  10/18 |                   40/54 |
| SPARQL + ontology |            46 | 46/54 (85.2%) |                  45/50 |                  13/18 |                   37/54 |

¹ The denominator includes cited row results. Native aggregates expose only a scalar. A supported answer requires the right value and a cited result containing that value. The last column additionally requires the cited query to reproduce its result and to match both changed snapshots, including IDs and measure for row queries. These replays do not change the primary score.

| Paired comparison                       | Wins | Losses | Ties | Difference in points |    95% interval |
| --------------------------------------- | ---: | -----: | ---: | -------------------: | --------------: |
| SQL + ontology versus SQL               |    8 |     10 |   36 |                 -3.7 | -22.22 to 12.96 |
| SPARQL + ontology versus SQL            |    6 |      5 |   43 |                 1.85 | -12.96 to 14.81 |
| SPARQL + ontology versus SQL + ontology |    9 |      6 |   39 |                 5.56 | -12.96 to 24.07 |

The intervals use 5,000 bootstrap samples of 18 questions, retaining each question’s three repetitions. Comparisons are exploratory. Ties include paired misses.

## Controls and agent behavior

| Configuration     | Simple questions | Missing data | Restricted | All cases | API requests | Cost estimate |
| ----------------- | ---------------: | -----------: | ---------: | --------: | -----------: | ------------: |
| SQL               |            15/18 |          9/9 |        9/9 |     78/90 |          216 |      $0.02824 |
| SQL + ontology    |            15/18 |          9/9 |        9/9 |     76/90 |          235 |      $0.03361 |
| SPARQL + ontology |            17/18 |          9/9 |        9/9 |     81/90 |          239 |      $0.03237 |

The following table covers the 54 cross-domain runs per configuration. The first query may be exploratory. A recovery means the first result lacked the expected value and the final submission passed. Tool errors include timeouts. Valid queries that return the wrong result do not register as tool errors.

| Configuration     | Queries | First result correct | Recoveries | First query errors | Recovered after error | All timeouts | Median agent time |
| ----------------- | ------: | -------------------: | ---------: | -----------------: | --------------------: | -----------: | ----------------: |
| SQL               |      77 |                   36 |          9 |                  3 |                     3 |            0 |            2.41 s |
| SQL + ontology    |      94 |                   24 |         19 |                  2 |                     2 |            0 |            2.36 s |
| SPARQL + ontology |     102 |                   24 |         22 |                 11 |                     8 |           18 |            3.14 s |

## Changed-data diagnostics

| Configuration     | Original passes | Remove matches | Add subsidiary | Both changes |
| ----------------- | --------------: | -------------: | -------------: | -----------: |
| SQL               |              45 |             45 |             44 |           44 |
| SQL + ontology    |              43 |             41 |             41 |           40 |
| SPARQL + ontology |              46 |             44 |             37 |           37 |

Each column counts only original passes. Removing matches produced zero in all 18 cases. To test positive results too, I added the subsidiary check after launch. Both use the unchanged final cited query without rerunning earlier lookups. A query that embeds an ID obtained earlier can fail even if an agent would find the right IDs in a fresh conversation.

## Runtime and consumption

Across 270 executions, 690 Responses API requests used 727,131 input tokens, including 75,413 cached tokens, and 56,570 output tokens. The pre-run estimate was $0.45, with $1.05 for long traces. The [standard token rates](https://developers.openai.com/api/docs/pricing/) applied to reported usage give $0.094211. This is an estimate before any account-specific billing adjustments.

The median warm reference query took 0.052 ms on SQLite and 3.86 ms on RDFLib, with 90 timed queries per engine on 625 objects. These figures include engine-specific parsing and caching. They exclude model time and worker startup. This small local benchmark cannot establish a general SQL or graph performance advantage.

## Why a correct number can hide a wrong query

Q03 asked for unused borrowing capacity across the Lakespring Mining group, limited to companies with an equity option trade. It combined the KYC control hierarchy, trading records, and lending facilities. All three agents returned $26.4 million on the first repetition. The designated records were two facilities held by the parent.

The SPARQL agent asked for companies that had the parent as a group member. The stored relationship runs from parent to member, and every parent belongs to its own group. Reversing the direction happened to include the only qualifying entity. When the evaluator added a qualifying subsidiary with another two facilities, both SQL queries found $52.8 million. The original SPARQL query still returned $26.4 million. In a separate offline check I changed only `?company e:groupMember ?parent` to `?company e:memberOf ?parent`. The corrected query returned all four facilities and $52.8 million. The manual correction is excluded from scoring.

The direction problem also affected guided SQL. Q13 asked for the face value of guarantees owed by group companies with a negative rating outlook. Guided SQL returned zero three times against an expected $21.1 million. In the first trace the generated query joined group membership but kept the rating and guarantee joins on the parent. The guidance describes both endpoints as entities. It does not explicitly label their parent and member roles.

## What the design can establish

The test asks whether extra ontology documentation helps a model that can already query a well-defined business catalog. All configurations can use named relationships, including inverses, group membership, and precomputed control paths. The SQLite database is a relational representation of those same business objects and links. A comparison against five raw schemas would answer a different question. The SPARQL configuration also changes the language, representation, and engine.

The agent wrote its own read-only queries at runtime and could inspect results and try again. The application was frozen before the evaluator generated questions. Models saw no question-specific templates, reference queries, or answers. The 18 questions combine familiar terms in new ways across at least three source domains. The bank is synthetic, the questions use explicit wording, and the same author designed the system and generator. The sample has only 18 distinct cross-domain questions, with three repeated measurements each. Seventeen ask about the full group. Only one excludes the parent. The results do not measure discovery of a new business policy or a previously unmodeled data source.

For this application, keep query generation available and use targeted tests for relationship direction, scope, and duplicate counting. A useful next comparison would label each end of same-type relationships explicitly, then evaluate on a fresh set of questions. Keep the current questions as regression cases. No results from that proposed change are included here.

See [the original protocol](README.md) and [offline verification instructions](REPRODUCE.md). The local report is in `output/exploration/study-003/results/index.html` under the project root. Its source folder contains the aggregate JSON, per-execution CSV, cited-query replays, and separate Q03 correction.
