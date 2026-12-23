"""Exercise the browser and configured validation model on isolated instances of the installed bank."""

import json
import os
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from scripts.credit_bank import originate
from scripts.credit_controls import PORT, ROLES, Replica, host, read, save
from scripts.portfolio_sol import validation

DAY = "2025-12-31"
SEED = 1616
from hc16.native import root

BANK = "h16v5port"
BUNDLE = "credit2_portfolio"


def book():
    from scripts.credit_portfolio_checks import expected

    data = [originate(i, 125, SEED, "corporate") for i in (0, 125)]
    values = expected(data[0], DAY) | expected(data[1], DAY)
    assert len(values) == 258 and sum(r[1] for r in values.values()) == 54938327539
    return data, values


def controls(out, parts):
    os.umask(0o077)
    out = out.resolve()
    out.mkdir(parents=True)
    base = root().resolve()
    os.environ.update(HC16_PORT=str(PORT), HC16_VALIDATION="0")
    _, values = book()
    from demo.analyst import SERVICE

    assert SERVICE == f"http://127.0.0.1:{PORT}"
    rows = [
        {"group": k, "gross_usd": v[1], "undrawn_usd": v[3]}
        for k, v in sorted(values.items())
    ]
    first = rows[0]
    (over,) = [k for k, v in values.items() if v[5] < 0]
    _, gross, _, unused, cap, _ = values[over]
    cut = (unused + 5) // 10
    q = read(base / "full3/questions.json")
    q = {k: a for k, a in q.items() if k.startswith(("U1.", "U2.", "U3.", "U4."))}
    for a in q.values():
        a["release"] = BANK
        if a["subject"]:
            a["subject"] = over
    o = {k: {"values": {}} for k in q}
    o["U3.ties"]["ordered"] = sorted([[v[0], k, v[1]] for k, v in values.items()])
    o["U1.full"]["values"]["rows"] = rows
    o["U1.simulation"]["values"] = {
        "rows": rows,
        "first_reduction_usd": (first["undrawn_usd"] + 5) // 10,
        "first_hypothetical_gross_usd": first["gross_usd"]
        - (first["undrawn_usd"] + 5) // 10,
    }
    o["U1.scoped"]["values"] = {
        "group": over,
        "gross_usd": gross,
        "denied_peer": next(k for k in values if k != over),
    }
    o["U1.decision"]["values"] = {
        "gross_usd": gross,
        "undrawn_usd": unused,
        "approved_cap_usd": cap,
        "reduction_usd": cut,
        "hypothetical_gross_usd": gross - cut,
        "hypothetical_breach": gross - cut > cap,
        "hypothetical_headroom_usd": cap - gross + cut,
        "excess_usd": max(0, gross - cut - cap),
    }
    o["U4.long"]["values"]["total_gross_usd"] = sum(v[1] for v in values.values())
    bundles = {"full": BUNDLE}
    if set(parts) & {"privacy", "rollover", "repeat"}:
        from scripts.portfolio_cohorts import privacy

        privacy(base, q, o, bundles)
    save(out / "questions.json", q)
    save(out / "oracle.json", o)
    os.environ.update(
        HC16_PORT=str(PORT),
        HC16_VALIDATION="0",
    )
    meter = validation(out)
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        replica = Replica(base, Path(tmp), out, bundles)
        stack.callback(replica.close)
        print("Isolated service", replica.start(), flush=True)
        replica.admin("scope")
        for i, role in enumerate(ROLES):
            server = host(role, PORT + 1 + i, out / "host", meter=meter)
            stack.callback(setattr, server, "should_exit", True)
        os.environ.setdefault(
            "NODE_PATH",
            str(
                Path.home()
                / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
            ),
        )
        with subprocess.Popen(
            [
                "node",
                "scripts/credit_controls.cjs",
                str(out),
                str(out),
                "portfolio",
                *parts,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as browser:
            try:
                for line in browser.stdout:
                    result = replica.admin(json.loads(line)["op"])
                    browser.stdin.write(json.dumps(result) + "\n")
                    browser.stdin.flush()
            finally:
                browser.stdin.close()
            assert browser.wait() == 0, "browser control failures"


if __name__ == "__main__":
    controls(Path(sys.argv[1]), sys.argv[2:])
