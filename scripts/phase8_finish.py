"""Complete only the remaining five interactions of the original Phase 8 preflight."""

import os
from pathlib import Path

from openai import OpenAI

from demo.agent import api_key
from demo.harbor_agent import require
from esi.agent import LoopError
from esi.harbor.source import canonical, sha
from scripts.phase8 import CAP, CASES, RESERVE, Budget, plan, run_case
from scripts.phase8_checks import RELEASE, ROOT, check_release, now, read, write
from scripts.phase8_reconcile import analyst_checks, evidence, prior_case
from scripts.phase8_resume import FROZEN


def main():
    os.umask(0o077)
    receipt, outstanding, used, cost, count = prior_case(ROOT)
    check_release()
    # Historical runs require an explicitly selected credential file.
    os.environ.pop("OPENAI_API_KEY", None)
    require(os.getenv("ESI_OPENAI_ENV_FILE"), "Set ESI_OPENAI_ENV_FILE for this run")
    key = api_key()
    require(key and key.startswith("sk-"), "Missing OpenAI credential")
    work = ROOT / "finish-2"
    work.mkdir()
    write(work / "contract.json", plan())
    write(work / "analyst-REST.json", receipt)
    helpers = {
        s: sha(Path("scripts") / s)
        for s in (
            "phase8_finish.py",
            "phase8_reconcile.py",
            "phase8_receipt.py",
            "phase8_resume.py",
        )
    }
    write(
        work / "continuation.json",
        {
            "at": now(),
            "original_plan": FROZEN,
            "prior_unsettled_nanodollars": outstanding,
            "remaining_nanodollars": CAP - used,
            "helpers": helpers,
            "carried_upper": used,
            "carried_estimate": cost,
            "settled_requests": count,
            "remaining_cases": CASES[1:],
            "decision": "Independent review confirmed a distinct empty lookup followed by one successful lookup. Retain the analyst REST case and original verifier stop. Finish the five unstarted cases under the same plan and shared ceiling.",
        },
    )
    budget = Budget(work / "usage.jsonl")
    budget.ceiling_used, budget.estimate, budget.count = used, cost, count
    try:
        with OpenAI(
            api_key=key, base_url="https://api.openai.com/v1", timeout=75, max_retries=0
        ) as client:
            for role, transport in CASES[1:]:
                require(
                    plan() == read(work / "contract.json")
                    and all(sha(Path("scripts") / k) == v for k, v in helpers.items())
                    and prior_case(ROOT) == (receipt, outstanding, used, cost, count),
                    "Input drift",
                )
                try:
                    run_case(work, role, transport, client, budget)
                except LoopError as exc:
                    if (
                        (role, transport) != ("analyst", "MCP")
                        or str(exc) != "Unexpected tool loop"
                        or budget.pending
                    ):
                        raise
                    folder = work / "analyst-MCP"
                    write(
                        folder / "verifier-stop.json", {"reason": str(exc), "at": now()}
                    )
                    extra = analyst_checks(folder, transport, *evidence(folder))
                    require(len(extra["lookup_hits"]) > 1, "Missing zero-hit lookup")
                    write(folder / "verified.json", extra)
                    print(
                        now(),
                        "Verified MCP lookup recovery",
                        extra["lookup_hits"],
                        flush=True,
                    )
        check_release()
        write(
            work / "complete.json",
            {
                "release": RELEASE,
                "requests": budget.count,
                "estimated_nanodollars": budget.estimate,
                "uncached_upper": budget.ceiling_used - outstanding,
                "with_prior_reservation": budget.ceiling_used,
            },
        )
    except Exception as exc:  # noqa: BLE001 - no private provider diagnostics
        failure = {
            "class": type(exc).__name__,
            "reason": str(exc) if isinstance(exc, LoopError) else "Stopped",
            "unsettled": budget.pending,
            "status": getattr(exc, "status_code", None),
            "code": getattr(exc, "code", None),
            "reserved_and_used": budget.ceiling_used
            + (RESERVE if budget.pending else 0),
        }
        write(work / "stopped.json", failure)
        print(canonical(failure), flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
