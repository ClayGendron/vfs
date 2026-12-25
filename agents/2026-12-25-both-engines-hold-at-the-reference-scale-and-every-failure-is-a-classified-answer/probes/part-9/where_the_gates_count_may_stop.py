"""What the gate sends for one directory today, and what a count that stops at a limit answers and visits.

    timeout 900 uv run python where_the_gates_count_may_stop.py

1. A named caller moves, or deletes, one directory that is closed to everyone: 20 files of its own; and 3,000 files whose
   first is another caller's. The statements of the gate's walk are counted, and the rows they return.
2. The count of the rows everyone does not hold, for each of 200 directories, with no limit and with a limit of 6; by the
   range of each directory over live rows, and by `trash_root_id` over the rows of 100 deleted directories.
3. The same count for one directory of 3,000 such rows, with the limit the gate would use, 1,001. And one directory of 3,000 rows that everyone holds, by today's page and by the count.

On Postgres the rows visited are those of EXPLAIN ANALYZE, a filter's discards among them. On SQLite they are the steps of
its virtual machine. Counts, never seconds.
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import and_, func, literal, literal_column, select, text, true, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.descent import descendant_filter
from vfs.storage.backends.database.ranges import open_rows
from vfs.storage.backends.database.rights import WriteGate
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.protocol import ResolvedPair

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
DIRS, FILES, BIG, NEED, PAGE = 200, 20, 3_000, 2, 1_000


def names(n, root="/s"):
    return [f"{root}/d{i:03}" for i in range(n)]


async def world(s):
    made = [Entry(path=Path(f"{d}/f{j:02}.txt"), content="x") for d in [*names(DIRS), *names(100, "/g")] for j in range(FILES)]
    made += [Entry(path=Path(f"/own/{d}/f{j:02}.txt"), content="x") for d in ("m", "r") for j in range(FILES)]
    made += [Entry(path=Path(f"/own/{d}/f{j:04}.txt"), content="x") for d in ("bm", "br") for j in range(BIG)]
    made += [Entry(path=Path(f"/open/f{j:04}.txt"), content="x") for j in range(BIG)]
    made += [Entry(path=Path("/z"), kind="directory")]
    assert (await s.write(entries=made, parents=True, authority=SYSTEM)).success
    entry = s._host.tables.entry
    async with s._host.engine.begin() as conn:
        for d in [*names(DIRS)[::2], *names(100, "/g")]:
            await conn.execute(update(entry).where(entry.c.path > d + "/", entry.c.path < d + "0").values(everyone_level=0))
        for d in ("m", "r", "bm", "br"):
            mine = and_(entry.c.path >= f"/own/{d}", entry.c.path < f"/own/{d}0")
            await conn.execute(update(entry).where(mine).values(everyone_level=0, owner_id="ann"))
        firsts = ["/own/bm/f0000.txt", "/own/br/f0000.txt"]
        await conn.execute(update(entry).where(entry.c.path.in_(firsts)).values(owner_id="bob"))
    assert (await s.delete(paths=[Path(d) for d in names(100, "/g")], authority=SYSTEM)).success
    await s._host.settle_statistics()


async def gate_today(s, call):
    seen, walk = [], WriteGate._refused_beneath

    class Paged:
        def __init__(self, session):
            self.session = session

        async def execute(self, stmt):
            frozen = (await self.session.execute(stmt)).freeze()
            seen.append(len(frozen().all()))
            return frozen()

    async def counted(self, session, *rest):
        return await walk(self, Paged(session), *rest)

    WriteGate._refused_beneath = counted
    try:
        result = await call(s)
    finally:
        WriteGate._refused_beneath = walk
    return "ok" if result.success else result.errors[0].kind, seen


def counted(profile, driver, on, entry, stop):
    """How many rows of *entry* pass *on* for each row of the driver, or *stop* where more do."""
    rows, key = driver
    held = select(literal(1).label("one")).select_from(entry).where(on).correlate(rows)
    if stop is not None:
        held = held.limit(stop)
    if profile.target_seek == "lateral":
        total = select(func.count().label("n")).select_from(held.lateral()).lateral()
        return select(key.label("k"), total.c.n).select_from(rows).join(total, true())
    total = select(func.count()).select_from(held.subquery()).scalar_subquery()
    return select(key.label("k"), total.label("n")).select_from(rows)


def live(entry, profile, dirs, stop):
    rows, lo, hi = open_rows([(d + "/", d + "0") for d in dirs], profile.range_source)
    on = and_(entry.c.path > lo, entry.c.path < hi, entry.c.deleted_at.is_(None), entry.c.everyone_level.in_(range(NEED)))
    return counted(profile, (rows, lo), on, entry, stop)


def spelled(entry_id, profile):
    """An id as a literal of its engine: SQLAlchemy cannot write one into the text that EXPLAIN is given."""
    digits = ULID.from_str(entry_id).bytes.hex()
    return literal_column(f"'{digits}'::uuid" if profile.name == "postgresql" else f"x'{digits}'")


def deleted(entry, profile, ids, stop):
    """The deleted roots drive, read by their ids; each set's other rows are counted by `trash_root_id`."""
    root = entry.alias("root")
    on = and_(
        entry.c.trash_root_id == root.c.entry_id,
        entry.c.deleted_at.is_not(None),
        entry.c.entry_id != root.c.entry_id,
        entry.c.everyone_level.in_(range(NEED)),
    )
    return counted(profile, (root, root.c.entry_id), on, entry, stop).where(root.c.entry_id.in_([spelled(i, profile) for i in ids]))


