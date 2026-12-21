"""Native interface checks only. No client, agent, hidden reference or scoring."""

import os
import time
import tempfile
from pathlib import Path

from .contract import OUT, TODAY, SHOCK, filehash, Halt, digest
from .sources import Native
from .schema import physical, SOURCE
from .tools import Session, record
from .audit import check


def exercise(s):
    def tool(tool_name, **args):
        return s.call(tool_name, args, small=True)["handle"]

    def read(t):
        q = {"source": SOURCE[t]}
        if SOURCE[t] == "kyc":
            q.update(collection=physical(t), filter={})
        else:
            q.update(sql="SELECT * FROM " + physical(t))
        return tool("read", **q)

    def work(h, op, **args):
        return tool("work", handles=[h], op=op, **args)

    p = read("parties")
    roots = work(p, "filter", where="is_parent")
    scope = work(
        roots,
        "select",
        columns={
            "root_id": "_id",
            "status": ["literal", "unassessed"],
            "reason": ["literal", "interface check only"],
        },
    )
    info = check(s, "coverage", s.load(scope))
    handles = {
        t: read(t)
        for t in (
            "ownership",
            "support",
            "buffers",
            "liens",
            "security",
            "events",
            "history",
            "terms",
            "alerts",
            "coverage",
            "limits",
            "waivers",
            "commercial",
            "flows",
            "liquidity",
            "lines",
        )
    }
    if s.arm == "A":
        edges = work(
            handles["ownership"],
            "filter",
            where=[
                "and",
                ["eq", "right", ["literal", "control"]],
                [
                    "and",
                    ["le", "valid_from", ["literal", TODAY]],
                    [
                        "or",
                        ["eq", "valid_until", ["literal", ""]],
                        ["ge", "valid_until", ["literal", TODAY]],
                    ],
                ],
            ],
        )
        controls = work(edges, "closure", **{"from": "holder", "to": "investee"})
    else:
        proofs = s.call("ontology", {"date": TODAY})["proofs"]
        if set(proofs) != {"controls", "backs", "sharesSecurity", "hasPartner"}:
            raise Halt("missing inference")
        controls = proofs["controls"]
    paths = s.load(controls)
    if not paths.height or paths["path"].list.len().max() < 3:
        raise Halt("no indirect control")
    counts = {t: s.inventory[h]["rows"] for t, h in handles.items()}
    if not all(counts.values()):
        raise Halt("incomplete materialization")
    info.update(
        paths=paths.height, counts=counts, documents=digest(s.call("documents", {}))
    )
    if s.arm == "E":
        chosen = work(
            handles["support"],
            "filter",
            where=["eq", "valid_until", ["literal", "2024-12-31"]],
        )
        sample = work(
            chosen, "select", columns={"contract_id": "contract_id", "failed": False}
        )
        called = tool("measure", name="calls", date=SHOCK, handle=sample)
        if not s.load(called).height or s.load(called)["charge"].sum() != 0:
            raise Halt("expired protection")
        loans = work(handles["liens"], "select", columns={"claim": "lien_id"})
        trades = work(handles["security"], "select", columns={"claim": "claim_id"})
        all_claims = tool("work", handles=[loans, trades], op="union")
        awarded = tool("measure", name="protection", date=TODAY, handle=all_claims)
        f = s.load(awarded)
        if (
            f.height != counts["liens"] + counts["security"]
            or (f["allocation"] > f["capacity"]).any()
        ):
            raise Halt("claim coverage or allocation")
        info["claims"] = f.height
        info["claims_review"] = f["review"].sum()
    return info


def main():
    os.umask(0o077)
    folder = OUT / ("interfaces-" + str(time.time_ns()))
    folder.mkdir()
    print(folder, flush=True)
    baseline = None
    for arm in "ABE":
        with Native() as db, tempfile.TemporaryDirectory() as tmp:
            s = Session(
                arm, db, Path(tmp) / "test", filehash(OUT / "extension-digests.json")
            )
            try:
                info = exercise(s)
                facts = (info["counts"], info["documents"], info["paths"])
                if baseline and facts != baseline:
                    raise Halt("arm parity")
                baseline = facts
                info.update(
                    arm=arm,
                    seconds=round(time.monotonic() - s.start, 2),
                    bytes=s.used,
                    statements=s.count,
                )
                record(folder / "interfaces.jsonl", info)
                print(info, flush=True)
            except Exception as error:
                record(
                    folder / "interfaces.jsonl",
                    {"arm": arm, "failure": type(error).__name__},
                )
                raise
            finally:
                if s.journal.exists():
                    (folder / (arm + ".jsonl")).write_bytes(s.journal.read_bytes())


if __name__ == "__main__":
    main()
