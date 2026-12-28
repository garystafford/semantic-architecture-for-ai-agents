"""An isolated revolver used to trace lifecycle events. All amounts are native cents."""

from .credit_example import records


def revolver(*args):
    rows = records(*args)
    rows["lines"][0] = (*rows["lines"][0][:5], 300_000_000, *rows["lines"][0][6:])
    for t in ("parties", "customers", "subjects", "counterparties", "borrowers"):
        rows[t] = [
            tuple(
                "Bennett Motor Group Ltd" if x == "River Transport LLC" else x
                for x in row
            )
            for row in rows[t]
        ]
    for account, draw in (("ANorth", 120_000_000), ("ASouth", 80_000_000)):
        for j, p in enumerate(rows["postings"]):
            if p[:2] == (account, 1):
                rows["postings"][j] = (*p[:4], draw, *p[5:])
        for j, s in enumerate(rows["statements"]):
            if s[0] == account and s[3]:
                rows["statements"][j] = (*s[:2], draw, 3, draw + 100, *s[5:])
    return rows


if __name__ == "__main__":
    import os

    from .load_sources import main

    if (
        os.getenv("COMPOSE_PROJECT_NAME") != "harbor7-data"
        or os.getenv("HARBOR_OPERATIONAL") != "1"
    ):
        raise SystemExit("Use the isolated operator profile")
    main("h16worked", "corporate", 2, 1616, producer=records)
    main("h16revolver", "corporate", 2, 1616, producer=revolver)
    main(os.environ["HARBOR_PORTFOLIOS"], "corporate", 250, 1616)
