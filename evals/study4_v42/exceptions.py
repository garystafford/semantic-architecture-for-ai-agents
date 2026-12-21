"""Reviewer-side scan for omitted, financially material identity exceptions.
Session-scoped. No generated answers or agent-definable filters.
"""

from collections import defaultdict
from .contract import TODAY, PRIOR, SHOCK, Invalid
from .sources import identity
from .schema import physical, SOURCE
from .release import DIRECTORY


def propagate(edges, affected):
    parents = defaultdict(set)
    for child, parent in edges:
        parents[child].add(parent)
    seen = set(affected)
    stack = list(seen)
    while stack:
        for parent in parents[stack.pop()] - seen:
            seen.add(parent)
            stack.append(parent)
    return seen


def check_material(session, day):
    if day not in (PRIOR, TODAY, SHOCK):
        raise Invalid("unknown close")
    if day in session.exceptions:
        return session.exceptions[day]
    close = TODAY if day == SHOCK else day
    candidates = defaultdict(set)
    for r in identity():
        if r["status"] == "concern":
            candidates[r["directory"], r["local_id"]].add(r["kyc"])
    h = session.fetch(
        dict(
            source="kyc", collection=physical("ownership"), filter={"right": "control"}
        ),
        True,
    )
    edges = [
        (r["investee"], r["holder"])
        for r in session.load(h).iter_rows(named=True)
        if r["valid_from"] <= day <= (r["valid_until"] or "9999")
    ]
    predicates = {
        "accounts": f"opened<='{close}'",
        "lines": "committed_minor>0",
        "marks": f"mark_date='{close}' AND exposure_minor>0",
        "sureties": f"expires>='{close}' AND face_minor>0",
        "ceilings": f"valid_from<='{close}' AND valid_until>='{close}'",
        "support": f"valid_from<='{day}' AND valid_until>='{day}' AND enforceable=1 AND cap_usd>0",
        "limits": f"valid_from<='{close}' AND valid_until>='{close}'",
        "flows": f"event_date>'{PRIOR}' AND event_date<='{close}' AND usd>0",
        "buffers": f"as_of='{close}'",
    }
    result = {}
    for t, where in predicates.items():
        directory, col = DIRECTORY[t]
        h = session.fetch(
            dict(
                source=SOURCE[t],
                sql=f"SELECT DISTINCT {col} FROM {physical(t)} WHERE {where}",
            ),
            True,
        )
        frame = session.load(h)
        affected = set()
        if frame.height:
            for local in frame[col]:
                affected.update(candidates.get((directory, local), ()))
        result[t] = propagate(edges, affected)
    session.exceptions[day] = result
    return result
