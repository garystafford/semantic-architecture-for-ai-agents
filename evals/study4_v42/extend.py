"""Single-use local steward CLI. Build only additive e3_phase12_* objects.
Never consult a generator key, application answer, metric, score or held-out example.
"""

from collections import Counter, defaultdict
from datetime import date
import hashlib, json, os, random, sys
from pathlib import Path
from esi.enterprise.store import Snapshot
from .schema import EXT, SOURCE, FIELDS_ALL, physical
from .contract import TODAY, PRIOR, OUT, SHOCK, filehash, Halt, digest
from .sources import verify_bank, identity

SEED = 42112026
# Fixed simulation assumptions. No estimates of real-world prevalence.
CALIBRATION = {
    "population": "all 25,000 roots, 125 large families in the unchanged base",
    "support": "two percent of lines plus a named stress chain. Rank 1-3. Positive caps in USD, parallel, reciprocal and expired controls.",
    "liquidity": "buffers 2-20 percent of approved group amount, small positive buffers for designated shock path",
    "collateral": "recognized 35-100 percent of appraisal, discount 0-30 percent. One trading claim per five unique assets where contracts exist.",
    "changes": "keep actual ownership dates. 75 percent purchase, remainder reorganization for newly controlled companies. Closed coverage on 94 percent of years.",
    "concentration": "commercial relationships per linked customer. Shares around 50 percent, alternatives around day 90, including missing assessments.",
    "limits": "explicit exceptions, exemptions, waivers and missing individual terms. Net ceilings 60-110 percent of gross ceilings.",
    "rejection": "stop on empty family, duplicate ID, invalid date, unresolved base discrepancy, inconsistent history or failed reference integrity. Preserve first build. Report joint missingness and distribution before scoring.",
}


def commit():
    return dict(
        seed=SEED,
        assumptions=CALIBRATION,
        method=filehash(Path(__file__)),
        schema=filehash(Path(__file__).with_name("schema.py")),
    )


def ident(*s):
    return "X" + digest(s)[:18]


