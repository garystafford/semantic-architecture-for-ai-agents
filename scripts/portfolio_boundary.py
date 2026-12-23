"""Run the isolated boundary service and permission tests. Keep grants out of receipts."""

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

from scripts.credit_controls import PORT, Replica, save
from scripts.portfolio_controls import DAY, root
from scripts.portfolio_variants import inventory, variant


async def deny(out, manifest):
    from demo.analyst import SERVICE, Client

    assert SERVICE == f"http://127.0.0.1:{PORT}"
    for k, q in inventory().items():
        if not q.get("blocked"):
            continue
        name = variant(k)[0]
        for ch in ("REST", "MCP"):
            c = Client(q["role"], channel=ch)
            info = await c.call("discover")
            assert info["release_id"] == manifest
            if q.get("probe") in ("holder", "guarantee"):
                src, field = (
                    ("holders", "cif")
                    if q["probe"] == "holder"
                    else ("sureties", "guarantee")
                )
                result = await c.call(
                    "query",
                    plan={
                        "release": name,
                        "source": src,
                        "as_of": DAY,
                        "interpretation": q["question"],
                        "select": {field: "$" + field},
                    },
                    idempotency_key=os.urandom(16).hex(),
                )
            else:
                result = await c.call(
                    "find", name=name, kind="parties", q="Aurora", as_of=DAY
                )
            passed = result == {"error": "Access denied"}
            if not q.get("probe"):
                passed &= name not in info["releases"]
            save(
                out / (k + "." + ch + ".json"),
                {
                    "case": k,
                    "channel": ch,
                    "passed": passed,
                    "manifest": manifest,
                    "trace": c.trace,
                },
            )
            print(k, ch, passed, flush=True)
            assert passed


def start(folder):
    os.umask(0o077)
    base = root().resolve()
    os.environ.update(
        HC16_PORT=str(PORT),
        HC16_VALIDATION="0",
        HC16_PROVIDER="local",
        HC16_MODEL="qwen3:4b",
        HC16_PAID_ENABLED="0",
    )
    folder.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        replica = Replica(base, Path(tmp), folder, {"full": "credit2_boundary"})
        try:
            mid = replica.start()
            print("READY", mid, flush=True)
            asyncio.run(deny(folder, mid))
            while not (folder / "finish").exists():
                time.sleep(3)
        finally:
            replica.close()


if __name__ == "__main__":
    start(Path(sys.argv[1]))
