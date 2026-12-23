"""Bind local model choices to permitted reports. No customer names, amounts or answers."""

import json
import re

from hc16.contract import canonical

REPORTS = {
    "Shared loans": ("credit_obligations", ["eq", "$liability", "joint and several"]),
    "Syndicated facilities": ("facility_capacity", "$syndicated"),
    "Recognized guarantees": ("protection", ["gt", "$recognized_minor", 0]),
    "Shared across desks": ("asset_claims", "$trading"),
    "Canadian subsidiary guarantors": (
        "guarantee_network",
        ["and", ["eq", "$country", "CA"], "$subsidiary"],
    ),
    "Circular guarantees": ("guarantee_network", "$cycle"),
    "Independent companies": (
        "business_dependencies",
        ["eq", "$common_control", False],
    ),
    "Limit breaches": ("group_decisions", ["eq", "$status", "breach"]),
    "Changes in control": (
        "group_decisions",
        [
            "and",
            ["eq", "$mode", "control"],
            [
                "or",
                ["gt", "$membership_effect_minor", 0],
                ["lt", "$membership_effect_minor", 0],
            ],
        ],
    ),
    "Breaches from changed control": (
        "group_decisions",
        [
            "and",
            ["eq", "$mode", "control"],
            ["le", "$prior_members_minor", "$cap_minor"],
            ["gt", "$observed_minor", "$cap_minor"],
            ["eq", "$status", "breach"],
        ],
    ),
    "Offsetting trades": ("counterparty_risk", ["gt", "$offset_minor", 0]),
}
MEANINGS = {
    "Shared loans": "joint and several obligations, co-borrowers",
    "Shared across desks": "same collateral used in lending and trading",
    "Canadian subsidiary guarantors": "the guarantor is a subsidiary registered in Canada",
    "Independent companies": "economic dependence without common control",
    "Changes in control": "effect of acquisitions on commitment limits, keeping current positions fixed",
    "Breaches from changed control": "did a change in ownership or acquisition create a breach at current balances and limits",
    "Offsetting trades": "portfolios with a positive reduction from netting",
    "Guarantor failure": "which borrowers are affected if the selected company cannot honor its guarantees, and contractual protection at risk",
    "Guarantee providers": "who backs a borrower on default, contractual and recognized protection",
    "Group scenario": "gross exposure and approved limit after reducing unused commitments",
    "Branch allocation": "breakdown of group facilities by servicing branch",
}


def options(catalogs, selected, credit):
    choices = {k: v for k, v in REPORTS.items() if credit and v[0] in catalogs}
    if credit and "protection" in catalogs:
        if selected:
            choices["Guarantor failure"] = ("protection", True)
        choices["Guarantee providers"] = ("protection", True)
    if selected and "groups" in catalogs:
        choices["Group scenario"] = ("groups", True)
    if "allocations" in catalogs:
        choices["Branch allocation"] = ("allocations", True)
    return choices


def bind(question, choice, choices, catalogs, selected):
    source, where = choices[choice]
    columns = catalogs[source]["fields"]
    p = {"source": source, "where": where, "interpretation": choice + " · " + question}
    if choice == "Group scenario":
        matches = re.findall(
            r"(?<![\d.-])(\d{1,3})\s*(?:%|percent\b)", question, re.IGNORECASE
        )
        if (
            len(matches) != 1
            or int(matches[0]) > 100
            or not selected
            or not re.search(r"\b(?:unused|undrawn)\b", question, re.IGNORECASE)
            or not re.search(
                r"\b(?:fall|fell|falls|drop\w*|cut\w*|reduc\w*|decreas\w*|lower\w*)\b",
                question,
                re.IGNORECASE,
            )
            or re.search(
                r"\b(?:raise\w*|increas\w*|grow\w*)\b", question, re.IGNORECASE
            )
        ):
            return None
        p["reduction_pct"] = int(matches[0])
        columns = [
            "name",
            "country",
            "grade",
            "members",
            "gross_usd",
            "undrawn_usd",
            "limit_usd",
            "headroom_usd",
        ]
    elif re.search(r"\d", question):
        return None
    elif choice == "Guarantor failure":
        p["subject_scope"] = "provider"
    elif choice == "Branch allocation" and selected:
        p["subject_scope"] = "group_members"
    if not set(columns) <= set(catalogs[source]["fields"]):
        return None
    p["select"] = {k: "$" + k for k in columns}
    return canonical({"operation": "query", "arguments": {"plan": p}})


async def choose(question, catalogs, selected, credit, generate):
    choices = options(catalogs, selected, credit)
    if not choices or not re.search(
        r"guarant|protection|trad|netting|offset|collateral|joint|syndicat|shared|co.borrow|limit|unused|undrawn|branch|independent|acqui|control|economic|dependen",
        question,
        re.IGNORECASE,
    ):
        return None
    prompt = (
        "Select a report only if it answers the entire request for the current selection or portfolio. "
        "For a new name, other filters, rankings, counts, dates or unmatched questions choose other. "
        "Report meanings follow.\n"
        + "\n".join(k + " — " + MEANINGS.get(k, k) for k in choices)
    )
    schema = {
        "type": "object",
        "properties": {"report": {"type": "string", "enum": [*choices, "other"]}},
        "required": ["report"],
        "additionalProperties": False,
    }
    raw = await generate(
        [{"role": "system", "content": prompt}, {"role": "user", "content": question}],
        schema=schema,
    )
    choice = json.loads(raw)["report"]
    if (
        choice in {"Changes in control", "Limit breaches"}
        and "Breaches from changed control" in choices
        and re.search(r"acqui|control|ownership", question, re.IGNORECASE)
        and re.search(r"breach|exceed|over the limit", question, re.IGNORECASE)
    ):
        choice = "Breaches from changed control"
    if (
        choice == "Guarantee providers"
        and "Guarantor failure" in choices
        and re.search("fail|honou?r|at risk", question, re.IGNORECASE)
    ):
        choice = "Guarantor failure"
    if choice in choices:
        return bind(question, choice, choices, catalogs, selected)