class Writer:
    def __init__(self, db):
        self.db = db
        self.pending = defaultdict(list)
        self.counts = Counter()
        self.h = {t: hashlib.sha256() for t in EXT}

    def check_empty(self):
        for t, (s, _) in EXT.items():
            name = physical(t)
            if s == "kyc":
                exists = name in self.db.kyc.list_collection_names()
            elif s == "trading":
                exists = self.db.trades.command("EXISTS TABLE " + name)
            else:
                with self.db.sql[s].cursor() as cur:
                    cur.execute(
                        "SELECT count(*) FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                        ("lending" if s == "lending" else "public", name),
                    )
                    exists = cur.fetchone()[0]
            if exists:
                raise Halt("extension collision " + name)

    def create(self):
        self.check_empty()
        for t, (s, cols) in EXT.items():
            name = physical(t)
            if s == "kyc":
                self.db.kyc.create_collection(name)
                self.db.kyc[name].create_index(FIELDS_ALL[t][1])
                continue
            typ = (
                ("Int64", "String")
                if s == "trading"
                else ("BIGINT NOT NULL", "VARCHAR(64) NOT NULL")
            )
            fields = ", ".join(
                f"{f.lstrip('+')} {typ[0 if f.startswith('+') else 1]}"
                for f in cols.split()
            )
            k = FIELDS_ALL[t][0]
            if s == "trading":
                self.db.trades.command(
                    f"CREATE TABLE {name} ({fields}) ENGINE=MergeTree ORDER BY {k}"
                )
            else:
                with self.db.sql[s].cursor() as cur:
                    cur.execute(f"CREATE TABLE {name} ({fields}, PRIMARY KEY ({k}))")
                    cur.execute(
                        f"CREATE INDEX {name}_ref ON {name} ({FIELDS_ALL[t][1]})"
                    )
        for c in self.db.sql.values():
            c.commit()

    def put(self, t, *vals):
        if len(vals) != len(FIELDS_ALL[t]):
            raise Halt(t)
        if "valid_until" in FIELDS_ALL[t]:
            record = dict(zip(FIELDS_ALL[t], vals))
            if record["valid_until"] < record["valid_from"]:
                raise Halt("inverted interval")
        self.pending[t].append(vals)
        self.h[t].update((json.dumps(vals, separators=(",", ":")) + "\n").encode())
        self.counts[t] += 1
        if len(self.pending[t]) >= 8000:
            self.flush(t)

    def flush(self, t):
        rows = self.pending[t]
        if not rows:
            return
        s = SOURCE[t]
        fields = FIELDS_ALL[t]
        name = physical(t)
        if s == "kyc":
            self.db.kyc[name].insert_many([dict(zip(fields, r)) for r in rows])
        elif s == "trading":
            self.db.trades.insert(name, rows, column_names=fields)
        else:
            with self.db.sql[s].cursor() as cur:
                if s == "lending":
                    cur.executemany(
                        f"INSERT INTO {name} VALUES ({','.join(['%s'] * len(fields))})",
                        rows,
                    )
                else:
                    with cur.copy(f"COPY {name} FROM STDIN") as stream:
                        for r in rows:
                            stream.write_row(r)
            self.db.sql[s].commit()
        rows.clear()

    def finish(self):
        for t, (s, _) in EXT.items():
            self.flush(t)
            name = physical(t)
            if s == "kyc":
                n = self.db.kyc[name].count_documents({})
            elif s == "trading":
                n, u = self.db.trades.query(
                    f"SELECT count(),uniqExact(claim_id) FROM {name}"
                ).result_rows[0]
                if n != u:
                    raise Halt(t)
            else:
                with self.db.sql[s].cursor() as cur:
                    cur.execute(f"SELECT count(*) FROM {name}")
                    n = cur.fetchone()[0]
            if not n or n != self.counts[t]:
                raise Halt("row count " + t)
        return dict(
            counts=dict(self.counts),
            insertion_digests={k: v.hexdigest() for k, v in self.h.items()},
        )


