"""Frozen user tasks only. No answers, suggested plans or case IDs passed to a model."""

import json

from scripts.h16_half_data import HOME, D


def questions():
    inventory = json.loads((HOME / "index.json").read_text())
    jobs = {}

    def put(f, sub, q, *, party="", day=D, role="analyst", operations=(), **more):
        for v in sub.split():
            key = f + "." + v
            row = inventory[key]
            assert key not in jobs
            jobs[key] = dict(
                question=q,
                release=row["release"],
                subject=party,
                day=day,
                role=role,
                ops=list(operations),
                **more,
            )

    put(
        "I1",
        "proven_absence possible_owner",
        "For this customer alone, what gross credit exposure in USD can we certify? Include any attribution issue.",
        party="X",
    )
    put(
        "I1",
        "multiple_ids",
        "List the lending borrower identifiers and the corresponding legal party for this customer.",
        party="A",
    )
    put(
        "I2",
        "same_name",
        "Find the customer called Aurora and tell me its registration number.",
    )
    put(
        "I2",
        "alias",
        "What is the registered legal name and registration number for the customer with the alias Harbor A?",
    )
    put(
        "I2",
        "duplicate",
        "Show every Core Banking customer ID linked to this customer.",
        party="A",
    )
    put(
        "I2",
        "conflicting_registration",
        "Show the owner and resolution status of lending borrower BA. Leave the owner unknown if unresolved.",
    )
    put(
        "I2",
        "reassigned",
        "Which legal party currently owns Core Banking identifier id9?",
        day="2026-01-31",
    )
    put(
        "I3",
        "common_root across_roots optional_owner",
        "Is there at least one guarantee obligation anywhere in this worldwide group? Show a yes or no flag, preserving uncertainty.",
        party="P",
    )
    put(
        "I4",
        "uncertain_servicing source_only",
        "List every active credit facility, including the borrower identifier, confirmed joint servicing owner and whether exposure is attributed.",
    )
    put(
        "G1",
        "diamond deep_chain minority",
        "How many distinct controlled descendants does this parent have, and how many worldwide group members including the parent?",
        party="P",
    )
    put(
        "G1",
        "late_current",
        "As originally known at the reporting close, who was this company’s ultimate controlling parent? Show the root identifier.",
        party="A",
    )
    put(
        "G1",
        "late_restated",
        "Restate the reporting close using information known by January 31, 2026. Show this company’s ultimate root identifier.",
        party="A",
    )
    put(
        "G2",
        "cycle conflicting_roots",
        "Which ultimate root can we establish for this legal party? Show its identifier and any attribution issue.",
        party="A",
    )
    put(
        "G2",
        "onboarding",
        "What registration and gross USD exposure does this newly onboarded customer have?",
        party="X",
        day="2026-01-31",
    )
    put(
        "G3",
        "same_sibling different_sibling grandchild no_children unknown",
        "For this group, is there a controlled descendant that is both registered in Canada and an obligor on a guarantee? Return one flag and preserve unknowns.",
        party="P",
    )
    put(
        "C1",
        "separate_roles",
        "Show the registration, headquarters and risk countries for this legal party separately.",
        party="P",
    )
    put("C1", "sites", "List this company’s operating site countries.", party="P")
    put(
        "C1",
        "secondary_only competing",
        "What is this company’s primary approved industry activity code? Preserve unknowns.",
        party="P",
    )
    put(
        "C1",
        "corrected",
        "What was this company’s primary industry activity code at the reporting date, restated with evidence known January 31, 2026?",
        party="P",
    )
    put(
        "C2",
        "downgrade boundary day365 day366 withdrawn tie late",
        "What is this company’s effective credit grade, investment grade band and any reason a grade is unavailable?",
        party="P",
    )
    put(
        "C3",
        "unbounded_newer excluded",
        "Which credit grade is confirmed for this party, and what uncertainty affects it?",
        party="P",
    )
    put(
        "F1",
        "draw fee reversal offset no_entries",
        "List all December 2025 booked postings with account, sequence, signed amount in minor units, transaction type and reversal link.",
        party="A",
    )
    put(
        "F2",
        "utc_before utc_after",
        "List December 2025 postings by UTC booking date with sequence, timestamp and signed minor units.",
        party="A",
    )
    put(
        "F2",
        "value_date",
        "List December 2025 postings by value date rather than booking date. Show sequence, value date and signed minor units.",
        party="A",
    )
    put(
        "F2",
        "correction",
        "What was the closing account balance in minor units at the reporting date, restated using evidence known January 31, 2026?",
        party="A",
    )
    put(
        "F2",
        "branch",
        "Which branch services each account for this party at the reporting close?",
        party="A",
    )
    put(
        "F2",
        "closed",
        "List the active accounts of this customer at the reporting close.",
        party="A",
    )
    put(
        "F3",
        "day0 day1 day90 day91",
        "List active credit facilities maturing strictly after the reporting date through March 31, 2026 inclusive. Show identifier and maturity.",
        party="A",
    )
    put(
        "F4",
        "all_legs wrong_currency",
        "List currencies where this subsidiary had negative December 2025 net servicing movement and a facility maturing in that same currency during January through March 2026. Include net minor units across all its servicing accounts and the worldwide group net.",
        party="A",
    )
    put(
        "F4",
        "shared_subset different_leg",
        "Show currencies and December 2025 net minor units for which this subsidiary has negative movement across all servicing accounts and a same-currency facility secured by shared collateral maturing in Q1 2026.",
        party="A",
    )
    put(
        "F5",
        "multiple_accounts",
        "Show every facility with drawn and committed USD once per facility, irrespective of account count.",
    )
    put(
        "F5",
        "shared",
        "Give the consolidated worldwide group gross exposure and distinct collateral value in USD.",
        party="P",
    )
    put(
        "F5",
        "owner_conflict",
        "What confirmed joint servicing owner does each facility have?",
    )
    put(
        "F6",
        "nov30",
        "List each trade’s mark on November 30, 2025 with currency and native minor units.",
        day="2025-11-30",
    )
    put(
        "F6",
        "dec31 missing zero halfway",
        "Show all trades and their closing gross exposure in whole USD. Preserve missing valuations.",
    )
    put(
        "F6",
        "corrected",
        "Show closing gross USD exposure by trade for the reporting date restated using information known January 31, 2026.",
    )
    put(
        "F7",
        "weighted no_rule residual negative",
        "List the approved branch allocations of facility commitments in whole USD per facility and branch. Preserve any unknown allocation.",
    )
    put(
        "F8",
        "no_cap approved equality ambiguity revoked proposed",
        "Show the worldwide group’s gross exposure, undrawn commitments and applicable approved credit limit in USD.",
        party="P",
        operations=["assess"],
    )
    put(
        "P4",
        "selected",
        "What is the drawn exposure in USD for this legal party?",
        party="A",
    )
    put(
        "P4", "empty", "List the identifiers of all legal parties registered in Brazil."
    )
    put(
        "P4",
        "drill",
        "Show this party’s account and closing balance in minor units.",
        party="A",
        operations=["explain"],
    )
    put(
        "R1",
        "sole_owner",
        "Which deposit accounts are held by this individual, and what are the closing balances in minor units?",
        party="A",
        role="retail",
    )
    put(
        "R1",
        "without_products",
        "List accounts held by this individual.",
        party="A",
        role="retail",
    )
    put(
        "R1",
        "signer",
        "List the company and role for each business appointment held by this person.",
        party="A",
        role="retail",
    )
    put(
        "R2",
        "joint_owner missing_shares transfer",
        "List each current account holder, ownership share in basis points and allocated closing balance in minor units.",
        role="retail",
    )
    put(
        "R2",
        "overdraft",
        "Show each account’s closing balance in minor units and whether it is overdrawn.",
        role="retail",
    )
    put(
        "R3",
        "personal_grade",
        "What is this person’s effective personal credit grade and any issue with it?",
        party="P",
        role="retail",
    )
    put(
        "R3",
        "co_borrower",
        "List all co-borrower relationships, with facility identifier, borrower ID and role.",
        role="retail",
    )
    put(
        "R4",
        "retail",
        "Show this individual’s account and closing balance in minor units.",
        party="A",
        role="retail",
    )
    put(
        "R4",
        "corporate",
        "Can a corporate-only user see the retail population?",
        blocked=True,
    )
    put(
        "R4",
        "combined",
        "Which customer types and party identifiers are in this population?",
        role="combined",
        operations=["other_population"],
    )
    put(
        "U1",
        "full",
        "List worldwide group IDs and gross exposure in USD in ascending order of group ID.",
        operations=["explain"],
    )
    put(
        "U1",
        "simulation",
        "List worldwide group IDs, gross and undrawn USD in ascending order of group ID.",
        role="scenario",
        operations=["scenario"],
    )
    put(
        "U2",
        "four",
        "What is the total gross USD exposure for groups in primary activity 28? Return a single aggregate called gross.",
        role="aggregate",
    )
    put(
        "U2",
        "five",
        "What is total gross USD exposure for German-registered groups? Return a single aggregate called gross.",
        role="aggregate",
    )
    put(
        "U2",
        "six",
        "What is total gross USD exposure for European groups? Return a single aggregate called gross.",
        role="aggregate2",
    )
    put(
        "U1",
        "summary",
        "Give the sum of gross USD exposure for groups whose registration country is DE, as a single aggregate called gross.",
        role="aggregate",
    )
    for name, ops in [
        ("first_ten", []),
        ("next_ten", ["next"]),
        ("last_three", ["next", "next"]),
        ("full_total", ["all"]),
        ("page_total", ["next", "screen"]),
    ]:
        put(
            "U3",
            name,
            "List group ID, member count and gross USD exposure for all worldwide groups, ordered by member count then group ID ascending. Show ten rows per page.",
            operations=ops,
        )
    for name in ["duplicate", "changed", "cancel", "disconnect"]:
        put(
            "U4",
            name,
            "List all worldwide group identifiers and gross exposures in USD by ascending group ID.",
            operations=[name],
        )
    for k, r in inventory.items():
        if r["release"] is None:
            f, v = k.split(".")
            put(f, v, "Is this unpublished source release available?", blocked=True)
    assert set(jobs) == set(inventory)
    return jobs


if __name__ == "__main__":
    (HOME / "questions.json").write_text(json.dumps(questions(), indent=2))
