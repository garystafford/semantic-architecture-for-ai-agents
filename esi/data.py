"""Deterministic fictional ledger and projections into five source systems."""

from dataclasses import dataclass
from datetime import date, timedelta
from random import Random

SYSTEMS = ("kyc", "core", "lending", "trading", "risk")
START = date(2023, 1, 1)
AS_OF = date(2025, 12, 31)


@dataclass(frozen=True)
class Party:
    name: str
    parent: int | None
    controlled: bool
    drawn: int
    undrawn: int
    derivative: int
    guarantee: int
    asset: int


@dataclass(frozen=True)
class Group:
    number: int
    parties: tuple[Party, ...]
    assets: tuple[int, ...]
    limit: int


def ledger(groups=100, seed=42):
    """The control perimeter and undrawn amounts exist before projection."""
    if groups < 1:
        raise ValueError("groups must be positive")
    yield Group(
        0,
        (
            Party(
                "Meridian Global Holdings",
                None,
                True,
                100_000_000,
                40_000_000,
                20_000_000,
                10_000_000,
                0,
            ),
            Party(
                "Meridian Logistics",
                0,
                True,
                60_000_000,
                20_000_000,
                10_000_000,
                10_000_000,
                0,
            ),
            Party(
                "Meridian Components",
                1,
                True,
                24_200_000,
                12_600_000,
                8_400_000,
                6_800_000,
                1,
            ),
            Party(
                "Meridian Ventures",
                0,
                False,
                90_000_000,
                5_000_000,
                7_000_000,
                9_000_000,
                1,
            ),
        ),
        (50_000_000, 50_000_000),
        250_000_000,
    )
    rng = Random(seed)
    for g in range(1, groups):
        # Include chains, siblings, and minority holdings. A minority is always a leaf.
        parents = (None, 0, rng.randrange(2), rng.randrange(3))
        include_last = rng.choice((True, False))
        parties = tuple(
            Party(
                f"Synthetic {name} {g}",
                parents[i],
                i != 3 or include_last,
                *(rng.randint(1, maximum) * 100_000 for maximum in (90, 30, 20, 20)),
                i // 2,
            )
            for i, name in enumerate(("Group", "Logistics", "Components", "Ventures"))
        )
        yield Group(g, parties, (3_000_000, 3_000_000), rng.randint(10, 45) * 1_000_000)


def project(group):
    g = group.number
    data = {
        "kyc": {"entities": [], "relationships": []},
        "core": {"balances": []},
        "lending": {"facilities": [], "guarantees": [], "collateral": []},
        "trading": {"positions": []},
        "risk": {"limits": []},
    }
    ids = [f"SYN-{g:05d}-{i}" for i in range(len(group.parties))]
    for i, party in enumerate(group.parties):
        reg = ids[i]
        data["kyc"]["entities"].append(
            {
                "kyc_id": f"LE-{g:05d}-{i}",
                "registry": reg,
                "legal_name": party.name,
                "is_group": int(i == 0),
            }
        )
        if party.parent is not None:
            data["kyc"]["relationships"].append(
                {
                    "relationship_id": f"REL-{g}-{i - 1}",
                    "parent": ids[party.parent],
                    "child": reg,
                    "kind": "control" if party.controlled else "minority",
                }
            )
        fac = f"FAC-{g}-{i}"
        data["core"]["balances"].append(
            {
                "account_id": f"ACC-{g}-{i}",
                "customer_code": f"CUST-{g}-{i}",
                "facility_ref": fac,
                "balance_usd": party.drawn,
            }
        )
        data["lending"]["facilities"].append(
            {
                "facility_ref": fac,
                "borrower_code": f"BOR-{g}-{i}",
                "registration_ref": reg,
                "commitment_usd": party.drawn + party.undrawn,
                "collateral_ref": f"COL-{g}-{party.asset}",
            }
        )
        data["lending"]["guarantees"].append(
            {
                "guarantee_id": f"GUA-{g}-{i}",
                "obligor_ref": reg,
                "guarantee_usd": party.guarantee,
            }
        )
        data["trading"]["positions"].append(
            {
                "position_id": f"POS-{g}-{i}",
                "counterparty_code": f"CP-{g}-{i}",
                "registration_number": reg,
                "exposure_usd": party.derivative,
            }
        )
    for j, amount in enumerate(group.assets):
        data["lending"]["collateral"].append(
            {"collateral_ref": f"COL-{g}-{j}", "value_usd": amount}
        )
    data["risk"]["limits"].append(
        {
            "limit_id": f"LIM-{g}",
            "risk_party_code": f"RISK-{g}",
            "party_registration": ids[0],
            "limit_usd": group.limit,
        }
    )
    return data


def generate(groups: int = 100, seed: int = 42) -> dict:
    items = iter(ledger(groups, seed))
    data = project(next(items))
    for group in items:
        for system, tables in project(group).items():
            for name, rows in tables.items():
                data[system][name].extend(rows)
    return data


def transactions(balances, count, seed):
    """Stream signed USD drawdowns and repayments, from zero to the exact closing balance."""
    days = (AS_OF - START).days + 1
    if not 0 <= count <= days:
        raise ValueError(f"history must be between 0 and {days} per account")
    if not count:
        return
    dates = [START + timedelta(days=days * i // count - 1) for i in range(1, count + 1)]
    for row in balances:
        account, drawn = row["account_id"], row["balance_usd"]
        rng = Random(f"{seed}/{account}")
        previous = 0
        for sequence, posted in enumerate(dates, 1):
            # Draw from every intermediate balance except the previous one.
            current = drawn
            if sequence < count:
                current = rng.randrange(drawn - 1)
                current += int(current >= previous)
            yield account, sequence, posted, current - previous
            previous = current


PRIMARY_KEYS = {
    "entities": "kyc_id",
    "relationships": "relationship_id",
    "balances": "account_id",
    "facilities": "facility_ref",
    "guarantees": "guarantee_id",
    "collateral": "collateral_ref",
    "positions": "position_id",
    "limits": "limit_id",
}
