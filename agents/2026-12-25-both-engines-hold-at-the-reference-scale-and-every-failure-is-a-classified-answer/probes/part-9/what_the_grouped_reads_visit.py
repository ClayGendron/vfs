"""What the three grouped reads over many directories answer and visit: the sizes, a copy's rows, and the rows a gate judges.

    timeout 900 uv run python what_the_grouped_reads_visit.py

One store on each engine: 200 directories, each beside a file whose name begins with the directory's, 20 live files in
each, 20 deleted ones in the first 100, and names outside ASCII in one. Half the directories are closed to everyone.

1. The sizes: the live rows beneath each directory and the greatest byte length of a path there, in one statement,
   in two spellings.
2. A copy's rows: each directory's own row and the live rows beneath it, in one statement.
3. The gate: the live rows everyone does not hold, counted by directory, then read by groups of at most a page; beside
   one ordered, limited page after another over all the ranges at once.

On Postgres the rows visited are those of EXPLAIN ANALYZE: every scan's rows, those a filter threw away among them. On
SQLite the plan is printed, and the steps of its virtual machine at 100 and at 200 directories.
"""

from __future__ import annotations

import asyncio
import re
import uuid

from sqlalchemy import LargeBinary, and_, cast, func, select, text, true, union_all, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.ranges import open_rows, pinned_join, point_rows
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
DIRS, FILES, PAGE, NEED = 200, 20, 1_000, 2


def names(n):
    return [f"/s/d{i:03}" for i in range(n)]


async def world(s):
    made = [Entry(path=Path(f"{d}/f{j:02}.txt"), content="x") for d in names(DIRS) for j in range(FILES)]
    made += [Entry(path=Path(f"{d}-beside.txt"), content="x") for d in names(DIRS)]
    made += [Entry(path=Path(f"{d}/gone{j:02}.txt"), content="x") for d in names(100) for j in range(FILES)]
    made += [Entry(path=Path("/s/d000/" + "\u00e9" * 40), content="x")]
    made += [Entry(path=Path(f"/z/n{i:04}.txt"), content="x") for i in range(4_000)]
    assert (await s.write(entries=made, parents=True, authority=SYSTEM)).success
    gone = [Path(f"{d}/gone{j:02}.txt") for d in names(100) for j in range(FILES)]
    assert (await s.delete(paths=gone, authority=SYSTEM)).success
    entry = s._host.tables.entry
    await s._host.settle_statistics()
    async with s._host.engine.begin() as conn:
        # Every second directory's rows, and all of /z, are closed to everyone: more than the asked ranges hold.
        for d in names(DIRS)[::2]:
            await conn.execute(update(entry).where(entry.c.path > d + "/", entry.c.path < d + "0").values(everyone_level=0))
        await conn.execute(update(entry).where(entry.c.path > "/z/", entry.c.path < "/z0").values(everyone_level=0))
    await s._host.settle_statistics()


def opens(n):
    return [(d + "/", d + "0") for d in names(n)]


def live(entry):
    return entry.c.deleted_at.is_(None)


def over(entry, profile, asked, terms, *columns, total=False):
    """*columns* of the live rows inside each open range: the ranges drive, unpacked from one bound list.

    On Postgres the joined select is `LATERAL` and fenced, by `OFFSET 0` or by being an aggregate.
    """
    rows, lo, hi = open_rows(asked, profile.range_source)
    on = and_(entry.c.path > lo, entry.c.path < hi, live(entry), *terms)
    if profile.target_seek == "lateral":
        inner = select(*columns).select_from(entry).where(on).correlate(rows)
        found = (inner if total else inner.offset(0)).lateral()
        return select(lo.label("low"), *found.c).select_from(rows).join(found, true())
    stmt = select(lo.label("low"), *columns).select_from(pinned_join(rows, entry, on, profile))
    return stmt.group_by(lo, hi) if total else stmt


def size_of(entry, profile):
    return func.octet_length(entry.c.path) if profile.name == "postgresql" else func.length(cast(entry.c.path, LargeBinary))


def sizes(entry, profile, n):
    return over(entry, profile, opens(n), [], func.count().label("n"), func.max(size_of(entry, profile)).label("longest"), total=True)


def flat_sizes(entry, profile, n):
    """The same, as a plain join and a `GROUP BY`: the shape of `range_counts`."""
    rows, lo, hi = open_rows(opens(n), profile.range_source)
    on = and_(entry.c.path > lo, entry.c.path < hi, live(entry))
    return select(lo, func.count(), func.max(size_of(entry, profile))).select_from(pinned_join(rows, entry, on, profile)).group_by(lo, hi)


def copied(entry, profile, n):
    """Each directory's own row and the live rows beneath it, in one statement."""
    points, point = point_rows(names(n), profile.range_source)
    on = and_(entry.c.path == point, live(entry))
    if profile.target_seek == "lateral":
        found = select(entry.c.entry_id, entry.c.path).where(on).correlate(points).offset(0).lateral()
        roots = select(point.label("low"), *found.c).select_from(points).join(found, true())
    else:
        roots = select(point.label("low"), entry.c.entry_id, entry.c.path).select_from(pinned_join(points, entry, on, profile))
    return union_all(roots, over(entry, profile, opens(n), [], entry.c.entry_id, entry.c.path))


