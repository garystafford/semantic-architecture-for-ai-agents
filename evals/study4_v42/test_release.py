import pytest
import polars as pl
from .contract import TODAY, PRIOR, Invalid
from .release import validate
from .relations import REFS
from .run import prompt


def test_bank_scope():
    assert "25,000 registered groups" in prompt("S0")
    assert "25,000 registered groups" not in prompt("S2")


@pytest.mark.parametrize(
    "defect",
    [
        "wrong_currency",
        "stale",
        "absent",
        "unrelated",
        "blocked",
        "invented",
        "stale_mark",
        "ok",
    ],
)
def test_lineage(monkeypatch, defect):
    from . import release

    monkeypatch.setattr(
        release,
        "identity",
        lambda: iter(
            [
                dict(
                    directory="counterparties",
                    local_id="c",
                    status="review" if defect == "blocked" else "matched",
                )
            ]
        ),
    )
    marks = pl.DataFrame(
        dict(
            trade_id=["t", "u"],
            cp_id=["c", "c"],
            ccy=["EUR", "USD"],
            mark_date=[PRIOR if defect == "stale_mark" else TODAY, TODAY],
        )
    )
    fx = pl.DataFrame(
        dict(
            ccy=["CAD" if defect == "wrong_currency" else "EUR", "USD"],
            rate_date=[PRIOR if defect == "stale" else TODAY, TODAY],
        )
    )
    refs = ["m#0"] + (
        [] if defect == "absent" else ["f#1" if defect == "unrelated" else "f#0"]
    )
    data = pl.DataFrame(
        {
            "key": ["invalid" if defect == "invented" else "t", "u"],
            "status": ["confirmed"] * 2,
            "amount_usd": [1, 2],
            REFS: [refs, ["m#1", "f#1", "f#0"]],
        }
    )
    tables = {"f": ("fx", fx), "m": ("marks", marks)}
    if defect == "ok":
        validate("findings", data, tables)
    else:
        with pytest.raises(Invalid):
            validate("findings", data, tables)


def test_permuted_roots():
    data = pl.DataFrame({"root_id": ["a", "b"], REFS: [["p#1"], ["p#0"]]})
    with pytest.raises(Invalid):
        validate(
            "coverage",
            data,
            {
                "p": (
                    "parties",
                    pl.DataFrame({"_id": ["a", "b"], "is_parent": [True, True]}),
                )
            },
        )


def test_unsubstantiated_group():
    party = pl.DataFrame({"_id": ["root"], "is_parent": [True]})
    data = pl.DataFrame(
        {"key": ["root"], "amount_usd": [25], "status": ["confirmed"], REFS: [["p#0"]]}
    )
    with pytest.raises(Invalid, match="unsubstantiated"):
        validate("findings", data, {"p": ("parties", party)})


def test_hidden_exception(monkeypatch):
    from . import release, exceptions

    monkeypatch.setattr(
        release,
        "identity",
        lambda: iter(
            [dict(directory="counterparties", local_id="c", status="matched")]
        ),
    )
    hidden = exceptions.propagate([("child", "parent"), ("parent", "root")], {"child"})
    assert hidden == {"child", "parent", "root"}
    monkeypatch.setattr(exceptions, "check_material", lambda s, d: {"accounts": hidden})
    tables = {
        "p": ("parties", pl.DataFrame({"_id": ["root"], "is_parent": [True]})),
        "f": ("fx", pl.DataFrame({"ccy": ["USD"], "rate_date": [TODAY]})),
        "m": (
            "marks",
            pl.DataFrame(
                {
                    "trade_id": ["t"],
                    "cp_id": ["c"],
                    "mark_date": [TODAY],
                    "ccy": ["USD"],
                }
            ),
        ),
    }
    data = pl.DataFrame(
        {
            "key": ["root"],
            "amount_usd": [25],
            "status": ["confirmed"],
            REFS: [["p#0", "f#0", "m#0"]],
        }
    )
    with pytest.raises(Invalid, match="material unresolved"):
        validate("findings", data, tables, object())
