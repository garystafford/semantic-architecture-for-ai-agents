"""Shared bank documents. No task data or example queries."""

DOCUMENTS = {
    "Credit manual · group limits · 2025-12-31": """
The reporting group includes the parent and all entities under effective direct or
indirect control. Minority stakes confer no control. Effective periods include both
endpoints and a blank end is open. A directory review is unresolved. Uncertain scope
permits supported subtotals but no definitive group limit decision. Grade means the
latest rating effective on the reporting date. The active parent ceiling governs the group.
Gross credit usage comprises drawn balances, unused commitments, same-day derivative
exposures and the face value of unexpired guarantees. Each instrument counts once.
Collateral is reported separately. Excess is the positive part of usage less the ceiling.
Missing or stale marks, conflicting identities and unreconciled facilities are exceptions.
""",
    "Operations dictionary · currency and servicing": """
Source directories identify customers, borrowers, counterparties and risk subjects
locally. Servicing reference (lines.servicing_ref, accounts.loan_ref) identifies the
facility across loan and deposit systems. Borrower and customer must be the same
legal entity and the currencies must match. Drawn is the sum of closing balances
across the facility's accounts, translated as one amount. Unused is the translated
commitment less translated drawn. Monetary fields ending in _minor use hundredths
of the currency. The reporting-day usd_per_10000 field is USD per 10,000 major
currency units. The desk rounds each translated amount to whole USD, half up.
""",
}