def page_today(entry, profile, d):
    """The first page of today's walk beneath one directory."""
    beneath = descendant_filter(entry, d, profile)
    terms = (entry.c.everyone_level < NEED, entry.c.path > d, entry.c.deleted_at.is_(None))
    columns = (entry.c.id, entry.c.path, entry.c.owner_id, entry.c.everyone_level)
    return select(*columns).where(beneath, *terms).order_by(entry.c.path, entry.c.id).limit(PAGE)


def walk_plan(node, seen):
    if "Relation Name" in node:
        discards = node.get("Rows Removed by Filter", 0) + node.get("Rows Removed by Index Recheck", 0)
        seen["n"] += round((node["Actual Rows"] + discards) * node["Actual Loops"])
    if "Index Name" in node:
        seen["by"].add(node["Index Name"])
    for child in node.get("Plans", ()):
        walk_plan(child, seen)


async def visited(conn, stmt, engine):
    if engine == "Postgres":
        sql = stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        [plan] = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + str(sql).replace("%%", "%"))).scalar_one()
        seen = {"n": 0, "by": set()}
        walk_plan(plan["Plan"], seen)
        return seen["n"], ", ".join(sorted(seen["by"]))
    raw = (await conn.get_raw_connection()).driver_connection
    sql = str(stmt.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    steps = [0]

    def tick():
        steps[0] += 1
        return 0

    await raw.set_progress_handler(tick, 10)
    await (await raw.execute(sql)).fetchall()
    await raw.set_progress_handler(None, 0)
    plan = [r[3] for r in await (await raw.execute("EXPLAIN QUERY PLAN " + sql)).fetchall()]
    return steps[0] * 10, "; ".join(p for p in plan if p.startswith(("SEARCH", "SCAN vfs")))


async def on(engine):
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    if engine == "Postgres":
        await ddl(f"CREATE SCHEMA {schema}")
    s = InMemoryStorage() if engine == "SQLite" else PostgresStorage(url=URL, schema=schema)
    try:
        await world(s)
        entry, profile = s._host.tables.entry, s._host.profile
        unit = "rows visited" if engine == "Postgres" else "steps"
        print(f"\n### {engine}\n\n| The count | answers | {unit}, no limit | {unit}, with the limit | read by, with the limit |\n|---|---|---|---|---|")
        async with s._host.engine.connect() as conn:
            gone = select(entry.c.entry_id).where(entry.c.path.in_(names(100, "/g")), entry.c.deleted_at.is_not(None))
            ids = list((await conn.execute(gone)).scalars())
            assert len(ids) == 100
            for name, build, keys, stop in (
                ("200 directories, limit 6", live, names(DIRS), 6),
                ("100 deleted sets, limit 6", deleted, ids, 6),
                ("one directory of 3,000, limit 1,001", live, ["/own/bm"], PAGE + 1),
            ):
                full = {r.k: r.n for r in await conn.execute(build(entry, profile, keys, None))}
                cut = {r.k: r.n for r in await conn.execute(build(entry, profile, keys, stop))}
                assert len(full) == len(keys)
                assert cut == {k: min(n, stop) for k, n in full.items()}
                a, _ = await visited(conn, build(entry, profile, keys, None), engine)
                b, by = await visited(conn, build(entry, profile, keys, stop), engine)
                print(f"| {name} | the lesser of {sorted(set(full.values()))} and {stop:,} | {a:,} | {b:,} | {by} |")
            for name, stmt in (
                ("today's page", page_today(entry, profile, "/open")),
                ("the count, limit 1,001", live(entry, profile, ["/open"], PAGE + 1)),
            ):
                n, by = await visited(conn, stmt, engine)
                print(f"\nOne directory of 3,000 rows that everyone holds, {name}: {n:,} {unit}, by {by}.")
        print("\n| One directory, a named caller, today | answer | rows of each page the gate reads |\n|---|---|---|")
        pair = lambda d: [ResolvedPair(src=Path(f"/own/{d}"), dest=Path(f"/z/{d}"))]  # noqa: E731
        for name, call in (
            ("move, 20 files of its own", lambda s: s.move(operations=pair("m"), authority=ANN)),
            ("delete, 20 files of its own", lambda s: s.delete(paths=[Path("/own/r")], authority=ANN)),
            ("move, 3,000, the first another caller's", lambda s: s.move(operations=pair("bm"), authority=ANN)),
            ("delete, 3,000, the first another caller's", lambda s: s.delete(paths=[Path("/own/br")], authority=ANN)),
        ):
            answer, pages = await gate_today(s, call)
            print(f"| {name} | {answer} | {pages} |")
    finally:
        await s.close()
        if engine == "Postgres":
            await ddl(f"DROP SCHEMA {schema} CASCADE")


async def ddl(sql):
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


async def main():
    for engine in ("SQLite", "Postgres"):
        await on(engine)


asyncio.run(main())
