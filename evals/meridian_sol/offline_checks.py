"""Negative controls on copies of the public demonstration. No network calls."""

from copy import deepcopy
import pytest
from reconcile import D, F, read, validate_values, verify, provenance, recover


def test_complete():
    a, b, e = verify()["rerun"]
    assert all(all(row["corrected_checks"].values()) for row in (a, b))
    assert all(not row["strict_original"]["values"] for row in (a, b, e))
    assert [k for k, v in e["corrected_checks"].items() if not v] == ["instruments"]
    assert e["preflight_gaps"] == ["ontology inspection"]
    assert (
        len(e["extra_instruments"]) == 2
        and e["extra_instruments"] == e["additional_cited_pledges"]
    )
    assert len(e["cited_indirect"]) == 2 and not e["missing_instruments"]


@pytest.mark.parametrize(
    "bad",
    [
        "wrong_total",
        "missing_total",
        "unknown",
        "pledge",
        "rating",
        "unknown_party",
        "stale",
        "wrong_detail",
        "ambiguous",
        "wrong_commitment",
    ],
)
def test_reject(bad):
    key = read(D / "independent/reference.json")
    events = recover(F / "0000.jsonl")
    seen, _, _ = provenance(events)
    answer = events[-1]["answer"]
    values = deepcopy(answer["values"])
    refs = set(answer["evidence"])
    label = next(iter(values["by_entity"]))
    detail = values["by_entity"][label]
    assert not validate_values(values, key, refs, seen)
    if bad == "wrong_total":
        values["gross_usd"] += 1
    if bad == "missing_total":
        del values["gross_usd"]
    if bad == "unknown":
        values["mystery_usd"] = 20
    if bad == "pledge":
        refs.remove(next(r for r in refs if r.startswith("pledges:")))
    if bad == "rating":
        detail["rating"] = "unknown"
    if bad == "unknown_party":
        values["by_entity"]["Unknown"] = detail
    if bad == "stale":
        values["as_of"] = "1900-01-01"
    if bad == "wrong_detail":
        detail["gross_usd"] += 1
    if bad == "wrong_commitment":
        values["committed_usd"] += 1
    if bad == "ambiguous":
        p, q = list(key["entities"])[:2]
        key["facts"]["parties:" + q] = dict(key["facts"]["parties:" + p])
    assert validate_values(values, key, refs, seen)
