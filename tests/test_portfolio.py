"""Unscored synthetic contract checks. Graph cases execute the Java reasoner."""

import base64
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from esi.enterprise.resolve import Resolver
from esi.enterprise.schema import PARTIES
from esi.harbor.api import create_app
from esi.harbor.book_graph import POLICY, projection, query_book, serialize
from esi.harbor.graph import Fuseki
from esi.harbor.portfolio import calculate
from esi.harbor.source import DAY, HERE, sha
from scripts.portfolio_sources import population


def resolve_local(data):
    resolver = Resolver(data["parties"])
    links = {}
    for t, fields in PARTIES.items():
        for row in data[t]:
            status, p, r, cs = resolver.match(t, row)
            links[t, row[fields[0]]] = {
                "status": status,
                "party": p,
                "reason": r,
                "candidates": [c["kyc"] for c in cs],
            }
    return links


@pytest.fixture(scope="module")
def query(tmp_path_factory):
    jar = Path("output/fuseki.jar")
    if not jar.exists():
        pytest.skip("Requires the pinned local Fuseki jar")
    assert (
        sha(jar) == "f88a891ea9a8c7ad37d6c29d77c61f6548f3b9cd7fafdf891fe99000ed040d99"
    )
    folder = tmp_path_factory.mktemp("jena")
    cp = os.pathsep.join([str(jar), str(folder)])
    subprocess.run(
        [
            "javac",
            "-cp",
            cp,
            "-d",
            str(folder),
            "harbor/Harbor.java",
            "harbor/Portfolio.java",
            "tests/BookProbe.java",
        ],
        check=True,
    )

    def execute(data, policy=POLICY):
        links = resolve_local(data)
        catalog = projection(data, links, "test", policy)
        path = folder / "book.nq"
        serialize(catalog, path)
        gv = sha(path)
        with subprocess.Popen(
            ["java", "-cp", cp, "BookProbe", str(path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "BOOK_ID": gv},
        ) as proc:

            def post(url, data):
                proc.stdin.write(
                    url.split("/")[1]
                    + " "
                    + base64.b64encode(data["query"].encode()).decode()
                    + "\n"
                )
                proc.stdin.flush()
                for line in proc.stdout:
                    if line.startswith("RESULT "):
                        return httpx.Response(
                            200,
                            request=httpx.Request("POST", "http://test"),
                            headers={"X-Graph-Release": gv},
                            json=json.loads(base64.b64decode(line.split()[1])),
                        )
                pytest.fail("Jena returned no result")

            graph = Fuseki(gv, "test")
            graph.client.post = post
            try:
                return query_book(graph, catalog, {})
            finally:
                proc.stdin.close()
                graph.client.close()

    return execute


@pytest.fixture(scope="module")
def graph(query):
    return query(population())


def run(data, graph, policy=POLICY):
    audit = {}
    catalog, pairs = graph
    out = calculate(data, resolve_local(data), catalog, pairs, policy, audit)
    return out, audit


def test_parent_selection_and_reversible_policy(query, graph):
    d = population()
    report, a = run(d, graph)
    assert (report["eligible_usd"], report["book_usd"], report["share_pct"]) == (
        80000000,
        200000000,
        40,
    )
    assert report["distinct_pledges"] == 6 and len(a["contributions"]) == 9
    assert report["known_components_usd"] == {
        "drawn": 109000000,
        "undrawn": 76000000,
        "derivatives": 10000000,
        "guarantees": 5000000,
    }
    ids = [r["_id"] for r in d["parties"]]
    assert len(a["paths"][ids[0]][ids[2]][0]) == 2
    assert {r["root"]: r["known_usd"] for r in a["root_totals"]} == dict(
        zip([ids[i] for i in [0, 3, 4, 6]], [80000000, 45000000, 50000000, 25000000])
    )

    # Two independent incorrect methods must be distinguishable.
    def subtotal(keys):
        return sum(
            sum(c["components"].values())
            for c in a["contributions"]
            if c["party"] in keys
        )

    from esi.harbor.book_classification import assignment, grade, reviews

    parents = {k for k, r in a["classification"].items() if r["status"] == "eligible"}
    subjects, unresolved = reviews(d, resolve_local(d), POLICY, {})
    individual = set()
    for k in ids:
        cc = assignment(d["registrations"], k, POLICY)["code"]
        industry = assignment(d["activities"], k, POLICY, True)["code"]
        band = grade(k, subjects, unresolved, POLICY)[0]
        if (
            cc in {"GB", "CH", "DE", "NL", "ES", "IE", "FR"}
            and 10 <= int(industry) <= 33
            and band in {"BB", "B", "CCC"}
        ):
            individual.add(k)
    assert parents == {ids[0]} and individual == {ids[0], ids[5]}
    assert subtotal(parents) == 40000000 and subtotal(individual) == 50000000
    heuristic = {r["_id"] for r in d["parties"] if "Manufacturing" in r["legal_name"]}
    assert heuristic.isdisjoint(parents) and subtotal(heuristic) == 25000000
    revised = deepcopy(POLICY)
    revised["release"] += "-diagnostic"
    parents = revised["scales"]["HC-6-v1"]["parents"]
    parents["investment"].remove("BBB")
    parents["below"].append("BBB")
    other, b = run(d, query(d, revised), revised)
    assert (other["eligible_usd"], other["book_usd"], other["share_pct"]) == (
        125000000,
        200000000,
        62.5,
    )
    assert [
        k
        for k, v in b["classification"].items()
        if v["status"] != a["classification"][k]["status"]
    ] == [ids[3]]
    assert run(d, query(d))[0] == report


@pytest.mark.parametrize(
    "variant",
    [
        "stale",
        "withdrawal",
        "tie",
        "unknown_scale",
        "unknown_grade",
        "late",
        "disputed",
        "unbounded",
    ],
)
def test_grade_evidence(graph, variant):
    d = population()
    r, ev = d["ratings"][5], d["review_events"][5]
    if variant == "stale":
        r["effective"] = "2024-12-30"
    if variant == "withdrawal":
        ev["status"] = "withdrawn"
    if variant == "unknown_scale":
        ev["scale_id"] = "unknown"
    if variant == "unknown_grade":
        r["grade"] = "ZZ"
    if variant == "late":
        ev["recorded_at"] = "2026-01-01T00:00:00Z"
    if variant in ("tie", "disputed", "unbounded"):
        sid = r["subject_id"]
        if variant != "tie":
            sub = {**d["subjects"][4], "subject_id": "other", "tax_id": "wrong"}
            if variant == "unbounded":
                sub.update(
                    rated_name="Missing",
                    registration="",
                    registration_country="ZZ",
                    inception="",
                )
            d["subjects"].append(sub)
            sid = "other"
        d["ratings"].append(
            {
                **r,
                "review_id": "new",
                "subject_id": sid,
                "grade": "BB",
                "effective": r["effective"] if variant == "tie" else DAY,
            }
        )
        d["review_events"].append({**ev, "review_id": "new", "supersedes": ""})
        graph = (projection(d, resolve_local(d), "test"), graph[1])
    out, _a = run(d, graph)
    assert (
        out["eligible_usd"] is None
        and out["share_pct"] is None
        and out["book_usd"] == 200000000
    )
    if variant != "unbounded":
        assert out["known_usd"] == {
            "eligible": 80000000,
            "ineligible": 75000000,
            "unknown": 45000000,
        }


@pytest.mark.parametrize(
    "kind", ["missing_mark", "stale_mark", "fx", "usd", "unresolved", "missing_leg"]
)
def test_coverage(graph, kind):
    d = population()
    if kind == "missing_mark":
        d["marks"].clear()
    if kind == "stale_mark":
        d["marks"].pop()
    if kind == "fx":
        d["fx"].pop(0)
    if kind == "usd":
        d["fx"].pop()
    if kind == "unresolved":
        d["customers"][0]["tax_no"] = "conflict"
        graph = (projection(d, resolve_local(d), "test"), graph[1])
    if kind == "missing_leg":
        d["accounts"].pop(0)
    out, _ = run(d, graph)
    assert out["share_pct"] is None
    assert out["book_usd"] == (200000000 if kind == "unresolved" else None)
    assert out["eligible_usd"] == (
        None if kind in ("missing_leg", "unresolved", "usd") else 80000000
    )
    if kind == "usd":
        assert (
            out["known_usd"]["ineligible"] == 55000000 and out["unvalued_pledges"] == 6
        )


@pytest.mark.parametrize(
    "kind",
    [
        "fx",
        "inventory",
        "servicing",
        "currency",
        "review",
        "party",
        "dates",
        "duplicate_mark",
    ],
)
def test_invalid(graph, kind):
    d = population()
    if kind == "fx":
        d["fx"].append({**d["fx"][0], "usd_per_10000": 11000})
    if kind == "inventory":
        d["trade_register"].pop(0)
    if kind == "servicing":
        ref = d["lines"][0]["servicing_ref"]
        d["lines"][1]["servicing_ref"] = d["facility_register"][1]["servicing_ref"] = (
            ref
        )
    if kind == "currency":
        d["accounts"][0]["ccy"] = "EUR"
    if kind == "party":
        d["accounts"][0]["cif"] = d["account_register"][0]["local_party"] = d[
            "customers"
        ][2]["cif"]
    if kind == "review":
        d["ratings"].append({**d["ratings"][0], "grade": "CCC"})
    if kind == "dates":
        d["facility_register"][0]["last_day"] = "2023-11-01"
    if kind == "duplicate_mark":
        d["marks"].append(d["marks"][-1])
    with pytest.raises(ValueError):
        run(d, graph)


@pytest.mark.parametrize(
    "kind",
    [
        "alternate",
        "cycle",
        "two_roots",
        "dispute",
        "missing",
        "holding",
        "unmapped",
        "late",
        "closing",
    ],
)
def test_ownership_and_activities(query, kind):
    d = population()
    ids = [r["_id"] for r in d["parties"]]
    if kind in ("cycle", "alternate", "two_roots"):
        i, j = {"cycle": (2, 1), "alternate": (0, 2), "two_roots": (3, 2)}[kind]
        d["ownership"].append(
            {**d["ownership"][0], "_id": "extra", "holder": ids[i], "investee": ids[j]}
        )
        d["disclosures"][j]["edges"].append("extra")
    if kind == "dispute":
        d["ownership"][0]["disputed"] = True
    if kind == "missing":
        d["disclosures"].pop(1)
    if kind == "holding":
        d["activities"][0]["code"] = "64"
    if kind == "unmapped":
        d["registrations"][0]["code"] = "ZZ"
    if kind == "late":
        d["activities"][0]["recorded_at"] = "2026-01-01T00:00:00Z"
    if kind == "closing":
        d["activities"][0]["valid_from"] = DAY
    out, a = run(d, query(d))
    assert out["book_usd"] == 200000000
    if kind in ("alternate", "closing"):
        assert out["share_pct"] == 40
        if kind == "alternate":
            assert len(a["paths"][ids[0]][ids[2]]) == 2
    elif kind == "holding":
        assert out["share_pct"] == 0
    else:
        assert out["share_pct"] is None
        if kind not in ("late", "unmapped"):
            assert out["quarantined_parties"] >= 2


def exercise(client, role, transport, args):
    if transport == "REST":
        r = client.post("/v1/portfolio/analyze", json=args)
        return r.status_code, r.json()
    r = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "analyze_portfolio", "arguments": args},
        },
        headers={"accept": "application/json, text/event-stream"},
    )
    if r.status_code != 200:
        return r.status_code, r.json()
    value = r.json()["result"]
    assert not value["isError"]
    out = json.loads(value["content"][0]["text"])
    return out.get("status_code", 200), out


