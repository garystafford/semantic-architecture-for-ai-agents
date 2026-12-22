"""Run the separately authorized second attempt with the original frozen case runner."""

import json
import os
from pathlib import Path

from openai import OpenAI

from demo.agent import api_key
from demo.harbor_agent import require
from esi.agent import LoopError
from esi.harbor.source import canonical, digest, sha
from scripts.phase8 import CAP, CASES, RESERVE, Budget, plan, run_case
from scripts.phase8_checks import RELEASE, ROOT, check_release, now, read, write

FROZEN = "07962033c681bd23e5bb8e9118e7ebd6f81f3f89aa4d2a684f44f44e6cb7324d"


def validate_prior(root):
    prior = root / "preflight-1"
    require(
        digest(plan()) == FROZEN == read(root / "authorization.json")["plan"]
        and read(prior / "contract.json") == read(root / "freeze.json") == plan(),
        "Preflight definition changed",
    )
    check = read(root / "local-passed.json")
    require(
        check["release"] == RELEASE
        and check["events"] == 22
        and check["paid_calls"] == 0
        and len(check["denied"]) == 4,
        "Missing checks",
    )
    stopped = read(prior / "stopped.json")
    require(
        stopped["unsettled"]
        and stopped["status"] == 429
        and stopped["code"] == "credit_balance_exhausted",
        "Unexpected prior outcome",
    )
    (reservation,) = map(json.loads, (prior / "usage.jsonl").read_text().splitlines())
    require(
        reservation["prior"] == 0
        and reservation["reservation"] == RESERVE
        and reservation["request"] == 1
        and reservation["case"] == "analyst-REST",
        "Unexpected outstanding balance",
    )
    return reservation["reservation"]


def main():
    os.umask(0o077)
    outstanding = validate_prior(ROOT)
    check_release()
    os.environ.pop("OPENAI_API_KEY", None)
    os.environ["ESI_OPENAI_ENV_FILE"] = str(
        Path.home() / "Documents/projects/neuralvox-openai/.env"
    )
    key = api_key()
    require(key and key.startswith("sk-"), "Missing prior credential")
    work = ROOT / "preflight-2"
    work.mkdir()
    write(work / "contract.json", plan())
    write(
        work / "continuation.json",
        {
            "at": now(),
            "original_plan": FROZEN,
            "prior_unsettled_nanodollars": outstanding,
            "remaining_nanodollars": CAP - outstanding,
            "runner": sha(Path(__file__)),
            "decision": "User renewed the six-case preflight with the same credential and shared $0.10 ceiling after the first credit rejection. Same authorized synthetic payloads and destination.",
        },
    )
    budget = Budget(work / "usage.jsonl")
    budget.ceiling_used = outstanding
    try:
        with OpenAI(
            api_key=key, base_url="https://api.openai.com/v1", timeout=75, max_retries=0
        ) as client:
            for role, transport in CASES:
                require(
                    plan() == read(work / "contract.json")
                    and validate_prior(ROOT) == outstanding,
                    "Input drift",
                )
                run_case(work, role, transport, client, budget)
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
