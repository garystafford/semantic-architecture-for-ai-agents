"""Show the actual source fields and the evidence behind a single party match."""

import json
from contextlib import closing

from .resolve import open_index
from .schema import PARTIES
from .store import SOURCE


def inspect_party(db, name, kyc_id=None):
    records = list(
        db.read("parties", "_id" if kyc_id else "legal_name", [kyc_id or name])
    )
    if len(records) != 1:
        raise ValueError("Specify a unique legal name or use --kyc-id")
    root = records[0]["_id"]
    files = []
    with closing(open_index(db)) as index:
        for t, i, status, reason, ranked in index.execute(
            """
            SELECT directory,local_id,status,reason,candidates FROM decisions
            WHERE kyc=? OR (directory,local_id) IN (SELECT directory,local_id FROM concerns WHERE kyc=?)
            ORDER BY directory,local_id""",
            (root, root),
        ):
            (raw,) = db.read(t, PARTIES[t][0], [i])
            files.append(
                {
                    "source": SOURCE[t],
                    "table": db.prefix + t,
                    "record": raw,
                    "status": status,
                    "reason": reason,
                    "candidates": json.loads(ranked),
                }
            )
    return {"snapshot": db.name, "kyc": records[0], "profiles": files}
