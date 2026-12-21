# Meridian offline evaluation

Run from the repository root with Python 3.10 or newer. No API key, network access, running database, or model is required for the Python check.

```bash
python3 evals/meridian/replay.py
```

With Promptfoo installed locally (tested with 0.123.1), run the same checks through its Python provider.

```bash
PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 promptfoo eval -c evals/meridian/promptfooconfig.yaml --no-cache --no-share --no-write
```

The three JSON fixtures capture public events from the Responses loop using GPT-6 Luna at low reasoning effort with the synthetic December 2025 enterprise snapshot. Each file preserves tool arguments, results, source references, usage, and the displayed answer. Call IDs are renumbered within each trace. The original local run and Promptfoo report remain under the ignored `output/agent-traces/luna-001/` directory.

| Case                                   | What to inspect                                                                  | Model requests | Tool calls |
| -------------------------------------- | -------------------------------------------------------------------------------- | -------------: | ---------: |
| [Control](fixtures/control.json)       | Empty lookup, corrected name, UK parent, and $77M from two indirect subsidiaries |              4 |          3 |
| [Proposal](fixtures/proposal.json)     | $372M projected usage and $22M excess under a proposed $350M limit               |              4 |          3 |
| [Collateral](fixtures/collateral.json) | Two distinct pledged assets worth $100M before a 30% haircut and $70M after it   |              3 |          2 |

The checks pair calls with results, inspect identity and scope, verify reads across all five systems, and look for expected figures and source IDs. The tests also inject incorrect data into in-memory copies. Replay grades archived behavior. It cannot establish current model performance, validate every sentence, or demonstrate the incremental benefit of the ontology. See the [evaluation design](../../docs/evaluation.md) for the proposed comparison.

## Refresh the Evaluations tab

The [Evaluations tab](../../demo/index.html#evaluations) displays an embedded copy of the three fixtures and the corresponding Promptfoo results. Opening it makes no model requests. To replace the saved results after an offline replay, run the following from the project root with Promptfoo installed.

```bash
mkdir -p output/agent-traces/luna-001
PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 promptfoo eval -c evals/meridian/promptfooconfig.yaml --no-cache --no-share --no-write -o output/agent-traces/luna-001/promptfoo.json
python3 -m demo.evaluations output/agent-traces/luna-001/promptfoo.json
```

The importer checks the case names, recorded answers, and grading outcomes before updating the page. It includes only the public trace fixtures, run identifier, timestamp, and grading results. The database snapshot refresh remains independent.
