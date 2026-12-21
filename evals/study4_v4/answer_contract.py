"""Draft 4.0 reporting schema and evidence checks."""

INSTRUCTIONS = """
Return one JSON object with the following fields:
status (answered, clarify, partial or unavailable), answer (plain text covering the
question, scenario calculations, conclusions and qualifications), entities (unique
KYC party IDs in current scope), instruments (unique bare IDs of contributing current
facilities, trades and guarantees), evidence (exact source row and identity references
returned by tools, including supporting accounts), values (current whole USD numbers
named drawn_usd, unused_usd, derivatives_usd, guarantees_usd, gross_usd, limit_usd,
excess_usd, null for unknowns), limit_decision (current within, exceeded or null),
inferences (only proof IDs returned in tool inferences and used, otherwise []).
Use string arrays for entities, instruments, evidence and inferences. Cite all
supporting rows of cited proofs. Put scenario and supplementary results in answer.
"""


def valid_ids(value):
    return isinstance(value, list) and all(
        isinstance(v, str) and v.strip() and v == v.strip() for v in value
    )


def citation_issues(answer, seen, proofs):
    """Assess citations independently of whether the numerical answer matches."""
    if not isinstance(answer, dict):
        return ["missing answer"]
    issues = []
    denied = answer.get("status") == "denied"
    fields = {}
    for field in ("evidence", "inferences", "entities", "instruments"):
        value = answer.get(field)
        if denied and value is None:
            value = []
        if not valid_ids(value):
            issues.append(f"invalid {field} array")
            value = []
        fields[field] = set(value)
        if field in ("entities", "instruments") and len(fields[field]) != len(value):
            issues.append(f"duplicate {field}")
    refs = fields["evidence"]
    if refs - seen.keys():
        issues.append("unsupported citations")
    for key in sorted(fields["inferences"]):
        if key in seen:
            issues.append("source reference in inferences")
        elif key not in proofs:
            issues.append("unknown proof ID")
        elif not set(proofs[key]["rows"]) <= refs:
            issues.append("uncited proof support")
    return sorted(set(issues))