def barred(entry, profile, n):
    """The rows the label does not pass, by directory: how many."""
    return over(entry, profile, opens(n), [entry.c.everyone_level.in_(range(NEED))], func.count().label("n"), total=True)


def group(entry, profile, asked):
    return over(entry, profile, asked, [entry.c.everyone_level.in_(range(NEED))], entry.c.path, entry.c.owner_id, entry.c.everyone_level)


def page(entry, profile, n, after):
    rows, lo, hi = open_rows(opens(n), profile.range_source)
    on = and_(entry.c.path > lo, entry.c.path < hi, live(entry), entry.c.everyone_level < NEED, entry.c.path > after)
    return select(entry.c.path).select_from(pinned_join(rows, entry, on, profile)).order_by(entry.c.path, entry.c.id).limit(PAGE)


def grouped(counts):
    out, held = [], 0
    for lo in sorted(counts):
        if not out or held + counts[lo] > PAGE:
            out.append([])
            held = 0
        out[-1].append((lo, lo[:-1] + "0"))
        held += counts[lo]
    return out


def walk(node, seen):
    if "Relation Name" in node:
        loops = node["Actual Loops"]
        seen["visited"] += round((node["Actual Rows"] + node.get("Rows Removed by Filter", 0) + node.get("Rows Removed by Index Recheck", 0)) * loops)
        seen["by"].add(node["Node Type"] + " " + node.get("Index Name", ""))
    if node["Node Type"] == "Bitmap Index Scan":
        seen["by"].add(node.get("Index Name", ""))
    for child in node.get("Plans", ()):
        walk(child, seen)


async def visited(conn, stmt, engine):
    if engine == "Postgres":
        sql = stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        [plan] = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + str(sql).replace("%%", "%"))).scalar_one()
        seen = {"visited": 0, "by": set()}
        walk(plan["Plan"], seen)
        return seen["visited"], ", ".join(sorted(b.strip() for b in seen["by"] if b))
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
    return steps[0] * 10, "; ".join(p for p in plan if re.match("SEARCH|SCAN vfs|USE TEMP", p))


async def on(engine):
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    if engine == "Postgres":
        await ddl(f"CREATE SCHEMA {schema}")
    s = InMemoryStorage() if engine == "SQLite" else PostgresStorage(url=URL, schema=schema)
    try:
        await world(s)
        entry, profile = s._host.tables.entry, s._host.profile
        async with s._host.engine.connect() as conn:
            found = {r[0]: tuple(r[1:]) for r in await conn.execute(sizes(entry, profile, DIRS))}
            want = {d + "/": (FILES, len(f"{d}/f00.txt")) for d in names(DIRS)} | {"/s/d000/": (FILES + 1, 8 + 80)}
            assert found == want
            assert found == {r[0]: tuple(r[1:]) for r in await conn.execute(flat_sizes(entry, profile, DIRS))}
            rows = (await conn.execute(copied(entry, profile, DIRS))).all()
            assert len(rows) == len(set(rows)) == DIRS * (FILES + 1) + 1
            assert all(r.path == r.low or r.path.startswith(r.low) for r in rows)
            counts = {r.low: r.n for r in await conn.execute(barred(entry, profile, DIRS)) if r.n}
            cuts = grouped(counts)
            got = [len((await conn.execute(group(entry, profile, cut))).all()) for cut in cuts]
            assert sum(got) == sum(counts.values()) and max(got) <= PAGE
            print(f"\n### {engine}\n\nThe sizes, the rows and the groups are those of the store. {sum(counts.values()):,} rows are not everyone's, in {len(cuts)} groups of {got}.\n")
            unit = "rows visited" if engine == "Postgres" else "steps"
            print(f"| Statement | {unit}, 100 directories | {unit}, 200 | read by |\n|---|---|---|---|")
            for name, build in (("the sizes", sizes), ("the sizes, as a plain join", flat_sizes), ("a copy's rows", copied), ("the gate's count", barred)):
                half, _ = await visited(conn, build(entry, profile, 100), engine)
                whole, by = await visited(conn, build(entry, profile, DIRS), engine)
                print(f"| {name} | {half:,} | {whole:,} | {by} |")
            total = 0
            for cut in cuts:
                n, by = await visited(conn, group(entry, profile, cut), engine)
                total += n
            print(f"| the gate's groups, together | | {total:,} | {by} |")
            total, after, sent = 0, "", 0
            while True:
                stmt = page(entry, profile, DIRS, after)
                n, by = await visited(conn, stmt, engine)
                total, sent = total + n, sent + 1
                rows = (await conn.execute(stmt)).scalars().all()
                if len(rows) < PAGE:
                    break
                after = rows[-1]
            print(f"| the ordered pages, {sent} of them | | {total:,} | {by} |")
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
