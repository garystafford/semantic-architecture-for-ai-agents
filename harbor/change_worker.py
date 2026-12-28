"""Publish replayable changes. Only projected notices are accessible to this role."""

import json
import os
import time
from pathlib import Path

import httpx

from .contract import canonical, require
from .graph import edge_context
from .native import Reader
from .operational import SYSTEMS, checkpoint, journal, location


def replace(path, data):
    pending = path.with_suffix(".next")
    with pending.open("w") as file:
        file.write(canonical(data))
        file.flush()
        os.fsync(file.fileno())
    pending.replace(path)


def publish(client, headers, name, source, reader, recover=False):
    rows = journal(reader, source, True)
    prior = checkpoint(name, source)
    generation = reader.manifest["generation"]
    require(
        prior.get("generation", generation) == generation
        and rows[: prior["pos"]] == prior["changes"],
        "restore source or replay publication",
    )
    folder = location("control")
    if not recover and prior.get("generation") and prior["pos"] == len(rows):
        return
    from .directory import match_notice, stage
    from .operational import contexts

    for row in rows[0 if recover else prior["pos"] :]:
        for _, context, a, b, c in contexts(name, row):
            client.post(
                "http://ontology:3032/assert",
                headers=headers
                | {"X-Context": context, "X-From": a, "X-To": c, "X-Relation": b},
            ).raise_for_status()
        if row["change"] == "identity" and row["values"]["party"]:
            context, a, c = match_notice(name, row)
            client.post(
                "http://ontology:3032/assert",
                headers=headers
                | {
                    "X-Context": context,
                    "X-From": a,
                    "X-To": c,
                    "X-Relation": "resolvedTo",
                },
            ).raise_for_status()
        if row["change"] in ("transfer", "resolve"):
            values = row["values"]
            context = edge_context(
                name, {"edge": row["target"], "recorded": row["recorded"]}
            )
            result = client.post(
                "http://ontology:3032/assert",
                headers=headers
                | {
                    "X-Context": context,
                    "X-From": values["holder"],
                    "X-To": values["investee"],
                    "X-Relation": "controlsDirectly",
                },
            )
            result.raise_for_status()
    # Immutable graph names and the corresponding directory changes become visible
    # together by replacing one file. An interrupted run can reinsert the same facts.
    data = {"changes": rows, "generation": generation, "pos": len(rows)}
    version = folder / f"{name}-{source}-{len(rows)}.revision"
    if not version.exists():
        replace(version, data)
    require(json.loads(version.read_text()) == data, "conflicting publication")
    stage(folder, name, source, rows, generation, headers["X-Graph-Release"])
    replace(folder / f"{name}-{source}.json", data)
    print("activated", name, source, len(rows), flush=True)


def main():
    os.umask(0o077)
    meta = json.loads(Path("/release/manifest.json").read_text())
    require(
        meta["operational"] and meta["graph"] == os.environ["GRAPH_VERSION"],
        "wrong graph",
    )
    headers = {
        "X-Publisher": Path("/run/secrets/publisher").read_text().strip(),
        "X-Graph-Release": meta["graph"],
    }
    with httpx.Client(trust_env=False, timeout=8) as client:
        verified = {}
        while True:
            for name in meta["releases"]:
                for source in SYSTEMS:
                    try:
                        with Reader(name).open({source}, "notice") as reader:
                            publish(
                                client,
                                headers,
                                name,
                                source,
                                reader,
                                time.monotonic() - verified.get((name, source), -60)
                                > 60,
                            )
                            if (
                                time.monotonic() - verified.get((name, source), -60)
                                > 60
                            ):
                                verified[(name, source)] = time.monotonic()
                    except (
                        Exception
                    ) as exc:  # noqa: BLE001 - keep healthy sources available during a source outage
                        print(
                            "withheld",
                            name,
                            source,
                            type(exc).__name__,
                            str(exc)[:128],
                            flush=True,
                        )
            time.sleep(2)


if __name__ == "__main__":
    main()
