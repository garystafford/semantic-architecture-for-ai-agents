"""Render private interactive validation notes from immutable recorded outcomes."""

import gzip
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from html import escape

from esi.harbor.source import sha
from hc16.contract import canonical, require
from scripts.h16_diagnostic import HOME, read, records
from scripts.h16_half_host import CACHED, CAP, EFFORT, INPUT, MODEL, OUTPUT
from scripts.h16_half_pin import pins

TEMPLATE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline'">
<title>Harbor Credit · Half validation</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1180px;padding:22px;background:#f5f7f7;color:#132b39;font:16px/1.52 system-ui}header{border-top:5px solid #087569;padding:20px 0}h1{font-size:clamp(26px,4vw,38px);line-height:1.16;letter-spacing:-.04em;margin:.5em 0}small,b{font-weight:650}small{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#196556}
nav{position:sticky;top:0;z-index:10;background:#f5f7f7;display:flex;gap:10px;padding:10px 0;flex-wrap:wrap;align-items:center}
input,select{padding:10px;border:1px solid #99b2b2;border-radius:6px;font:inherit;max-width:100%}input{flex:1}
article{border:1px solid #d3dedf;border-radius:10px;background:white;margin:12px 0}
summary{cursor:pointer;padding:15px}article>details>summary{display:grid;grid-template-columns:minmax(168px,1fr) 2fr 2fr;gap:8px;align-items:center}
summary:hover{background:#f1fafa}article>details[open]>summary{border-bottom:1px solid #ddd}p{margin:8px 0}
div.content{padding:18px}div.cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}pre{font:13px/1.5 ui-monospace,monospace;background:#f4f7f7;padding:14px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;max-height:520px}section{min-width:0}section summary{padding:8px 0;color:#186b68}span{font-size:14px}.check{color:#933d09}.ok{color:#026659}
@media(max-width:750px){div.cols,article>details>summary{grid-template-columns:1fr}nav{position:static}}
</style><header><small>Harbor Credit · v1.6 · Local synthetic validation</small>
<h1>Questions, agent actions and observed answers</h1>
<b>COUNTS</b><p>GPT-6.2 Sol · medium reasoning · Phase 8 credential source · $5 shared cap</p>
<p>Each row compares two independent attempts at the same task. Open it for the exact question, independent expectation and both traces. REST and MCP label the selected business interface. Page initialization uses REST.</p>
<p>“Values consistent” means selected fields agree with the independent expectations. Review the actual plan before drawing conclusions about intent, permissions or completeness. This is a diagnostic sample, with no formal accuracy score. A scripted follow-up is a UI action performed by the test harness.</p></header>
<nav><input id="search" type="search" placeholder="Find a question or scenario…" aria-label="Find a question or scenario">
<select id="mode" aria-label="Filter results"><option value="">All scenarios</option><option value="review">Needs attention</option><option value="ok">Consistent or expected control</option>OPTIONS</select><b id="count"></b></nav>
BODY
<script>
function show(){
const q=document.querySelector('#search').value.toLowerCase(),pick=document.querySelector('#mode').value
let n=0
for(const r of document.querySelectorAll('article')){
r.hidden=!(r.dataset.keys.toLowerCase().includes(q)&&(!pick||r.dataset.state===pick||r.dataset.labels.split('|').includes(pick)))
if(!r.hidden)n++
}
document.querySelector('#count').textContent=n+' scenarios'
}
document.querySelector('#search').oninput=show;document.querySelector('#mode').onchange=show;show()
</script></html>"""


def code(item):
    return (
        "<pre>"
        + escape(
            item
            if isinstance(item, str)
            else json.dumps(item, indent=2, ensure_ascii=False)
        )
        + "</pre>"
    )


def details(title, item):
    return (
        "<details><summary>" + escape(title) + "</summary>" + code(item) + "</details>"
    )


def validate(db):
    billed = allowance = 0
    actions = defaultdict(list)
    for (
        i,
        tag,
        stage,
        reserved,
        amount,
        n,
        cached,
        out,
        reason,
        model,
        effort,
        _,
    ) in db.execute("SELECT * FROM calls ORDER BY id"):
        req = read(HOME / f"calls/{i}-input.json")
        res = read(HOME / f"calls/{i}-output.json")
        require(
            req["tag"] == tag == res["tag"]
            and req["model"] == MODEL
            and req["effort"] == effort == EFFORT
            and model.startswith(MODEL)
            and res["model"] == model,
            "model drift",
        )
        require(
            stage in ("completed", "incomplete")
            and res["status"] == stage
            and res["tier"] in ("default", None),
            "status drift",
        )
        u = res["usage"]
        require(
            (
                u["input_tokens"],
                u["output_tokens"],
                u["input_tokens_details"]["cached_tokens"],
                u["output_tokens_details"]["reasoning_tokens"],
            )
            == (n, out, cached, reason),
            "usage drift",
        )
        require(
            amount == (n - cached) * INPUT + cached * CACHED + out * OUTPUT
            and reserved == n * INPUT + out * OUTPUT,
            "money drift",
        )
        billed += amount
        allowance += reserved
        actions[tag].append(res["action"] or res.get("refusals") or res.get("reason"))
    require(allowance <= CAP and billed <= allowance, "cap")
    return billed, allowance, actions


def render():
    os.umask(0o077)
    query = read(HOME / "questions.json")
    oracle = read(HOME.parent / "private/half-oracle.json")
    require(read(HOME / "freeze.json") == pins(), "release drift")
    with sqlite3.connect(
        "file:" + str(HOME / "cost.sqlite") + "?mode=ro", uri=True
    ) as db:
        billed, uncached, actions = validate(db)
        claims = dict(db.execute("SELECT tag,session from claims"))
    status = Counter()
    states = Counter()
    sources = Counter()
    metrics = Counter()
    pages = Counter()
    observations = {}
    blocks = defaultdict(list)
    tags = defaultdict(list)
    for tag, kind, note, money, ev, log in records():
        key, channel = tag.rsplit(".", 1)
        q = query[key]
        status[kind] += 1
        tags[key].append(kind)
        primary = log["views"][0]["state"] if log["views"] else ""
        states[primary or "no displayed state"] += 1
        pending = (ev["ask"] or [{}])[0]
        listed = [
            x
            for x in log["events"]
            if x["req"]["channel"] == channel and x["req"]["op"] == "ask"
        ]
        if q.get("blocked"):
            require(
                not listed and tag not in claims and tag not in actions,
                "boundary violation",
            )
        else:
            require(
                len(listed) == 1
                and listed[0]["req"]["session"] == claims[tag]
                and tag in actions,
                "no model binding " + tag,
            )
            require(
                listed[0]["req"]["args"]["question"] == q["question"], "question drift"
            )
        outcomes = ev["page"]
        visible = [o["rows"] for o in outcomes if "rows" in o]
        if visible:
            pages[channel] += 1
        if "ticket" in pending:
            path = HOME / "audit" / (tag + ".json.gz")
            with gzip.open(path, "rt") as f:
                job = json.load(f)
            require(
                job["id"] == pending["ticket"]
                and job["session"] == claims[tag]
                and job["channel"].upper() == channel,
                "job drift",
            )
            metrics[job["state"]] += 1
            if job["state"] == "completed":
                result = job["result"]
                require(
                    result["summary"]["release"] == q["release"]
                    and result["summary"]["as_of"] == q["day"],
                    "job binding",
                )
                expected = read(HOME / "bundles/half" / (q["release"] + ".json"))
                for a in result["audit"]:
                    if a[0] != "Fuseki":
                        require(
                            expected["parts"][str(a[2])][a[1]] == a[3],
                            "source drift " + tag,
                        )
                    sources[a[0]] += 1
                for o in outcomes:
                    if "rows" not in o:
                        continue
                    start = o.get("offset", 0) or 0
                    part = result["rows"][start : start + len(o["rows"])]
                    require(
                        [
                            {k: v for k, v in row.items() if not k.startswith("_")}
                            for row in part
                        ]
                        == o["rows"],
                        "page drift " + tag,
                    )
        scripted = {op: ev[op] for op in ("assess", "scenario", "total") if ev[op]}
        if log.get("replayOK") is not None:
            scripted["idempotency_verified"] = log["replayOK"]
        if log.get("cancellation"):
            scripted["cancellation_state"] = log["cancellation"].get("state")
        if ev["explain"]:
            scripted["evidence_returned"] = "error" not in ev["explain"][-1]
        out = {
            "display_state": primary,
            "pages": visible,
            "message": pending.get("clarification")
            or pending.get("error")
            or (outcomes or [{}])[-1].get("error")
            or (log["views"] or [{}])[-1].get("notice")
            or None,
        }
        observations[tag] = {
            "diagnostic": kind,
            "note": note,
            "requests": money[0],
            "estimated_nanodollars": money[1],
            "ui_sha": sha(HOME / "ui" / (tag + ".json")),
            "state": primary,
            "data_page": bool(visible),
        }
        content = (
            "<section><b>"
            + channel
            + "</b> · "
            + str(money[0])
            + " API requests<p>"
            + escape(note)
            + "</p>"
            + code(out)
        )
        if scripted:
            content += "<b>Scripted follow-up</b>" + code(scripted)
        if actions.get(tag):
            content += details(
                "Actual model actions", "\n\n".join(str(r) for r in actions[tag])
            )
        content += (
            details(
                "User-visible result",
                log["views"][-1]["text"] if log["views"] else log["errors"],
            )
            + "</section>"
        )
        blocks[key].append(content)
    require(
        len(observations) == 232 and len(claims) == len(actions) == 214,
        "incomplete coverage",
    )
    ok = {
        "Conflict blocked",
        "Access blocked",
        "Ambiguity flagged",
        "Suppressed",
        "Values consistent",
        "Lifecycle observed",
    }
    body = ""
    for k in sorted(query, key=lambda k: (k[0], int(k.split(".")[0][1:]), k)):
        q = query[k]
        heading = escape(k.replace("_", " "))
        prompts = escape(q["question"])
        text_labels = "|".join(tags[k])
        mode = "ok" if set(tags[k]) <= ok else "review"
        cells = "".join(
            f'<span class="{"ok" if t in ok else "check"}">{ch} · {escape(t)}</span>'
            for ch, t in zip(("REST", "MCP"), tags[k], strict=True)
        )
        body += f'<article data-keys="{escape(k)} {heading} {prompts}" data-state="{mode}" data-labels="{escape(text_labels)}"><details><summary><b>{heading}</b>{cells}</summary><div class="content"><small>{escape(q["role"])} · {q["day"]} · {escape(q["subject"] or "population")}</small><h3>{prompts}</h3><p><b>Independent expectation</b> · {escape(oracle[k]["expected"])}</p>'
        if oracle[k].get("values"):
            body += details("Reference values", oracle[k]["values"])
        body += (
            '<div class="cols">'
            + "".join(blocks[k])
            + "</div></div></details></article>"
        )
    count = sum(map(len, actions.values()))
    costs = f"116 scenarios · 232 interface checks · {count} API requests · estimated \u0024{billed / 1e9:.4f}"
    html = (
        TEMPLATE.replace("COUNTS", costs)
        .replace(
            "OPTIONS",
            "".join("<option>" + escape(t) + "</option>" for t in sorted(status)),
        )
        .replace("BODY", body)
    )
    require(
        not re.search(
            r"sk-(?:proj-)?[A-Za-z0-9_-]{24,}|Bearer [a-zA-Z0-9_-]{18,}", html
        ),
        "credential",
    )
    report = HOME / "report.html"
    report.write_text(html)
    sums = {
        "requests": count,
        "estimated_nanodollars": billed,
        "uncached_nanodollars": uncached,
        "hosted_interactions": len(actions),
        "diagnostics": dict(status),
        "ui": dict(states),
        "pages": dict(pages),
        "jobs": dict(metrics),
        "operations": dict(sources),
        "html": sha(report),
    }
    (HOME / "receipt.json").write_text(
        canonical({"summary": sums, "records": observations})
    )
    print(sums)


if __name__ == "__main__":
    render()
