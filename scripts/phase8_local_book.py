"""No model, no external requests. Verify the new portfolio host binding locally."""

import os
from time import monotonic

from demo.harbor_agent import connection, portfolio_result, render_portfolio, require
from esi.harbor.portfolio import SEGMENT
from esi.harbor.source import DAY
from scripts.phase8_checks import (
    RELEASE,
    ROOT,
    check_release,
    collect,
    headers,
    listing,
    verify,
    write,
)


def main():
    os.umask(0o077)
    work = ROOT / ("local-portfolio-" + str(os.getpid()))
    work.mkdir()
    print(work, flush=True)
    check_release()
    prior = None
    for transport in ("REST", "MCP"):
        folder = work / transport
        folder.mkdir()
        head = headers("portfolio")
        before = listing()
        started = monotonic()
        try:
            with connection(head, transport) as (http, invoke):
                data = portfolio_result(
                    http, invoke, {"as_of": DAY, "segment": SEGMENT}, RELEASE
                )
                elapsed = monotonic() - started
                write(folder / "output.json", data)
        finally:
            evidence = collect(folder, before)
        checks = verify(
            folder,
            evidence,
            "portfolio",
            transport,
            head["x-interaction"],
            [{"type": "result", "name": "analyze_portfolio", "result": data}],
        )
        rendered = render_portfolio(data)
        require(
            "withheld" in rendered and "%" not in rendered, "Invalid displayed result"
        )
        comparable = {k: v for k, v in data.items() if k != "evidence_ref"}
        require(prior is None or comparable == prior, "Disclosure mismatch")
        prior = comparable
        write(
            folder / "checked.json",
            {
                "mode": "direct host binding",
                "model_calls": 0,
                "seconds": elapsed,
                "checks": checks,
                "rendered": rendered,
            },
        )
        print(
            "Verified direct portfolio host binding",
            transport,
            round(elapsed, 2),
            flush=True,
        )
    check_release()


if __name__ == "__main__":
    main()
