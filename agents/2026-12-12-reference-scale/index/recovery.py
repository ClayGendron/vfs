"""Check the surviving scratch schema after an interrupted Postgres wide run."""

from __future__ import annotations

import asyncio
import os
import re
import sys
from contextlib import ExitStack

import baseline
from sqlalchemy import URL, select

from vfs.storage.backends.database import DatabaseStorage


async def main(operation: str, schema: str) -> None:
    baseline.ENGINE = "postgres"
    if not re.fullmatch(r"bench_[0-9a-f]{32}", schema):
        raise ValueError("expected a generated benchmark schema")
    url = URL.create(
        "postgresql+asyncpg",
        username=os.environ["PGUSER"],
        host=os.environ["PGHOST"],
        port=int(os.environ["PGPORT"]),
        database="idx",
    )
    store = DatabaseStorage(url=url, schema=schema)
    try:
        refused = await store._host.ensure_ready()
        assert refused is None, refused
        t = store._host.tables.index_state
        async with store.engine.connect() as conn:
            row = (
                await conn.execute(select(t.c.current_gram_epoch, t.c.index_generation, t.c.lease_holder.is_not(None)))
            ).one()
        baseline.emit("after_stop", pointer=row[0], generation=row[1], lease_present=row[2])
        if tuple(row) != (1, 2, True):
            raise ValueError("expected surviving base and one delta with a held lease")
        await baseline.sizes(store, "before_retry")
        if operation == "inspect":
            result = await store.rebuild()
            baseline.emit("early_retry", success=result.success, errors=[e.message for e in result.errors])
            assert not result.success and result.errors[0].retryable
        elif operation == "retry":
            with ExitStack() as stack:
                meter = baseline.Meter(store, stack)
                await meter.measure("fold_or_dirty", store.rebuild(), n=10000)
                await baseline.sizes(store, "folded")
    finally:
        await store.close()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
