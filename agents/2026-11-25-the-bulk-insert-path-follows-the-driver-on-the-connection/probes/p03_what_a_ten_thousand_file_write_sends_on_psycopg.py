"""What one 10,000-file write sends on psycopg 3 under the spec's option (a): Core's branch left as it is.

The Postgres profile's bulk_insert is pinned to "core" for the run, the
mode the spec's bulk_insert_mode takes on a driver that is not asyncpg.
Three counters, each an operation count:

- SQLAlchemy: every INSERT that reaches before_cursor_execute, with its
  executemany flag and its parameter-set count;
- psycopg: every AsyncCursor.executemany call and its parameter-set
  count, and which of psycopg's two executemany generators ran it, the
  pipelined one or the one without a pipeline (psycopg enters its
  pipeline through a private context manager, so the generator is the
  observable seam);
- the server: rows inserted per table, read from pg_stat_user_tables
  after the write, a count the server keeps.

Wire round trips are counted separately with strace (see the review):

    strace -f -e trace=sendto,recvfrom -o <log> uv run --no-sync python <this file>

Run from the repository root with psycopg installed into the environment:

    PROBE_URL=postgresql+psycopg://vfs:vfs@localhost:54320/vfs_bulk uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import sys
from collections import Counter
from uuid import uuid4

import psycopg
from psycopg import pq
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import dialects
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ.get("PROBE_URL", "postgresql+psycopg://vfs:vfs@localhost:54320/vfs_bulk")
FILES = int(os.environ.get("PROBE_FILES", "10000"))


async def schema(name: str, *, create: bool) -> None:
    engine = create_async_engine(URL)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {name}" if create else f"DROP SCHEMA {name} CASCADE"))
    finally:
        await engine.dispose()


async def main() -> int:
    dialects.PROFILES["postgresql"] = dataclasses.replace(dialects.POSTGRESQL, bulk_insert="core")
    print(f"psycopg {psycopg.__version__}, libpq {pq.version()}, pipeline supported={psycopg.Pipeline.is_supported()}")
    executemany_calls: list[tuple[int, str]] = []
    generators = Counter()
    original_executemany = psycopg.AsyncCursor.executemany
    piped = psycopg.AsyncCursor._executemany_gen_pipeline
    unpiped = psycopg.AsyncCursor._executemany_gen_no_pipeline

    async def counted_executemany(self, query, params_seq, *, returning=False):  # noqa: ANN001, ANN202
        params = list(params_seq)
        result = await original_executemany(self, query, params, returning=returning)
        sql = query if isinstance(query, str) else repr(query)
        executemany_calls.append((len(params), " ".join(sql.split()[:3])))
        return result

    def counted_piped(self, *arguments):  # noqa: ANN001, ANN202
        generators["pipeline"] += 1
        return piped(self, *arguments)

    def counted_unpiped(self, *arguments):  # noqa: ANN001, ANN202
        generators["no pipeline"] += 1
        return unpiped(self, *arguments)

    psycopg.AsyncCursor.executemany = counted_executemany  # type: ignore[method-assign]
    psycopg.AsyncCursor._executemany_gen_pipeline = counted_piped  # type: ignore[method-assign]
    psycopg.AsyncCursor._executemany_gen_no_pipeline = counted_unpiped  # type: ignore[method-assign]

    name = f"vfs_probe_{uuid4().hex[:10]}"
    await schema(name, create=True)
    storage = PostgresStorage(url=URL, schema=name, embedder=HashEmbeddingProvider())
    sa_inserts: Counter[tuple[str, bool]] = Counter()
    sa_rows: Counter[tuple[str, bool]] = Counter()
    sa_statements = Counter()
    try:
        assert (await storage.mkdir(path=Path("/warm"))).success

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def count(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001, ARG001
            sa_statements["all"] += 1
            if statement.startswith("INSERT INTO"):
                key = (statement.split()[2], executemany)
                sa_inserts[key] += 1
                sa_rows[key] += len(parameters) if executemany else 1

        executemany_calls.clear()
        generators.clear()
        entries = [
            Entry(path=Path(f"/lake/d{i // 500:02}/r{i:05}.json"), content=f'{{"n": {i}, "w": "needle"}}')
            for i in range(FILES)
        ]
        result = await storage.write(entries=entries, parents=True)
        print(f"write success={result.success} observations={len(result.observations)}")
        print(f"SQLAlchemy statements in the write: {sa_statements['all']}")
        for (table, many), pages in sorted(sa_inserts.items()):
            print(f"  INSERT {table} executemany={many}: statements={pages} parameter sets={sa_rows[(table, many)]}")
        print(f"psycopg executemany calls: {len(executemany_calls)}")
        for rows, head in executemany_calls:
            print(f"  rows={rows} sql={head}")
        print(f"psycopg executemany generators run: {dict(generators)}")
        engine = create_async_engine(URL)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT pg_stat_force_next_flush()"))
                rows = (
                    await conn.execute(
                        text(
                            "SELECT relname, n_tup_ins FROM pg_stat_user_tables WHERE schemaname = :s AND n_tup_ins > 0 ORDER BY relname"
                        ),
                        {"s": name},
                    )
                ).all()
        finally:
            await engine.dispose()
        print("server rows inserted per table (pg_stat_user_tables.n_tup_ins, whole run):", dict(rows))
    finally:
        await storage.close()
        await schema(name, create=False)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
