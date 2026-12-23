"""Harbor 2.0 source contract and versioned path bindings. No customer facts."""

from pathlib import Path

from .contract import digest, require

# Source names, natural identifiers, qualified fields. No shared customer key.
SCHEMA = {
    "liabilities": ("lending", "assignment obligation borrower_id basis"),
    "appraisals": ("lending", "event asset pledge currency valued amount"),
    "guarantee_register2": ("lending", "event agreement trigger"),
    "dependencies": (
        "kyc",
        "event dependent supplier basis numerator denominator replaceable",
    ),
    "servicing": ("core", "allocation account obligation weight_bp"),
    "obligations": (
        "lending",
        "obligation facility borrower_id creditor liability pool",
    ),
    "participations": (
        "lending",
        "event facility lender component share_bp retained_bp recourse",
    ),
    "uses": ("lending", "event pool instrument purpose currency amount"),
    "roles_on_contract": ("lending", "assignment agreement participant role"),
    "coverages": (
        "lending",
        "coverage agreement obligation cap_id component percent_bp priority",
    ),
    "caps": ("lending", "cap_id currency amount direction trigger"),
    "cap_events": ("lending", "event cap_id action amount"),
    "interests": (
        "lending",
        "interest obligation asset pledge pledgor priority currency ceiling",
    ),
    "trade_terms": (
        "trading",
        "event trade master netting margin bank jurisdiction notional currency",
    ),
    "margin_state": (
        "trading",
        "event netting asset currency variation initial disputed",
    ),
    "fair_values": ("trading", "event trade valued currency signed"),
    "perimeters": (
        "risk",
        "membership scope_id subject_id member_id mode authority decision review_due",
    ),
    "credit_limits": (
        "risk",
        "decision_id scope_id parent_limit basis currency cap waiver_until authority",
    ),
    "opinions": (
        "risk",
        "opinion agreement basis jurisdiction eligible haircut_bp expires",
    ),
    "risk_runs": (
        "risk",
        "run netting bank input_version model horizon confidence scenario currency amount decision replaces",
    ),
}
TIME = ["valid_from", "valid_until", "recorded"]
FIELDS = {t: fields.split() + TIME for t, (_, fields) in SCHEMA.items()}
SOURCE = {t: s for t, (s, _) in SCHEMA.items()}
NUMBERS = {
    "numerator",
    "denominator",
    "replaceable",
    "weight_bp",
    "share_bp",
    "retained_bp",
    "recourse",
    "amount",
    "percent_bp",
    "priority",
    "ceiling",
    "notional",
    "variation",
    "initial",
    "disputed",
    "signed",
    "cap",
    "eligible",
    "haircut_bp",
    "horizon",
    "confidence",
}
# Each graph binding below is a versioned record, not a binary party shortcut.
# These are the fields that may be materialized. All amounts stay native.
PATHS = {
    "liabilities": (
        "LiabilityAssignment",
        "obligation:Obligation borrower_id:BorrowerRecord basis:LiabilityBasis",
    ),
    "appraisals": ("AssetValuation", "asset:Asset pledge:Pledge"),
    "guarantee_register2": (
        "GuaranteeRegistration",
        "agreement:Guarantee trigger:DefaultTrigger",
    ),
    "cap_events": ("CapEvent", "cap_id:SharedCap"),
    "risk_runs": ("ExposureRun", "netting:NettingSet bank:BankEntity"),
    "fair_values": ("TradeValuation", "trade:Trade"),
    "dependencies": ("EconomicDependency", "dependent:Party supplier:Party"),
    "servicing": ("ServicingAllocation", "account:Account obligation:Obligation"),
    "obligations": (
        "Obligation",
        "facility:CreditFacility borrower_id:BorrowerRecord creditor:BankEntity pool:CapacityPool",
    ),
    "participations": ("Participation", "facility:CreditFacility lender:BankEntity"),
    "uses": ("CapacityUse", "pool:CapacityPool instrument:Undertaking"),
    "roles_on_contract": (
        "RoleAssignment",
        "agreement:Guarantee participant:Participant role:ContractRole",
    ),
    "coverages": (
        "Coverage",
        "agreement:Guarantee obligation:Obligation cap_id:SharedCap",
    ),
    "caps": ("SharedCap", "direction:Direction"),
    "interests": (
        "SecurityInterest",
        "asset:Asset obligation:Obligation pledge:Pledge pledgor:BorrowerRecord",
    ),
    "trade_terms": (
        "TradeAgreement",
        "trade:Trade master:MasterAgreement netting:NettingSet margin:MarginAgreement bank:BankEntity",
    ),
    "margin_state": ("MarginState", "netting:NettingSet asset:Asset"),
    "perimeters": (
        "Membership",
        "scope_id:CreditGroup subject_id:RiskSubject member_id:RiskSubject mode:MembershipRule",
    ),
    "credit_limits": (
        "LimitDecision",
        "scope_id:CreditGroup parent_limit:LimitDecision",
    ),
    "opinions": ("LegalOpinion", "agreement:Agreement"),
}
VIEWS = {
    "asset_claims": "asset currency valuation_minor claims obligations lending trading allocated_minor status",
    "guarantee_network": "agreement provider provider_id country subsidiary parent borrower borrower_id obligation currency remaining_minor trigger cycle status",
    "business_dependencies": "dependent supplier basis numerator denominator concentration_pct replaceable common_control connected status",
    "facility_capacity": "facility borrower party company currency commitment_minor drawn_minor reserved_minor available_minor excess_minor bank_share_minor retained_minor bank_drawn_minor bank_reserved_minor syndicated status",
    "credit_obligations": "obligation facility borrower party company co_borrowers creditor liability currency principal_minor bank_principal_minor status",
    "protection": "agreement provider beneficiary direction cap_id currency covered_minor remaining_minor contractual_minor security_minor recognized_minor residual_minor obligations borrowers status",
    "group_decisions": "decision_id scope_id parent company mode parent_limit members currency cap_minor observed_minor excess_minor headroom_minor prior_members_minor membership_effect_minor discrepancy escalation status",
    "counterparty_risk": "netting master counterparty company trade_count currency positive_minor signed_minor offset_minor netted_minor variation_minor future_minor horizon confidence model status",
    "credit_links": "source record relationship target target_id valid_from valid_until recorded",
}
POLICY = Path(__file__).with_name("credit_policy.ttl").read_text()
VERSION = digest([SCHEMA, PATHS, VIEWS, TIME, sorted(NUMBERS), POLICY, "credit-2.1"])
BASE = "urn:harbor:credit:"


