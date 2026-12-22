"""Deterministic phase 7 checks. No agent or model calls."""

import json
import os
import secrets
from pathlib import Path
from time import monotonic

import httpx
import pytest
from test_portfolio import exercise, resolve_local

from esi.enterprise.synthetic import group
from esi.harbor.book_graph import POLICY, projection, structure
from esi.harbor.book_source import INVENTORIES
from esi.harbor.full import components
from esi.harbor.full_finance import batches, evaluate
from esi.harbor.full_source import FULL, fingerprint, hashed
from esi.harbor.source import canonical
from scripts.full_release import SEED, batch
from scripts.portfolio_sources import population


def test_inventory_issuance():
    registers = batch(0, 18, True)
    live = batch(0, 18, False)
    assert set(registers) == INVENTORIES.keys()
    for t, (_, table, key, *_) in INVENTORIES.items():
        assert {r["instrument_key"] for r in registers[t]} == {
            r[key] for r in live[table]
        }
    for i in range(18):
        rows, *_ = group(i, SEED, issue=lambda *args: None)
        assert not set(rows) & {"ratings", "accounts", "lines", "marks", "sureties"}
    before = fingerprint(list(map(hashed, live["marks"])))
    live["marks"].pop()
    assert before != fingerprint(list(map(hashed, live["marks"])))
    assert registers == batch(0, 18, True)


def test_explained_source_flags():
    d = population()
    p = d["parties"][-1]
    p["is_parent"] = False
    k = p["_id"]
    pairs = {
        (e["holder"], e["investee"])
        for e in d["ownership"]
        if e["right"] == "control" and not e["valid_until"]
    }
    pairs.add((d["parties"][0]["_id"], d["parties"][2]["_id"]))
    audit = {}
    catalog = projection(d, {}, "test")
    roots, owners = structure(catalog, pairs, POLICY, audit)
    assert len(roots) == 4 and owners[k] == k
    assert set(audit["parent_explanations"][k]["excluded"].values()) == {"expired"}
    catalog["ownership"] = [r for r in catalog["ownership"] if r["investee"] != k]
    next(r for r in catalog["disclosures"] if r["party"] == k)["edges"] = []
    roots, owners = structure(catalog, pairs, POLICY, audit)
    assert k not in owners and k in audit["quarantined"]
    assert components(audit["quarantined"], catalog["ownership"]) == 1


class Example:
    def __init__(self):
        self.data = population()
        for t in INVENTORIES:
            for r in self.data[t]:
                r["source_release"] = FULL

    def rows(self, t, _):
        return iter(self.data[t])


def run_batches(db):
    links = resolve_local(db.data)
    yield from map(evaluate, batches(db, links, {}, lambda *args: None, size=1))


def test_batched_valuation():
    db = Example()
    events = list(run_batches(db))
    rows = [r for e in events for r in e["contributions"]]
    assert (
        len(rows) == 9 and sum(sum(r["components"].values()) for r in rows) == 200000000
    )
    assert sorted(x[-1] for e in events for x in e["excluded_contracts"]) == [
        "cancelled",
        "expired",
    ]
    assert (
        sum(len(r["observations"]["accounts"]) for r in rows if r["table"] == "lines")
        == 8
    )
    db.data["marks"].clear()
    rows = [r for e in run_batches(db) for r in e["contributions"]]
    assert len(rows) == 9 and sum(r["components"] is None for r in rows) == 1


@pytest.mark.parametrize(
    "kind", ["servicing_ref", "duplicate", "orphan", "misdated", "currency"]
)
def test_batched_fail_closed(kind):
    db = Example()
    d = db.data
    if kind == "servicing_ref":
        d["facility_register"][-1]["servicing_ref"] = d["facility_register"][0][
            "servicing_ref"
        ]
    elif kind == "duplicate":
        d["trade_register"].append(d["trade_register"][0])
    elif kind == "orphan":
        d["account_register"].pop()
    elif kind == "misdated":
        d["guarantee_register"][0]["last_day"] = "2025-12-30"
    else:
        d["marks"][0]["ccy"] = "USD"
    with pytest.raises(ValueError):
        list(run_batches(db))


@pytest.mark.skipif(
    os.getenv("HARBOR_FULL_LIVE") != "1", reason="Requires the separate full release"
)
def test_full_live():
    work = Path(os.environ["FULL_WORK"])
    home = Path(os.environ["HARBOR_HOME"])
    transport = os.environ["TRANSPORT"]
    tokens = json.loads((home / "tokens.json").read_text())
    control = json.loads((work.parent / "independent.json").read_text())
    for role in ("analyst", "summary", "reviewer", "denied", "portfolio"):
        headers = {
            "x-service-key": (home / "service").read_text().strip(),
            "authorization": "Bearer " + tokens[role],
            "x-interaction": secrets.token_urlsafe(24),
        }
        with httpx.Client(
            base_url="http://127.0.0.1:8094",
            headers=headers,
            trust_env=False,
            timeout=None,
        ) as c:
            if role != "portfolio":
                status, response = exercise(c, role, transport, {})
                assert status == 403 and "book_usd" not in response
                continue
            for args in [{"segment": "other"}, {"as_of": "2025-01-01"}]:
                assert exercise(c, role, transport, args)[0] == 403
            start = monotonic()
            status, out = exercise(c, role, transport, {})
            elapsed = monotonic() - start
            (work / (transport + ".json")).write_text(
                canonical({"status": status, "output": out, "seconds": elapsed})
            )
            assert status == 200
            assert out["release"] == os.environ["BUNDLE"] and out["snapshot"] == FULL
            assert out["instrument_counts"] == control["active"]
            assert out["known_components_usd"] == control["known_components_usd"]
            assert (
                sum(out["known_usd"].values()) == out["book_usd"] == control["book_usd"]
            )
            assert out["unattributed_instruments"] == sum(
                control["unattributed"].values()
            )
            assert not out["missing_amounts"] and out["known_usd"]["unknown"] > 0
            assert (
                out["status"] == "incomplete"
                and out["share_pct"] is None
                and out["eligible_usd"] is None
            )
            assert not set(out) & {
                "native",
                "paths",
                "reviews",
                "identity",
                "contributions",
                "classification",
                "sparql",
            }
            assert (
                sum(out["root_counts"].values()) == out["coverage"]["confirmed_roots"]
            )
            if transport == "MCP":
                rest = json.loads((work / "REST.json").read_text())["output"]
                assert out.pop("evidence_ref") != rest.pop("evidence_ref")
                assert out == rest


def test_disputed_line_does_not_excuse_two_core_owners():
    db = Example()
    d = db.data
    links = resolve_local(d)
    links["borrowers", d["lines"][0]["borrower_id"]]["party"] = None
    links["customers", d["accounts"][1]["cif"]]["party"] = d["parties"][3]["_id"]
    with pytest.raises(ValueError, match="Conflicting account owner"):
        evaluate(next(batches(db, links, {}, lambda *args: None, size=1)))


def test_shacl_requires_fx_for_valued_observations(monkeypatch):
    from esi.harbor import book_finance
    from esi.semantic import E

    validate = book_finance.validate

    def remove_fx(g, **kwargs):
        g.remove((None, E.fxRate, None))
        return validate(g, **kwargs)

    monkeypatch.setattr(book_finance, "validate", remove_fx)
    with pytest.raises(ValueError, match="SHACL"):
        list(run_batches(Example()))


def test_usd_parity():
    db = Example()
    next(r for r in db.data["fx"] if r["ccy"] == "USD")["usd_per_10000"] = 9000
    with pytest.raises(ValueError, match="parity"):
        list(run_batches(db))
