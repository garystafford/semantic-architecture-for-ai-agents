"""Constrained selection of common credit and account reports.

The model chooses the report. Dates, native identifiers, and units come from
the request. All calculations and permissions stay in the query service.
"""

import json
import re
from datetime import date, datetime, timedelta

from hc16.contract import canonical

REPORTS = {
    "Individual gross exposure and attribution": (
        "parties",
        "gross_usd attribution_issue",
    ),
    "Drawn exposure of a legal party": ("parties", "drawn_usd"),
    "Legal name and registration identifier": (
        "parties",
        "legal_name registration country",
    ),
    "Registration and exposure at onboarding": (
        "parties",
        "registration country gross_usd",
    ),
    "Registration headquarters and risk countries": (
        "parties",
        "country headquarters risk_country",
    ),
    "Registration country": ("parties", "country"),
    "Operating site countries": ("parties", "sites"),
    "Primary industry activity and section": ("parties", "activity section"),
    "Registered parties by country and industry": ("parties", "party activity section"),
    "Group members and individual activities": ("parties", "party activity"),
    "Population party identifiers and types": ("parties", "party kind"),
    "Ultimate controlling parent and root identifier at the requested date, with ownership issues": (
        "parties",
        "root ownership_issue attribution_issue",
    ),
    "Standalone status and own exposure": (
        "parties",
        "root descendant_count standalone gross_usd",
    ),
    "Parent alone versus consolidated exposure": ("parties", "gross_usd"),
    "Effective credit grade band and uncertainty": (
        "parties",
        "grade band grade_issue",
    ),
    "Personal limit and exposure": ("parties", "limit_usd gross_usd"),
    "Borrower IDs and legal owner resolution": (
        "borrowers",
        "borrower_id owner identity",
    ),
    "Guarantee count per borrower": ("borrowers", "borrower_id owner identity"),
    "Active facility count per borrower": ("borrowers", "borrower_id owner identity"),
    "Core customer IDs and owner resolution": ("customers", "cif owner identity"),
    "Risk subject legal owner resolution": ("subjects", "subject_id owner identity"),
    "Business appointments": ("roles", "company role"),
    "Group size and distinct descendants": ("groups", "members descendant_count"),
    "Guarantee existence across the group": ("groups", ""),
    "Guarantees by controlled descendants registered in a country": ("groups", ""),
    "Threshold number of direct subsidiaries with guarantees": ("groups", ""),
    "Every direct subsidiary has guarantees": ("groups", ""),
    "Group exposure and distinct collateral": ("groups", "gross_usd collateral_usd"),
    "Consolidated exposure unused and approved limit": (
        "groups",
        "gross_usd undrawn_usd limit_usd",
    ),
    "Group exposure and unused only for simulation": (
        "groups",
        "gross_usd undrawn_usd",
    ),
    "Signed ledger postings": (
        "postings",
        "account seq delta currency booked value_day event_type reversal",
    ),
    "Purpose recorded for an account entry by account and sequence number": (
        "postings",
        "account seq purpose",
    ),
    "Counterparty recorded for an account entry by account and sequence number": (
        "postings",
        "account seq counterparty",
    ),
    "Historical or regrouped ownership of postings": (
        "postings",
        "account seq delta currency",
    ),
    "Negative servicing movement and same currency maturity": (
        "movements",
        "currency movement_minor group_movement_minor",
    ),
    "Active facilities and maturities": ("lines", "facility maturity"),
    "Facility drawn and committed once": ("lines", "facility drawn_usd commitment_usd"),
    "Facility borrower and joint servicing attribution": (
        "lines",
        "facility borrower_id joint_owner attributed",
    ),
    "Commitments allocated to branches": (
        "allocations",
        "facility branch allocated_usd",
    ),
    "Co-borrower relationships": ("co_borrowers", "facility borrower_id role"),
    "Trade marks by valuation date": ("marks", "trade valued currency amount usd"),
    "Gross USD exposure by trade": ("trades", "trade gross_usd"),
    "Account holders shares and allocated balance": (
        "holders",
        "account cif owner share_bp allocated_balance currency",
    ),
    "Account servicing branch and balance": (
        "accounts",
        "account facility branch balance currency",
    ),
    "Account balances and dates": (
        "accounts",
        "account balance currency product opened closed",
    ),
    "Overdraft and account balance": ("accounts", "account currency balance overdraft"),
}
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
COUNTRY = {
    "Canada": "CA",
    "Brazil": "BR",
    "Germany": "DE",
    "Japan": "JP",
    "France": "FR",
    "Switzerland": "CH",
    "Australia": "AU",
    "Ireland": "IE",
    "United Kingdom": "GB",
    "United States": "US",
}


