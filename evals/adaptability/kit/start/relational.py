"""Shared relational control service. No graph projection."""

from contextlib import closing
import sqlite3
from service import DAY


class Domain:
    categories = """case when start>:day or (finish<>'' and finish<:day) then 'inactive'
        when kind='control' then 'control' else 'other' end"""
    sql = "select ref, {categories} as state from edges"

    def __init__(self, rows, policy, cut):
        self.policy = policy
        visible = {r["ref"]: r for r in rows if r["seen"] <= cut}
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(
                "create table edges(parent,child,kind,start,finish,ref primary key,assertion,seen,policy)"
            )
            db.executemany(
                "insert into edges values (:parent,:child,:kind,:start,:end,:ref,:key,:seen,:policy)",
                visible.values(),
            )
            query = self.sql.format(categories=self.categories)
            labels = db.execute(query, dict(day=DAY, policy=policy, cut=cut)).fetchall()
            self.classified = [(visible[ref], state) for ref, state in labels]
            db.execute("create table claims(ref primary key,state)")
            db.executemany("insert into claims values (?,?)", labels)
            paths = db.execute("""with recursive reach(a,b) as (
                  select parent,child from edges join claims using(ref) where state='control'
                  union select reach.a,e.child from reach join edges e on reach.b=e.parent
                  join claims c on e.ref=c.ref where c.state='control')
                  select a,b from reach""").fetchall()
            self.paths = set(paths)

    def resolve(self, root):
        members = {root} | {b for a, b in self.paths if a == root}
        return members, set()

    def weight(self):
        return (1, 1)
