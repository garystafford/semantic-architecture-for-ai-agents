"""Refresh the self-contained Meridian analyst app from the five local databases."""

import json
from pathlib import Path

from esi.enterprise.report import Snapshot, assemble
from esi.semantic import E
from rdflib import OWL, RDF, RDFS, Graph

ROOT = "K41C2E6C503760455"


def ontology():
    """Project the same local schema and include the verbatim sources for offline inspection."""
    base = Path(__file__).resolve().parents[1] / "esi"
    files = {
        name: (base / name).read_text()
        for name in ("finance.ttl", "fibo.ttl", "shapes.ttl")
    }
    graph = Graph().parse(data=files["finance.ttl"], format="turtle")

    def local(term):
        return str(term).split("#")[-1] if term else None

    def terms(kind):
        return sorted(graph.subjects(RDF.type, kind))

    def properties(kind):
        return [
            {
                "name": local(p),
                "domain": local(graph.value(p, RDFS.domain)),
                "range": local(graph.value(p, RDFS.range)),
                "parent": local(graph.value(p, RDFS.subPropertyOf)),
                "transitive": (p, RDF.type, OWL.TransitiveProperty) in graph,
            }
            for p in terms(kind)
        ]

    return {
        "classes": {
            local(c): local(graph.value(c, RDFS.subClassOf)) for c in terms(OWL.Class)
        },
        "relationships": properties(OWL.ObjectProperty),
        "fields": properties(OWL.DatatypeProperty),
        "files": files,
    }


def source_references(db, rows, extra, firms):
    """Join only the source IDs selected by the graph, preserving reference grain."""
    names = {f["id"]: f["name"] for f in firms}
    ratings = {r["review_id"]: r for r in extra["ratings"].values()}
    date = extra["as_of"]

    def lookup(kind, table, key):
        ids = {k for _, _, t, k, _ in rows if t == kind}
        result = {}
        for row in db.read(table, key, ids):
            if table == "marks" and row["mark_date"] != date:
                continue
            if row[key] in result:
                raise ValueError(f"Duplicate {table} reference {row[key]}")
            result[row[key]] = row
        if result.keys() != ids:
            raise ValueError(f"Missing {table} source for {ids - result.keys()}")
        return result

    lines = lookup("Facility", "lines", "line_id")
    accounts = lookup("Account", "accounts", "account")
    assets = lookup("Collateral", "pledges", "pledge_id")
    marks = lookup("Derivative", "marks", "trade_id")
    guarantees = lookup("Guarantee", "sureties", "guarantee_id")
    edges = lookup("Ownership", "ownership", "_id")
    ceilings = lookup("Group limit", "ceilings", "policy_id")
    servicing = {line["servicing_ref"]: k for k, line in lines.items()}
    if len(servicing) != len(lines):
        raise ValueError("Ambiguous facility servicing reference")

    def money(minor, ccy):
        return {
            "original_amount": f"{minor // 100}.{minor % 100:02}",
            "currency": ccy,
            "usd_per_unit": extra["fx_usd_per_10000"][ccy] / 10000,
            "fx_date": date,
        }

    records = []
    for company, system, kind, key, usd in sorted(set(rows)):
        r = {
            "company": company,
            "system": system,
            "type": kind,
            "source_id": key,
            "value_usd": usd,
            "as_of": date,
        }
        if kind == "Account":
            a = accounts[key]
            r.update(
                money(a["closing_minor"], a["ccy"]),
                facility_id=servicing[a["loan_ref"]],
                servicing_ref=a["loan_ref"],
                amount_basis="Closing balance",
            )
        elif kind == "Facility":
            f = lines[key]
            r.update(
                money(f["committed_minor"], f["currency"]),
                facility_id=key,
                servicing_ref=f["servicing_ref"],
                collateral_id=f["pledge_id"],
                product=f["product"],
                maturity=f["maturity"],
                amount_basis="Total commitment",
            )
        elif kind == "Collateral":
            a = assets[key]
            linked = sorted(k for k, f in lines.items() if f["pledge_id"] == key)
            r.update(
                money(a["appraised_minor"], a["ccy"]),
                collateral_id=key,
                secured_facilities=" | ".join(linked),
                shared=len(linked) > 1,
                product=a["asset_type"],
                valuation_date=a["valued_on"],
                amount_basis="Appraisal per asset ID",
            )
        elif kind == "Derivative":
            m = marks[key]
            r.update(
                money(m["exposure_minor"], m["ccy"]),
                product=m["product"],
                valuation_date=m["mark_date"],
                amount_basis="Reported exposure",
            )
        elif kind == "Guarantee":
            s = guarantees[key]
            r.update(
                money(s["face_minor"], s["currency"]),
                product=s["form"],
                expiry=s["expires"],
                obligor_id=s["obligor"],
                amount_basis="Face value",
                assumption="Separate bank-issued obligation assumed",
            )
        elif kind == "Group limit":
            c = ceilings[key]
            r.update(
                original_amount=str(c["cap_usd"]),
                currency="USD",
                valid_from=c["valid_from"],
                valid_until=c["valid_until"],
                amount_basis="Approved internal group limit",
            )
        elif kind == "Ownership":
            edge = edges[key]
            r.update(
                holder=names[edge["holder"]],
                investee=names[edge["investee"]],
                relationship="Direct control"
                if edge["right"] == "control"
                else "Minority interest",
                stake_pct=edge["stake_bp"] / 100,
                valid_from=edge["valid_from"],
                valid_until=edge["valid_until"],
            )
        elif system == "risk" and key in ratings:
            review = ratings[key]
            r.update(
                type="Rating review",
                grade=review["grade"],
                effective=review["effective"],
                outlook=review["outlook"],
                stale=review["stale"],
            )
        records.append(r)
    return records


