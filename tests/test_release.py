"""Keep the current release's public evidence and documentation usable."""

import csv
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_regression_coverage():
    with (ROOT / "docs/regression-results.csv").open() as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == len({row["Scenario"] for row in rows}) == 231
    assert Counter(r["AI used"] for r in rows) == {"yes": 204, "no": 27}
    for channel in ("REST", "MCP"):
        assert Counter(r[channel] for r in rows) == {
            "matched": 166,
            "clarified": 4,
            "withheld": 2,
            "browser passed": 32,
            "bad data rejected": 21,
            "access blocked": 6,
        }
        assert Counter(r["Full portfolio " + channel] for r in rows) == {
            "matched": 149,
            "clarified": 2,
            "": 80,
        }


def test_local_documentation_links():
    pages = list(ROOT.glob("*.md")) + list((ROOT / "docs").glob("*.md"))
    pages.append(ROOT / "ontology/README.md")
    for page in pages:
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if "://" in link:
                continue
            path, _, anchor = link.partition("#")
            target = page.parent / path if path else page
            assert target.is_file(), (page.name, link)
            if re.fullmatch(r"L\d+", anchor):
                assert 0 < int(anchor[1:]) <= len(target.read_text().splitlines()), link
            elif anchor:
                headings = re.findall(r"^#+ (.*)$", target.read_text(), re.MULTILINE)
                slugs = {
                    re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                    for h in headings
                }
                assert anchor in slugs, (page.name, link)
