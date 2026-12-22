"""Common source integrity checks. No scenario classifications or benchmark keys."""

from .contract import TODAY, PRIOR, SHOCK, Invalid
from .schema import KEYS
from .relations import REFS
from .sources import identity

DIRECTORY = {
    "accounts": ("customers", "cif"),
    "flows": ("customers", "cif"),
    "liquidity": ("customers", "cif"),
    "lines": ("borrowers", "borrower_id"),
    "support": ("borrowers", "provider_id"),
    "sureties": ("borrowers", "obligor"),
    "marks": ("counterparties", "cp_id"),
    **{
        name: ("subjects", "subject_id")
        for name in (
            "ratings",
            "ceilings",
            "limits",
            "buffers",
            "waivers",
            "alerts",
            "coverage",
        )
    },
}
CURRENCY = {
    "accounts": "ccy",
    "lines": "currency",
    "pledges": "ccy",
    "sureties": "currency",
    "marks": "ccy",
}
IDS = {
    "kyc",
    "root_id",
    "entity_id",
    "group",
    "provider_id",
    "party_id",
    "borrower_id",
    "external_id",
    "line_id",
    "asset_ref",
    "trade_id",
    "contract_id",
    "limit_id",
    "deal_id",
    "claim_id",
    "lien_id",
    "subject_id",
    "guarantee_id",
    "account",
    "pledge_id",
    "policy_id",
    "cif",
    "holder",
    "investee",
    "_id",
    "cp_id",
    "pool_id",
    "obligor",
    "alias_id",
}


def asset_key(claim):
    """An asset/claim finding does not by itself identify a customer."""
    if claim.get("amount_kind") != "protection" or any(
        value is not None
        and any(
            token in column.lower().split("_")
            for token in (
                "root",
                "customer",
                "kyc",
                "borrower",
                "provider",
                "party",
                "counterparty",
                "group",
                "cif",
                "cp",
                "obligor",
                "entity",
                "subject",
                "parent",
                "owner",
            )
        )
        for column, value in claim.items()
    ):
        return None
    parts = str(claim.get("key", "")).split("|")
    if len(parts) != 2 or not parts[1] or parts[0] != claim.get("asset_ref"):
        return None
    return tuple(parts)


