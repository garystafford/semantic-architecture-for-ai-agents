"""Keep the offline ontology explorer synchronized with the semantic engine."""

import json
from pathlib import Path

from rdflib import Graph

from demo.refresh import embed, ontology


def test_embedded_ontology():
    html = (Path(__file__).resolve().parents[1] / "demo/index.html").read_text()
    snapshot = json.loads(html.split('id="snapshot">', 1)[1].split("</script>", 1)[0])
    model = snapshot["ontology"]
    assert model == ontology()
    assert model["classes"]["GroupParent"] == "LegalEntity"
    assert model["classes"]["CreditFacility"] == "FinancialInstrument"
    props = {p["name"]: p for p in model["relationships"]}
    assert props["controls"]["transitive"]
    assert props["controlsDirectly"]["parent"] == "controls"
    assert props["ownsMinorityInterestIn"]["parent"] is None
    assert props["securedBy"]["range"] == "Collateral"
    assert len(model["fields"]) == 5
    for text in model["files"].values():
        assert len(Graph().parse(data=text, format="turtle")) > 0


def test_embedded_turtle_is_safe_and_refreshable(tmp_path):
    target = tmp_path / "sample.html"
    target.write_text(
        '<script type="application/json" id="snapshot">{}</script><footer>App</footer>'
    )
    data = {"ontology": ontology(), "comment": "</script>"}
    embed(target, data)
    original = target.read_text()
    embed(target, data)
    assert original == target.read_text()
    assert original.count("</script>") == 1
    assert original.endswith("<footer>App</footer>")
