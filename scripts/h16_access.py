"""Local steward actions inside FastAPI's private state volume. Never exposed over MCP."""

import argparse
import hashlib
import os
import subprocess

from hc16.contract import canonical, require
from hc16.native import check_name, root


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["revoke", "restore", "scope"])
    p.add_argument(
        "role",
        choices=[
            "relationship",
            "analyst",
            "retail",
            "scenario",
            "combined",
            "aggregate",
            "aggregate2",
        ],
    )
    p.add_argument("--release")
    p.add_argument("roots", nargs="*")
    a = p.parse_intermixed_args()
    key = hashlib.sha256(
        (root() / "secrets" / ("user-" + a.role)).read_text().strip().encode()
    ).hexdigest()
    if a.action == "scope":
        require(
            a.role == "relationship" and a.release and a.roots,
            "provide a relationship scope",
        )
        check_name(a.release)
    payload = canonical(
        {
            "who": key,
            "action": a.action,
            "release": a.release,
            "roots": sorted(set(a.roots)),
        }
    )
    subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "harbor-validation-v16-semantic-1"
            if os.getenv("HC16_VALIDATION") == "1"
            else "harbor-v16-semantic-1",
            "python",
            "-c",
            ADMIN,
        ],
        input=payload.encode(),
        check=True,
    )


ADMIN = """
import sys,json,time,sqlite3
from pathlib import Path
from hc16.runtime import readonly
from hc16.contract import canonical,require,digest
from hc16.native import root
a=json.load(sys.stdin)
require(a['who'] in json.loads(Path('/run/secrets/grants.json').read_text()),'unknown grant')
with sqlite3.connect(root()/'jobs.sqlite') as db:
    db.execute('begin immediate')
    if a['action']=='scope':
        release=a['release']
        with readonly(Path('/release')/(release+'.sqlite')) as ix:
            for k in a['roots']:
                require(ix.execute("select 1 from directory where kind='parties' and id=?",(k,)).fetchone(),'unknown party')
        path=root()/'relationship.json'
        tmp=path.with_suffix('.new')
        tmp.write_text(canonical({release:a['roots']}))
        tmp.replace(path)
    elif a['action']=='revoke':
        db.execute('insert or ignore into revoked values(?)',(a['who'],))
    else:
        db.execute('delete from revoked where owner=?',(a['who'],))
    if a['action']!='restore':
        db.execute("update jobs set expiration=0 where owner=?",(a['who'],))
    db.execute("insert into actions values(?,?,?,?,?,?,?)",(time.time(),a['who'],'local','steward',a['action'],None,digest(a)))
"""
if __name__ == "__main__":
    main()
