"""Publish a new policy over verified, unchanged inventories and private graphs."""

import argparse
import gzip
import json
import os
import shutil
import tempfile
from pathlib import Path

from rdflib import Graph

from esi.integrity import sha
from harbor import credit_catalog as catalog
from harbor.contract import EDITIONS, FIELDS, canonical, digest, require
from scripts.verify_runtime import check_bundle


def publish(base, target, expected):
    require(sha(base / "manifest.json") == expected, "untrusted source manifest")
    meta = check_bundle(base)
    require(
        not target.exists() and target.name.startswith("credit2_"),
        "choose an unused credit2_ destination",
    )
    require(
        meta["catalog"] == digest(FIELDS)
        and meta["editions"] == EDITIONS
        and meta["credit_releases"],
        "incompatible baseline",
    )
    for name in meta["credit_releases"]:
        require(
            json.loads((base / (name + ".json")).read_text())["credit"]
            == catalog.INVENTORY,
            "incompatible inventory",
        )
    definitions = Graph()
    for path in ("esi/finance.ttl", "esi/fibo.ttl", "harbor/analytics.ttl"):
        definitions.parse(Path(__file__).resolve().parents[1] / path, format="turtle")
    from scripts.credit_shapes import validate_definitions

    catalog.definitions(definitions)
    validate_definitions(definitions)
    # Changing source bindings, reference partitions or control contexts requires full publication.
    original = meta.get("knowledge")
    require(
        meta.get("cover_version") == catalog.COVER_VERSION
        and original
        and "restricted.json" in original,
        "full publication required",
    )
    require(
        all(
            original[f] == catalog.KNOWLEDGE[f]
            for f in ("bindings.json", "reference.json", "bank.ttl", "terms.ttl")
        )
        and json.loads(original["restricted.json"])["resolution"]
        == json.loads(catalog.KNOWLEDGE["restricted.json"])["resolution"]
        and all(
            json.loads(original["policy.json"])["rules"][s] == catalog.RULES["rules"][s]
            for s in ("identity", "control")
        )
        and json.loads(original["policy.json"])["control"] == catalog.RULES["control"],
        "full publication required",
    )
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp) / target.name
        folder.mkdir()
        for name in meta["releases"]:
            for ext in (".sqlite", ".json"):
                shutil.copyfile(base / (name + ext), folder / (name + ext))
        suffix = b" <urn:hc16:ontology> ."
        with (
            gzip.open(base / "graph.nq.gz", "rb") as src,
            (folder / "graph.nq.gz").open("wb") as file,
            gzip.GzipFile(fileobj=file, mode="wb", compresslevel=2, mtime=0) as dest,
        ):
            for row in src:
                if not row.rstrip().endswith(suffix):
                    dest.write(row)
            for line in sorted(definitions.serialize(format="nt").splitlines()):
                if line:
                    dest.write(line.rsplit(" .", 1)[0].encode() + suffix + b"\n")
        meta.update(
            bundle=target.name,
            knowledge=catalog.KNOWLEDGE,
            credit_catalog=catalog.VERSION,
            graph=sha(folder / "graph.nq.gz"),
        )
        (folder / "manifest.json").write_text(canonical(meta))
        check_bundle(folder)
        require(sha(base / "manifest.json") == expected, "source changed")
        folder.rename(target)
    return sha(target / "manifest.json")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("expected", help="trusted source manifest SHA-256")
    args = parser.parse_args()
    print(publish(**vars(args)))