def generate(db, w):
    rng = random.Random(SEED)
    money = lambda x: max(1, int(x))
    read = lambda t: sorted(db.read(t), key=lambda x: x[FIELDS_ALL[t][0]])
    links = defaultdict(dict)
    for d in identity():
        if d["status"] == "matched":
            links[d["directory"]][d["local_id"]] = d["kyc"]
    roots = {
        r["_id"]: r["legal_name"]
        for r in db.kyc.e3_phase11_parties.find({"is_parent": True}, {"legal_name": 1})
    }
    if len(roots) != 25000:
        raise Halt("root count")
    for e in db.kyc.e3_phase11_ownership.find().sort("_id", 1):
        x = e["_id"]
        day = e["valid_from"]
        if day > PRIOR:
            kind = (
                ("purchase" if rng.random() < 0.75 else "reorganization")
                if e["right"] == "control"
                else "minority"
            )
            w.put("events", ident(x, day), x, day, kind, ident("deal", x))
        if e["valid_until"] > PRIOR:
            w.put(
                "events",
                ident(x, "end"),
                x,
                e["valid_until"],
                "disposal",
                ident("sale", x),
            )
    # Bank ledger records start at zero. Reconstruct historical balances from posted movements.
    with db.sql["core"].cursor() as c:
        c.execute("""SELECT a.account, a.cif,a.loan_ref,a.ccy, a.closing_minor,
           COALESCE(sum(p.delta_minor) FILTER(WHERE p.posted<='2024-12-31'),0),sum(p.delta_minor)
           FROM e3_phase11_accounts a JOIN e3_phase11_postings p USING(account)
           GROUP BY a.account ORDER BY a.account""")
        byloan = Counter()
        drawn = Counter()
        customers = set()
        for a, cif, ref, ccy, closing, prior, end in c:
            if closing != end or prior < 0:
                raise Halt("ledger")
            w.put("history", ident(a, PRIOR), a, PRIOR, int(prior))
            byloan[ref] += int(prior)
            drawn[ref] += closing
            customers.add(cif)
    fx = {r["ccy"]: r["usd_per_10000"] for r in read("fx") if r["rate_date"] == TODAY}

    def usd(a, ccy):
        return (a * fx[ccy] + 500000) // 1000000

    for cif in sorted(customers):
        k = links["customers"].get(cif)
        w.put(
            "liquidity", ident(cif, "cash"), cif, TODAY, rng.randrange(50000, 5000000)
        )
        if not k:
            continue
        role = rng.choice(["buyer", "supplier", "funding"])
        total = 100 * rng.randrange(1000, 200000)
        major = total * rng.choice([35, 49, 50, 51, 65, 85]) // 100
        for j, value in enumerate((major, total - major)):
            external = ident(
                "counterparty", role, rng.randrange(3500) if not j else cif
            )
            alias = ident("alias", external, cif)
            days = rng.choice([30, 89, 90, 91, 180, 365])
            day = (
                TODAY
                if role == "funding"
                else rng.choice(["2025-03-31", "2025-06-30", "2025-09-30", TODAY])
            )
            w.put(
                "commercial",
                ident(k, alias),
                k,
                external,
                role,
                alias,
                "missing" if rng.random() < 0.03 else "confirmed",
                int(rng.random() < 0.65),
                days,
            )
            w.put(
                "flows",
                ident(cif, alias),
                cif,
                alias,
                role,
                day,
                "USD",
                100 * value,
                value,
            )
    del customers
    lines = read("lines")
    providers = sorted(links["borrowers"])
    principal = {}
    byroot = {}
    for f in lines:
        ref = f["servicing_ref"]
        line = f["line_id"]
        principal[line] = usd(drawn[ref], f["currency"])
        w.put(
            "terms",
            ident(line, "prior"),
            line,
            PRIOR,
            max(byloan[ref], int(f["committed_minor"] * rng.uniform(0.75, 1.25))),
        )
        k = links["borrowers"].get(f["borrower_id"])
        if k in roots and principal[line] > 10000:
            byroot[k] = f
    meridian = "K41C2E6C503760455"
    if roots.get(meridian) != "Meridian Global Holdings" or meridian not in byroot:
        raise Halt("Meridian")
    stress = [meridian] + rng.sample(sorted(set(byroot) - {meridian}), 6)

    def support(
        f, p, label, ratio=1, rank=1, end="2027-12-31", ok=1, pool=None, shared=None
    ):
        line = f["line_id"]
        key = ident(line, p, label)
        cap = money(principal[line] * ratio)
        w.put(
            "support",
            key,
            p,
            line,
            "2024-01-01" if end == PRIOR else "2025-01-01",
            end,
            cap,
            pool or key,
            shared or cap,
            rank,
            ok,
        )

    for i, j in [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 1), (5, 6), (6, 5)]:
        support(byroot[stress[i]], byroot[stress[j]]["borrower_id"], "stress", 0.55)
    support(byroot[meridian], byroot[stress[1]]["borrower_id"], "parallel", 0.15, 2)
    support(byroot[meridian], byroot[stress[6]]["borrower_id"], "expired", 1, 1, PRIOR)
    for f in lines:
        if rng.random() < 0.02:
            provider = rng.choice(providers)
            support(
                f,
                provider,
                "portfolio",
                rng.uniform(0.1, 1.25),
                rng.randint(1, 3),
                ok=int(rng.random() > 0.05),
            )
            if rng.random() < 0.08:
                support(f, rng.choice(providers), "competing", 0.8, 1)
    for i in range(0, min(600, len(lines)), 2):
        p = rng.choice(providers)
        pool = ident("pool", i)
        for f in lines[i : i + 2]:
            support(f, p, "joint", 0.8, 1, pool=pool, shared=200000)
    print("contracts complete", flush=True)
    assets = {
        r["pledge_id"]: usd(r["appraised_minor"], r["ccy"]) for r in read("pledges")
    }
    terms = {a: (ident("asset", a), rng.choice([0, 1000, 2000, 3000])) for a in assets}
    for f in lines:
        a = f["pledge_id"]
        x, h = terms[a]
        w.put(
            "liens",
            ident(f["line_id"], a),
            a,
            x,
            f["line_id"],
            TODAY,
            rng.randint(1, 3),
            h,
            int(rng.random() > 0.02),
            int(assets[a] * rng.uniform(0.35, 1)),
        )
    trades = db.trades.query(
        "SELECT trade_id,exposure_minor,ccy FROM e3_phase11_marks WHERE mark_date='2025-12-31' ORDER BY trade_id"
    ).result_rows
    for a in sorted(assets)[::5]:
        tr, amount, currency = rng.choice(trades)
        x, h = terms[a]
        w.put(
            "security",
            ident(a, tr),
            x,
            tr,
            TODAY,
            rng.randint(1, 3),
            h,
            1,
            min(int(assets[a] * rng.uniform(0.35, 1)), usd(amount, currency)),
        )
    for i, s in enumerate(read("subjects")):
        subject = s["subject_id"]
        if i % 101 == 0:
            continue
        status = "exempt" if i % 37 == 0 else "unlimited" if i % 61 == 0 else "approved"
        lim = ident("individual", subject)
        w.put(
            "limits",
            lim,
            subject,
            "individual",
            "2025-01-01",
            "2026-12-31",
            status,
            rng.randint(1, 80) * 1000000,
        )
        if i % 47 == 0 and status == "approved":
            w.put(
                "waivers",
                ident(lim),
                lim,
                subject,
                "individual",
                "2025-07-01",
                TODAY,
                "approved",
                "replace",
                50000000,
            )
    for i, r in enumerate(read("ceilings")):
        subject = r["subject_id"]
        k = links["subjects"].get(subject)
        amt = r["cap_usd"]
        lim = r["policy_id"]
        if i % 41 == 0:
            w.put(
                "waivers",
                ident(lim),
                lim,
                subject,
                "group",
                r["valid_from"],
                min(r["valid_until"], TODAY),
                "approved",
                "replace",
                money(amt * 1.1),
            )
        if r["valid_until"] < TODAY:
            continue
        w.put(
            "limits",
            ident("net", lim),
            subject,
            "net",
            r["valid_from"],
            r["valid_until"],
            "approved",
            money(amt * rng.uniform(0.6, 1.1)),
        )
        w.put(
            "buffers",
            ident("buffer", subject),
            subject,
            TODAY,
            100 if k in stress else money(amt * rng.uniform(0.02, 0.20)),
        )
        w.put(
            "coverage",
            ident("coverage", lim),
            subject,
            lim,
            "group",
            "2025-01-01",
            TODAY,
            int(rng.random() > 0.06),
        )
        if rng.random() < 0.22:
            w.put("alerts", ident("alert", lim), subject, lim, "group", TODAY)
    return w.finish()


def build():
    os.umask(0o077)
    meta = verify_bank()
    if not (OUT / "before.json").is_file():
        raise Halt("baseline fingerprint missing")
    with Snapshot("phase11").open() as db:
        if db.counts() != meta["counts"]:
            raise Halt("base count drift")
        w = Writer(db)
        w.check_empty()
        with (OUT / "commit.json").open("x") as stream:
            json.dump(commit(), stream, indent=2)
        w.create()
        result = generate(db, w)
        with (OUT / "extension.json").open("x") as stream:
            json.dump(result, stream, indent=2)
        print(result["counts"])


if __name__ == "__main__":
    if sys.argv[1:] != ["--create-phase12"]:
        raise SystemExit("Explicit local generation flag required")
    build()
