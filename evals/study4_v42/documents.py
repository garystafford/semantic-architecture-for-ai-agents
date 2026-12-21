"""Only role-approved business text. No crawling, attachments, code, or links."""

import re
from .contract import digest, Invalid

# Static, reviewed display copy. New vocabulary is simulated business metadata.
DOCS = {
    "group-usage": (
        "Credit risk",
        "How group limit usage works",
        "Count drawn balances and 100% of undrawn commitments. Undrawn equals the facility commitment less its drawn balance. Add positive derivative exposures as reported and separate guarantee obligations at face value.",
    ),
    "guarantees": (
        "Credit risk",
        "Guarantee assumption",
        "We assume the bank issued each guarantee on behalf of a group company for a separate obligation. The source identifies the obligor. Verify the issuer, applicant, beneficiary and underlying obligation before relying on this assumption. Guarantees received would require a separate credit protection assessment.",
    ),
    "scope": (
        "Credit risk",
        "Scope and limits",
        "The calculation uses recorded control and matched records. Economic interdependence and other tests for connected counterparties are outside this review. No credit conversion factors, netting or collateral deductions apply. Regulatory exposure at default and expected credit loss require separate calculations.",
    ),
    "review": (
        "Credit risk",
        "Review and approval",
        "Credit Risk reviews the excess under the bank’s policy. The delegated credit authority decides on exceptions. Record the scope and expiry of any approval.",
    ),
    "group": (
        "Credit risk",
        "Group limit",
        "The limit covers the parent and all controlled subsidiaries.",
    ),
    "accounts": (
        "Finance",
        "Account notice",
        "USD rounding is allocated across accounts at the facility level.",
    ),
    "collateral": (
        "Secured lending",
        "Collateral notice",
        "Count this appraisal once per collateral ID across companies.",
    ),
    "directory": (
        "KYC",
        "Business dictionary — customers and rights",
        "The holder holds the recorded right in the investee. Control and minority interests are separate rights. Dates include the stated end date. An empty end date is open-ended. Parent status identifies a registered root. Each business system assigns its own customer identifiers. An identity concern identifies a possible match requiring review.",
    ),
    "amounts": (
        "Finance",
        "Business dictionary — positions and currencies",
        "Amounts in minor units are hundredths of the stated currency. FX quotes are USD per 10,000 currency units. Account loan references and facility servicing references identify the serviced agreement. A credit line has one borrower. A trade can have marks on several valuation dates. Historical account balances and facility commitments carry a reporting date.",
    ),
    "support": (
        "Lending",
        "Product terms — protection received",
        "The provider is a lending customer guaranteeing the covered line. Each contract has an effective interval, enforceability status and maximum USD amount. A pool identifies a shared maximum. Lower priority numbers have seniority. An issued surety is recorded separately from protection received.",
    ),
    "security": (
        "Secured lending",
        "Product terms — secured claims",
        "Asset references identify the same underlying property across desks. A recorded lien relates a pledge to a lending line. A trading security claim identifies a trade. Rank one is most senior. Haircuts are in basis points. Recognition is the amount each desk has recorded as protection.",
    ),
    "mandates": (
        "Credit risk",
        "Business dictionary — approvals",
        "Ceilings are approved for the group. Individual and protection-adjusted net limits have separate scopes. An unlimited approval has no finite maximum. Exempt status waives the specified test. An approved replacement changes the referenced limit for its stated scope and dates. An alert records an event. Coverage states whether records are complete for an interval. A buffer is the amount available for liquidity calls.",
    ),
    "relations": (
        "KYC",
        "Business dictionary — commercial relationships",
        "A customer may report an external business partner under a local alias. Buyer and supplier entries describe receipts and payments. Funding is outstanding funding. An assessment records repayment risk and days to a viable replacement. Missing assessments have no reliable value. A purchase, a reorganization and a disposal are distinct ownership events.",
    ),
}


def documents():
    return [
        dict(
            id=k,
            owner=o,
            title=t,
            text=v,
            version="4-analyst",
            as_of="2025-12-31",
            origin="display" if i < 7 else "simulated",
            role="credit analyst",
            sha256=digest([k, o, t, v]),
        )
        for i, (k, (o, t, v)) in enumerate(DOCS.items())
    ]


def search(query):
    if not isinstance(query, str) or len(query) > 500:
        raise Invalid("search text required")
    tokens = set(re.findall(r"\w+", query.lower()))

    def score(d):
        return len(
            tokens & set(re.findall(r"\w+", (d["title"] + " " + d["text"]).lower()))
        )

    return sorted(
        (d for d in documents() if not tokens or score(d)),
        key=lambda d: (-score(d), d["id"]),
    )
