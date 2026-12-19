"""Embed a reviewed Promptfoo replay and its public fixtures in the offline demo."""

import argparse
import json
from pathlib import Path

from evals.meridian.replay import QUESTIONS, TRACES, grade

MARKER = '<script type="application/json" id="eval-data">'


def snapshot(report):
    run = report["results"]
    rows = run["results"]
    by_case = {row["vars"]["case"]: row for row in rows}
    if len(rows) != len(QUESTIONS) or by_case.keys() != QUESTIONS.keys():
        raise ValueError("Expected one Promptfoo result per Meridian question")
    cases = []
    for name in QUESTIONS:
        trace = json.loads((TRACES / f"{name}.json").read_text())
        row = by_case[name]
        output = row["response"]["output"]
        if isinstance(output, str):
            output = json.loads(output)
        errors = grade(name, trace)
        if (
            output["answer"] != trace["events"][-1]["text"]
            or output["errors"] != errors
            or row["success"] != (not errors)
            or row["gradingResult"]["pass"] != row["success"]
        ):
            raise ValueError(
                f"Promptfoo result does not match {name}. Rerun the replay."
            )
        cases.append(
            {
                "trace": trace,
                "result": {
                    "passed": row["success"],
                    "score": row["score"],
                    "reason": row["gradingResult"]["reason"],
                    "errors": errors,
                },
            }
        )
    return {"id": report["evalId"], "timestamp": run["timestamp"], "cases": cases}


def embed(page, report):
    before, after = page.read_text().split(MARKER)
    _, suffix = after.split("</script>", 1)
    payload = json.dumps(snapshot(report), separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    page.write_text(before + MARKER + payload + "</script>" + suffix)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    embed(Path(__file__).with_name("index.html"), json.loads(args.report.read_text()))
