"""A run of file moves as one set of statements, beside today's pair by pair: the same rows, and how many statements.

    timeout 580 uv run python a_set_of_moves_and_todays_moves.py

The prototype covers the shape that sets the bound: files, free destinations, the system actor, an open posture. It
reads the sources, the destinations and their parents, claims every file in one guarded update a chunk, and rewrites
the mirror rows, the postings and the parents' versions. Each file comes from a directory and has a name of its own.
Both forms run over equal stores of 200 files, and every table is compared by path. Then the set form alone runs at
2,000 and 10,000, with `membership_budget` as it is and cut to 1,000.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import bindparam, column, delete, event, select, text, update, values
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.dialects import chunked, statement_budget, supports_values_update
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.segments import path_segments
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


def pairs(n):
    return [ResolvedPair(src=Path(f"/s/d{i}/f{i}.txt"), dest=Path(f"/z/e{i % 7}/g{i}.txt")) for i in range(n)]


async def world(s, n):
    made = [Entry(path=p.src, content=f"x{i}") for i, p in enumerate(pairs(n))]
    made += [Entry(path=Path(f"/z/e{i}"), kind="directory") for i in range(7)]
    assert (await s.write(entries=made, parents=True, authority=SYSTEM)).success
    await s._host.settle_statistics()


async def read(session, entry, paths, budget, profile):
    found = {}
    for chunk in chunked(sorted(paths), budget):
        stmt = select(entry.c.path, entry.c.entry_id, entry.c.version, entry.c.parent_id, entry.c.kind).where(membership(entry.c.path, chunk, profile), entry.c.deleted_at.is_(None))
        found |= {r.path: r for r in await session.execute(stmt)}
    return found


def claims(entry, rows):
    cells = values(column("i", entry.c.entry_id.type), column("v", entry.c.version.type), column("o", entry.c.path.type), column("par", entry.c.parent_id.type), column("n", entry.c.name.type), column("p", entry.c.path.type), column("e", entry.c.ext.type), name="incoming").data(rows)
    return update(entry).where(entry.c.entry_id == cells.c.i, entry.c.version == cells.c.v, entry.c.path == cells.c.o, entry.c.deleted_at.is_(None)).values(parent_id=cells.c.par, name=cells.c.n, path=cells.c.p, ext=cells.c.e, version=entry.c.version + 1, tool=False).returning(entry.c.entry_id)


async def set_move(s, ops, budget):
    host = s._host
    t, profile = host.tables, host.profile
    entry, now = t.entry, datetime.now(UTC)
    async with host.session_factory() as session:
        sources = await read(session, entry, {str(p.src) for p in ops}, budget, profile)
        around = {str(p.dest) for p in ops} | {str(p.dest.parent_dir) for p in ops}
        found = await read(session, entry, around, budget, profile)
        assert not any(str(p.dest) in found for p in ops)
        rows, bumps, renames, gone, new = [], Counter(), [], [], []
        for p in ops:
            row, parent = sources[str(p.src)], found[str(p.dest.parent_dir)]
            rows.append((row.entry_id, row.version, row.path, parent.entry_id, p.dest.name, str(p.dest), p.dest.ext))
            bumps[row.parent_id] += 1
            bumps[parent.entry_id] += 1
            before, after = path_segments(row.path), path_segments(str(p.dest))
            if len(before - after) == len(after - before) == 1:
                renames.append({"b_i": row.entry_id, "b_o": min(before - after), "b_n": min(after - before)})
            else:
                gone += [{"b_i": row.entry_id, "b_o": seg} for seg in sorted(before - after)]
                new += [{"entry_id": row.entry_id, "segment": seg} for seg in sorted(after - before)]
        dialect = session.get_bind().dialect
        if supports_values_update(profile, dialect):
            each = statement_budget(lambda r: claims(entry, r), rows[0], dialect, parameter_budget=host.parameter_budget, row_width=7, row_cap=budget)
            for chunk in chunked(rows, each):
                assert len((await session.execute(claims(entry, list(chunk)))).all()) == len(chunk)
        else:
            stmt = update(entry).where(entry.c.entry_id == bindparam("b_i"), entry.c.version == bindparam("b_v"), entry.c.path == bindparam("b_o"), entry.c.deleted_at.is_(None))
            stmt = stmt.values(parent_id=bindparam("b_par"), name=bindparam("b_n"), path=bindparam("b_p"), ext=bindparam("b_e"), version=entry.c.version + 1, tool=False)
            for chunk in chunked(rows, budget):
                sent = [dict(zip(("b_i", "b_v", "b_o", "b_par", "b_n", "b_p", "b_e"), row, strict=True)) for row in chunk]
                assert (await session.execute(stmt, sent)).rowcount == len(chunk)
        seg, edges = t.segments, t.edges
        for chunk in chunked(rows, budget):
            await session.execute(update(edges).where(edges.c.target_id == bindparam("b_i"), edges.c.edge_type == "fs").values(source_id=bindparam("b_p")), [{"b_i": r[0], "b_p": r[3]} for r in chunk])
        for chunk in chunked(renames, budget):
            await session.execute(update(seg).where(seg.c.entry_id == bindparam("b_i"), seg.c.segment == bindparam("b_o")).values(segment=bindparam("b_n")), list(chunk))
        for chunk in chunked(gone, budget):
            await session.execute(delete(seg).where(seg.c.entry_id == bindparam("b_i"), seg.c.segment == bindparam("b_o")), list(chunk))
        if new:
            await bulk_insert(session, seg, new)
        for times in sorted(set(bumps.values())):
            for chunk in chunked(sorted(i for i, n in bumps.items() if n == times), budget):
                await session.execute(update(entry).where(membership(entry.c.entry_id, chunk, profile)).values(version=entry.c.version + times))
        await read(session, entry, {str(p.dest) for p in ops}, budget, profile)
        await session.commit()


async def image(s):
    t = s._host.tables
    async with s._host.engine.connect() as conn:
        rows = (await conn.execute(select(t.entry))).mappings().all()
        name = {r["entry_id"]: r["path"] for r in rows}
        skip = {"id", "entry_id", "parent_id", "created_at", "updated_at"}
        told = [Counter((name.get(r["parent_id"]), *(repr(v) for k, v in r.items() if k not in skip)) for r in rows)]
        told.append(Counter((r.segment, name[r.entry_id]) for r in await conn.execute(select(t.segments))))
        told.append(Counter((name[r.source_id], name[r.target_id], r.edge_type) for r in await conn.execute(select(t.edges))))
    return told


async def ddl(sql):
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


async def on(engine, n, act):
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    if engine == "Postgres":
        await ddl(f"CREATE SCHEMA {schema}")
    s = InMemoryStorage() if engine == "SQLite" else PostgresStorage(url=URL, schema=schema)
    try:
        await world(s, n)
        sent = []

        def record(conn, cursor, sql, params, context, many):
            if not sql.lstrip().upper().startswith(("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK", "ANALYZE")) and "sqlite_stat1" not in sql:
                sent.append(sql)

        event.listen(s._host.engine.sync_engine, "before_cursor_execute", record)
        await act(s)
        event.remove(s._host.engine.sync_engine, "before_cursor_execute", record)
        return len(sent), await image(s)
    finally:
        await s.close()
        if engine == "Postgres":
            await ddl(f"DROP SCHEMA {schema} CASCADE")


async def today(s, n):
    assert (await s.move(operations=pairs(n), authority=SYSTEM)).success


async def main():
    print("| Engine | files | today | the set form | the same rows |\n|---|---|---|---|---|")
    for engine in ("SQLite", "Postgres"):
        old, before = await on(engine, 200, lambda s: today(s, 200))
        new, after = await on(engine, 200, lambda s: set_move(s, pairs(200), s._host.membership_budget))
        print(f"| {engine} | 200 | {old} | {new} | {before == after} |", flush=True)
        for n, cut in ((2_000, None), (10_000, None), (10_000, 1_000)):
            new, _ = await on(engine, n, lambda s: set_move(s, pairs(n), cut or s._host.membership_budget))
            print(f"| {engine} | {n:,}{', chunks of 1,000 keys' if cut else ''} | | {new} | |", flush=True)


asyncio.run(main())
