"""Fresh, unscored 3.2-S2. Fixed A/B/E order, no retries or output ceiling."""

import json, datetime, os, sys
from pathlib import Path
from sol_native.run import (
    fingerprint,
    Journal,
    recover,
    Ledger,
    _Permit,
    converse,
    DEMO,
    CONTEXT,
)
from sol_native.contract import ROOT, Halt, filehash, digest, dump
from sol_native.sources import Native
from sol_native.review import preflight
from evals.native.run import fingerprint as baseline
from wire_sol import examine
from budget import prior, tally
from sol_native.contract import PROMPT, POLICY
from evals.native.contract import POLICY as original_policy
from demo.agent import api_key
from openai import OpenAI
import httpx

D = Path(__file__).resolve().parent
F = D / "live"
M = json.loads((ROOT / "output/native/preparation-001/score-manifest.json").read_text())
ORDER = [[a, "analyst", DEMO] for a in "ABE"]


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def save(name, x):
    with (F / name).open("x") as f:
        print(json.dumps(x, indent=2), file=f)


def manifest():
    if (
        digest(M) != "1b599845403011f43983890bbfe1d2a423b0d8ee70248db9a8d7f68a2135fce2"
        or M["code"] != baseline()
    ):
        raise Halt("baseline drift")
    c = fingerprint()
    if not all(c[k] == M["code"][k] for k in ("tools", "rounds", "deadline")) or (
        c["model"],
        c["effort"],
        c["output"],
    ) != ("gpt-6.2-sol", "medium", None):
        raise Halt("configuration drift")
    if (
        POLICY != original_policy
        or not PROMPT.startswith(POLICY)
        or "inferences to []" not in PROMPT
    ):
        raise Halt("prompt drift")
    if "69 passed" not in (D / "verified.log").read_text():
        raise Halt("unverified")
    return dict(
        name="3.2-S2",
        prior=prior(),
        code=c,
        baseline=digest(M),
        sources=M["sources"],
        schedule=ORDER,
        files={
            n: filehash(D / n)
            for n in [
                "wire_sol.py",
                "run_s2.py",
                "test_contract.py",
                "budget.py",
                "verified.log",
                "runtime.diff",
            ]
        },
    )


def attest(label):
    with Native() as db:
        state = db.attest()
        if state != M["sources"]:
            raise Halt("source drift")
    save(label + ".json", dict(time=now(), sources=digest(state)))


def main():
    m = manifest()
    if sys.argv[1:] != [digest(m)]:
        raise Halt("manifest mismatch")
    F.mkdir(mode=0o700, exist_ok=False)
    cap = 20000000
    save(
        "freeze.json",
        dict(
            manifest=m,
            approval=dict(
                time=now(),
                id="call_46797ad0449f42d8a47cdb19aecdd9b4",
                decision="User approved corrected rerun of A, B and E with Sol medium and no token limit, within the original shared $20",
                scope="fresh Sol medium Meridian only, omit output token ceiling",
                micro_usd=cap,
            ),
        ),
    )
    permit = _Permit(ORDER)
    ledger = Ledger(cap, CONTEXT, spent=sum(x["upper"] for x in m["prior"]))
    print("Prior upper bound USD", ledger.spent / 1e6, flush=True)
    attest("start")
    try:
        for i, (arm, role, q) in enumerate(ORDER):
            if manifest() != m:
                raise Halt("drift")
            print("Starting", arm, flush=True)
            path = F / f"{i:04}.jsonl"
            with (F / (arm + ".wire")).open("x") as wire:

                def check_request(req):
                    body = json.loads(req.content)
                    examine(body)
                    if (
                        req.url.host != "api.openai.com"
                        or req.url.path != "/v1/responses"
                        or not ledger.pending
                        or body.get("service_tier", "default") != "default"
                    ):
                        raise Halt("request drift")
                    print(
                        dump(
                            dict(
                                model=body["model"],
                                reasoning=body["reasoning"],
                                output_limit_present="max_output_tokens" in body,
                                body_hash=digest(body),
                            )
                        ),
                        file=wire,
                        flush=True,
                    )

                with (
                    OpenAI(
                        api_key=api_key(),
                        max_retries=0,
                        base_url="https://api.openai.com/v1",
                        http_client=httpx.Client(
                            event_hooks={"request": [check_request]}
                        ),
                    ) as client,
                    Native() as db,
                ):
                    if db.versions != M["sources"]["versions"]:
                        raise Halt("source drift")
                    converse(
                        arm,
                        role,
                        q,
                        db,
                        client,
                        ledger,
                        Journal(path),
                        offline=False,
                        permit=permit,
                    )
            events = recover(path)
            audit = preflight(events)
            used = [v for v in events if v["event"] == "usage"]
            save(arm + "-usage.json", tally(F, i))
            print("Citation checks", audit["citation_issues"], flush=True)
            if ledger.pending or len(used) != len(
                (F / (arm + ".wire")).read_text().splitlines()
            ):
                raise Halt("usage drift")
            print(
                arm,
                events[-1]["reason"],
                len(used),
                "requests",
                ledger.spent / 1e6,
                "USD cumulative upper bound. Missing",
                audit["missing"],
                flush=True,
            )
            if events[-1]["reason"] != "answer":
                raise Halt("incomplete conversation, stop before next arm")
            if audit["citation_issues"]:
                raise Halt("citation review required")
            if i < 2:
                print("Review", audit["trace_digest"], flush=True)
                if input().strip() != audit["trace_digest"]:
                    raise Halt("paused after review")
                save(
                    arm + "-review.json",
                    dict(
                        at=now(),
                        reviewed=arm,
                        missing=audit["missing"],
                        trace=audit["trace_digest"],
                        next_unattempted=ORDER[i + 1][0],
                    ),
                )
    finally:
        save(
            "ledger.json",
            dict(
                time=now(),
                upper_bound_micro_usd=ledger.spent,
                reserved_micro_usd=ledger.pending,
            ),
        )
        print("Checking ending state", flush=True)
        attest("end")
        print("Sources verified", flush=True)


if __name__ == "__main__":
    main()
