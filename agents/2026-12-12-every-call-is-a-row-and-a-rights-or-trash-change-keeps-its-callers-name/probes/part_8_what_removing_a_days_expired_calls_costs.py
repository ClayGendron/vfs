"""What removing one day of expired calls costs under three statement shapes, on SQLite and on Postgres.

Run from the repository root, with a Postgres server at the URL below:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_8_what_removing_a_days_expired_calls_costs.py``

The tables are part 5's chosen layout, filled by part 5's probe with ``STANDING`` calls over seven days and one
subject row a call. Each shape then removes one day of them, a chunk of at most 5,000 calls a transaction:

- ``parents after dependents`` is the kernel store's destroyer for a table with dependents: subject rows that
  name an expired call first, then expired calls with no subject row left, both counted against the chunk.
- ``by time`` deletes the subject rows and then the calls of the 5,000 oldest expired calls, chosen twice
  through the time index.
- ``by key`` reads the 5,000th call id below the id of the cutoff, then deletes the subject rows and the calls
  at or below it: two range deletes on the two keys.

It then holds one chunk open and times a reader and a flush beside it, runs two removers at once, times a
pass that finds nothing, and times making a call's id.

The clock is read here because this is a probe, and no test asserts on it.
"""

import asyncio
import contextvars
import os
import random
import statistics
import sys
import tempfile
import time
import timeit
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

sys.path.insert(0, ".")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import part_5_what_the_subjects_and_the_lookups_cost as part_5
from sqlalchemy import Delete, MetaData, Table, and_, delete, event, exists, select, text, tuple_
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.sql.compiler import SQLCompiler
from sqlalchemy.sql.expression import ClauseElement, Executable
from ulid import ULID

from vfs.storage.backends.database.bulk import bulk_insert

CHUNK = 5_000
LAYOUT = part_5.LAYOUTS[-1]
START = part_5.START
DAY = timedelta(days=1)

Chunk = Callable[[AsyncConnection, Table, Table, datetime], Awaitable[int]]


def floor_id(instant: datetime) -> str:
    """The smallest id a call that began at *instant* can have: its millisecond and eighty zero bits."""
    return str(ULID.from_bytes(int(instant.timestamp() * 1000).to_bytes(6, "big") + bytes(10)))


async def parents_after_dependents(conn: AsyncConnection, calls: Table, subjects: Table, cutoff: datetime) -> int:
    """One chunk as ``expiry_destroyer`` makes it: dependents of expired parents, then parents with none left."""
    expired = select(calls.c.call_id).where(calls.c.started_at <= cutoff)
    key = tuple_(subjects.c.call_id, subjects.c.principal_id)
    chosen = select(subjects.c.call_id, subjects.c.principal_id).where(subjects.c.call_id.in_(expired))
    removed = (await conn.execute(delete(subjects).where(key.in_(chosen.limit(CHUNK))))).rowcount
    if removed >= CHUNK:
        return removed
    orphaned = and_(calls.c.started_at <= cutoff, ~exists().where(subjects.c.call_id == calls.c.call_id))
    oldest = select(calls.c.call_id).where(orphaned).order_by(calls.c.started_at).limit(CHUNK - removed)
    return removed + (await conn.execute(delete(calls).where(calls.c.call_id.in_(oldest)))).rowcount


async def by_time(conn: AsyncConnection, calls: Table, subjects: Table, cutoff: datetime) -> int:
    """One chunk through the time index: the subject rows, then the calls, of the 5,000 oldest expired calls."""
    oldest = select(calls.c.call_id).where(calls.c.started_at < cutoff).order_by(calls.c.started_at).limit(CHUNK)
    await conn.execute(delete(subjects).where(subjects.c.call_id.in_(oldest)))
    return (await conn.execute(delete(calls).where(calls.c.call_id.in_(oldest)))).rowcount


async def by_key(conn: AsyncConnection, calls: Table, subjects: Table, cutoff: datetime) -> int:
    """One chunk through the two keys: every row at or below the 5,000th call id under the cutoff's id."""
    floor = floor_id(cutoff)
    below = select(calls.c.call_id).where(calls.c.call_id < floor).order_by(calls.c.call_id)
    last = (await conn.execute(below.limit(1).offset(CHUNK - 1))).scalar_one_or_none()
    if last is None:
        await conn.execute(delete(subjects).where(subjects.c.call_id < floor))
        return (await conn.execute(delete(calls).where(calls.c.call_id < floor))).rowcount
    await conn.execute(delete(subjects).where(subjects.c.call_id <= last))
    return (await conn.execute(delete(calls).where(calls.c.call_id <= last))).rowcount


SHAPES: tuple[tuple[str, Chunk], ...] = (
    ("parents after dependents", parents_after_dependents),
    ("by time", by_time),
    ("by key", by_key),
)


