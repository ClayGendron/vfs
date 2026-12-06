"""Probe of 2026-12-06: the statements of the session row, run on the kernel store over SQLite.

A stand-in `vfs_sessions` with the key, indexes and timestamps of decision 2 (less its two name
columns) is made in a commit of a real `KernelStore`, and the statements of decisions 6, 7 and 12
are run against it. Run from the main
checkout, whose native extension serves, with this worktree's `src` first on the path:

    cd /Users/claygendron/Git/Repos/vfs && PYTHONPATH=<worktree>/src uv run python <this file>

Each line printed is one claim the spec quotes. Nothing here reads a clock but the store's own.
"""

from __future__ import annotations

import asyncio
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    UniqueConstraint,
    event,
    func,
    select,
    text,
    update,
)

from vfs.authority import Authority, Principal, owner_key
from vfs.kernel_store import KernelStore
from vfs.models.rows import BytewiseString
from vfs.storage.protocol import RecordPlace

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def sessions_table(metadata: MetaData) -> Table:
    return Table(
        "vfs_sessions",
        metadata,
        Column("session_key", BigInteger().with_variant(Integer, "sqlite"), Identity(), primary_key=True),
        Column("id", BytewiseString(255), nullable=True),
        Column("owner_key", BytewiseString(64), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("last_used_at", DateTime(timezone=True), nullable=False),
        Column("removed_at", DateTime(timezone=True), nullable=True),
        UniqueConstraint("id", name="uq_vfs_sessions_id"),
        Index("ix_vfs_sessions_owner_id", "owner_key", "id"),
        Index("ix_vfs_sessions_last_used_at", "last_used_at"),
        Index(
            "ix_vfs_sessions_removed_at",
            "removed_at",
            sqlite_where=text("removed_at IS NOT NULL"),
            postgresql_where=text("removed_at IS NOT NULL"),
        ),
        sqlite_autoincrement=True,
    )


def counting(store: KernelStore) -> list[str]:
    sent: list[str] = []
    skipped = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")

    def record(_conn, _cursor, statement, _parameters, _context, _executemany) -> None:  # noqa: ANN001
        if not statement.lstrip().upper().startswith(skipped):
            sent.append(statement.split()[0].upper())

    event.listen(store.engine.sync_engine, "before_cursor_execute", record)
    return sent


async def claim(store: KernelStore, table: Table, session_id: str, key: str) -> str:
    """The flush's claim of decision 6: read, insert where absent, read again; the owner key that holds the id."""

    async def body(transaction) -> str:  # noqa: ANN001
        found = (await transaction.execute(select(table.c.owner_key).where(table.c.id == session_id))).scalar()
        if found is not None:
            return found
        row = {"id": session_id, "owner_key": key, "created_at": NOW, "last_used_at": NOW}
        await store.upsert_rows(transaction, table, [row], key=("id",), update=())
        return (await transaction.execute(select(table.c.owner_key).where(table.c.id == session_id))).scalar_one()

    return await store.commit(body)


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "probe.db"
        store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)))
        metadata = MetaData()
        table = sessions_table(metadata)

        async def make(transaction) -> None:  # noqa: ANN001
            connection = await transaction.connection()
            await connection.run_sync(metadata.create_all)

        await store.commit(make)

        keys = [owner_key(Authority.of(Principal(f"user{n}"))) for n in range(8)]
        sent = counting(store)
        winners = await asyncio.gather(*(claim(store, table, "conv_1", key) for key in keys))
        rows = await store.query(lambda t: t.execute(select(func.count()).select_from(table)))
        print("eight claims of one id by eight owners at once:", rows.scalar_one(), "row,", len(set(winners)), "winner")
        print("statements of the eight claims, in order:", sent)

        sent.clear()
        await claim(store, table, "conv_2", keys[0])
        print("statements of one first claim (read, insert, read):", sent)

        async def two_markers(transaction) -> int:  # noqa: ANN001
            for key in keys[:2]:
                row = {"id": None, "owner_key": key, "created_at": NOW, "last_used_at": NOW, "removed_at": NOW}
                await transaction.execute(table.insert().values(row))
            return (await transaction.execute(select(func.count()).where(table.c.id.is_(None)))).scalar_one()

        print("rows with a null id under the unique constraint:", await store.commit(two_markers))

        sent.clear()

        async def remove(transaction) -> list[tuple[int, datetime]]:  # noqa: ANN001
            statement = (
                update(table)
                .where(table.c.id == "conv_2", table.c.owner_key == keys[0])
                .values(id=None, removed_at=NOW + timedelta(seconds=1))
                .returning(table.c.session_key, table.c.last_used_at)
            )
            return list((await transaction.execute(statement)).all())

        marked = await store.commit(remove)
        print("a removal's mark, one UPDATE ... RETURNING:", len(marked), "row returned,", sent)

        sent.clear()
        again = await claim(store, table, "conv_2", keys[1])
        print("the freed id taken by another owner:", again == keys[1], "in", len(sent), "statements")

        family = MetaData()
        Table("vfs_kernel_meta", family, Column("id", Integer, primary_key=True))
        sessions_table(family)
        names = tuple(t.name for t in reversed(family.sorted_tables))
        print("one table more, its drop order:", names)
        await store.close()


asyncio.run(main())
