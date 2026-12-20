"""Generate a stand-alone local report from the audited run, without provider identifiers."""

from pathlib import Path
import sys, json

base = Path(__file__).parent


def load(path):
    return json.loads(path.read_text())


def render(run, results):
    summary = load(results / "summary.json")
    cases = load(run / "questions.json")
    traces = {}
    replay = load(results / "replays.json")
    for f in sorted((run / "live").glob("Q*.json")):
        r = load(f)
        if "grade" not in r:
            continue
        traces[f.stem] = dict(
            grade=r["grade"],
            answer=r["answer"],
            status=r["status"],
            ms=r["ms"],
            cost=sum(t["cost_nano"] for t in r["requests"]),
            requests=len(r["requests"]),
            calls=[
                dict(args=x["args"], result=x["result"], ms=x["ms"]) for x in r["calls"]
            ],
            replay=replay.get(f.stem, {}),
        )
    if "paired" in summary:
        assert len(traces) == 270
    data = dict(
        example=(
            load(results / "example.json")
            if (results / "example.json").exists()
            else None
        ),
        cases=cases,
        traces=traces,
        summary=summary,
        prompts=load(run / "freeze.json")["prompts"],
    )
    html = (base / "head.html").read_text() + (base / "body.html").read_text().replace(
        "@@boat@@", (base / "boat.svg").read_text()
    )
    html += (
        '<script type="application/json" id="data">'
        + json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
        + "</script><script>"
        + (base / "view.js").read_text()
        + "</script></body></html>"
    )
    with (results / "index.html").open("x") as f:
        f.write(html)


if __name__ == "__main__":
    render(*map(Path, sys.argv[1:]))
