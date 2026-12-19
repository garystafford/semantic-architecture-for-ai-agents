"""Offline quality checks. This module is never imported by the agent."""

from .data import AS_OF, PRIMARY_KEYS, START, ledger, project


def expected(group, haircut=30):
    """Use canonical scope flags and amounts, independent of RDF, joins, and commitments."""
    included = [p for p in group.parties if p.controlled]
    total = sum(p.drawn + p.undrawn + p.derivative + p.guarantee for p in included)
    assets = sum(group.assets[k] for k in {p.asset for p in included})
    return {
        "entities": sorted(p.name for p in included),
        "exposure_usd": {
            "drawn": sum(p.drawn for p in included),
            "undrawn": sum(p.undrawn for p in included),
            "derivatives": sum(p.derivative for p in included),
            "guarantees": sum(p.guarantee for p in included),
            "gross_commitment_exposure": total,
        },
        "risk_limit_usd": group.limit,
        "limit_breach_usd": max(0, total - group.limit),
        "unique_collateral_usd": assets,
        "stressed_collateral_usd": assets * (100 - haircut) // 100,
    }


def check_report(group, report, haircut=30):
    for field, value in expected(group, haircut).items():
        if report[field] != value:
            raise ValueError(
                f"Group {group.number}: {field} mismatch, expected {value}, got {report[field]}"
            )


def check_snapshot(data, groups, seed):
    """Check every persisted source row, independent of database retrieval order."""
    indexes = {}
    for system, tables in data.items():
        for table, rows in tables.items():
            indexes[system, table] = {}
            for row in rows:
                key = row[PRIMARY_KEYS[table]]
                if key in indexes[system, table]:
                    raise ValueError(f"Duplicate {system}.{table} {key}")
                indexes[system, table][key] = row
    count = 0
    for group in ledger(groups, seed):
        for system, tables in project(group).items():
            for table, rows in tables.items():
                for row in rows:
                    key = row[PRIMARY_KEYS[table]]
                    if indexes[system, table].pop(key, None) != row:
                        raise ValueError(f"Mismatch in {system}.{table} {key}")
                    count += 1
    if any(indexes.values()):
        raise ValueError("Unexpected source records")
    return count


def verify_database(groups, seed, history):
    from .semantic import SemanticBank
    from .storage import check_history, load

    snapshot = load()
    counts = {
        system: {table: len(records) for table, records in tables.items()}
        for system, tables in snapshot.items()
    }
    rows = check_snapshot(snapshot, groups, seed)
    del snapshot
    entries = check_history(history)
    checked = []
    for group in ledger(groups, seed):
        if group.number in {0, 1, groups // 2, groups - 1}:
            name = group.parties[0].name
            bank = SemanticBank(load(name))
            bank.validate()
            root = bank.find(name)[0]["entity_id"]
            check_report(group, bank.analyze(root, 30))
            checked.append(name)
    return {
        "snapshot_rows": rows,
        "snapshot_counts": counts,
        "history_start": START.isoformat() if history else None,
        "as_of": AS_OF.isoformat(),
        "reconciled_accounts": counts["core"]["balances"] if history else 0,
        "transactions": entries,
        "total_records": rows + entries,
        "groups": groups,
        "seed": seed,
        "history_per_account": history,
        "semantic_reports_checked": checked,
    }
