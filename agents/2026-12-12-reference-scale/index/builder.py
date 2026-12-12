"""Run the production lexical phase alone with ten controlled chunks per covered file."""

from __future__ import annotations

import asyncio
import sys
import time
from typing import TYPE_CHECKING, Any

import baseline
from sqlalchemy import event, func, select
from tests.support.database_helpers import writer_engine
from ulid import ULID

from vfs.offload import offload_pool
from vfs.results import Maintenance
from vfs.storage.backends.database import indexing, lexical

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

CHUNKS = 10
PREFIX = "amber violet lantern light green paper yellow planet answer path mail work readers search Monday " * 4


async def main(engine: str, files: int) -> None:
    baseline.ENGINE = engine
    n = files * CHUNKS
    pg = engine == "postgres"
    if pg:
        source = f"SELECT i, lpad(to_hex(i/{CHUNKS}),32,'0')::uuid AS k FROM generate_series(0,{n - 1}) g(i)"
    else:
        source = f"""WITH RECURSIVE g(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM g WHERE i<{n - 1})
                     SELECT i, CAST(printf('%016d',i/{CHUNKS}) AS BLOB) AS k FROM g"""
    covered = {str(ULID.from_bytes(i.to_bytes(16, "big") if pg else f"{i:016d}".encode())): 1 for i in range(files)}
    async with baseline.fixture() as (store, meter):
        t = store._host.tables
        async with writer_engine(store._host.engine).begin() as c:
            if pg:
                await c.exec_driver_sql(f"SET LOCAL search_path TO {t.entry.schema}, public")
            await c.exec_driver_sql(f"""INSERT INTO vfs_chunks(entry_id,chunk_index,line_start,line_end,encoded,content)
                SELECT k,i%{CHUNKS},1,1,true,'{PREFIX}' || (i%1000) FROM ({source}) p""")
            await c.exec_driver_sql("ANALYZE vfs_chunks")
            page = lexical.lexical_scan_page(t, after=n // 2)
            sql = str(page.compile(dialect=c.dialect, compile_kwargs={"literal_binds": True}))
            plan = await c.exec_driver_sql(("EXPLAIN (COSTS OFF) " if pg else "EXPLAIN QUERY PLAN ") + sql)
            baseline.emit("plan", details=[r[-1].replace(str(t.entry.schema) + ".", "") for r in plan])
        calls = 0
        returned = 0
        cpu = 0.0

        def count(conn: Any, cursor: Any, sql: str, parameters: Any, context: Any, many: bool) -> None:
            nonlocal calls, returned
            if sql.startswith("SELECT") and "vfs_chunks.id" in sql and "LIMIT" in sql:
                calls += 1
                returned += len(cursor._rows)

        async def build(session: AsyncSession) -> Maintenance:
            nonlocal cpu
            start = time.process_time()
            await indexing.build_lexical_epoch(session, t, 1, offload_pool(), covered)
            cpu = time.process_time() - start
            return Maintenance(ops=("rebuild",))

        event.listen(store.engine.sync_engine, "after_cursor_execute", count)
        await meter.measure(
            "lexical", store._execute_maintenance("rebuild", build, Maintenance), visits=True, files=files
        )
        event.remove(store.engine.sync_engine, "after_cursor_execute", count)
        await baseline.sizes(store, "lexical_rows")
        async with store._host.engine.connect() as conn:
            df = (await conn.execute(select(func.sum(t.lex_df.c.df)))).scalar_one()
            blocks = (await conn.execute(select(func.sum(t.lex_postings.c.doc_count)))).scalar_one()
            size = (await conn.execute(select(func.sum(func.length(t.chunks.c.content))))).scalar_one()
        baseline.emit(
            "keyset",
            pages=calls,
            returned=returned,
            bindings=int(df),
            block_docs=int(blocks),
            characters=int(size),
            client_cpu_seconds=round(cpu, 5),
        )
        assert returned == meter.stats["lexical_docs"] == n and df == blocks


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], int(sys.argv[2])))
