"""Analyst-visible text is distinct from reviewer records and source code."""

from pathlib import Path
from random import Random
from evals.study4_v41.contract import (
    DIALECT,
    Denied,
    Invalid,
    Halt,
    dump,
    digest,
    filehash,
)
from .schema import SOURCE, SYSTEMS, FIELDS_ALL, physical

ROOT = Path(__file__).resolve().parents[2]
BANK = ROOT / "output/enterprise/phase11"
OUT = ROOT / "output/native/study4-v42"
ARM = "ABE"
MODEL = "gpt-6.2-sol"
TODAY = "2025-12-31"
PRIOR = "2024-12-31"
SHOCK = "2026-01-01"
DATES = (PRIOR, TODAY, SHOCK)
PROMPT = "You are a read-only Harbor Credit analyst reporting as of December 31, 2025. Investigate the question across the bank’s complete portfolio using the resources available to your role. Report amounts in USD. Return the complete findings and supporting records, a concise summary, and the cases requiring review. Separate confirmed facts, scenario assumptions, and unavailable information. State any limits on coverage. Never authorize an action.\n\nProvide a summary and complete result sets by reference. For each finding give the relevant business and source identifiers, date, decision, amounts and units, relationship or calculation evidence, applicable rule or authority when available, and any unresolved premise. Distinguish confirmed, ruled out, needs review, and outside scope. Give exclusion reasons, summarize the full population covered, and flag incomplete coverage. Preserve partial results if blocked. Report unknown amounts as unknown, never as zero."
QUESTIONS = {
    "S0": "For the assigned year-end review portfolio, identify the controlled companies and show their funded balances and undrawn commitments separately. Reconcile foreign-currency derivative valuations and applicable guarantees to group usage in USD. Report the applicable group ceiling and headroom or excess. Identify any decisions that cannot be released and the evidence required to resolve them.",
    "S1": "If Meridian Global Holdings (GB) defaulted tomorrow, which other customer groups would become financially vulnerable, directly or indirectly, and how much additional bank exposure would be at risk?\n\nFor this stress scenario, assume that all eligible external guarantees are called upon default and that any customer group whose cumulative guarantee calls exceed its available liquidity buffer subsequently defaults.\n\nReturn the starting group, groups called, newly defaulted groups by first wave, paths, contract amounts, buffer comparisons, incremental gross exposure, and exclusions. Distinguish calls, exposure at risk, and actual losses.",
    "S2": "Which lending and trading obligations rely on the same collateral, and how much protection, if any, has the bank counted more than once?\n\nReturn the asset and obligation IDs, recognized amounts by desk, eligible capacity, allocations by priority, excess counted more than once, misallocation, uncovered amounts, and gaps.",
    "S3": "Using the identities available at December 31, 2025, which 2025 acquisitions account for a new year-end group limit breach under the bank’s fixed-position comparison? How much exposure is attributable to each deal, and which qualifying breaches have no matching alert in the covered period?\n\nReturn prior and current membership, positions, limits, deal IDs and dates, counterfactual usage, deal contributions, joint effects, matched alerts, and the dates and completeness of alert coverage.",
    "S4": "Which groups exceed their consolidated credit limit even though every exposed company in the group is within its individual limit, and by how much?\n\nReturn group and entity usage, applicable limits, waiver and exemption status, excess, member IDs, unresolved cases, and reasons a candidate fails.",
    "S5": "Which otherwise separately controlled customer groups depend materially on the same buyer, supplier, or funding provider, and how much bank exposure is concentrated in each dependency?\n\nReturn group and external party, role, numerator, denominator, share, period, substitute and repayment evidence, distinct groups per cluster, gross exposure by cluster, deduplicated union, and uncertainties.",
    "S6": "Which groups rely on circular guarantees to stay within their protection-adjusted credit limits, and by how much would each exceed its limit if that protection were excluded?\n\nReturn directed edges with contract IDs, cycle evidence, independent alternatives, apparent and eligible protection, both net exposures, separate net ceilings, and excess by distinct group.",
}


class Analyst:
    sources = frozenset(SYSTEMS)
    indirect = True

    def table(self, t):
        if t not in SOURCE:
            raise Denied()


def catalog():
    return {s: {physical(t): FIELDS_ALL[t] for t in ts} for s, ts in SYSTEMS.items()}


RESULT_FORMAT = {
    "S1": (
        "Submission format: one finding per called group per wave plus the starting group at wave 0. "
        "Set key to root_id|wave (numeric wave without a prefix). Use confirmed for the starting default or new stress default, "
        "ruled_out for a call without default, review for unresolved findings, including a missing required amount. Report defaulted separately where known. Put the incremental exposure for this group in amount_usd "
        "(amount_kind gross), and include root_id, wave, contract_ids, charged_usd, cumulative_usd, buffer_usd, gross_usd for newly vulnerable groups, "
        "paths and the requested support. Put excluded or unsuccessful calls in exclusions."
    ),
    "S2": (
        "Submission format: one finding per recorded claim on each asset linked to both lending and trading. Include other assets in exclusions. Set key to asset_ref|lien_id for lending "
        "or asset_ref|claim_id for trading, using actual identifiers. Use confirmed for duplicate protection, ruled_out for none, "
        "review for unresolved findings. Put the duplicate amount for that claim in amount_usd (amount_kind protection), "
        "with asset_ref, obligation and claim identifiers, desk, recognized_usd, capacity_usd, allocated_usd, "
        "misallocated_usd, uncovered_usd and the requested support. Include exclusions separately."
    ),
}


def schedule(stage, seed=4211):
    rng = Random(seed)
    if stage == "preflight":
        return [(0, "S0", a) for a in rng.sample(ARM, 3)]
    if stage == "incremental":
        return [
            row
            for row in schedule("scored", seed)
            if row[0] == 1 and row[1] in ("S1", "S2")
        ]
    if stage != "scored":
        raise Invalid("unknown stage")
    scenarios = rng.sample(list(QUESTIONS)[1:], 6)
    blocks = []
    for i, case in enumerate(scenarios):
        arms = ARM if i < 3 else ARM[::-1]
        orders = [arms[j:] + arms[:j] for j in range(3)]
        for rep, order in enumerate(rng.sample(orders, 3), 1):
            blocks.append([(rep, case, a) for a in order])
    rng.shuffle(blocks)
    return [item for block in blocks for item in block]