def dates(q):
    matches = list(
        re.finditer(
            r"\b(" + "|".join(MONTHS) + r") (\d{1,2})(?:,? (\d{4}))?\b",
            q,
            re.IGNORECASE,
        )
    )
    # A trailing year belongs to the preceding list of dates. A later
    # restatement clause can have its own year.
    result = []
    for i, match in enumerate(matches):
        year = next((m[3] for m in matches[i:] if m[3]), None)
        if not year:
            year = next((m[3] for m in reversed(matches[:i]) if m[3]), None)
        if not year:
            raise ValueError("Specify a year for the requested dates")
        result.append(
            date(
                int(year), MONTHS.index(match[1].title()) + 1, int(match[2])
            ).isoformat()
        )
    return result


def bind(title, question, close, subjects):
    q = question.lower()
    source, cols = REPORTS[title]
    sel = {k: "$" + k for k in cols.split()}
    p = {"source": source, "select": sel}

    def where(expr):
        p["where"] = expr if "where" not in p else ["and", p["where"], expr]

    try:
        days = dates(q)
    except ValueError:
        return None
    if re.search("restat|known (?:by |on )?[a-z]+ [0-9]", q) and days:
        p["known_at"] = days.pop()
    if "regroup" in q and days:
        p["membership_at"] = days.pop()
    code = next((c for n, c in COUNTRY.items() if n.lower() in q), None)
    if title.startswith("Registered parties"):
        if not code:
            return None
        where(["eq", "$country", code])
    if title.startswith("Group members"):
        p["subject_scope"] = "group_members"
    if title.startswith("Parent alone"):
        sel["group_gross_usd"] = ["first", "group", "g", "$g.gross_usd"]
    if source in ("borrowers", "customers", "subjects"):
        tag, key = {
            "borrowers": ("borrower", "borrower_id"),
            "customers": ("(?:customer ID|Core Banking identifier)", "cif"),
            "subjects": ("risk subject", "subject_id"),
        }[source]
        m = re.search(r"\b" + tag + r"\s+([a-zA-Z0-9_-]+)", question, re.IGNORECASE)
        if m and m[1].lower() not in (
            "identifiers",
            "identifier",
            "id",
            "ids",
            "and",
            "for",
            "has",
            "with",
            "does",
            "linked",
        ):
            where(["eq", "$" + key, m[1]])
        if "count per borrower" in title:
            rel = "sureties" if title.startswith("Guarantee") else "lines"
            sel["count"] = ["count", rel, "r", True]
    if source == "groups" and not sel:
        has = ["any", "s.sureties", "g", True]
        if title.startswith("Guarantee existence"):
            flag = ["any", "sureties", "g", True]
        elif title.startswith("Guarantees by"):
            if not code:
                return None
            flag = ["any", "descendants", "s", ["and", ["eq", "$s.country", code], has]]
        elif title.startswith("Threshold"):
            num = re.search(r"\bat least (\d+|two|three|four)\b", q)
            if not num:
                return None
            n = (
                int(num[1])
                if num[1].isdigit()
                else {"two": 2, "three": 3, "four": 4}[num[1]]
            )
            flag = ["ge", ["count", "children", "s", True, has], n]
        else:
            flag = ["eq", ["any", "children", "s", ["eq", has, False]], False]
            if "at least one" in q or "nonempty" in q:
                flag = ["and", ["any", "children", "s", True], flag]
        # A selected company can be an intermediate parent. Only a question
        # about the group should move the starting point to its ultimate parent.
        if "direct subsidiar" in q and "group" not in q:
            p["source"] = "parties"
        sel["flag"] = flag
    if "collateral_usd" in sel and "haircut" in q:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(%|percent)", q)
        if not m or float(m[1]) > 100:
            return None
        sel["stressed_collateral_usd"] = [
            "mul",
            "$collateral_usd",
            1 - float(m[1]) / 100,
        ]
    if source in ("postings", "movements"):
        m = re.search(r"\b(" + "|".join(MONTHS) + r") (20\d\d)\b", q, re.IGNORECASE)
        if not m:
            return None
        start = datetime.strptime(m[0].title(), "%B %Y").date()
        if (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(
            days=1
        ) != date.fromisoformat(close):
            return None
        p["since"] = start.isoformat()
        if "by value date" in q:
            p["date_basis"] = "value"
        if "purpose" in sel or "counterparty" in sel:
            m = re.search(r"entry (\d+) of account ([\w-]+)", question, re.IGNORECASE)
            if not m:
                return None
            where(["and", ["eq", "$account", m[2]], ["eq", "$seq", int(m[1])]])
            if any(
                (field in q) != (field in sel) for field in ("purpose", "counterparty")
            ):
                return None
        if title.startswith("Historical"):
            field = "reporting_root" if "regroup" in q else "historical_root"
            sel[field] = "$" + field
    if source == "lines" and "maturing" in q:
        if not days or "after" not in q:
            return None
        where(["and", ["gt", "$maturity", close], ["le", "$maturity", days[-1]]])
    if source == "movements":
        m = re.search(r"(?:q([1-4])|january through march) (20\d\d)", q)
        if not m:
            return None
        quarter = int(m[1] or 1)
        start = date(int(m[2]), quarter * 3 - 2, 1)
        end = date(start.year + int(quarter == 4), quarter * 3 % 12 + 1, 1)
        due = [
            "and",
            ["ge", "$f.maturity", start.isoformat()],
            ["lt", "$f.maturity", end.isoformat()],
        ]
        if "shared collateral" in q:
            due = ["and", due, ["any", "f.pledges", "p", ["eq", "$p.shared", True]]]
        where(
            [
                "and",
                ["lt", "$movement_minor", 0],
                ["any", "lines", "f", ["and", ["eq", "$f.currency", "$currency"], due]],
            ]
        )
    if source == "marks":
        if not days and "closing" not in q:
            return None
        where(["eq", "$valued", (days or [close])[0]])
        for day in days[1:]:
            p["where"] = ["or", p["where"], ["eq", "$valued", day]]
    if source == "accounts":
        if "deposit" in q:
            where(["eq", "$product", "deposit"])
        if "servicing accounts" in q:
            where(["eq", "$product", "servicing"])
    return p


def candidates(question):
    """Route the vocabulary of a request to a subject area, never to an answer."""
    q = question.casefold()
    if re.search(r"\bposting|\bentry \d+", q):
        return {"postings"}
    if re.search(r"\bmovements?\b", q):
        return {"movements", "lines"}
    if re.search(r"\btrades?\b|trading position|valuation|\bmarks?\b", q):
        return {"trades", "marks"}
    if re.search(r"account|overdrawn|holder", q) and "facility with" not in q:
        return {"accounts", "holders"}
    if re.search(
        r"core banking|customer id|risk subject|lending borrower|appointment", q
    ):
        return {"borrowers", "customers", "roles", "subjects"}
    if re.search(r"allocat|branch|co-borrower|facilit", q):
        return {"lines", "allocations", "co_borrowers"}
    if (
        "guarantee" in q
        or "collateral" in q
        or ("group" in q and ("limit" in q or "simulation" in q))
    ):
        return {"groups"}
    if re.search(r"descendant|group size", q) and "own gross" not in q:
        return {"groups"}
    return {"parties"}


# Explicit units, key types and relationships restrict compatible reports. Within
# these constraints the model selects the requested action or declines it.
def compatible(question, reports):
    q = question.casefold()

    def narrow(pattern, match):
        nonlocal reports
        if re.search(pattern, q):
            reports = {t for t in reports if re.search(match, t, re.IGNORECASE)}

    narrow(r"alias|called |matching |with identifier|named ", "legal name")
    narrow(r"risk subject", "risk subject")
    narrow(r"core banking|customer id", "core customer")
    narrow(r"lending borrower", "borrower")
    narrow(r"number of (?:its )?(?:active )?facilit", "facility count")
    narrow(r"number of guarantees", "guarantee count")
    narrow(r"joint servicing|exposure is attributed", "attribution")
    if "posting" not in q:
        narrow(r"ultimate (root|controlling)|root identifier", "root|standalone")
    narrow(r"standalone", "standalone")
    narrow(r"credit grade|investment grade", "grade")
    narrow(r"registration.+headquarters|risk countr", "risk countries")
    narrow(r"operating site", "site")
    narrow(r"registered in .+", "registered")
    narrow(r"collateral (?:value|usd)", "collateral")
    narrow(r"own gross.+group", "versus")
    narrow(r"individual.*limit|personal credit limit", "personal limit")
    narrow(r"appointment", "appointment")
    narrow(r"co-borrower", "co-borrower")
    narrow(r"\bmovement", "movement")
    narrow(r"\bmatur(?:ity|ing|ities)", "matur|movement")
    narrow(r"posted|transaction type|timestamp|by value date", "signed ledger")
    narrow(r"counterparty|purpose", "recorded for an account entry")
    narrow(r"root at booking|regrouped", "historical")
    narrow(r"allocated closing|account holder|ownership share", "holders")
    narrow(r"\bmarks?\b|valuation date", "trade marks")
    narrow(
        r"gross.+(?:trade|valuation)|(?:trade|trading).+gross",
        "gross usd exposure by trade",
    )
    narrow(r"list each legal party|each (?:entity|company).+group", "group members")
    narrow(
        r"accounts? held|deposit accounts?|accounts? of|opening date|closing account|account and closing",
        "account balances",
    )
    narrow(r"customer types", "population")
    narrow(r"guarantee obligation anywhere", "guarantee existence")
    narrow(r"country of registration", "registration country")
    narrow(r"overdrawn", "overdraft")
    narrow(r"branch", "branch")
    narrow(r"grade|onboard", "grade|onboard")
    narrow(r"drawn exposure", "drawn exposure")
    narrow(r"own gross|customer alone", "individual gross|standalone|parent alone")
    narrow(r"direct subsidiar", "direct subsidiar")
    narrow(r"at least (?:two|three|four|[2-9])", "threshold")
    narrow(r"all direct|every direct", "every direct")
    narrow(r"controlled descendant.+guarantee", "guarantees by")
    narrow(r"distinct controlled|member count", "group size")
    narrow(r"approved credit limit", "approved limit")
    return reports


async def prepare(question, close, subjects, available, model, client, release):
    """Offer the locally available reporting menu. Never send authorization data."""
    reports = {
        k
        for k, (src, _) in REPORTS.items()
        if src in available["sources"] and src in candidates(question)
    }
    if "assess" not in available["operations"]:
        reports.discard("Consolidated exposure unused and approved limit")
    if candidates(question) == {"parties"}:
        if re.search(
            "grade|exposure|limit|root|parent|standalone|onboard",
            question,
            re.IGNORECASE,
        ):
            reports = {
                t
                for t in reports
                if re.search(
                    "grade|exposure|limit|root|standalone|onboard", t, re.IGNORECASE
                )
            }
        else:
            reports = {
                t
                for t in reports
                if not re.search(
                    "grade|exposure|limit|root|standalone|onboard", t, re.IGNORECASE
                )
            }
    reports = compatible(question, reports)
    if not reports:
        return None
    if re.search(r"\bentry \d+ of account\b", question, re.IGNORECASE) and all(
        REPORTS[t][0] == "postings" for t in reports
    ):
        raw = await model(
            [
                {
                    "role": "system",
                    "content": (
                        "Identify one ledger entry. Copy the exact account ID and numeric entry (sequence) number. "
                        "Account and sequence are identifiers included in every result, even when explicitly requested. "
                        "The attribute is the payment detail requested in addition to those identifiers. "
                        "Choose purpose for the recorded purpose, or counterparty for the recorded counterparty. "
                        "A booking period filters the entry. Preserving missing information does not request an extra field. "
                        "Choose unsupported if the user asks for both details, neither detail, or another payment field."
                    ),
                },
                {"role": "user", "content": question},
            ],
            schema={
                "type": "object",
                "properties": {
                    "account": {"type": "string"},
                    "entry": {"type": "integer"},
                    "attribute": {
                        "type": "string",
                        "enum": ["purpose", "counterparty", "unsupported"],
                    },
                },
                "required": ["account", "entry", "attribute"],
                "additionalProperties": False,
            },
        )
        intent = json.loads(raw)
        title = next(
            (t for t in reports if t.split()[0].lower() == intent["attribute"]), None
        )
        reference = re.search(
            r"\bentry (\d+) of account ([\w-]+)", question, re.IGNORECASE
        )
        if (
            not title
            or not reference
            or (intent["entry"], intent["account"]) != (int(reference[1]), reference[2])
        ):
            return None
    else:
        choices = {t.split()[0].lower(): t for t in sorted(reports)}
        if len(choices) != len(reports):
            choices = {t.lower(): t for t in sorted(reports)}
        choices["other"] = "unrelated request"
        raw = await model(
            [
                {
                    "role": "system",
                    "content": "Choose the key for the most relevant report. Report fields can include more detail than requested. The service handles dates and filters. Choose other only for unrelated questions. Report keys to titles "
                    + canonical(choices),
                },
                {"role": "user", "content": question},
            ],
            schema={
                "type": "object",
                "properties": {"report": {"type": "string", "enum": list(choices)}},
                "required": ["report"],
                "additionalProperties": False,
            },
        )
        title = choices[json.loads(raw)["report"]]
        if title not in reports:
            # A date clause can overshadow the underlying request. Give the model
            # descriptive choices and retain the option to refuse an unsupported report.
            labels = sorted(reports) + ["Unsupported"]
            raw = await model(
                [
                    {
                        "role": "system",
                        "content": "Classify the financial information requested, including the user's intended scope. A reporting date or restatement applies to every report and does not require a separate report. Select the best matching report title or Unsupported.",
                    },
                    {
                        "role": "user",
                        "content": question
                        + "\nAvailable reports: "
                        + canonical(labels),
                    },
                ],
                schema={
                    "type": "object",
                    "properties": {"title": {"type": "string", "enum": labels}},
                    "required": ["title"],
                    "additionalProperties": False,
                },
            )
            title = json.loads(raw)["title"]
            if title not in reports:
                return None
    p = bind(title, question, close, subjects)
    if not p:
        return None
    p["interpretation"] = title + " · " + question
    if (
        re.search(r"customer alone|own gross|party.s own", question, re.IGNORECASE)
        and p["source"] != "parties"
    ):
        return None
    if not subjects and title.startswith("Legal name"):
        m = re.search(
            r"\b(?:alias|named|called|matching|with identifier)\s+(.+?)(?:\s+and\s+|[.?!]|$)",
            question,
            re.IGNORECASE,
        )
        if not m:
            return None
        result = await client.call(
            "find", name=release, as_of=close, kind="parties", q=m[1], limit=10
        )
        if "rows" not in result:
            return None
        if len(result["rows"]) != 1:
            return {
                "clarification": "Several records match. Select the intended record in the directory before continuing."
                if result["rows"]
                else "No visible match. Check the spelling, identifier, population and date."
            }
        p["subjects"] = [result["rows"][0]["id"]]
        p["lookup"] = result
    return p


def supports(text):
    """Allow the existing free-form planner to handle scenarios, limits and advanced analytics."""
    q = text.casefold()
    if re.search(
        r"\b(?:top|bottom|average|median|ratio|highest|lowest|largest|smallest|compare|rank|trend|breach|breaches|acquisition|exceed|reduce|fell|fewer|offsetting|desks|honor|honour|circle|circular|syndicated|available credit|total|totals|order|ordered|ascending|descending)\b",
        q,
    ):
        return False
    if "guarantee" in q and not re.search(r"obligor|obligation|lending borrower", q):
        return False
    return bool(
        re.search(
            r"\b(?:credit grade|lending borrower|risk subject|core banking|customer id|customer types|attribution|obligor|obligations?|identifiers?|alias|matching|called|root|onboarded|standalone|descendants?|registration|registered|activity|site countries|posting|postings|entry|accounts?|facilities|facility|balance|movement|mark|marks|trades?|trading position|allocations|drawn exposure|own gross|distinct collateral|collateral usd|business appointment|co-borrower|personal credit limit|simulation|undrawn commitments)\b",
            q,
        )
    )
