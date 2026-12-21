"""Shared 3.2-S2 answer contract. No domain knowledge, model output repairs, or key access."""

INSTRUCTIONS = """
Return one JSON object. For an unrestricted response include all fields:
status (answered, clarify, partial or unavailable), answer (text), entities (unique KYC party
IDs), instruments (unique source IDs of contributing instruments), evidence (source row
and identity references), values (named results with units), limit_decision (null, within
or exceeded), inferences (proof IDs). Each ID field is an array of strings. Use [] if empty.
Use bare IDs for entities and instruments. For a group usage total include the facility,
trade and guarantee IDs in instruments. Cite supporting accounts separately in evidence.
Put source rows (table:key[:date]) and identity references only in evidence. Use the exact
references returned by tools. Inferences is reserved exclusively for proof IDs returned
in a tool's inferences list in this conversation. If none were returned or used, set
inferences to []. Never put a source row, identity reference or your own deduction in
inferences. For each cited proof, include all its supporting row references in evidence.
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
