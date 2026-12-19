"""Read-only replay of ER8 and preparation of bounded, label-free inputs."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from ..enterprise.report import active
from ..enterprise.schema import PARTIES
from ..enterprise.store import Snapshot
from ..enterprise.synthetic import group
from . import adjudicate, records
from .__main__ import digest
from .book import Book, scopes
from .continuation import parity
from .er9_baseline import SEED, STUDY, V1, V2, N, read
from .grade import save_decisions
from .inputs import Fresh, inputs
from .validation import read_changes

VALIDATION = STUDY / "er9-validation"
COHORTS = ("bank", "validation")


@dataclass
class State:
    labels: Path
    prior: Path
    roots: dict
    links: dict
    pending: dict
    book: Book
    anchors: dict
    people: dict
    seed: int
    numbers: range


def render(state, accepted, folder, stage):
    links = state.links.copy()
    for x, k in accepted.items():
        if (
            x not in state.pending
            or links[x] is not None
            or k not in {c["kyc"] for c in state.pending[x][1]}
        ):
            raise ValueError("Illegal assignment")
        links[x] = k
    totals, assets, limits, blocked, _ = state.book.aggregate(links, state.roots)
    queue = Counter()
    material = set()
    for x, (_, cs) in state.pending.items():
        if x not in accepted:
            ids = {state.roots[c["kyc"]] for c in cs if c["kyc"] in state.roots}
            queue.update(ids)
            if x in state.book.material:
                material.update(ids)
    blocked.update(material)
    folder.mkdir()
    save_decisions(
        folder,
        [(stage, {}, len(links), queue, blocked, totals, assets, limits)],
        state.roots,
    )
    return queue, material, blocked


def load(db, folder, temp):
    prior = read(folder / "summary.json")
    seed = prior["seed"]
    if isinstance(db, Fresh):
        index = temp / "er0.jsonl"
        labels = folder / "evaluation.jsonl"
        parity(prior["labels_sha256"], digest(temp / "evaluation.jsonl"))
        numbers = db.numbers
    else:
        index = db.folder / "resolution.sqlite"
        labels = db.folder / "evaluation.jsonl"
        manifest = read(db.folder / "manifest.json")
        parity(manifest["counts"], db.counts())
        parity(seed, manifest["seed"])
        numbers = range(manifest["groups"])
    people = {p["_id"]: p for p in db.read("parties")}
    roots = scopes(db, people)
    links, pending, anchors = inputs(db, people, index)
    parity(prior["ER0_sha256"], digest(index))
    parity(prior["labels_sha256"], digest(labels))
    for old in [folder / "replay" / "supplemented", folder / "expanded"]:
        for _, x, k, _ in read_changes(old):
            if links[x] is not None:
                raise ValueError("Replaced baseline link")
            del pending[x]
            links[x] = k
    summary = prior["arms"]["expanded"][-1]
    parity(summary["matched"], sum(k is not None for k in links.values()))
    parity(summary["reviews"], len(pending))
    state = State(
        labels,
        folder,
        roots,
        links,
        pending,
        Book(db, links),
        anchors,
        people,
        seed,
        numbers,
    )
    render(state, {}, temp / "check", 8)
    parity(digest(folder / "expanded" / "ER8.csv"), digest(temp / "check" / "ER8.csv"))
    return state


@contextmanager
def snapshot(name):
    with TemporaryDirectory() as temp:
        temp = Path(temp)
        if name == "bank":
            with Snapshot().open() as db:
                yield db, load(db, V2 / "bank", temp)
        elif name == "validation":
            parity(
                read(VALIDATION / "complete.json")["baseline"],
                digest(VALIDATION / "summary.json"),
            )
            db = Fresh(temp, SEED, N)
            yield db, load(db, VALIDATION, temp)
        else:
            raise ValueError(name)


def documents(state):
    """Simulated business records. The replay observer receives no KYC key or label."""
    docs = {}
    for number in state.numbers:
        events = []
        data, _, _ = group(
            number, state.seed, observe=lambda *e, sink=events: sink.append(e)
        )
        firms = data["parties"]
        for t, i, cc, r, tax in events:
            if (t, i) not in state.pending:
                continue
            rng = Random(f"er9/{state.seed}/{t}/{i}")
            if rng.random() >= 0.60:
                continue
            owners = [p for p in firms if records.identity(p) == (cc, r, tax)]
            if len(owners) != 1:
                continue
            p = owners[0]
            if len(firms) > 1 and rng.random() < 0.05:
                p = rng.choice([q for q in firms if q is not p])
            cc, r, tax = records.identity(p)
            status = "revoked" if rng.random() < 0.05 else "active"
            end = "2024-12-31" if rng.random() < 0.10 else "2026-06-30"
            legal = p["legal_name"]
            body = rng.choice(
                [
                    f'Onboarding confirmation for local file {i}. The legal name "{legal}" is registered in {cc}. Company number {r}, tax reference {tax}.',
                    f'Registry excerpt. Account reference {i}, jurisdiction {cc}. Fiscal ID {tax} belongs to legal name "{legal}", registration no. {r}.',
                    f'Compliance renewal for client record {i}. Registry entry {r} in jurisdiction {cc} lists legal name "{legal}" and tax number {tax}.',
                ]
            )
            docs[t, i] = {
                "ref": f"DOC-{rng.getrandbits(48):012X}",
                "text": body + f" Effective 2023-01-01 through {end}. Status {status}.",
            }
    return docs


def prepare_cases(db, state):
    feed = (
        V1 / "bank" / "evidence.sqlite"
        if db.name == "bank"
        else state.prior / "evidence.sqlite"
    )
    meta = read(state.prior / "summary.json")
    parity(meta["evidence_sha256"], digest(feed))
    parity(meta["records_sha256"], digest(state.prior / "records.jsonl"))
    proofs = records.verified(feed)
    filings, archives = adjudicate.load_records(
        state.prior / "records.jsonl", state.people
    )
    docs = documents(state)
    owners = defaultdict(list)
    for edge in db.read("ownership"):
        if active(edge):
            owners[edge["investee"]].append(
                {"holder": edge["holder"], "right": edge["right"], "ref": edge["_id"]}
            )
    unique = Counter()
    for p in state.people.values():
        unique[p["jurisdiction"], p["registration"]] += 1
        unique[p["tax_id"]] += 1
    cases = {}
    for t, fields in PARTIES.items():
        for row in db.read(t):
            x = t, row[fields[0]]
            if x not in state.pending:
                continue
            reason, cs = state.pending[x]
            src = dict(
                zip(
                    (
                        "id",
                        "name",
                        "country",
                        "reg",
                        "tax",
                        "postal",
                        "formed",
                        "city",
                        "day",
                    ),
                    [row[f] for f in fields],
                    strict=True,
                )
            )
            candidates = []
            edges = []
            for cand in sorted(cs, key=lambda c: c["kyc"]):
                k = cand["kyc"]
                p = state.people[k]
                candidates.append(
                    {
                        "id": k,
                        "name": p["legal_name"],
                        "aliases": p["aliases"],
                        "country": p["jurisdiction"],
                        "city": p["address"]["city"],
                        "postal": p["address"]["postal"],
                        "formed": p["incorporated"],
                        "reg": p["registration"],
                        "tax": p["tax_id"],
                        "reviewed": p["kyc_review"],
                        "signals": cand["signals"],
                        "conflicts": cand["conflicts"],
                        "filing": k in filings,
                        "unique_ids": unique[p["jurisdiction"], p["registration"]]
                        == unique[p["tax_id"]]
                        == 1,
                    }
                )
                edges.extend({"entity": k, **e} for e in owners[k])
            contracts = [
                {"ref": y[1], "anchor": state.anchors.get(y)}
                for y in sorted(state.book.neighbors.get(x, set()))
            ]
            hist = archives.get(x)
            stop = reason == "contradictory_evidence"
            verified = proofs.get(x, {}).copy()
            if x in archives:
                valid = [
                    c["id"]
                    for c in candidates
                    if hist
                    and adjudicate.history_valid(
                        hist, state.people[c["id"]], src["day"]
                    )
                ]
                if len(valid) == 1:
                    verified["archive"] = valid[0]
                else:
                    stop = True
            if len(set(verified.values())) > 1:
                stop = True
            cases[x] = {
                "source": src,
                "table": t,
                "reason": reason,
                "candidates": candidates,
                "graph": {
                    "ownership": sorted(edges, key=lambda e: e["ref"]),
                    "contracts": contracts,
                },
                "history": {
                    "verified": verified,
                    "archive_event": hist[8] if hist else None,
                },
                "stop": stop,
                "document": docs.get(x),
            }
    parity(cases.keys(), state.pending.keys())
    return cases