def expanded(name):
    return name.startswith("h16v5")


def bindings():
    """One predicate per role and domain. Keys are source-owned and never public."""
    for source, (kind, columns) in PATHS.items():
        for spec in columns.split():
            column, target = spec.split(":")
            yield source, kind, column, target, BASE + kind + "." + column


def links(table, rows):
    from urllib.parse import quote

    key = FIELDS[table][0]
    paths = [(kind, c, target, p) for t, kind, c, target, p in bindings() if t == table]
    for row in rows:
        for kind, col, target, predicate in paths:
            require(row[col] or col == "parent_limit", "missing relationship endpoint")
            if not row[col]:
                continue
            # Time belongs to the assignment. Revisions remain independently readable.
            version = "/".join(quote(row[f], safe="") for f in [key, *TIME])
            yield (
                BASE + kind + "/" + version,
                predicate,
                BASE + target + "/" + quote(row[col], safe=""),
            )


def definitions(g):
    from rdflib import Literal, URIRef
    from rdflib.namespace import OWL, RDF, RDFS

    g.parse(data=POLICY, format="turtle")
    for table, kind, column, target, p in bindings():
        subject = URIRef(BASE + kind)
        obj = URIRef(BASE + target)
        prop = URIRef(p)
        for node in (subject, obj):
            g.add((node, RDF.type, OWL.Class))
        g.add((prop, RDF.type, OWL.ObjectProperty))
        g.add((prop, RDFS.domain, subject))
        g.add((prop, RDFS.range, obj))
        g.add((prop, RDFS.label, Literal(column.replace("_", " "))))
    for name, description in {
        "Guarantee": "An undertaking with its own provider, beneficiary and obligations.",
        "Obligation": "A single credit claim under a facility. Count once across borrowers.",
        "CapacityUse": "A reservation against a pool or a separately issued instrument.",
        "SharedCap": "One ceiling for the covered claims under an agreement.",
        "EconomicDependency": "Reliance on a supplier or funding source, subject to assessment.",
        "CreditGroup": "A dated control, named or approved connected population.",
        "SecurityInterest": "One claim against an identified asset for a specific obligation.",
        "TradeAgreement": "The contractual context of a trade at a reporting date.",
        "Participation": "A lender's contractual and retained shares for a component.",
        "NettingSet": "A set of trades subject to a separate legal decision on offsets.",
    }.items():
        g.add((URIRef(BASE + name), RDFS.comment, Literal(description)))
    for name, base in [
        ("CreditFacility", "CreditFacility"),
        ("Guarantee", "Guarantee"),
    ]:
        g.add(
            (
                URIRef(BASE + name),
                RDFS.subClassOf,
                URIRef("https://example.org/esi/finance#" + base),
            )
        )
    g.add((URIRef(BASE + "model"), RDF.type, OWL.Ontology))
    g.add((URIRef(BASE + "model"), OWL.versionInfo, Literal(VERSION)))


def policy_terms():
    from rdflib import Graph, URIRef

    expected = Graph().parse(data=POLICY, format="turtle")
    subject = BASE + "policy"
    rules = {
        str(p).removeprefix(BASE): str(o)
        for p, o in expected.predicate_objects(URIRef(subject))
        if str(p).startswith(BASE)
    }
    return rules


def read_policy(graph):
    subject = BASE + "policy"
    rules = policy_terms()
    rows = graph.run(f"""SELECT ?s ?r ?o WHERE {{ GRAPH <urn:hc16:ontology> {{
      VALUES ?s {{ <{subject}> }}
      ?s ?r ?o . FILTER(STRSTARTS(STR(?r), "{BASE}"))
    }} }}""")
    active = {p.removeprefix(BASE): v for s, p, v in rows if s == subject}
    require(
        active == rules and len(rows) == len(active),
        "missing or conflicting policy edition",
    )
    return active