def test_portfolio_policy_guard(tmp_path):
    from esi.harbor.operations import Denied

    grants = json.loads((HERE / "grants.json").read_text())
    grants["partial"] = {**grants["portfolio"], "whole_book": False}
    grants["restricted"] = {**grants["portfolio"], "disclose_portfolio": False}
    grants["nocompute"] = {**grants["portfolio"], "compute": False}
    hits = []

    def authenticate(headers):
        who = headers["authorization"]
        if who == "denied":
            raise Denied()
        return who, "test", grants[who]

    graph = SimpleNamespace(client=SimpleNamespace(close=lambda: None))
    rt = SimpleNamespace(
        key="test",
        audit=tmp_path,
        graph=graph,
        authenticate=authenticate,
        portfolio=SimpleNamespace(
            graph=graph, analyze=lambda e: hits.append(1) or {"book_usd": 10}
        ),
    )
    with TestClient(create_app(rt)) as c:
        for transport in ["REST", "MCP"]:
            for role in grants:
                c.headers["authorization"] = role
                status, _ = exercise(c, role, transport, {})
                assert status == (200 if role == "portfolio" else 403)
            c.headers["authorization"] = "portfolio"
            for args in [{"as_of": "2024-12-31"}, {"segment": "other"}]:
                assert exercise(c, "portfolio", transport, args)[0] == 403
            assert c.get("/v1/entities?query=test").status_code == 403
            assert (
                c.post("/v1/portfolio/analyze", json={"query": "raw"}).status_code
                == 422
            )
    assert hits == [1, 1]


