"""Additive changes over an immutable ER0 decision index."""

from .model import likelihood


def eligible(reason, ranked):
    if len(ranked) != 1 or reason in {"ambiguous", "contradictory_evidence"}:
        return False
    best = ranked[0]
    signals = set(best["signals"])
    return (
        not best["conflicts"]
        and bool(
            signals & {"name_or_alias", "near_name", "possible_rename", "truncated"}
        )
        and bool(signals & {"city", "postal", "incorporation"})
    )


def promote(stage, reviews, already, feeds, model, neighbors, anchors):
    out = {}
    for key, (reason, ranked) in reviews.items():
        if key in already or not eligible(reason, ranked):
            continue
        k = ranked[0]["kyc"]
        signals = set(ranked[0]["signals"])
        proofs = feeds.get(key, {})
        if stage == 1:
            if proofs.get("certificate") == k:
                out[key] = (k, "registry_certificate")
            continue
        if any(other != k for other in proofs.values()):
            continue
        if stage == 2:
            if proofs.get("onboarding") == k:
                out[key] = (k, "active_prior_verification")
        elif stage == 3:
            if not {"incorporation", "city"} <= signals:
                continue
            ratio = likelihood(model, signals)
            if ratio >= model["minimum_ratio"]:
                out[key] = (k, f"likelihood_ratio={ratio:.4g}")
        elif stage == 4:
            # A local loan account and its borrower can corroborate each other.
            # No inference across shared collateral, control, or other inferred links.
            peers = neighbors.get(key, set())
            if (
                {"name_or_alias", "city"} <= signals
                and peers
                and {anchors.get(other) for other in peers} == {k}
            ):
                out[key] = (k, "contract:" + ",".join(sorted(i for _, i in peers)))
    return out
