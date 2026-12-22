import json
import resource
import shutil
import time

from esi.enterprise.store import Snapshot
from hc16.contract import FIELDS, SOURCE, require
from hc16.native import Reader, root


def main():
    from hc16.native import fingerprint

    with Reader("h16pilot").open() as pilot:
        values = pilot.rows("postings", 0, False)
        col = FIELDS["postings"].index("reversal")
        require(all(type(r[col]) is str for r in values), "unexpected pilot type")
        require(
            fingerprint([(*r[:col], int(r[col]), *r[col + 1 :]) for r in values])
            == pilot.manifest["parts"]["0"]["postings"],
            "additional pilot mismatch",
        )
        (root() / "pilot-exception.json").write_text(
            json.dumps(
                {
                    "release": "h16pilot",
                    "failure": "postings reversal classified as text, expected integer",
                    "observed": pilot.audit,
                    "expected": pilot.manifest["parts"]["0"]["postings"],
                    "converted_equal": True,
                    "promoted": False,
                }
            )
        )
    name = "h16cap2"
    t = time.monotonic()
    with Reader(name).open() as db:
        counts = {k: len(db.rows(k, 0)) for k in FIELDS}
        require(counts == db.manifest["counts"], "capacity inventory")
    sizes = {}
    with Snapshot(name).open() as w:
        for s in ("core", "risk"):
            sizes[s] = sum(
                w.sql[s]
                .execute("select pg_total_relation_size(%s)", (w.prefix + k,))
                .fetchone()[0]
                for k, v in SOURCE.items()
                if v == s
            )
        with w.sql["lending"].cursor() as c:
            c.execute(
                "SELECT sum(data_length+index_length) from information_schema.tables WHERE table_schema='lending' and table_name like 'e3_h16cap2_%'"
            )
            sizes["lending"] = int(c.fetchone()[0])
        sizes["kyc"] = sum(
            w.kyc.command("collStats", w.prefix + k)["size"]
            for k, v in SOURCE.items()
            if v == "kyc"
        )
        sizes["trading"] = w.trades.query(
            "SELECT sum(bytes_on_disk) FROM system.parts WHERE database='trading' AND table LIKE 'e3_h16cap2_%'"
        ).result_rows[0][0]
    check = {
        "count": counts,
        "seconds": time.monotonic() - t,
        "bytes": sizes,
        "scale": 200,
        "maxrss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "free": shutil.disk_usage(".").free,
    }
    print(json.dumps(check), flush=True)
    (root() / "capacity.json").write_text(json.dumps(check))
    require(
        sum(sizes.values()) * 200 * 2 + 6 * 1024**3 < check["free"], "insufficient disk"
    )


if __name__ == "__main__":
    main()
