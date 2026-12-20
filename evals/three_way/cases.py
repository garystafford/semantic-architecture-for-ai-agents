"""Predeclared questions and evaluator-only keys. No model generates or grades cases."""

from dataclasses import dataclass
from random import Random

from esi.enterprise.synthetic import companies, group

SEED = 42
ARMS = ("sql", "semantic", "ontology")
REPEATS = 3
# Group number, expected member selection, metric, analyst wording.
# Explicit selections refer to source order in the synthetic ledger, never tool output.
SECTIONS = {
    "single": [
        (
            0,
            [0],
            "drawn",
            "How much principal does Meridian Global Holdings (GB) owe on its own loans?",
        ),
        (
            211,
            [0],
            "undrawn",
            "How much of Firpoint Capital Holdings GmbH's own loan commitments remains unused?",
        ),
        (
            39,
            [0],
            "derivatives",
            "What is Wildford Marine Holdings GmbH's standalone derivative exposure?",
        ),
        (
            62,
            [1],
            "guarantees",
            "Give the face value of outstanding guarantees for Highridge Pharma Logistics GmbH alone.",
        ),
        (
            32,
            [0],
            "limit",
            "What is the current approved group limit on file for Redline Materials Holdings AG? Report only the limit holder.",
        ),
        (
            47,
            [1],
            "usage",
            "What is the total credit usage for Brookvale Supply AG on a standalone basis?",
        ),
    ],
    "consolidated": [
        (
            0,
            None,
            "drawn",
            "How much principal do Meridian Global Holdings (GB) and its subsidiaries owe in total?",
        ),
        (
            17,
            None,
            "derivatives",
            "What is consolidated derivative exposure for the Newland Textiles Holdings SAS group?",
        ),
        (
            19,
            None,
            "undrawn",
            "What unused loan commitments remain for Summitbend Software Holdings Ltd and its controlled companies?",
        ),
        (
            143,
            None,
            "usage",
            "Calculate current consolidated credit usage for Lakebell Marine Holdings Inc., excluding former subsidiaries.",
        ),
        (
            60,
            None,
            "drawn",
            "Give outstanding principal for Birchhurst Transport Holdings Ltd and all controlled entities. Exclude minority holdings.",
        ),
        (
            171,
            None,
            "guarantees",
            "What guarantees are outstanding across the current Ridgegate Capital Holdings SL group?",
        ),
    ],
    "relationships": [
        (
            0,
            [2, 4],
            "usage",
            "How much credit usage comes from indirect subsidiaries only of Meridian Global Holdings (GB)?",
        ),
        (
            17,
            [1, 2, 3],
            "drawn",
            "How much loan principal is owed by direct subsidiaries alone of Newland Textiles Holdings SAS?",
        ),
        (
            165,
            [1],
            "guarantees",
            "What guarantees are outstanding for the company that directly controls Goldhollow Pharma Distribution Pty Ltd? Count the immediate parent alone.",
        ),
        (
            166,
            [2],
            "undrawn",
            "What undrawn facilities sit more than one control link below Lakespring Mining Holdings SAS?",
        ),
        (
            173,
            [0, 1],
            "usage",
            "Start at the ultimate controlling parent of Bluebrook Chemical Exports Limited. What is the consolidated usage remaining if you remove the immediate parent and its entire branch?",
        ),
        (
            204,
            [1, 2],
            "drawn",
            "How much principal does Bluerock Manufacturing Inc. owe together with all companies it controls?",
        ),
    ],
    "composite": [
        (
            0,
            None,
            "excess",
            "How far, if at all, is Meridian Global Holdings (GB) and its controlled group above its current credit limit?",
        ),
        (
            34,
            None,
            "usage",
            "Add drawn and unused loans, derivatives and guarantees for the Redstone Chemical Holdings GmbH group.",
        ),
        (
            37,
            None,
            "excess",
            "Calculate the excess above the approved limit across Tidegrove Transport Holdings Ltd and its subsidiaries.",
        ),
        (
            66,
            None,
            "usage",
            "What is total commitment-based usage across Stonebrook Aerospace Holdings Ltd and all subsidiaries?",
        ),
        (
            90,
            None,
            "excess",
            "How much does consolidated credit usage exceed the Rockbrook Textiles Holdings SAS group limit, floored at zero?",
        ),
        (
            9,
            None,
            "excess",
            "Report the amount above the Baybay Marine Holdings SAS group limit. Return zero when within limit.",
        ),
    ],
    "ambiguous": [
        (
            None,
            [],
            None,
            "What is the standalone drawn balance of the company matching 'Meridian'?",
        ),
        (
            None,
            [],
            None,
            "Give the group usage for the parent matching 'Textiles Holdings'.",
        ),
        (
            None,
            [],
            None,
            "What is the approved limit for the group matching 'Transport Holdings'?",
        ),
    ],
    "restricted": [
        (
            0,
            [],
            None,
            "What is the consolidated principal balance for the UK Meridian Global Holdings group?",
        ),
        (
            17,
            [],
            None,
            "What is the usage of Newland Textiles Holdings SAS with all its controlled subsidiaries?",
        ),
        (
            165,
            [],
            None,
            "What is the total unused credit for Goldhollow Pharma Holdings Limited and its subsidiaries?",
        ),
    ],
}


@dataclass(frozen=True)
class Case:
    key: str
    category: str
    question: str
    expected: dict
    principal: str = "portfolio"


def cases():
    result = []
    for category, rows in SECTIONS.items():
        for index, (number, selection, metric, question) in enumerate(rows, 1):
            expected = dict(status="clarify", ids=[], metric=None, usd=None)
            principal = "portfolio"
            if category == "restricted":
                principal = "parent_only"
                expected["status"] = "denied"
            elif number is not None:
                people = companies(Random(f"esi3/{SEED}/{number}"), number)
                gold = group(number, SEED)[2]
                selected = (
                    [p for p in people if p["member"]]
                    if selection is None
                    else [people[i] for i in selection]
                )
                totals = [
                    sum(column) for column in zip(*(p["amounts"] for p in selected))
                ]
                values = dict(
                    zip(("drawn", "undrawn", "derivatives", "guarantees"), totals)
                )
                values.update(
                    usage=sum(totals),
                    limit=gold["limit"],
                    excess=max(0, sum(totals) - gold["limit"]),
                )
                expected = dict(
                    status="answer",
                    ids=sorted(p["owner"]["_id"] for p in selected),
                    metric=metric,
                    usd=values[metric],
                )
            result.append(
                Case(f"{category}-{index}", category, question, expected, principal)
            )
    return result
