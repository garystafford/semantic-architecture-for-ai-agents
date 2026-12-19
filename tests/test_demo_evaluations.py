"""The standalone page must match the reviewed replay fixtures."""

import json
from pathlib import Path

import pytest

from demo.evaluations import MARKER, embed, snapshot
from evals.meridian.replay import QUESTIONS, TRACES, grade


def test_embedded_evaluations():
    page = (Path(__file__).resolve().parents[1] / "demo/index.html").read_text()
    data = json.loads(page.split(MARKER, 1)[1].split("</script>", 1)[0])
    assert data["id"] and data["timestamp"]
    assert [row["trace"]["case"] for row in data["cases"]] == list(QUESTIONS)
    for row in data["cases"]:
        trace, result = row["trace"], row["result"]
        name = trace["case"]
        assert trace == json.loads((TRACES / f"{name}.json").read_text())
        assert result["errors"] == grade(name, trace)
        assert result["passed"] == (not result["errors"])
        assert result["score"] == int(result["passed"])


def test_report_alignment_and_safe_embedding(tmp_path):
    rows = []
    for name in reversed(QUESTIONS):
        trace = json.loads((TRACES / f"{name}.json").read_text())
        rows.append(
            {
                "vars": {"case": name},
                "success": True,
                "score": 1,
                "gradingResult": {"pass": True, "reason": "</script>"},
                "response": {
                    "output": {"answer": trace["events"][-1]["text"], "errors": []}
                },
            }
        )
    report = {
        "evalId": "example",
        "results": {"timestamp": "2026-12-19T00:00:00Z", "results": rows},
    }
    page = tmp_path / "page.html"
    page.write_text(MARKER + "</script><footer>End</footer>")
    embed(page, report)
    assert page.read_text().count("</script>") == 1
    assert [r["trace"]["case"] for r in snapshot(report)["cases"]] == list(QUESTIONS)
    rows[0]["response"]["output"]["answer"] = "stale answer"
    with pytest.raises(ValueError, match="does not match"):
        snapshot(report)
    rows.pop()
    with pytest.raises(ValueError, match="one Promptfoo result"):
        snapshot(report)
