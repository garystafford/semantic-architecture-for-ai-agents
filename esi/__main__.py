import argparse
import json
import os
from pathlib import Path

from .data import generate
from .semantic import SemanticBank


def main():
    parser = argparse.ArgumentParser(
        description="Enterprise Semantic Intelligence demo"
    )
    parser.add_argument("--groups", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--source", choices=["fixture", "database", "enterprise"], default="fixture"
    )
    parser.add_argument(
        "--seed-db",
        action="store_true",
        help="Replace the five local demo source datasets",
    )
    parser.add_argument(
        "--history",
        type=int,
        default=0,
        help="Transaction entries per account for seeding or verification",
    )
    parser.add_argument(
        "--verify-db",
        action="store_true",
        help="Reconcile existing database snapshot and history",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Check materialized graph against SHACL shapes",
    )
    parser.add_argument(
        "--snapshot", default="bank", help="Name of the enterprise snapshot"
    )
    parser.add_argument(
        "--kyc-id", help="Disambiguate an enterprise entity by its exact KYC master key"
    )
    parser.add_argument("--entity", default="Meridian Global Holdings")
    parser.add_argument("--haircut", type=int, default=0)
    parser.add_argument(
        "--graph", type=Path, help="Export the materialized RDF graph (Turtle)"
    )
    parser.add_argument(
        "--ask", help="Optional natural-language question via OpenAI Responses API"
    )
    parser.add_argument(
        "--model",
        default=os.getenv("ESI_MODEL"),
        help="Model ID available to your API account",
    )
    args = parser.parse_args()
    if args.kyc_id and args.source != "enterprise":
        parser.error("--kyc-id requires --source enterprise")
    if args.source == "enterprise":
        if args.seed_db or args.verify_db or args.history:
            parser.error(
                "Use python -m esi.enterprise for enterprise snapshot operations"
            )
        from .enterprise.report import EnterpriseBank
        from .semantic import node

        bank = EnterpriseBank(args.snapshot)
        if not args.ask:
            if args.kyc_id:
                result = bank.analyze(
                    str(node("entity", args.kyc_id)),
                    args.haircut,
                    args.validate,
                    args.graph,
                )
            else:
                result = bank.by_name(
                    args.entity, args.haircut, args.validate, args.graph
                )
            print(json.dumps(result, indent=2))
            return
        if args.graph or args.validate or args.kyc_id:
            parser.error("Run a scoped report separately from --ask")
    if (args.seed_db or args.verify_db) and (args.ask or args.graph or args.validate):
        parser.error("Run reporting separately from database setup or verification")
    if args.seed_db and args.verify_db:
        parser.error("Use either --seed-db or --verify-db")
    if args.history and not (args.seed_db or args.verify_db):
        parser.error("--history requires --seed-db or --verify-db")
    if args.verify_db:
        from .reconcile import verify_database

        print(
            json.dumps(verify_database(args.groups, args.seed, args.history), indent=2)
        )
        return
    if args.seed_db:
        from .storage import seed

        seed(generate(args.groups, args.seed), args.history, args.seed)
        print("Seeded five local source databases.")
        return
    if args.source == "database":
        from .storage import DatabaseBank, load

        if args.ask and (args.graph or args.validate):
            parser.error("Export a database graph separately using --entity")
        bank = DatabaseBank() if args.ask else SemanticBank(load(args.entity))
    elif args.source == "fixture":
        bank = SemanticBank(generate(args.groups, args.seed))
    if args.validate:
        bank.validate()
    if args.graph:
        args.graph.parent.mkdir(parents=True, exist_ok=True)
        bank.graph.serialize(destination=str(args.graph), format="turtle")
    if args.ask:
        if not args.model:
            parser.error("--ask requires --model or ESI_MODEL")
        from .agent import ask

        if args.source == "enterprise":
            from .harbor.client import configured

            bank = configured(bank)
        try:
            print(ask(bank, args.ask, args.model))
        finally:
            if hasattr(bank, "close"):
                bank.close()
    else:
        results = [
            r
            for r in bank.find(args.entity)
            if r["name"].casefold() == args.entity.casefold()
        ]
        if len(results) != 1:
            parser.error("Provide an exact, unique entity name")
        print(json.dumps(bank.analyze(results[0]["entity_id"], args.haircut), indent=2))


if __name__ == "__main__":
    main()