def analyze_case(db, haircut=0):
    bank, extra = assemble(db, ROOT)
    bank.validate()
    g = bank.graph
    root = bank.entity(ROOT)
    result = bank.analyze(str(root), haircut)
    if extra["exceptions"]:
        raise ValueError("Resolve open concerns before refreshing the Meridian example")
    direct = set(g.objects(root, E.controlsDirectly))
    members = set(g.objects(root, E.controls)) | {root}
    minority = set(g.objects(root, E.ownsMinorityInterestIn))
    if (
        members & minority
        or len(members) != 5
        or len(direct) != 2
        or len(minority) != 1
    ):
        raise ValueError(
            "This walkthrough requires the original Meridian control structure"
        )
    rows = []
    firms = []
    collateral = {}

    def refs(subject, entity, kind, amount=None):
        for source in sorted(g.objects(subject, E.hasSourceRecord)):
            system = str(g.value(source, E.sourceSystem))
            key = str(g.value(source, E.sourceId))
            typ = kind
            usd = amount
            if kind == "Facility" and system == "core":
                typ = "Account"
                usd = next(
                    a["balance_usd"]
                    for a in bank.data["core"]["balances"]
                    if a["account_id"] == key
                )
            rows.append((entity, system, typ, key, usd))

    for m in sorted(members | minority):
        name = str(g.value(m, RDFS.label))
        ident = str(m).rsplit("/", 1)[-1]
        tier = (
            "Parent"
            if m == root
            else "Direct"
            if m in direct
            else "Indirect"
            if m in members
            else "Minority"
        )
        parent = next(g.subjects(E.controlsDirectly, m), None)
        values = [0] * 4
        pledges = set()
        refs(m, name, "Entity")
        for inst in sorted(g.objects(m, E.hasInstrument)):
            if (inst, RDF.type, E.CreditFacility) in g:
                drawn = int(g.value(inst, E.drawnUSD))
                commitment = int(g.value(inst, E.commitmentUSD))
                values[0] += drawn
                values[1] += commitment - drawn
                refs(inst, name, "Facility", commitment)
                for asset in g.objects(inst, E.securedBy):
                    code = str(asset).split("/")[-1]
                    pledges.add(code)
                    collateral[code] = int(g.value(asset, E.amountUSD))
                    refs(asset, name, "Collateral", collateral[code])
            else:
                derivative = (inst, RDF.type, E.DerivativePosition) in g
                value = int(g.value(inst, E.amountUSD))
                values[2 if derivative else 3] += value
                refs(inst, name, "Derivative" if derivative else "Guarantee", value)
        firms.append(
            {
                "name": name,
                "id": ident,
                "tier": tier,
                "parent": str(g.value(parent, RDFS.label)) if parent else None,
                "values": values,
                "assets": sorted(pledges),
                "rating": extra["ratings"].get(ident),
            }
        )
    for rel in g.subjects(RDF.type, RDF.Statement):
        refs(rel, str(g.value(g.value(rel, RDF.object), RDFS.label)), "Ownership")
    refs(
        g.value(root, E.hasRiskLimit),
        "Meridian Global Holdings",
        "Group limit",
        result["risk_limit_usd"],
    )
    if (
        sum(sum(f["values"]) for f in firms)
        != result["exposure_usd"]["gross_commitment_exposure"]
    ):
        raise ValueError("Exposure mismatch")
    if sum(collateral.values()) != result["unique_collateral_usd"]:
        raise ValueError("Collateral mismatch")
    projection = {
        "ontology": ontology(),
        "firms": firms,
        "records": source_references(db, rows, extra, firms),
        "collateral": collateral,
        "limit": result["risk_limit_usd"],
        "date": extra["as_of"],
    }

    return projection, result


def extract(db):
    return analyze_case(db)[0]


def embed(f, data):
    text = f.read_text()
    prefix, tail = text.split('<script type="application/json" id="snapshot">')
    _, suffix = tail.split("</script>", 1)
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    f.write_text(
        prefix
        + '<script type="application/json" id="snapshot">'
        + payload
        + "</script>"
        + suffix
    )


def main():
    with Snapshot().open() as db:
        data = extract(db)
    embed(Path(__file__).with_name("index.html"), data)
    print(len(data["records"]), "source references validated and embedded")


if __name__ == "__main__":
    main()
