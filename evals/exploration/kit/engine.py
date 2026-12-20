"""Queryable local projection. Common extension semantics, independently checked materializations."""

import re, sqlite3, json, sys, signal
from collections import defaultdict
from pathlib import Path
from rdflib import Graph, Namespace, RDF, RDFS, OWL, Literal, URIRef
from rdflib.plugins.sparql.parser import parseQuery
from rdflib.plugins.sparql.parserutils import CompValue
from pyparsing import ParseResults

E = Namespace("https://example.org/esi/finance#")
I = Namespace("urn:bank:")
TYPES = dict(
    Entity="LegalEntity",
    Trade="DerivativePosition",
    Facility="CreditFacility",
    Asset="Collateral",
    Account="Account",
    Rating="Rating",
    Limit="RiskLimit",
    Guarantee="Guarantee",
)
# Input predicate, public predicate, inverse, source and target type.
ROUTES = [
    ("direct", "controlsDirectly", "directParent", "Entity", "Entity"),
    ("minority", "ownsMinorityInterestIn", "minorityHolder", "Entity", "Entity"),
    ("borrow", "borrows", "borrower", "Entity", "Facility"),
    ("security", "securedBy", "secures", "Facility", "Asset"),
    ("trade", "hasTrade", "counterparty", "Entity", "Trade"),
    ("owe", "hasGuarantee", "obligor", "Entity", "Guarantee"),
    ("limit", "hasRiskLimit", "limitHolder", "Entity", "Limit"),
    ("serviced", "hasAccount", "onFacility", "Facility", "Account"),
    ("rating", "hasRating", "ratedCompany", "Entity", "Rating"),
    ("closure", "controls", "controlledBy", "Entity", "Entity"),
    ("group", "groupMember", "memberOf", "Entity", "Entity"),
    ("any", "hasInstrument", "instrumentOwner", "Entity", "Instrument"),
]
TYPES["Instrument"] = "FinancialInstrument"
COLS = "id type label country outlook drawn commitment unused appraisal mark face ceiling".split()


def schema():
    g = Graph().parse(Path(__file__).with_name("finance.ttl"), format="turtle")
    for key, p, inv, s, t in ROUTES:
        prop = E[p]
        g.add((prop, RDF.type, OWL.ObjectProperty))
        g.add((prop, OWL.inverseOf, E[inv]))
        g.add((prop, RDFS.domain, E[TYPES[s]]))
        g.add((prop, RDFS.range, E[TYPES[t]]))
        if key in ("borrow", "trade", "owe"):
            g.add((prop, RDFS.subPropertyOf, E.hasInstrument))
    return g


def annotations():
    g = schema()
    short = lambda x: str(x).split("#")[-1]

    def types(attr, p):
        return "/".join(
            sorted(k for k, v in TYPES.items() if E[v] in g.objects(p, attr))
        )

    cards = []
    for prop, inv in sorted(g.subject_objects(OWL.inverseOf)):
        extras = []
        if (prop, RDF.type, OWL.TransitiveProperty) in g:
            extras.append("transitive")
        extras.extend(
            "subproperty of " + short(x) for x in g.objects(prop, RDFS.subPropertyOf)
        )
        cards.append(
            f"{types(RDFS.domain,prop)} --{short(prop)}--> {types(RDFS.range,prop)} (inverse {short(inv)}) "
            + " ".join(extras)
        )
    return "\n".join(cards)


def rdf(data):
    g = schema()
    ids = data["nodes"]
    for k, attrs in ids.items():
        u = I[k]
        for t in list(g.transitive_objects(E[TYPES[attrs["type"]]], RDFS.subClassOf)):
            g.add((u, RDF.type, t))
        for attr, v in dict(id=k, **attrs).items():
            g.add((u, E[attr], Literal(v)))
    props = {k: E[p] for k, p, *_ in ROUTES}
    for a, rel, b, _ in data["links"]:
        for prop in list(g.transitive_objects(props[rel], RDFS.subPropertyOf)):
            g.add((I[a], prop, I[b]))
    for k, attrs in ids.items():
        if attrs["type"] != "Entity":
            continue
        for b in list(g.transitive_objects(I[k], E.controls)):
            if b != I[k]:
                g.add((I[k], E.controls, b))
            g.add((I[k], E.groupMember, b))
    for prop, inv in list(g.subject_objects(OWL.inverseOf)):
        for u, v in list(g.subject_objects(prop)):
            g.add((v, inv, u))
    return g


