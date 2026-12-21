"""Exactly nine fresh unscored conversations, rotating arm order."""

import datetime, os, json, sys
from pathlib import Path
import httpx
from openai import OpenAI
from demo.agent import api_key
from .run import fingerprint, Journal, recover, Ledger, _Permit, converse, CONTEXT
from .contract import ROOT, Halt, filehash, digest, dump, ROLES, PROMPT, SOURCES
from .tools import specifications
from .sources import Native
from .billing import metered
from .wire import examine
from .cases import QUESTIONS

D = ROOT / "output/native/study4-v41-001"
F = D / "live"
ORDER = [
    [a, "analyst", q]
    for q, permutation in zip(QUESTIONS, ("ABE", "BEA", "EAB"), strict=True)
    for a in permutation
]
CAP = 12_000_000


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def save(folder, name, obj):
    with (folder / name).open("x") as f:
        print(json.dumps(obj, indent=2), file=f)


def locked():
    state = json.loads((D / "sources.json").read_text())
    if (
        digest(state)
        != "cbce146125682d8bf591fbd177330698ea5bfd5889924813b611305bac53c4fb"
        or len(ORDER) != 9
    ):
        raise Halt("source or schedule drift")
    if (
        filehash(D / "independent/reference.json")
        != "cb00dff66a28633eca75bc1a169542d3d1e93eefd94ccc3ae3d87247edf0d0d0"
    ):
        raise Halt("reference seal")
    if "7 passed" not in (D / "tests.log").read_text():
        raise Halt("unqualified")
    return dict(
        code=fingerprint(),
        sources=state,
        schedule=ORDER,
        version="4.1 exploratory",
        cap=CAP,
        verification={
            n: filehash(D / n)
            for n in (
                "tests.log",
                "independent/reference.json",
                "independent/reference.py",
                "independent/verify.log",
                "independent/readiness.md",
            )
        },
    )


def attest(folder, stage, expected):
    with Native() as db:
        state = db.attest()
    save(folder, stage + ".json", dict(at=now(), sources=digest(state)))
    if state != expected:
        raise Halt("database drift")
    print("Verified rows", sum(t[0] for t in state["tables"].values()), flush=True)


def audit(events, entry):
    h = events[0]
    if [h["arm"], h["role"], h["question"]] != entry or h["mode"] != "live":
        raise Halt("schedule drift")
    reads = {}
    seen = {}
    proofs = set()
    for ev in events:
        tag = ev["event"]
        if tag == "statement":
            reads[ev["number"]] = ev["source"]
        if tag == "page":
            if reads[ev["statement"]] != ev["source"]:
                raise Halt("unlinked page")
            for ref in ev.get("refs", []):
                seen[ref] = ev["source"]
        if tag == "identity":
            for row in ev["matches"]:
                seen[row["ref"]] = "directory"
        if tag == "reason":
            if h["arm"] == "A" or ev["input_hash"] != digest(ev["direct"]):
                raise Halt("OWL drift")
            for proof in ev["inferences"]:
                if not set(proof["rows"]) <= seen.keys():
                    raise Halt("invented proof")
                proofs.add(proof["id"])
        if tag == "measure":
            if h["arm"] != "E" or not set(ev["output"]["contributing"]) <= seen.keys():
                raise Halt("measure drift")
        if tag == "tool" and ev["tool"] not in [
            t["name"] for t in specifications(h["arm"])
        ]:
            raise Halt("tool drift")
    answer = events[-1]["answer"]
    if not isinstance(answer, dict):
        answer = {}

    def ids(field):
        values = answer.get(field)
        return (
            set(values)
            if isinstance(values, list) and all(isinstance(x, str) for x in values)
            else set()
        )

    refs = ids("evidence")
    return dict(
        read=sorted(set(reads.values())),
        direct_cited=sorted({seen[v] for v in refs if v in seen}),
        statements=len(reads),
        unknown=sorted(refs - seen.keys()),
        unknown_proofs=sorted(ids("inferences") - proofs),
        proofs_cited=len(proofs & ids("inferences")),
        measures=[v["output"]["measure"] for v in events if v["event"] == "measure"],
    )


