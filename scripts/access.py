"""Steward commands used by the isolated access-control regression only."""

ADMIN = """
import sys,json,time,sqlite3
from pathlib import Path
from harbor.runtime import readonly
from harbor.contract import canonical,require,digest
from harbor.native import root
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