@pytest.mark.skipif(
    os.getenv("HARBOR_LIVE") != "1", reason="Requires the separate native book"
)
def test_live_portfolio():
    import secrets

    home = Path(os.environ["HARBOR_HOME"])
    tokens = json.loads((home / "tokens.json").read_text())
    outputs = []
    for transport in ("REST", "MCP"):
        for role in ("portfolio", "analyst", "summary", "reviewer", "denied"):
            headers = {
                "authorization": "Bearer " + tokens[role],
                "x-interaction": secrets.token_urlsafe(24),
                "x-service-key": (home / "service").read_text().strip(),
            }
            with httpx.Client(
                base_url="http://127.0.0.1:8094",
                headers=headers,
                trust_env=False,
                timeout=60,
            ) as c:
                status, answer = exercise(c, role, transport, {})
                if role != "portfolio":
                    assert status == 403 and "book_usd" not in answer
                    continue
                assert status == 200
                assert answer["release"] == os.environ["BUNDLE"]
                assert answer["known_components_usd"] == {
                    "drawn": 109000000,
                    "undrawn": 76000000,
                    "derivatives": 10000000,
                    "guarantees": 5000000,
                }
                assert (
                    answer["share_pct"] == 40
                    and answer["eligible_usd"] == 80000000
                    and answer["book_usd"] == 200000000
                )
                assert answer["root_counts"] == {
                    "eligible": 1,
                    "ineligible": 3,
                    "unknown": 0,
                }
                assert (
                    answer["quarantined_parties"] == 0 and not answer["missing_amounts"]
                )
                assert (
                    answer["status"] == "complete" and answer["distinct_pledges"] == 6
                )
                assert not set(answer) & {
                    "identities",
                    "paths",
                    "contributions",
                    "native",
                    "classification",
                }
                assert exercise(c, role, transport, {"segment": "other"})[0] == 403
                assert exercise(c, role, transport, {"as_of": "2025-01-01"})[0] == 403
                assert c.get("/v1/entities?query=Meridian").status_code == 403
                answer.pop("evidence_ref")
                outputs.append(answer)
    assert len(outputs) == 2 and outputs[0] == outputs[1]


