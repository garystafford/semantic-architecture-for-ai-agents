"""Build a local, self-contained copy for the analyst, without credentials or request IDs."""

import sys, json, csv
from pathlib import Path

here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
from analyze import inspect, load, RUN

partial = "--preview" in sys.argv
totals, offline, traces, sealed = inspect(partial)
patterns = {
    p["case_id"]: p for p in csv.DictReader((here.parent / "kit/cases.csv").open())
}
examples = {}
for code, case in sealed.items():
    d = case["data"]
    examples[code] = dict(
        question=case["question"],
        condition=patterns[code]["condition"],
        names={e[0]: e[1] for e in d["entities"]},
        offline={},
        live={},
    )
    for arm in totals:
        stage = RUN / "checkpoints" / (code[:2] + "-" + arm) / "B"
        outputs = load(stage / "outputs.json")[code]
        chosen = [p for p in outputs["batch"]["persisted"] if p["root"] == d["root"]]
        audit = outputs["audit"]["value"]
        assertions = (
            []
            if isinstance(audit, dict)
            else [
                r for r in d["relations"] if any(r["ref"] in v["claims"] for v in audit)
            ]
        )
        examples[code]["offline"][arm] = dict(
            grades=load(stage / "grades.json")[code],
            batch=chosen,
            audit=audit,
            assertions=assertions,
            rows=len(outputs["batch"]["persisted"]),
            credit=outputs["credit"]["value"],
        )
        examples[code]["live"][arm] = [
            dict(
                rep=r["rep"],
                ms=r["ms"],
                answer=r["answer"],
                checks=r["grade"],
                tools=[
                    {k: c[k] for k in ("arguments", "tool", "result")}
                    for c in r["calls"]
                ],
                requests=[
                    {k: q[k] for k in ("inputs", "outputs", "cached", "cost_nano")}
                    for q in r["requests"]
                ],
            )
            for r in traces
            if r["arm"] == arm and r["case"] == code
        ]
payload = json.dumps(
    dict(totals=totals, offline=offline, examples=examples), separators=(",", ":")
).replace("<", r"\u003c")
html = (here / "head.html").read_text() + (here / "body.html").read_text()
html = (
    html.replace("__BOAT__", (here / "boat.svg").read_text())
    .replace("__JS__", (here / "view.js").read_text())
    .replace("__PAYLOAD__", payload)
)
assert not any(token in html for token in ["response_id", "sk-proj-", "call_id"])
out = Path(sys.argv[1])
out.write_text(html)
