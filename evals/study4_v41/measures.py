"""Reusable dated measures. No group selection, graph traversal, scenario or ranking."""

from .contract import Invalid


def compute(name, refs, records, links):
    if name not in ("exposure", "cover") or not refs:
        raise Invalid("Use exposure or cover with financial row refs")
    refs = list(dict.fromkeys(refs))
    rows = {r: records[r] for r in refs if r in records}
    if len(rows) != len(refs):
        raise Invalid(
            "Use retrieved native row refs only, not identity or proof references"
        )

    def get(t):
        return [(k, v) for k, v in rows.items() if k.startswith(t + ":")]

    dates = {r["as_of"] for r in rows.values() if "as_of" in r}
    if len(dates) != 1:
        raise Invalid("Select one reporting date per call")
    day = dates.pop()
    out = {}
    used = set()
    gaps = []

    def party(directory, local):
        k = links.get((directory, local))
        if not k:
            raise Invalid("Confirm identity first")
        used.add("id:" + directory + ":" + local)
        return k

    for k, r in get("lines"):
        line = r["line_id"]
        if name == "cover" and not any(
            v["covered_line_id"] == line
            and v["valid_from"] <= day <= (v["valid_until"] or "9999-12-31")
            for g, v in get("guarantees")
        ):
            continue
        legs = [
            (a, v) for a, v in get("accounts") if v["loan_ref"] == r["servicing_ref"]
        ]
        owner = party("borrowers", r["borrower_id"])
        if not legs or any(party("customers", v["cif"]) != owner for a, v in legs):
            gaps.append(k)
            continue
        amt = sum(v["drawn_usd"] for a, v in legs)
        if not 0 <= amt <= r["committed_usd"]:
            raise Invalid("Reconcile account")
        if name == "exposure":
            values = out.setdefault(owner, dict(funded=0, undrawn=0, positive_marks=0))
            values["funded"] += amt
            values["undrawn"] += r["committed_usd"] - amt
        else:
            for g, v in get("guarantees"):
                if v["covered_line_id"] == line and v["valid_from"] <= day <= (
                    v["valid_until"] or "9999-12-31"
                ):
                    provider = party("borrowers", v["guarantor_borrower_id"])
                    out[v["guarantee_id"]] = dict(
                        guarantor=provider,
                        borrower=owner,
                        covered_usd=min(amt, v["cap_usd"]),
                    )
                    used.add(g)
        used.add(k)
        used.update(a for a, v in legs)
    if name == "exposure":
        for k, v in get("marks"):
            holder = party("counterparties", v["cp_id"])
            values = out.setdefault(holder, dict(funded=0, undrawn=0, positive_marks=0))
            values["positive_marks"] += max(0, v["mark_usd"])
            used.add(k)
        for v in out.values():
            v["gross_usd"] = v["funded"] + v["undrawn"] * 0.5 + v["positive_marks"]
    if name == "exposure":
        gaps.extend(k for k, v in get("accounts") if k not in used)
    if name == "cover":
        gaps.extend(
            k
            for k, v in get("guarantees")
            if k not in used
            and v["valid_from"] <= day <= (v["valid_until"] or "9999-12-31")
        )
    return dict(
        measure=name,
        as_of=day,
        values=out,
        gaps=gaps,
        contributing=sorted(used),
        selected_rows_only=True,
        scope_verified=False,
    )
