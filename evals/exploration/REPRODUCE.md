# Reproducing Study 3

Read [the pre-run design](README.md) and [the results](RESULTS.md). The scored pack, snapshots, API metadata, recovery archive, and HTML are local files in the project's ignored output directory. Run these commands from the project root with the same virtual environment. The recorded versions are Python 3.11.14, OpenAI 2.54.0, RDFLib 7.6.0, pyparsing 3.3.4, and SQLite 3.54.1.

## Check the saved run without API calls

```sh
export PYTHONPATH="$PWD"
export PYTHONDONTWRITEBYTECODE=1
P=.venv/bin/python
S=evals/exploration
R=output/exploration/study-003
"$P" "$S/kit/preserve.py" output/exploration/baseline
"$P" "$S/verify.py" "$R"
```

The first command checks the first two studies and recovery archives. The second checks application hashes, qualification, the generated pack and answer sets, the randomized schedule, response IDs, grades, role restrictions, usage, totals, report reproduction, and file checksums. These are local integrity checks. The original run is never used as an output destination.

## Repeat the query checks locally

```sh
D=$(mktemp -d)
"$P" "$S/analyze.py" "$R" "$D/results"
"$P" "$S/example.py" "$R" "$D/results"
"$P" "$S/report/render.py" "$R" "$D/results"
diff "$R/results/summary.json" "$D/results/summary.json"
```

The analyzer replays the agent's unchanged cited queries on the original and altered datasets using isolated workers. A replay can time out on a slower machine. Check the detailed replays for the cause of any differences. The separate example script checks the manual correction to the saved Q03 query only. No corrected query contributes to the performance scores.

## Prepare a new pack offline

The local database integration requires the five existing populated demo stores and the resolved enterprise index. Install the project's database, AI, and test extras. The model-independent application lives in `kit/`. `cases.py` generates only evaluator inputs and its reference queries never enter the live agent.

```sh
NEW=$(mktemp -d)
"$P" "$S/kit/data.py" "$NEW/bank.json"
"$P" "$S/kit/data.py" "$NEW/verified.json" --db
"$P" "$S/kit/agent.py" freeze "$NEW"
"$P" "$S/cases.py" "$NEW"
"$P" "$S/qualify.py" "$NEW"
"$P" "$S/diagnostic.py" "$NEW"
```

The random seed is saved under the new directory and will produce a different question pack. Qualification uses a mock Responses transport, local queries, and negative tests. The live runner is separate and requires explicit pricing and spending authorization. A fresh run incurs charges. Never point the live runner at the saved study. The independent manual example is specific to the saved question and trace.

## Interpretation and limitations

- Input sourcing follows the matched demo cohort from the first pilot. The relational and RDF projections are built in memory with the same identifiers. No model-generated text is sent directly to the source databases.
- The generator chooses filter and target combinations from different domains, keeping combinations with nonempty results where the filter matters. It skips the core-to-lending direction. Of the 18 selected cases, 17 include the group parent and one excludes it. No direct-only case was selected. The choice of source domains, positive answers, and explicit analytical wording limit generalization.
- The agent may return IDs for a shared aggregation step or a native scalar. A scalar cannot establish set correctness. Empty results count as zero for ID aggregation. A null native scalar is rejected. Tool-error counts cover execution failures. A syntactically valid query following the wrong direction can silently produce a business error.
- The first changed-data check modifies source attributes or links. On all 18 novel questions it removes all matches. The second, exploratory check adds a qualifying subsidiary with new IDs and related records. The evaluator derives fresh answers from source links and checks reference queries in both languages before replay. An unchanged final query may depend on earlier IDs. A replay failure alone cannot establish that a fresh agent session would fail.
- The comparative intervals use 5,000 paired bootstrap samples of question IDs, retaining the three repetitions for each sampled question. The data share a common bank and related templates. The intervals describe this small sample and omit those dependencies. The separate comparisons have no multiple-testing adjustment.
- The timing microbenchmark alternates engine order and discards one warm-up pass. Each remaining sample times one reference query on an already loaded database, including parsing and result handling. SQL statement caching and RDFLib validation overhead differ. The live agent timings also include the API, retries within the conversation, and query worker startup.

