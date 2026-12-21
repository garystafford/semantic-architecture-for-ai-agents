"""Published physical interface. Dates are ISO calendar dates, intervals inclusive.
No table stores a resolved group, scored disposition, inferred edge or model answer.
"""

from esi.enterprise.store import SOURCE as BASE, FIELDS

# Fields prefixed + are integer amounts, days, booleans (0/1), or ranks.
# Dated positions refer to the original local record. Extension identifiers come first.
EXT = {
    "events": ("kyc", "_id ownership_id event_date event_type deal_id"),
    "commercial": (
        "kyc",
        "_id party_id external_id role alias_id assessed +repayment_risk +replacement_days",
    ),
    "history": ("core", "record_id account as_of +balance_minor"),
    "flows": ("core", "flow_id cif alias_id role event_date ccy +amount_minor +usd"),
    "liquidity": ("core", "record_id cif as_of +cash_usd"),
    "terms": ("lending", "term_id line_id as_of +committed_minor"),
    "support": (
        "lending",
        "contract_id provider_id line_id valid_from valid_until +cap_usd pool_id +pool_cap_usd +priority +enforceable",
    ),
    "liens": (
        "lending",
        "lien_id pledge_id asset_ref line_id as_of +rank_no +haircut_bp +enforceable +recognized_usd",
    ),
    "security": (
        "trading",
        "claim_id asset_ref trade_id as_of +rank_no +haircut_bp +enforceable +recognized_usd",
    ),
    "limits": (
        "risk",
        "limit_id subject_id scope valid_from valid_until status +amount_usd",
    ),
    "waivers": (
        "risk",
        "waiver_id limit_id subject_id scope valid_from valid_until status effect +amount_usd",
    ),
    "buffers": ("risk", "buffer_id subject_id as_of +buffer_usd"),
    "alerts": ("risk", "alert_id subject_id limit_id breach_type event_date"),
    "coverage": (
        "risk",
        "record_id subject_id limit_id breach_type valid_from valid_until +complete",
    ),
}
SOURCE = {**BASE, **{t: s for t, (s, _) in EXT.items()}}
SYSTEMS = {
    s: [t for t, v in SOURCE.items() if v == s] for s in sorted(set(SOURCE.values()))
}
FIELDS_ALL = {t: list(fs) for t, fs in FIELDS.items()}
FIELDS_ALL.update(
    parties="_id legal_name jurisdiction registration tax_id aliases address incorporated is_parent industry kyc_review financials".split(),
    ownership="_id holder investee right stake_bp valid_from valid_until".split(),
    postings="account seq posted delta_minor".split(),
)
FIELDS_ALL.update(
    {t: [x.lstrip("+") for x in spec.split()] for t, (_, spec) in EXT.items()}
)
KEYS = {t: (v[0],) for t, v in FIELDS_ALL.items()}
KEYS.update(
    marks=("trade_id", "mark_date"),
    fx=("ccy", "rate_date"),
    postings=("account", "seq"),
)


def physical(t):
    return ("e3_phase12_" if t in EXT else "e3_phase11_") + t


TABLES = {physical(t): t for t in SOURCE}
