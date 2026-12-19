import argparse
import json
from contextlib import closing

from .store import Snapshot


def main():
    parser = argparse.ArgumentParser(
        description="Create, link, and verify a named enterprise snapshot"
    )
    parser.add_argument(
        "action", choices=["seed", "resolve", "verify", "review", "inspect"]
    )
    parser.add_argument("--snapshot", default="bank")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--groups", type=int, default=100)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--entity", default="Meridian Global Holdings")
    parser.add_argument("--kyc-id")
    args = parser.parse_args()
    db = Snapshot(args.snapshot)
    if args.action == "review":
        from .resolve import open_index

        if not 1 <= args.limit <= 500:
            parser.error("--limit must be 1..500")
        with closing(open_index(db)) as idx:
            rows = idx.execute(
                """SELECT directory,local_id,status,reason,candidates FROM decisions
                WHERE status!='matched' ORDER BY reason,local_id LIMIT ?""",
                (args.limit,),
            )
            print(
                json.dumps(
                    [
                        {
                            "directory": t,
                            "local_id": i,
                            "status": s,
                            "reason": r,
                            "candidates": json.loads(c),
                        }
                        for t, i, s, r, c in rows
                    ],
                    indent=2,
                )
            )
        return
    with db.open():
        if args.action == "inspect":
            from .inspect import inspect_party

            print(
                json.dumps(
                    inspect_party(db, args.entity, args.kyc_id),
                    indent=2,
                    ensure_ascii=False,
                )
            )
        if args.action == "resolve":
            from .resolve import resolve

            resolve(db)
        if args.action == "seed":
            print(json.dumps(db.seed(args.groups, args.seed), indent=2))
        if args.action == "verify":
            from .verify import verify

            print(json.dumps(verify(db), indent=2))


if __name__ == "__main__":
    main()
