"""Test a separate membership revision on real VFS assignments in disposable, pre-populated stores."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import Counter

from sqlalchemy import event, text
from stores import SYSTEM, must, store, write
from tests.support.statements import is_statistics_statement

from vfs.paths import Path
from vfs.storage import ResolvedPair

ASSIGNMENT = re.compile(r"(?:^|,\s*)(?:owner_id|path|everyone_level|deleted_at)\s*=", re.I)
UPDATE = re.compile(r"^(UPDATE (?:\w+\.)?vfs_entries SET )(.+?)( WHERE | FROM |$)", re.I | re.S)
COUNT = 500


async def exercise(engine, mark):
    async with store(engine) as s:
        await write(s, {f"/d/a/sub/f{i}.txt": f"record {i}" for i in range(COUNT)})
        await must(s.rebuild())
        db = s._host.engine
        table = s._host.tables.entry.fullname
        writer = db.execution_options(vfs_writer=True)
        if mark:
            async with writer.begin() as c:
                await c.exec_driver_sql(f"alter table {table} add column member_generation bigint not null default 0")
                await c.exec_driver_sql(f"alter table {table} add column member_pending int not null default 1")
                await c.exec_driver_sql(f"create index membership_pending on {table}(id) where member_pending=1")
                await c.exec_driver_sql(f"update {table} set member_pending=0")
        counts = Counter()

        def intercept(conn, cursor, sql, params, context, many):
            counts["planner" if is_statistics_statement(sql) else "adapter"] += 1
            hit = UPDATE.match(sql)
            if hit and ASSIGNMENT.search(hit[2]):
                counts["target_calls"] += 1
                counts["target_params"] += len(params) if many else 1
                if mark:
                    sql = hit[1] + "member_generation=member_generation+1,member_pending=1," + sql[len(hit[1]) :]
            return sql, params

        async def state():
            projection = "member_generation,member_pending" if mark else "0,0"
            query = f"select id,version,path,everyone_level,deleted_at is not null,encoded,chunked,{projection} from {table} where kind='file' order by id"
            async with db.connect() as c:
                return [tuple(r) for r in await c.exec_driver_sql(query)]

        async def act(name):
            if name in ("move", "return"):
                a, b = ("/d/a", "/d/b") if name == "move" else ("/d/b", "/d/a")
                await must(s.move(operations=[ResolvedPair(src=Path(a), dest=Path(b))], authority=SYSTEM))
            elif name in ("open", "close"):
                await must(
                    s.set_posture(path=Path("/d"), posture="read" if name == "open" else "none", authority=SYSTEM)
                )
            elif name in ("delete", "restore"):
                await must(getattr(s, name)(path=Path("/d/a"), authority=SYSTEM))
            elif name == "create":
                await write(s, {"/d/a/new.txt": "new record"})
            elif name == "overwrite":
                await write(s, {"/d/a/new.txt": "amended record"})

        results = []
        current = await state()
        for name in ("move", "return", "open", "close", "delete", "restore", "create", "overwrite"):
            counts.clear()
            event.listen(db.sync_engine, "before_cursor_execute", intercept, retval=True)
            try:
                await act(name)
            finally:
                event.remove(db.sync_engine, "before_cursor_execute", intercept)
            after = await state()
            row = dict(op=name, **counts)
            if name in ("create", "overwrite"):
                assert len(after) == COUNT + 1
                if mark and name == "create":
                    assert after[-1][-1] == 1
                results.append(row)
                continue
            assert len(current) == len(after) == COUNT
            same = sum(a[:2] == b[:2] for a, b in zip(current, after, strict=True))
            changed = sum(a[2:5] != b[2:5] for a, b in zip(current, after, strict=True))
            row.update(
                same_version=same,
                changed=changed,
                encoded=sum(int(b[5]) for b in after),
                chunked=sum(int(b[6]) for b in after),
            )
            assert same == changed == COUNT, row
            if mark:
                assert all(a[-2] < b[-2] and b[-1] == 1 for a, b in zip(current, after, strict=True)), row
                assert len({r[-2] for r in after}) == len({r[-2] for r in current}) == 1
                stmt = text(
                    f"update {table} set member_pending=0 where kind='file' and member_pending=1 and member_generation=:generation"
                )
                # All rows in this fixture belong to one published cohort. Reject the obsolete cohort after a race.
                async with writer.begin() as c:
                    stale = await c.execute(stmt, {"generation": current[0][-2]})
                    fresh = await c.execute(stmt, {"generation": after[0][-2]})
                    assert (stale.rowcount, fresh.rowcount) == (0, COUNT)
                    row.update(stale=stale.rowcount, cleared=fresh.rowcount)
                assert all(r[-1] == 0 for r in await state())
            results.append(row)
            current = after
        return results


def check(records):
    assert len(records) == 2 and {r["engine"] for r in records} == {"pg", "sqlite"}
    for r in records:
        base, marked = r["original"], r["marked"]
        assert len(base) == len(marked) == 8
        for o, m in zip(base, marked, strict=True):
            assert all(m[k] == v for k, v in o.items() if k != "planner"), (o, m)
            if "changed" in o:
                assert m["stale"] == 0 and m["cleared"] == o["same_version"] == o["changed"] == COUNT


async def run():
    records = []
    for engine in ("postgres", "sqlite"):
        result = dict(
            engine="pg" if engine == "postgres" else engine,
            original=await exercise(engine, False),
            marked=await exercise(engine, True),
        )
        records.append(result)
        print(json.dumps(result), flush=True)
    check(records)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    if p.parse_args().check:
        from pathlib import Path as FilePath

        check(
            [
                json.loads(row)
                for row in (FilePath(__file__).parent / "results/membership.jsonl").read_text().splitlines()
            ]
        )
    else:
        asyncio.run(run())
