# Replaying the Harbor Credit change study

Study 2 is a controlled implementation pilot on the preserved five-system projection, separate from the application and article. The original design is in README.md. Review kit/protocol-notes.md for the execution choices. The $0.55 authorization applied once, to the recorded live pilot. The commands below are offline.

From the enterprise-semantic-intelligence root with Python 3.11, the existing project environment, and patch available, run these checks.

```sh
.venv/bin/python -B evals/adaptability/verify_baseline.py
export STUDY_RUN="$PWD/output/adaptability/runs/reuse-001"
PYTHONPATH=. .venv/bin/python -B evals/adaptability/analyze.py
.venv/bin/python -B evals/adaptability/replay.py --original "$STUDY_RUN" "$PWD/output/adaptability/replays/verification-001"
```

The replay path must be new. Replay restores each isolated backend from the starting source and recorded unified diff. It executes qualification, all public examples, first-attempt and final checks, the original 30 regressions, rollback, and the local HTTP mock suite. It compares grades and application outputs with the saved files. Omit the --original argument to generate new synthetic variations within the same case families. New variations are exploratory. Do not pool them with the recorded run.

The local output directory is ignored by Git. It contains the original schedule and checksums, sealed cases and reference keys, SQLite batch outputs, independent application observations, patches, source snapshots, recorded model exchanges and usage, and the results directory. Keep its contents local. The study report exposes synthetic details for inspection. The scored cases are now visible, so a future blind trial needs new cases.

- The run identity and integrity checks live in design.json and live/manifest.json.
- The original qualification output and eight mutation checks live under qualification.
- Each ticket has its own directory under checkpoints. The first public pass is A, sealed transfer is B, and final verification is C. The archived service and backend hashes allow independent verification of client changes.
- B.json and C.json contain the scored checks. For each consumer and ticket, credit and the relevant downstream workflow must pass the four scenarios. A second copied policy implementation in a consumer invalidates reuse. Inspect changes/*.patch to confirm the absence of downstream copies. The code-line totals are descriptive only.
- The complete results tables are results/offline.csv and results/live.csv. A request is a model generation. A business tool call is a report invocation. The typed final submission is counted as a generation. Values labelled USD are estimates at the listed rates.
- To rebuild the interactive summary without API calls, use `PYTHONPATH=. .venv/bin/python -B evals/adaptability/report/render.py /private/tmp/harbor-reuse-review.html` after exporting STUDY_RUN as above. Choose an unused file.

All first-attempt tests use a schema designed up front for reporting scopes, versioned policies, multiple vintages, source assertions, and authorizations. This is a test of reusing that contract across clients. The same author implemented the changes in isolated workspaces. Source differences and validation durations are available. Independent development-time observations and a blinded external code review are unavailable. No comparative labor or break-even estimate is justified.
