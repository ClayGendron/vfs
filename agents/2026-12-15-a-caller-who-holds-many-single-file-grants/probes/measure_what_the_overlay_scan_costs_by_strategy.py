"""What the scan of rows awaiting the index costs a caller with N single-file grants, shipped and three other ways.

Run from the repository root after the baseline has run on the same world:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_overlay_scan_costs_by_strategy.py sqlite many_grants_1m 1000000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_overlay_scan_costs_by_strategy.py postgres many_grants_1m 1000000

``grep`` and ``search`` both read the files written since the last index pass by a scan
(``entries_for_scan``, the permanent ``NOT encoded`` overlay), and under a partial caller that scan
carries the caller's rights as a literal OR of every piece, packed into groups. In the reference
deployment 1,250 to 2,500 files await each 15-minute pass. Here, inside one transaction that is rolled
back at the end, about 2,000 corpus files (every file whose ``id % 500 = 7``) are marked as awaiting
the index, so the world is left as it was. The variants:

- ``shipped``: ``entries_for_scan`` with the caller's ``Visibility``, as grep calls it;
- ``python filter``: ``entries_for_scan`` with no view, every awaiting row fetched, and the shipped
  ``Rights.admits`` deciding each in Python (the scan is already bounded by what awaits the index);
- ``visible join``: the same scan joined to the shipped ``visible_entries`` derived table;
- ``multirange`` (Postgres only): the caller's pieces as one bound ``multirange`` of a range type over
  ``text COLLATE "C"`` (created in the scratch database as ``probe_pathrange``), tested per row with
  ``@>``, beside the everyone level and ``owner_id`` in the same ``WHERE``.

Every variant must return the same paths as the shipped scan; the script says when one does not.
Medians of five; the script carries its own deadline.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.deadline import Deadline
from vfs.storage.backends.database.reads import kind_membership
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.backends.database.scope import entries_for_scan
from vfs.storage.grants import GrantRow

DEADLINE_SECONDS = 2 * 3600
NS = tuple(int(n) for n in os.environ.get("PROBE_NS", "1000,10000,50000").split(","))
RUNS = 5
STATEMENT_TIMEOUT_S = 120
LIMIT = 1_000
FETCHED = frozenset({"path", "owner_id", "everyone_level", "size_bytes"})


async def timed(fn: Any, counter: world.Counter, session: AsyncSession) -> tuple[Any, Any, dict[str, int]]:
    """Median ms over the runs; a statement past the statement timeout answers ``timeout`` and no rows."""
    samples, value = [], None
    for _ in range(RUNS):
        counter.reset()
        counter.armed = True
        started = time.perf_counter()
        try:
            async with session.begin_nested():
                value = await fn()
        except DBAPIError:
            counter.armed = False
            return f"timeout > {STATEMENT_TIMEOUT_S} s", [], counter.summary()
        samples.append(time.perf_counter() - started)
        counter.armed = False
    return round(statistics.median(samples) * 1000, 2), value, counter.summary()


def multirange_literal(found: Any) -> str:
    parts = [f'["{p}","{p}"]' for p in found.points] + [f'("{lo}","{hi}")' for lo, hi in found.opens]
    return "{" + ",".join(parts) + "}"


async def main(engine: str, name: str, total: int) -> None:
    url = world.pg_url(name) if engine == "postgres" else world.sqlite_url(name)
    fs, storage = world.open_fs(url)
    host = storage._host
    entry, profile = host.tables.entry, host.profile
    counter = world.Counter()
    counter.attach(storage)
    order = world.shared_order(total)
    pg = engine == "postgres"
    print(f"# The overlay scan by strategy, {engine}, {name}\n")
    try:
        await fs.stat(path="/home", authority=world.SYSTEM)
        if pg:
            async with storage.engine.begin() as conn:
                exists = (await conn.execute(text("SELECT 1 FROM pg_type WHERE typname = 'probe_pathrange'"))).first()
                if exists is None:
                    await conn.execute(text('CREATE TYPE probe_pathrange AS RANGE (subtype = text, collation = "C")'))
        async with storage.engine.connect() as conn:
            trans = await conn.begin()
            marked = await conn.execute(text(
                "UPDATE vfs_entries SET encoded = false WHERE kind = 'file' AND encoded AND id % 500 = 7"))
            awaiting = (await conn.execute(text("SELECT count(*) FROM vfs_entries WHERE NOT encoded AND deleted_at IS NULL"))).scalar_one()
            print(f"- marked {marked.rowcount} corpus files as awaiting the index; {awaiting} live rows await it in all")
            session = AsyncSession(bind=conn, join_transaction_mode="create_savepoint")
            if pg:
                await session.execute(text(f"SET statement_timeout = '{STATEMENT_TIMEOUT_S}s'"))
            kinds = kind_membership(entry)
            for n in NS:
                rows = [GrantRow("ben", "/home/ben", "read_write"), *(GrantRow("ben", p, "read") for p in order[:n])]
                resolution = Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=())
                rights = resolution.at("read")
                view = Visibility(resolution, "read", host.tables, profile, host.membership_budget,
                                  host.parameter_budget, owner="ben")
                await view.prepare(session)

                async def shipped() -> list[str]:
                    found = await entries_for_scan(
                        session, host.tables, profile, host.parameter_budget, host.membership_budget, (), frozenset(),
                        everything=False, fetched=FETCHED, limit=LIMIT, deadline=Deadline.never(), view=view)
                    return [m["path"] for m in found.rows]

                async def python_filter() -> list[str]:
                    found = await entries_for_scan(
                        session, host.tables, profile, host.parameter_budget, host.membership_budget, (), frozenset(),
                        everything=False, fetched=FETCHED, limit=10 * awaiting + 10, deadline=Deadline.never(), view=None)
                    kept = [m["path"] for m in found.rows if rights.admits(m["path"], m["owner_id"], m["everyone_level"])]
                    return kept[:LIMIT]

                base = (
                    select(entry.c.path, entry.c.owner_id, entry.c.everyone_level)
                    .where(kinds.predicate, ~entry.c.encoded, entry.c.deleted_at.is_(None), entry.c.path != "/")
                    .order_by(entry.c.path)
                    .limit(LIMIT + 1)
                )

                async def visible_join() -> list[str]:
                    out: list[str] = []
                    for stmt in view.narrow(base):
                        out += [m["path"] for m in (await session.execute(stmt)).mappings()
                                if rights.admits(m["path"], m["owner_id"], m["everyone_level"])]
                    return sorted(out)[:LIMIT]

                literal = multirange_literal(rights.ranges().arms)

                async def multirange() -> list[str]:
                    stmt = text(
                        "SELECT path, owner_id, everyone_level FROM vfs_entries WHERE kind IN ('file') AND NOT encoded "
                        "AND deleted_at IS NULL AND path != '/' AND (everyone_level >= :r OR owner_id = :o OR "
                        "CAST(:mr AS probe_pathmultirange) @> CAST(path AS text)) ORDER BY path LIMIT :lim")
                    found = (await session.execute(stmt, {"r": rights.need, "o": "ben", "mr": literal, "lim": LIMIT + 1})).mappings()
                    return [m["path"] for m in found if rights.admits(m["path"], m["owner_id"], m["everyone_level"])][:LIMIT]

                print(f"\n## N = {n}\n")
                print("| variant | ms | statements | binds | bind bytes | SQL bytes | rows | agrees |")
                print("|---|---|---|---|---|---|---|---|")
                reference = None
                choices = [("shipped", shipped), ("python filter", python_filter), ("visible join", visible_join)]
                if pg:
                    choices.append(("multirange", multirange))
                for label, fn in choices:
                    ms, found, summary = await timed(fn, counter, session)
                    reference = found if reference is None else reference
                    print(f"| {label} | {ms} | {summary['statements']} | {summary['binds']} | {summary['bind_bytes']} | "
                          f"{summary['sql_bytes']} | {len(found)} | {found == reference} |")
            await session.close()
            await trans.rollback()
    finally:
        await fs.close()


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg), DEADLINE_SECONDS))