async def remove(engine: AsyncEngine, chunk: Chunk, calls: Table, subjects: Table, cutoff: datetime) -> list[float]:
    """Run chunks until one removes nothing, a transaction a chunk; the time of each chunk that removed rows."""
    times: list[float] = []
    while True:
        began = time.perf_counter()
        async with engine.begin() as conn:
            removed = await chunk(conn, calls, subjects, cutoff)
        if not removed:
            return times
        times.append((time.perf_counter() - began) * 1000)


class Explain(Executable, ClauseElement):
    """A statement with the engine's plan keyword before it, so its binds are sent as the statement's own are."""

    inherit_cache = False

    def __init__(self, statement: ClauseElement, keyword: str) -> None:
        self.statement = statement
        self.keyword = keyword


@compiles(Explain)
def _explain(element: Explain, compiler: SQLCompiler, **kw: object) -> str:
    written = compiler.process(element.statement, **kw)
    compiler._result_columns.clear()  # the plan's rows are text, not the statement's own columns
    return element.keyword + written


async def plans(engine: AsyncEngine, chunk: Chunk, calls: Table, subjects: Table, cutoff: datetime) -> list[str]:
    """The plan of each statement of one chunk, read from a chunk that is rolled back."""
    keyword = "EXPLAIN " if engine.dialect.name == "postgresql" else "EXPLAIN QUERY PLAN "
    sent: list[ClauseElement] = []

    def seen(_conn: object, element: ClauseElement, *_rest: object) -> None:
        sent.append(element)

    found: list[str] = []
    async with engine.connect() as conn:
        event.listen(engine.sync_engine, "before_execute", seen)
        try:
            await chunk(conn, calls, subjects, cutoff)
        finally:
            event.remove(engine.sync_engine, "before_execute", seen)
        await conn.rollback()
        for statement in sent:
            table = "subjects" if isinstance(statement, Delete) and statement.table is subjects else "calls"
            kind = f"{type(statement).__name__.lower()} {table}"
            lines = [str(row[-1]).strip() for row in (await conn.execute(Explain(statement, keyword))).all()]
            found.append(f"{kind}: " + " / ".join(line[:120] for line in lines[:6]))
        await conn.rollback()
    return found


async def beside_an_open_chunk(engine: AsyncEngine, calls: Table, subjects: Table, cutoff: datetime) -> None:
    """Hold one chunk uncommitted, and time a reader of one caller's day and a flush of 1,024 calls beside it."""
    postgres = engine.dialect.name == "postgresql"
    rng = random.Random(8)
    day = {"who": part_5.user(3), "a": START + 5 * DAY, "b": START + 6 * DAY}
    read = select(calls.c.call_id, calls.c.verb, calls.c.path).where(
        calls.c.actor == day["who"], calls.c.started_at >= day["a"], calls.c.started_at < day["b"]
    )
    old = select(calls.c.call_id).where(calls.c.started_at < cutoff).limit(1)
    rows, subject_rows = part_5.make_rows(part_5.FLUSH_ROWS, START + 8 * DAY, timedelta(seconds=51), rng, LAYOUT)
    async with engine.connect() as holder:
        began = time.perf_counter()
        removed = await by_key(holder, calls, subjects, cutoff)
        held = (time.perf_counter() - began) * 1000
        async with engine.connect() as reader:
            began = time.perf_counter()
            found = len((await reader.execute(read)).all())
            read_ms = (time.perf_counter() - began) * 1000
            still = (await reader.execute(old)).first() is not None
        print(f"- A chunk of {removed:,} calls ran {held:.0f} ms and was held open, not committed.")
        print(f"- Beside it, a reader of one heavy caller's day returned {found:,} rows in {read_ms:.1f} ms.")
        print(f"- Beside it, a reader still sees a call older than the cutoff: {still}.")
        began = time.perf_counter()
        writer = asyncio.ensure_future(part_5.flush(engine, calls, subjects, rows, subject_rows))
        await asyncio.sleep(0.25)
        waited = not writer.done()
        await holder.commit()
        await writer
        flush_ms = (time.perf_counter() - began) * 1000
        if waited:
            print(f"- Beside it, a flush of 1,024 calls waited until the chunk committed, {flush_ms:.0f} ms in all.")
        else:
            print(
                f"- Beside it, a flush of 1,024 calls returned in {writer.result():.0f} ms, before the chunk committed."
            )
    if not postgres:
        print("- SQLite has one writer, so a flush waits for a chunk and never for a pass.")


