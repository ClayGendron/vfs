"""A dirty bit covers live rows. A deleted parent needs a second, durable signal until the old slot retires.

Use only in an empty disposable database. Exercise SQLite with and without FK enforcement.
"""

from __future__ import annotations

import json
import sys
from contextlib import closing

from leaf import Store


def setup(db):
    db.sql("create table item(id integer primary key,path text,owner_id int,level int,rev int,dirty int,gone int)")
    db.sql("create index dirt on item(id) where dirty=1")
    db.sql("create table cover(slot integer primary key,alive int references item(id) on delete set null)")
    db.sql("create unique index parent_key on cover(alive)")
    db.sql("create index holes on cover(slot) where alive is null")
    db.sql("begin")
    for start in range(0, 10000, 100):
        values = ",".join(f"({i},'/v/{i}',12,0,1,0,0)" for i in range(start + 1, start + 101))
        db.sql("insert into item values " + values)
    db.sql("insert into cover select id,id from item")
    db.sql("commit")


def invalid(db):
    rows = db.sql("select id from item where dirty=1 union all select slot from cover where alive is null")
    return {i for (i,) in rows}


def scenario(db, enabled):
    if not db.pg:
        db.sql(f"pragma foreign_keys={int(enabled)}")
        assert db.one("pragma foreign_keys") == int(enabled)
    db.sql("begin")
    db.calls = 0
    affected = 0
    # A move, a label, an owner change and a logical delete. A write already changes every row in these ranges.
    for j, assignment in enumerate(("path='/other/'||id", "level=2", "owner_id=22", "gone=1")):
        result = db.sql(f"update item set {assignment},dirty=1,rev=rev+1 where id>? and id<=?", 100 * j, 100 * (j + 1))
        affected += result.rowcount
    assert db.calls == 4 and affected == 400
    assert invalid(db) == set(range(1, 401))
    # No publication between soft and hard deletion. An invalidation cannot rely on finding a deleted row.
    old = db.one("select rev from item where id=1")
    db.sql("update item set gone=1,rev=rev+1,dirty=1 where id=1")
    db.sql("update item set gone=0,rev=rev+1,dirty=1 where id=1")
    stale = db.sql("update item set dirty=0 where id=1 and rev=?", old).rowcount
    assert stale == 0
    before = db.db.total_changes if not db.pg else 0
    n = db.sql("delete from item where gone=1").rowcount
    sql_changes = db.db.total_changes - before if not db.pg else None
    cleared = db.one("select count(*) from cover where alive is null")
    marked = invalid(db)
    expected = set(range(1, 401 if enabled else 301))
    assert n == 100 and marked == expected
    assert cleared == (100 if enabled else 0)
    db.sql("rollback")
    assert invalid(db) == set()
    assert db.one("select count(*) from item") == 10000
    print(
        json.dumps(
            dict(
                engine="pg" if db.pg else "sqlite",
                foreign_keys=enabled,
                changed=affected,
                original_calls=4,
                marked=len(marked),
                purged=n,
                holes=cleared,
                sqlite_total_changes=sql_changes,
                stale=stale,
            )
        )
    )


if __name__ == "__main__":
    with closing(Store(sys.argv[1])) as target:
        setup(target)
        if not target.pg:
            scenario(target, False)
        scenario(target, True)