def attempt(folder, i, entry, permit, ledger, expected):
    arm, role, q = entry
    path = folder / f"{i:04}.jsonl"
    wirepath = path.with_suffix(".wire")
    key = api_key()
    if not key:
        raise Halt("key unavailable")
    print("Starting", i + 1, arm, flush=True)
    prior = ledger.spent
    with wirepath.open("x") as wire:

        def guard(req):
            body = json.loads(req.content)
            examine(body)
            if (
                req.url.host != "api.openai.com"
                or req.url.path != "/v1/responses"
                or not ledger.pending
                or body["input"][0] != {"role": "user", "content": q}
                or body["tools"] != specifications(arm)
                or body["instructions"]
                != PROMPT
                + "\nRole: analyst. "
                + dump(
                    dict(
                        sources=sorted(ROLES["analyst"].sources),
                        identity=True,
                        indirect=True,
                    )
                )
            ):
                raise Halt("request drift")
            print(
                dump(
                    dict(
                        model=body["model"],
                        reasoning=body["reasoning"],
                        body_hash=digest(body),
                        output_limit_present="max_output_tokens" in body,
                    )
                ),
                file=wire,
                flush=True,
            )

        with (
            OpenAI(
                api_key=key,
                max_retries=0,
                base_url="https://api.openai.com/v1",
                http_client=httpx.Client(event_hooks={"request": [guard]}),
            ) as client,
            Native() as db,
        ):
            if db.versions != expected["versions"]:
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
    usage = [v for v in events if v["event"] == "usage"]
    cost = sum(
        metered(v["inputs"], v["outputs"], v["cached"], v["cache_write_tokens"])
        for v in usage
    )
    if (
        ledger.pending
        or abs(ledger.spent - prior - cost) > 0.001
        or len(usage) != len(wirepath.read_text().splitlines())
    ):
        raise Halt("usage drift")
    reason = events[-1]["reason"]
    summary = dict(
        arm=arm,
        trace=filehash(path),
        reason=reason,
        requests=len(usage),
        estimated_usd=cost / 1e6,
        seconds=events[-1]["seconds"],
        **{
            k: sum(v[k] or 0 for v in usage)
            for k in ("inputs", "cached", "cache_write_tokens", "outputs", "reasoning")
        },
        **audit(events, entry),
    )
    save(folder, f"{i:04}-usage.json", summary)
    print(
        arm,
        reason,
        len(usage),
        "requests",
        round(cost / 1e6, 6),
        "USD",
        summary["direct_cited"],
        summary["measures"],
        flush=True,
    )
    if reason != "answer":
        raise Halt("incomplete conversation")


def main():
    os.umask(0o077)
    m = locked()
    if sys.argv[1:] != [digest(m)]:
        raise Halt("manifest mismatch")
    F.mkdir(mode=0o700, exist_ok=False)
    save(
        F,
        "freeze.json",
        dict(
            manifest=m,
            approval=dict(
                at=now(),
                id="call_d8779747f96f4d96a8f08f7d9645878f",
                decision="Approve Draft 4.1 with the missing synthetic facts and capabilities, then run the nine exploratory checks",
                micro_usd=CAP,
            ),
        ),
    )
    permit = _Permit(ORDER)
    ledger = Ledger(CAP, CONTEXT)
    attest(F, "start", m["sources"])
    try:
        for i, entry in enumerate(ORDER):
            if locked() != m:
                raise Halt("drift")
            attempt(F, i, entry, permit, ledger, m["sources"])
    finally:
        save(
            F,
            "ledger.json",
            dict(
                time=now(),
                estimated_micro_usd=ledger.spent,
                reserved_micro_usd=ledger.pending,
            ),
        )
        attest(F, "end", m["sources"])


if __name__ == "__main__":
    main()