async def two_removers(
    engine: AsyncEngine, chunk: Chunk, name: str, calls: Table, subjects: Table, cutoff: datetime
) -> None:
    """Two passes of one shape at once over the same expired day: what each removed, and any failure."""
    async with engine.connect() as conn:
        before = (
            await conn.execute(select(text("count(*)")).select_from(calls).where(calls.c.started_at < cutoff))
        ).scalar_one()
    began = time.perf_counter()
    results = await asyncio.gather(
        remove(engine, chunk, calls, subjects, cutoff),
        remove(engine, chunk, calls, subjects, cutoff),
        return_exceptions=True,
    )
    ms = (time.perf_counter() - began) * 1000
    async with engine.connect() as conn:
        after = (
            await conn.execute(select(text("count(*)")).select_from(calls).where(calls.c.started_at < cutoff))
        ).scalar_one()
    said = [
        f"{len(r)} chunks" if isinstance(r, list) else f"failed: {type(r).__name__}: {str(r)[:120]}" for r in results
    ]
    print(
        f"- Two removers at once, {name}: {before:,} expired before, {after:,} after, {ms:.0f} ms; {said[0]}; {said[1]}."
    )
    if after:
        left = await remove(engine, chunk, calls, subjects, cutoff)
        print(f"  One more pass removed the rest in {len(left)} chunks.")


async def run(engine: AsyncEngine, schema: str | None) -> None:
    metadata = MetaData(schema=schema)
    calls, subjects = part_5.tables(metadata, LAYOUT)
    assert subjects is not None
    rng = random.Random(5)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    step = 50_000
    span = timedelta(days=part_5.DAYS) / (part_5.STANDING // step)
    for part in range(part_5.STANDING // step):
        rows, subject_rows = part_5.make_rows(step, START + span * part, span, rng, LAYOUT)
        async with AsyncSession(engine) as session, session.begin():
            await bulk_insert(session, calls, rows)
            await bulk_insert(session, subjects, subject_rows)
    async with engine.connect() as conn:
        await conn.execute(text("ANALYZE"))
        await conn.commit()
    print(
        f"\n{part_5.STANDING:,} calls stand over {part_5.DAYS} days, {part_5.STANDING // part_5.DAYS:,} a day, one subject row a call.\n"
    )
    for n, (name, chunk) in enumerate(SHAPES, start=1):
        cutoff = START + n * DAY
        found = await plans(engine, chunk, calls, subjects, cutoff)
        part_5.STATEMENTS.clear()
        async with engine.begin() as conn:
            await chunk(conn, calls, subjects, cutoff)
        sent = len([s for s in part_5.STATEMENTS if s.lstrip().upper().startswith(("DELETE", "SELECT"))])
        times = await remove(engine, chunk, calls, subjects, cutoff)
        print(f"### {name}\n")
        print(
            f"- One day removed in {len(times) + 1} chunks, {sum(times) / 1000:.1f} s in all: "
            f"median {statistics.median(times):.0f} ms a chunk, longest {max(times):.0f} ms, {sent} statements a chunk."
        )
        for line in found:
            print(f"- Plan, {line}")
        if chunk is parents_after_dependents:
            print("- The plan is the first chunk's, which removes subject rows only; the calls go once those are gone.")
        print()
    print("### One chunk held open, by key\n")
    await beside_an_open_chunk(engine, calls, subjects, START + 3 * DAY + timedelta(hours=1))
    print("\n### Two removers at once\n")
    if schema is None:
        print("- Not run on SQLite: it has one writer, and the store takes it first, so two removers go in turn.")
    else:
        await remove(engine, by_key, calls, subjects, START + 4 * DAY)
        await two_removers(engine, by_key, "by key", calls, subjects, START + 5 * DAY)
        await two_removers(engine, by_time, "by time", calls, subjects, START + 6 * DAY)
    print("\n### A pass that finds nothing, by key\n")
    cutoff = START
    times = []
    for _ in range(7):
        began = time.perf_counter()
        part_5.STATEMENTS.clear()
        async with engine.begin() as conn:
            await by_key(conn, calls, subjects, cutoff)
        times.append((time.perf_counter() - began) * 1000)
    sent = len([s for s in part_5.STATEMENTS if s.lstrip().upper().startswith(("DELETE", "SELECT"))])
    print(f"- Median {statistics.median(times):.1f} ms, {sent} statements.")
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)


def the_cost_of_an_id() -> None:
    """What a call pays to have an id and to be the current call, with no row made."""
    current: contextvars.ContextVar[str | None] = contextvars.ContextVar("current", default=None)

    def one() -> None:
        token = current.set(str(ULID.from_datetime(datetime.now(UTC))))
        current.get()
        current.reset(token)

    loops = 200_000
    seconds = min(timeit.repeat(one, number=loops, repeat=5))
    print("\n## A call's id with no row\n")
    print(
        f"- The clock read, the id made, and the current call set, read and reset: {seconds / loops * 1e6:.2f} µs a call."
    )


async def main() -> None:
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
        engine = create_async_engine(f"sqlite+aiosqlite:///{scratch}/calls.sqlite")
        async with engine.begin() as conn:
            await conn.execute(text("PRAGMA journal_mode=WAL"))
        print("## SQLite")
        await run(engine, None)
        await engine.dispose()
    schema = f"probe_{ULID()!s}".lower()
    engine = create_async_engine(part_5.POSTGRES_URL)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    print("\n## Postgres")
    try:
        await run(engine, schema)
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()
    the_cost_of_an_id()


if __name__ == "__main__":
    asyncio.run(main())
