"""The kernel store on each driver: what ``upsert_rows`` counts, what ``preserve_rowcount`` costs, the isolation pin.

Written for the amendment after the first review. Changes no file of the
tree; patches names in memory only.

1. ``upsert_rows`` of 6 fresh rows, of 10,000 fresh rows and of the same
   10,000 rows updated, on a SQLite file, on asyncpg and on psycopg:
   as ``dev`` builds the statement, and with
   ``execution_options(preserve_rowcount=True)`` set on it, the statement
   count of each run beside the count it returns.
2. Whether the set-based ``UPDATE … RETURNING`` runs on each Postgres
   driver, which keeps the executemany rowcount paths off Postgres.
3. A ``connect`` event that sets ``default_transaction_isolation`` to
   ``repeatable read`` on every new connection and commits it, as a
   driver-neutral stand-in for asyncpg's ``server_settings``: what a
   plain connection and a store transaction each run at, on each driver.

Each Postgres run makes its schema through the test harness and drops
it. Run from the repository root with psycopg installed:

    PYTHONPATH=. uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import os
import pathlib
import sys
import tempfile
from typing import Any

from sqlalchemy import event, text
from tests.support.kernel_store import PROBE_KEY, probe_rows, probe_table
from tests.support.server_schemas import server_storage

from vfs import RecordPlace, SQLiteStorage
from vfs.kernel_store import KernelStore
from vfs.kernel_store import store as store_module
from vfs.storage.backends.database.dialects import POSTGRESQL, supports_values_update

BASE = "vfs:vfs@localhost:54320/vfs_bulk"
DRIVERS = {"asyncpg": "VFS_TEST_POSTGRES_URL", "psycopg": "VFS_TEST_POSTGRES_PSYCOPG_URL"}
ORIGINAL = store_module.upsert_constructor


def preserving(profile: Any) -> Any:
    """The store's constructor, with each statement it builds carrying ``preserve_rowcount``."""
    build = ORIGINAL(profile)
    return lambda table: build(table).execution_options(preserve_rowcount=True)


async def counts(store: KernelStore) -> list[tuple[str, int, int]]:
    """Each upsert's returned count and the statements it sent."""
    table = await probe_table(store)
    sent: list[str] = []
    event.listen(store.engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2]))
    found: list[tuple[str, int, int]] = []
    for label, rows in (
        ("6 fresh", probe_rows(6, owner="a")),
        ("10,000 fresh", probe_rows(10_000, owner="b", counter=1)),
        ("10,000 updated", probe_rows(10_000, owner="b", counter=2)),
    ):

        async def write(transaction: Any, rows: list[dict[str, object]] = rows) -> int:
            return await store.upsert_rows(transaction, table, rows, key=PROBE_KEY, update=("counter",))

        before = len(sent)
        written = await store.commit(write)
        found.append((label, written, sum(1 for sql in sent[before:] if sql.startswith("INSERT"))))
    return found


async def run_counts(place: RecordPlace, name: str) -> None:
    for mode in ("dev", "preserve_rowcount"):
        store_module.upsert_constructor = ORIGINAL if mode == "dev" else preserving
        store = KernelStore(place)
        try:
            print(f"{name}, {mode}: {await counts(store)}")
        finally:
            await store.close()
            store_module.upsert_constructor = ORIGINAL


async def isolation(name: str) -> None:
    async with server_storage(DRIVERS[name]) as storage:
        place = storage.record_place
        assert place is not None
        store = KernelStore(place)

        def repeatable(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("SET default_transaction_isolation TO 'repeatable read'")
            cursor.close()
            dbapi_connection.commit()

        event.listen(store.engine.sync_engine, "connect", repeatable)
        try:
            async with store.engine.connect() as connection:
                plain = (await connection.execute(text("SHOW transaction_isolation"))).scalar_one()

            async def read(transaction: Any) -> str:
                return (await transaction.execute(text("SHOW transaction_isolation"))).scalar_one()

            print(f"{name}: plain connection {plain!r}; store query {await store.query(read)!r}")
        finally:
            await store.close()


async def main() -> int:
    for name, variable in DRIVERS.items():
        os.environ[variable] = f"postgresql+{name}://{BASE}"
    with tempfile.TemporaryDirectory() as folder:
        place = SQLiteStorage(path=str(pathlib.Path(folder) / "probe.db")).record_place
        assert place is not None
        await run_counts(place, "sqlite")
    for name, variable in DRIVERS.items():
        async with server_storage(variable) as storage:
            place = storage.record_place
            assert place is not None
            await run_counts(place, name)
            dialect = storage._host.engine.sync_engine.dialect
            print(
                f"{name}: supports_values_update {supports_values_update(POSTGRESQL, dialect)};"
                f" supports_sane_multi_rowcount {dialect.supports_sane_multi_rowcount}"
            )
    for name in DRIVERS:
        await isolation(name)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