def validate(kind, frame, tables, session=None):
    if not frame.height:
        return
    decisive = kind == "findings"
    needed = set()
    if decisive:
        for t, rows in tables.values():
            if t in DIRECTORY:
                directory, col = DIRECTORY[t]
                if col not in rows.columns:
                    raise Invalid("identity column missing")
                needed.update((directory, k) for k in rows[col].unique())
    if needed:
        for item in identity():
            if item["status"] == "matched":
                needed.discard((item["directory"], item["local_id"]))
    columns = {
        h: list(
            set(data.columns)
            & (
                IDS
                | set(KEYS.get(t, ()))
                | {
                    "ccy",
                    "currency",
                    "mark_date",
                    "rate_date",
                    "is_parent",
                    "local_id",
                    "role",
                    "status",
                    "directory",
                }
            )
        )
        for h, (t, data) in tables.items()
    }
    sources = {h: (t, data.select(columns[h])) for h, (t, data) in tables.items()}
    for claim in frame.iter_rows(named=True):
        firm = claim.get("status") in ("confirmed", "ruled_out", "outside_scope")
        asset = (
            asset_key(claim)
            if decisive and firm and getattr(session, "case", None) == "S2"
            else None
        )
        linked_asset = False
        anchored = False
        ids = set()
        contributors = set()
        roots = set()
        fx = set()
        required = set()
        dated = claim.get("as_of", TODAY)
        if dated == SHOCK:
            dated = TODAY
        close = dated in (TODAY, PRIOR)
        valued = decisive and firm and claim.get("amount_usd") is not None
        for ref in claim[REFS]:
            h, i = ref.split("#")
            t, data = sources[h]
            r = data.row(int(i), named=True)
            contributors.add(t)
            if t == "parties" and r.get("is_parent"):
                roots.add(r["_id"])
            if kind == "coverage":
                if (
                    t == "parties"
                    and r.get("is_parent")
                    and r["_id"] == claim["root_id"]
                ):
                    anchored = True
                    break
                continue
            ids.update(
                str(v)
                for k, v in r.items()
                if v is not None
                and (k in IDS or k in KEYS.get(t, ()) or k == "local_id")
            )
            if asset and t in {"liens", "security"}:
                linked_asset |= (
                    r.get("asset_ref"),
                    r.get("lien_id" if t == "liens" else "claim_id"),
                ) == asset
            if (
                firm
                and decisive
                and not asset
                and t == "identity"
                and r.get("status") != "matched"
            ):
                raise Invalid("blocking identity in definite result")
            if firm and decisive and not asset and t in DIRECTORY:
                directory, col = DIRECTORY[t]
                if (directory, r[col]) in needed:
                    raise Invalid("unresolved source identity")
            if valued and t in CURRENCY:
                if not close or CURRENCY[t] not in r:
                    raise Invalid("missing valuation fields")
                d = r.get("mark_date", dated)
                if d != dated and not (
                    claim.get("prior_as_of") == PRIOR and d == PRIOR
                ):
                    raise Invalid("mark outside reporting period")
                required.add((r[CURRENCY[t]], d))
                if t in {"accounts", "lines"} and claim.get("prior_as_of") == PRIOR:
                    required.add((r[CURRENCY[t]], PRIOR))
            if t == "fx":
                fx.add((r["ccy"], r["rate_date"]))
        if kind == "coverage":
            if not anchored:
                raise Invalid("unlinked root")
            continue
        if asset and not linked_asset:
            raise Invalid(
                "asset_ref and claim key require the same native claim record"
            )
        if valued:
            if not contributors.intersection(
                set(CURRENCY)
                | {
                    "support",
                    "liens",
                    "security",
                    "flows",
                    "buffers",
                    "limits",
                    "ceilings",
                    "waivers",
                    "liquidity",
                    "terms",
                    "history",
                }
            ):
                raise Invalid("unsubstantiated amount")
            label = claim.get("amount_kind", "gross")
            if label not in {
                "gross",
                "net",
                "excess",
                "headroom",
                "call",
                "protection",
                "share",
                "limit",
                "component",
            }:
                raise Invalid("unknown unit")
            subject = claim.get("root_id") or claim.get("group")
            if subject is not None and subject not in roots:
                raise Invalid("group anchor missing")
            if (
                session is not None
                and getattr(session, "case", None) == "S0"
                and not roots
            ):
                raise Invalid("practice findings require registered group evidence")
            if roots and session is not None and not asset:
                from .exceptions import check_material

                relevant = set(contributors)
                if label in ("gross", "net", "excess", "headroom"):
                    if (
                        not contributors.intersection(
                            {"accounts", "lines", "marks", "sureties"}
                        )
                        or not fx
                    ):
                        raise Invalid("missing position evidence")
                    relevant.update({"accounts", "lines", "marks", "sureties"})
                if label in ("excess", "headroom"):
                    relevant.add("ceilings")
                dates = {claim.get("as_of", TODAY)}
                if claim.get("prior_as_of") == PRIOR:
                    dates.add(PRIOR)
                for d in dates:
                    blocked = check_material(session, d)
                    if any(roots & blocked.get(t, set()) for t in relevant):
                        raise Invalid("material unresolved identity")
        if required - fx:
            raise Invalid("missing dated currency evidence")
        if not isinstance(claim["key"], str) or not set(claim["key"].split("|")) & ids:
            raise Invalid("key lacks a contributing identifier")
        for k in IDS.intersection(claim):
            # The assumed starting default has no calling contract. A blank
            # provider here asserts no identity. All evidence checks still apply.
            if (
                k == "provider_id"
                and claim[k] == ""
                and getattr(session, "case", None) == "S1"
                and decisive
                and claim.get("wave") == 0
                and claim.get("contract_ids") in (None, "", [])
            ):
                continue
            if claim[k] is not None and str(claim[k]) not in ids:
                raise Invalid(
                    f"unlinked source identifier: {k}. Use null for an absent optional ID."
                )
