"""Version 1 interfaces. Only domain adapters may change during first transfer."""

import json, sqlite3
from pathlib import Path
from contextlib import closing
from collections import Counter, defaultdict
from copy import deepcopy

DAY = "2025-12-31"
CLOSE = DAY + "T23:59:59Z"


def packed(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"))


def baseline():
    d = json.loads(Path(__file__).with_name("snapshot.json").read_text())
    d["relations"] = [
        dict(
            parent=a,
            child=b,
            kind=t,
            start=start,
            end=end,
            ref=ref,
            key=ref,
            seen="2020-01-01T00:00:00Z",
            policy="",
        )
        for a, b, t, start, end, ref in d.pop("edges")
    ]
    root = next(k for k, n, *_ in d["entities"] if n == "Meridian Global Holdings")
    anchor = next(k for k, n, *_ in d["entities"] if n == "Meridian Components")
    d.update(root=root, anchor=anchor, modes=[["standard", CLOSE]], forbidden="")
    return d


def totals(rows, weight):
    numer, denom = weight
    sums = Counter()
    for _, kind, _, n in rows:
        sums[kind] += n
    unused = sums["committed"] - sums["drawn"]
    combined = sums["drawn"] + sums["derivatives"] + sums["guarantees"]
    usage = combined + (2 * unused * numer + denom) // (2 * denom)
    return dict(usage=usage, cap=sums["limit"], excess=max(0, usage - sums["limit"]))


class Repository:
    """A new authorized view for each invocation. Authorization belongs to the application."""

    def __init__(self, d, backend, arm):
        self._facts = d["facts"]
        self.relations = d["relations"]
        self.entities = d["entities"]
        self.backend = backend
        self.arm = arm
        self.events = []
        self.allowed = False
        self.cache = {}

    def view(self, policy, cut):
        if (policy, cut) not in self.cache:
            self.cache[policy, cut] = self.backend(self.relations, policy, cut)
        return self.cache[policy, cut]

    def authorize(self, root, modes, restriction):
        scopes = [(self.view(p, c).resolve(root), c) for p, c in modes]
        if restriction and any(
            restriction in ids or restriction in watch or restriction == cut
            for (ids, watch), cut in scopes
        ):
            self.events.append(["deny"])
            return False
        self.allowed = True
        self.events.append(["allow"])
        return True

    def read(self, members):
        if not self.allowed:
            raise PermissionError
        rows = [r for r in self._facts if r[0] in members]
        self.events.append(["read", sorted(members), sorted(r[2] for r in rows)])
        return rows

    def scope(self, root, policy, cut):
        if not self.allowed:
            raise PermissionError
        v = self.view(policy, cut)
        members, review = v.resolve(root)
        refs = sorted(
            r["ref"]
            for r, state in v.classified
            if r["parent"] in members and state in ("control", "review")
        )
        self.events.append(
            ["scope", self.arm, root, policy, cut, refs, list(v.weight())]
        )
        return dict(
            members=sorted(members), review=sorted(review), policy=policy, cut=cut
        )

    def amount(self, members, policy, cut):
        return totals(self.read(members), self.view(policy, cut).weight())


def credit(repo, root, modes):
    result = []
    for p, c in modes:
        part = repo.scope(root, p, c)
        result.append({**part, **repo.amount(part["members"], p, c)})
    return result


def portfolio(repo, modes, db):
    # A scheduled batch across every parent. No calls to the analyst workflow.
    for k, _, _, parent in repo.entities:
        if not parent:
            continue
        for p, c in modes:
            group = repo.scope(k, p, c)
            values = repo.amount(group["members"], p, c)
            row = dict(root=k, count=len(group["members"]), **group, **values)
            db.execute("insert into reports values (?,?,?,?)", (k, p, c, packed(row)))
    db.commit()
    return [
        json.loads(r[0]) for r in db.execute("select body from reports order by body")
    ]


def audit(repo, root, modes, anchor):
    # Independent reverse walk, including rejected claims. Rebuild amounts from instruments.
    out = []
    for p, c in modes:
        v = repo.view(p, c)
        reverse = defaultdict(list)
        for edge, state in v.classified:
            reverse[edge["child"]].append((edge, state))
        todo = [anchor]
        claims = {}
        while todo:
            for row, decision in reverse[todo.pop()]:
                if row["ref"] not in claims:
                    claims[row["ref"]] = decision
                    todo.append(row["parent"])
        members, watch = v.resolve(root)
        rows = repo.read(members)
        repo.events.append(["proof", repo.arm, p, c, claims, list(v.weight())])
        out.append(
            dict(
                policy=p,
                cut=c,
                anchor=anchor,
                claims=claims,
                refs=sorted(r[2] for r in rows),
                members=sorted(members),
                review=sorted(watch),
                **totals(rows, v.weight()),
            )
        )
    return out


def invoke(backend, arm, d, consumer, path=None):
    repo = Repository(d, backend, arm)
    root, modes = d["root"], d["modes"]
    saved = []
    if not repo.authorize(root, modes, d["forbidden"]):
        value = {"denied": True}
    elif consumer == "batch":
        if path is None or Path(path).exists():
            raise ValueError("Require fresh output")
        with closing(sqlite3.connect(path)) as db:
            db.execute(
                "create table reports(root,policy,cut,body,primary key(root,policy,cut))"
            )
            value = portfolio(repo, modes, db)
        with closing(
            sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            saved = [
                json.loads(x[0])
                for x in db.execute("select body from reports order by body")
            ]
    elif consumer == "audit":
        value = audit(repo, root, modes, d["anchor"])
    elif consumer == "credit":
        value = credit(repo, root, modes)
    else:
        raise ValueError(consumer)
    return dict(value=value, events=repo.events, persisted=saved)