@pytest.mark.parametrize(
    "variant", ["missing_trade_mark", "stale_grade", "bad_servicing", "zero"]
)
def test_exception_contract_both_interfaces(tmp_path, graph, variant):
    """Isolated source variants with real in-process REST and MCP transport paths."""
    data = population()
    if variant == "missing_trade_mark":
        data["marks"].clear()
    elif variant == "stale_grade":
        data["ratings"][5]["effective"] = "2024-12-30"
    elif variant == "bad_servicing":
        data["accounts"][0]["loan_ref"] = "unrecognized"
    else:
        for table, field in [
            ("marks", "exposure_minor"),
            ("lines", "committed_minor"),
            ("accounts", "closing_minor"),
            ("sureties", "face_minor"),
        ]:
            for record in data[table]:
                record[field] = 0

    def analyze(event):
        return calculate(data, resolve_local(data), graph[0], graph[1], POLICY, event)

    grant = json.loads((HERE / "grants.json").read_text())["portfolio"]
    dummy = SimpleNamespace(client=SimpleNamespace(close=lambda: None))
    rt = SimpleNamespace(
        key="test",
        audit=tmp_path,
        graph=dummy,
        authenticate=lambda headers: ("portfolio", "test", grant),
        portfolio=SimpleNamespace(graph=dummy, analyze=analyze),
    )
    outputs = []
    with TestClient(create_app(rt)) as c:
        for transport in ("REST", "MCP"):
            status, answer = exercise(c, "portfolio", transport, {})
            if variant == "bad_servicing":
                assert status == 422 and "book_usd" not in answer
                continue
            assert status == 200 and answer["share_pct"] is None
            answer.pop("evidence_ref")
            outputs.append(answer)
            if variant == "zero":
                assert answer["status"] == "zero_book" and answer["book_usd"] == 0
            elif variant == "stale_grade":
                assert (
                    answer["book_usd"] == 200000000 and answer["eligible_usd"] is None
                )
                assert answer["known_usd"]["unknown"] == 45000000
            else:
                assert answer["book_usd"] is None and answer["eligible_usd"] == 80000000
    if outputs:
        assert outputs[0] == outputs[1]
