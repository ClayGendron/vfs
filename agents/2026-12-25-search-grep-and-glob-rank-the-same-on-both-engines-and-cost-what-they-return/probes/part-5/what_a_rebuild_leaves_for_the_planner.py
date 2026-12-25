"""What statistics a rebuild leaves on Postgres today, and how ANALYZE (SKIP_LOCKED) behaves beside other sessions."""

from __future__ import annotations

import asyncio
import secrets

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()


async def main() -> None:
    schema = f"vfs_p_{secrets.token_hex(4)}"
    storage = PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider())
    other = create_async_engine(URL)
    tables = storage._host.tables
    named = [
        tables.entry, tables.content, tables.fresh, tables.chunks, tables.segments, tables.edges, tables.posting_list,
        tables.lex_docs, tables.lex_df, tables.lex_postings, tables.signals,
    ]  # fmt: skip

    async def known() -> str:
        async with other.connect() as conn:
            rows = await conn.execute(
                text("SELECT relname, reltuples::int FROM pg_class WHERE relnamespace = CAST(:s AS regnamespace) "
                     "AND relkind = 'r'"), {"s": schema}
            )  # fmt: skip
            found = {row.relname: row.reltuples for row in rows}
        return ", ".join(f"{t.name} {found[t.name]}" for t in named)

    try:
        entries = [Entry(path=Path(f"/d{n % 9}/f{n}.md"), content=f"alpha w{n} [l](f{n + 9}.md)\n") for n in range(300)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        print(f"- after a rebuild today, the rows the planner knows (-1 is never gathered): {await known()}")
        # An open write to the chunks and an open read of them, while the statement runs.
        writer, reader = await other.connect(), await other.connect()
        await writer.execute(text(f"UPDATE {tables.chunks.fullname} SET content = content"))
        await reader.execute(text(f"SELECT count(*) FROM {tables.chunks.fullname}"))
        async with storage._host.engine.begin() as conn:
            for table in named:
                await conn.exec_driver_sql(f"ANALYZE (SKIP_LOCKED) {table.fullname}")
        print(f"- after ANALYZE (SKIP_LOCKED) of each, beside an open write and an open read: {await known()}")
        await writer.rollback()
        await reader.rollback()
        # A rival that holds the lock ANALYZE takes.
        await writer.execute(text(f"LOCK TABLE {tables.chunks.fullname} IN SHARE UPDATE EXCLUSIVE MODE"))
        async with storage._host.engine.begin() as conn:
            await conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            await conn.exec_driver_sql(f"ANALYZE (SKIP_LOCKED) {tables.chunks.fullname}")
        print("- beside a session that holds the lock ANALYZE takes: it returned and did not wait")
        modes = "SELECT mode FROM pg_locks WHERE relation = CAST(:t AS regclass) AND granted AND pid = pg_backend_pid()"
        await writer.rollback()
        async with storage._host.engine.begin() as conn:
            await conn.exec_driver_sql(f"ANALYZE (SKIP_LOCKED) {tables.chunks.fullname}")
            held = (await conn.execute(text(modes), {"t": tables.chunks.fullname})).scalars().all()
        print(f"- the lock it holds on the table until its transaction ends: {held}")
        await writer.close()
        await reader.close()
        role = f"vfs_r_{secrets.token_hex(4)}"
        async with other.begin() as conn:
            await conn.exec_driver_sql(f"CREATE ROLE {role}")
            await conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA {schema} TO {role}")
        async with other.connect() as conn:
            await conn.exec_driver_sql(f"SET ROLE {role}")
            await conn.exec_driver_sql(f"ANALYZE (SKIP_LOCKED) {tables.chunks.fullname}")
            print("- by a role that does not own the table: no error")
            await conn.exec_driver_sql("RESET ROLE")
            await conn.rollback()
        async with other.begin() as conn:
            await conn.exec_driver_sql(f"DROP OWNED BY {role}")
            await conn.exec_driver_sql(f"DROP ROLE {role}")
    finally:
        await storage.close()
        async with other.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await other.dispose()


asyncio.run(main())