def sql(data):
    db = sqlite3.connect(":memory:")
    db.executescript(
        """create table objects(id text primary key,type text,label text,country text,outlook text,drawn integer,
        commitment integer,unused integer,appraisal integer,mark integer,face integer,ceiling integer);
        create table links(src text, rel text, dst text,primary key(src,rel,dst));
        create index by_target on links(dst,rel,src);create index by_rel on links(rel,src,dst);"""
    )
    db.executemany(
        "insert into objects values (" + ",".join("?" for _ in COLS) + ")",
        [[k] + [v.get(f) for f in COLS[1:]] for k, v in data["nodes"].items()],
    )
    names = {key: p for key, p, *_ in ROUTES}
    db.executemany(
        "insert or ignore into links values (?,?,?)",
        [(a, names[t], b) for a, t, b, _ in data["links"]],
    )
    db.executescript(
        """with recursive paths(a,b) as (
        select src,dst from links where rel='controlsDirectly' union
        select paths.a,links.dst from paths join links on paths.b=links.src where rel='controlsDirectly')
        insert into links select a,'controls',b from paths where a!=b;
        insert into links select id,'groupMember',id from objects where type='Entity';
        insert into links select src,'groupMember',dst from links where rel='controls';
        insert into links select src,'hasInstrument',dst from links where rel in ('borrows','hasTrade','hasGuarantee');"""
    )
    for _, p, inv, *_ in ROUTES:
        db.execute(
            "insert into links select dst,?,src from links where rel=?", (inv, p)
        )
    db.commit()
    db.execute("pragma query_only=on")
    db.execute("pragma temp_store=memory")
    for code, n in [
        (sqlite3.SQLITE_LIMIT_LENGTH, 65536),
        (sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16000),
        (sqlite3.SQLITE_LIMIT_COLUMN, 48),
        (sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 72),
    ]:
        db.setlimit(code, n)
    return db


def check_parity(data):
    g = rdf(data)
    db = sql(data)
    actual = set(db.execute("select * from links"))
    expected = {
        (str(a)[len(I) :], name, str(b)[len(I) :])
        for _, p, rev, *_ in ROUTES
        for name in (p, rev)
        for a, b in g.subject_objects(E[name])
        if str(a).startswith(str(I))
    }
    assert expected == actual
    for row in db.execute("select * from objects"):
        for key, val in zip(COLS, row):
            lit = g.value(I[row[0]], E[key])
            assert (lit.toPython() if lit is not None else None) == val
    db.close()
    return len(actual)


def local_select(node):
    if isinstance(node, CompValue):
        if node.name in ("ServiceGraphPattern", "DatasetClause", "Function"):
            raise ValueError("Local SELECT only")
        for v in node.values():
            local_select(v)
    elif isinstance(node, (list, tuple, ParseResults)):
        for x in node:
            local_select(x)


class Query:
    def __init__(self, data, arm):
        self.arm = arm
        if arm == "sparql":
            self.g = rdf(data)
        else:
            self.db = sql(data)

            def authorize(op, table, column, schema, origin):
                if op in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
                    return sqlite3.SQLITE_OK
                if op == sqlite3.SQLITE_READ and table in ("objects", "links"):
                    return sqlite3.SQLITE_OK
                if op == sqlite3.SQLITE_FUNCTION and column not in (
                    "load_extension",
                    "readfile",
                    "writefile",
                    "fts3_tokenizer",
                ):
                    return sqlite3.SQLITE_OK
                return sqlite3.SQLITE_DENY

            self.db.set_authorizer(authorize)

    def execute(self, text):
        if self.arm == "sparql":
            parsed = parseQuery(text)
            if parsed[1].name != "SelectQuery":
                raise ValueError("Local SELECT only")
            local_select(parsed)
            result = self.g.query(text, initNs={"e": E, "i": I})
            keys = [str(k) for k in result.vars]
            rows = (
                [
                    (
                        None
                        if v is None
                        else (
                            v.toPython()
                            if isinstance(v, Literal)
                            else str(v).removeprefix(str(I))
                        )
                    )
                    for v in row
                ]
                for row in result
            )
        else:
            ticks = 0

            def progress():
                nonlocal ticks
                ticks += 1
                return ticks > 10000

            self.db.set_progress_handler(progress, 1000)
            result = self.db.execute(text)
            keys = [c[0] for c in result.description]
            rows = iter(result)
        items = []
        for row in rows:
            items.append(list(row))
            if len(items) > 500:
                break
        return dict(columns=keys, rows=items[:500], more=len(items) > 500)


def handle(engine, text):
    if len(text) > 16000:
        return {"error": "Query too long"}
    try:
        result = engine.execute(text)
        json.dumps(result, allow_nan=False)
        return result
    except Exception as ex:
        return {"error": str(ex)[:240]}


if __name__ == "__main__":
    # Dedicated query process. No keys or access to external sources supplied.
    engine = Query(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2])

    def deny(event, args):
        if event.startswith(
            ("socket.", "subprocess.", "os.system", "sqlite3.load_extension")
        ):
            raise PermissionError("Local query only")

    sys.addaudithook(deny)
    print("ready", flush=True)
    for line in sys.stdin:
        request = json.loads(line)
        result = handle(engine, request)
        print(json.dumps(result, separators=(",", ":")), flush=True)
