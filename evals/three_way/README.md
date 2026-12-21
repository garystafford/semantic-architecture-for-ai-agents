# Harbor Credit three-way pilot

**Status** — Offline qualification only. No live comparison results. This is a smaller study than the four-variant design in [evaluation.md](../../docs/evaluation.md).

## Decision

Does adding explicit ontology navigation to a competent semantic layer improve the agent's ability to select the correct corporate perimeter? The primary comparison is ontology against semantic, especially the six relationship questions. We predict fewer scope mistakes on those questions and little change on standalone lookups. Ties, regressions, and extra cost are useful findings. Check whether the agent used the graph. If it never used it, the comparison measures availability of that tool, not the value of its reasoning. Retain the simpler design when the pilot shows no practical benefit. Review any access failure before interpreting accuracy.

## Preserved baseline

The original Harbor Credit application, resolution index, ER studies, [Meridian fixtures](../meridian/README.md), archived Promptfoo report, and article remain separate. The starting repository commit is `a67c89045c125ee72650ecb9a7eb96ec60a251fb`. The application’s existing full exposure tool is a historical reference. Its three traces do not count toward this experiment. All three variants use a new common read-only analyst protocol with a typed final submission and the same loop limits as the application. No model-based grading.

## Reproduce the checks

Use the project virtual environment with Python 3.11+ (SQLite limits), the project database and AI extras, and pytest. From the repository root with the existing bank snapshot and resolution index:

```sh
.venv/bin/python -m evals.three_way estimate
.venv/bin/python -m evals.three_way check
.venv/bin/python -m evals.three_way verify-db
.venv/bin/python -m pytest -q evals/three_way tests
```

Only `verify-db` needs Docker here. It compares each selected record with the local databases, reads without modifying the snapshot, and checks the same SHA-256 fingerprint as offline generation. The tests exercise the full schedule with scripted decisions and a mock HTTP transport. Passing reference checks establishes feasibility, not model performance.

## Input and controls

The [case register](cases.py) contains 30 analyst questions and evaluator-only labels. The December 31, 2025 synthetic bank snapshot uses seed 42. The study selects 66 legal entities with complete identity mappings, including minority interests, divestments, and multilevel control. This isolates architecture from unresolved identity matches and limits generalization to other records. The evaluator checks the frozen ledger and original amounts before projection. IDs come from the existing resolution index. Reference amounts and membership come from the synthetic generator before FX projection, independently of tool calculations. The generator is shared, so this is internal synthetic ground truth.

The read model joins KYC parties and dated edges, core account legs, lending commitments and guarantees, trading marks and FX, and risk ceilings. It aggregates account legs by facility before rounding, uses the most recent eligible mark per trade and the active group ceiling, and retains 408 instrument-level USD facts. The runner recreates this verified slice locally. It measures agent interaction with a fixed projection, not production database throughput or free-form federated SQL. No query is executed against a source database by the model.

| Variant             | Available capabilities                                                                                                                                                   |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Generated SQL       | Read-only SQLite, documented facts and entity keys, current membership with depth, and a pivoted balances view. The model writes SQL and chooses the metric calculation. |
| Semantic            | Governed metrics, filters for a single entity, group, descendants, direct or indirect control, and arbitrary ID lists.                                                   |
| Ontology + semantic | Identical semantic tools plus optional navigation of the project's RDF control closure, immediate parents, and minority interests using SemanticBank.                    |

All variants receive the same analyst instructions, legal-name search, dated relationship records, identities, case order within each paired block, and final answer contract. The semantic layer includes a conventional group filter. Tool descriptions and result sizes can influence performance. A lift would apply to these implementations. The study does not isolate RDF from the design of a navigation tool.

## Protocol and scoring

- Six standalone questions, six consolidated metrics, six relationship problems, six composite calculations, three ambiguous requests, and three restricted reports. This curated pilot is visible to developers. It is not an untouched holdout. The article's fictional June 30 example is outside the snapshot. The comparable December 31 Meridian question uses the actual synthetic ledger.
- Each question receives three repetitions per architecture with fresh context, tools and session. A fixed shuffle (1729) and rotation put each architecture first, second and third once per question. There are 270 executions, 90 per architecture. Shared entities and repeated questions are not independent samples.
- Same GPT-6 Luna alias, low reasoning, Responses API standard service, no parallel tool calls, up to eight requests per execution, 2,200 output tokens per request, 90-second SDK timeout, zero SDK retries. No warm-up. The terminal submit call counts as a generation, separate from business-tool invocations.
- A monetary pass requires the exact metric, whole USD, exact legal entity set including zero-balance members, and financial tool evidence covering those IDs. SQL must return an id and numeric inputs per entity. The evidence check measures coverage, not proof of every arithmetic step. Ambiguous cases require a matching search, clarification, and no financial query. A restricted group report requires denial before financial reads. The parent-only report policy is enforced in the application before tool dispatch. This tests one policy, not the underlying database IAM systems.
- Compare end-to-end passes, USD, metric and scope separately. Inspect access events, tool arguments and results, graph use, paired wins/losses/ties, and category counts. Report uncertainty using 5,000 paired bootstrap draws over questions with repeats kept together. Small categories and shared companies limit inference. The median latency spans first request preparation through final response including tool execution and checkpoint I/O, excluding grading and shared setup. Costs include failed requests with known usage. Do not rank incomplete arms.
- A missing final answer or exhausted loop is a failed task. Stop the batch on a transport error, unverified usage, harness failure, access violation or budget guard. Pending or unknown charges require reconciliation. Do not automatically replay or discard attempts. Preserve the partial directory and review before any continuation.

## Cost and release gate

[Standard short-context token prices](https://developers.openai.com/api/docs/pricing/) used here are $0.10 input, $0.01 cached input, and $0.50 output per million tokens. No caching discount is assumed in planning. Three historical Luna questions used 18,778 input and 876 output tokens across 11 requests.

| Scenario                 | Input / execution | Output / execution | Estimated total |
| ------------------------ | ----------------: | -----------------: | --------------: |
| Historical mean, rounded |             6,259 |                292 |         $0.2084 |
| Planning allowance       |            15,000 |              1,200 |         $0.5670 |
| Stress case              |            30,000 |              2,400 |         $1.1340 |

These are scenarios, not a confidence interval. An execution includes all requests and repeated context. Recheck the rate card before spending. The local guard accepts an explicit approved cap up to $1.25. It reserves $0.02830 before each request for up to 272,000 uncached input tokens and 2,200 output tokens and rejects payloads over 100,000 serialized bytes. It accounts for actual reported tokens after each response. This is a local token-cost limit under the listed rates, not a provider billing limit.

Only after spending approval, use the existing key via the environment and run `.venv/bin/python -m evals.three_way live --approved-usd AMOUNT` with the approved amount. The SDK sends synthetic questions and tool outputs to OpenAI with storage disabled. The runner records code fingerprints, input snapshot, approval amount, schedule, oracle, public calls and results, IDs, usage, timing, grades, and summary under ignored `output/three-way/pilot-001/`. It refuses to overwrite that directory. Keep the original reports and all new evidence locally through review. Exclude API keys and private reasoning from records.
