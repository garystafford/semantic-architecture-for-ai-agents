"""Bind model choices to permitted reports. No customer names, amounts or answers."""

import json
import re

from harbor.contract import canonical
from harbor.edition import POLICY

REPORTS = POLICY["reports"]["credit"]
MEANINGS = POLICY["reports"]["meanings"]


def options(catalogs, selected, credit, reports=None):
    menu = REPORTS if reports is None else reports["credit"]
    choices = {k: v for k, v in menu.items() if credit and v[0] in catalogs}
    if credit and "protection" in catalogs:
        if selected:
            choices["Guarantor failure"] = ("protection", True)
        choices["Guarantee providers"] = ("protection", True)
    if selected and "groups" in catalogs:
        choices["Group scenario"] = ("groups", True)
    if "allocations" in catalogs:
        choices["Branch allocation"] = ("allocations", True)
    return choices


def bind(question, choice, choices, catalogs, selected, reports=None):
    settings = reports or POLICY["reports"]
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
        columns = settings["scenarioColumns"]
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


async def choose(question, catalogs, selected, credit, generate, reports=None):
    meanings = MEANINGS if reports is None else reports["meanings"]
    choices = options(catalogs, selected, credit, reports)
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
        + "\n".join(k + " — " + meanings.get(k, k) for k in choices)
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
    controls, changed, providers, failure = (reports or POLICY["reports"])["overrides"]
    if (
        choice in controls
        and changed in choices
        and re.search(r"acqui|control|ownership", question, re.IGNORECASE)
        and re.search(r"breach|exceed|over the limit", question, re.IGNORECASE)
    ):
        return canonical(
            {
                "operation": "clarify",
                "arguments": {
                    "question": f"Do you want {choice.lower()} or {changed.lower()}?"
                },
            }
        )
    if (
        choice == providers
        and failure in choices
        and re.search("fail|honou?r|at risk", question, re.IGNORECASE)
    ):
        return canonical(
            {
                "operation": "clarify",
                "arguments": {
                    "question": "Do you want the providers or the exposure if the selected provider fails?"
                },
            }
        )
    if choice in choices:
        return bind(question, choice, choices, catalogs, selected, reports)


async def group_request(question, details, model):
    """Translate simple group extracts or a permitted summary using live discovery."""
    aggregate = details.get("aggregate_contract")

    def action(plan):
        return canonical({"operation": "query", "arguments": {"plan": plan}})

    async def choose_one(description, values):
        schema = {
            "type": "object",
            "properties": {"choice": {"type": "string", "enum": [*values, "other"]}},
            "required": ["choice"],
            "additionalProperties": False,
        }
        raw = await model(
            [
                {
                    "role": "system",
                    "content": description
                    + " Choose other if no exact match or further conditions are required.",
                },
                {"role": "user", "content": question},
            ],
            schema=schema,
        )
        return json.loads(raw)["choice"]

    if aggregate:
        predicates = {
            f"{name} {key} {label}": ["eq", "$" + name, key]
            for name, codes in aggregate["dimensions"].items()
            for key, label in codes.items()
        }
        predicates["all groups"] = True
        choice = await choose_one(
            "Select the requested filter for a single sum of gross group exposure in USD. Use country for registration, region for continents, activity for industry codes. Choices are "
            + canonical(list(predicates)),
            predicates,
        )
        if choice in predicates:
            return action(
                {
                    **{k: aggregate[k] for k in ("source", "select", "measures")},
                    "where": predicates[choice],
                }
            )
        return None
    # Map a requested column only if it is available to this principal.
    available = set(details["fields"])
    patterns = {
        "party": r"\b(?:id|ids|identifier|identifiers)\b",
        "members": r"\bmember count\b",
        "gross_usd": r"\bgross\b",
        "undrawn_usd": r"\b(?:unused|undrawn)\b",
        "limit_usd": r"\blimits?\b",
        "headroom_usd": r"\bheadroom\b",
        "name": r"\bnames?\b",
    }
    requested = [
        f
        for f, pattern in patterns.items()
        if re.search(pattern, question, re.IGNORECASE)
    ]
    if not set(requested) <= available:
        return canonical(
            {
                "operation": "clarify",
                "arguments": {
                    "question": "Some requested fields are unavailable for this account."
                },
            }
        )
    modes = {
        "ascending group IDs": ["party"],
        "descending group IDs": ["-party"],
        "group records without sorting": [],
    }
    sort_help = ""
    if {"members", "party"} <= set(requested):
        sort_help = (
            " The members column is the count of companies in each group, not a request for a total. "
            "A final sort direction applies to all listed keys unless another direction is specified. "
            "The report already uses ten rows per page. This default page size is a display preference, "
            "not an additional filter or limit on which groups to return."
        )
        modes.update(
            {
                "ascending member count then ascending group IDs": ["members", "party"],
                "descending member count then ascending group IDs": [
                    "-members",
                    "party",
                ],
            }
        )
    choice = await choose_one(
        "Choose the ordering for individual worldwide group records. The projected fields are "
        + canonical(requested)
        + ". Use party for the group identifier."
        + sort_help
        + " Choose other for filters, totals, scenarios, missing fields or a different subject. Options "
        + canonical(list(modes)),
        modes,
    )
    if choice in modes and (not modes[choice] or "party" in requested):
        return action(
            {
                "source": "groups",
                "select": {f: "$" + f for f in requested},
                "order": modes[choice],
            }
        )
    return None
