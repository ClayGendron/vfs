"""How long a new process's rows wait before its first flush lands, and what a statement in its first call costs.

Run from the repository root, with a Postgres server at the URL below:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_6_how_long_a_new_writer_goes_unseen.py``

On each engine the probe makes a kernel store on a place that holds no kernel table, registers one kind whose
write is a single small statement, puts one row behind and waits for the flush that carries it. That first
flush is where a writer's own row would first be stored. It then does the same on a second store of the same
place, whose first touch finds the tables made, and once more on that store when it is warm. Last, it times one
``record_after`` of the same statement on a third store, cold and then warm: what a writer's row written inside
its first call would add to that call. It also counts today's drops: 20,000 rows put while no flush can run.

The clock is read here because this is a probe, and no test asserts on it.
"""

import asyncio
import os
import statistics
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence

sys.path.insert(0, ".")

from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from vfs import RecordPlace, SQLiteStorage
from vfs.kernel_store import KernelStore
from vfs.kernel_store.behind import BEHIND_CAPACITY, BehindKind
from vfs.storage.backends.database import DatabaseStorage

RUNS = 7
POSTGRES_URL = os.environ.get("VFS_TEST_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:15419/vfs")


async def touch(store: KernelStore, transaction: object, _rows: Sequence[Mapping[str, object]] = ()) -> None:
    meta = store.tables.meta
    await transaction.execute(update(meta).values(created_at=meta.c.created_at))  # ty: ignore[unresolved-attribute]


def kind() -> BehindKind:
    return BehindKind("probe", touch)


async def first_flush(store: KernelStore) -> float:
    """Milliseconds from one row put behind to the end of the flush that carries it."""
    began = time.perf_counter()
    store.put_behind(store.probe_kind, [{"n": 1}])  # ty: ignore[unresolved-attribute]
    await store.drain()
    return (time.perf_counter() - began) * 1000


async def record(store: KernelStore) -> float:
    began = time.perf_counter()
    await store.record_after(lambda transaction: touch(store, transaction))
    return (time.perf_counter() - began) * 1000


def make(place: RecordPlace) -> KernelStore:
    store = KernelStore(place)
    store.probe_kind = kind()  # ty: ignore[unresolved-attribute]
    store.register_behind(store.probe_kind)  # ty: ignore[unresolved-attribute]
    return store


async def one_place(place: RecordPlace) -> dict[str, float]:
    found: dict[str, float] = {}
    fresh = make(place)
    found["first flush, no kernel table yet"] = await first_flush(fresh)
    await fresh.close()
    second = make(place)
    found["first flush, tables already made"] = await first_flush(second)
    found["a later flush, store warm"] = statistics.median([await first_flush(second) for _ in range(5)])
    await second.close()
    third = make(place)
    found["record_after in a first call, store cold"] = await record(third)
    found["record_after, store warm"] = statistics.median([await record(third) for _ in range(5)])
    await third.close()
    return found


async def drops(place: RecordPlace) -> str:
    store = make(place)
    store.put_behind(store.probe_kind, [{"n": n} for n in range(20_000)])  # ty: ignore[unresolved-attribute]
    after_put = store.dropped
    await store.close()
    store.put_behind(store.probe_kind, [{"n": 0}, {"n": 1}])  # ty: ignore[unresolved-attribute]
    return (
        f"20,000 rows put in one step against a bound of {BEHIND_CAPACITY:,}: {after_put:,} dropped by the bound; "
        f"2 rows put after close: {store.dropped - after_put} more dropped"
    )


async def engine(name: str, places: Sequence[RecordPlace]) -> None:
    print(f"\n## {name}\n")
    runs = [await one_place(place) for place in places[:RUNS]]
    for label in runs[0]:
        values = [run[label] for run in runs]
        print(f"- {label}: median {statistics.median(values):.1f} ms, from {min(values):.1f} to {max(values):.1f}.")
    print(f"- {await drops(places[RUNS])}.")


async def main() -> None:
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
        files = []
        for n in range(RUNS + 1):
            place = SQLiteStorage(path=f"{scratch}/root-{n}.db").record_place
            assert place is not None
            files.append(place)
        await engine("SQLite", files)
    names = [f"probe_{ULID()!s}".lower() for _ in range(RUNS + 1)]
    admin = create_async_engine(POSTGRES_URL)
    async with admin.begin() as conn:
        for name in names:
            await conn.execute(text(f"CREATE SCHEMA {name}"))
    storages = [DatabaseStorage(url=POSTGRES_URL, schema=name) for name in names]
    schemas = []
    for storage in storages:
        place = storage.record_place
        assert place is not None
        schemas.append(place)
    try:
        await engine("Postgres", schemas)
    finally:
        for storage in storages:
            await storage.close()
        async with admin.begin() as conn:
            for name in names:
                await conn.execute(text(f"DROP SCHEMA {name} CASCADE"))
        await admin.dispose()

if __name__ == "__main__":
    asyncio.run(main())
