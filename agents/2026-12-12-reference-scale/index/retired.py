"""Probe a delete-only full pass and a destroy-only full pass against a fresh store of the surviving files."""

from __future__ import annotations

import asyncio
import sys
from unittest.mock import patch

import baseline
from sqlalchemy import func, select

from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage, indexing

KEEP = [("/a.txt", "amber"), ("/b.txt", "violet"), ("/c.txt", "violet")]
REMOVE = [(f"/old{i}.txt", "amber") for i in range(5)]


async def inspect(store: DatabaseStorage, stage: str) -> None:
    t = store._host.tables
    async with store._host.session_factory() as session:
        pointer = await indexing.current_epoch(session, t)
        live = await indexing.live_set(session, t, pointer)
        current = select(func.count()).where(t.entry.c.kind == "file", t.entry.c.deleted_at.is_(None))
        docs = select(func.sum(t.lex_stats.c.n_docs)).where(t.lex_stats.c.epoch.in_(live))
        terms = select(t.lex_df.c.term, func.sum(t.lex_df.c.df)).where(t.lex_df.c.epoch.in_(live))
        frequencies = dict((await session.execute(terms.group_by(t.lex_df.c.term))).tuples().all())
        n = await session.scalar(docs)
        files = await session.scalar(current)
        chunks = await session.scalar(select(func.count()).select_from(t.chunks))
        mappings = await session.scalar(select(func.count()).select_from(t.lex_docs))
    rank = await store.search(query="amber violet", authority=baseline.SYSTEM)
    grep = await store.grep(pattern="amber", authority=baseline.SYSTEM)
    assert rank.success and grep.success
    baseline.emit(
        "state",
        stage=stage,
        pointer=pointer,
        live=live,
        files=files,
        chunks=chunks,
        mappings=mappings,
        n_docs=n,
        df=frequencies,
        rank=[(str(r.path), r.score) for r in rank.rows],
        grep=[str(r.path) for r in grep.rows],
        warnings=[e.message for e in rank.errors],
    )


async def main(engine: str) -> None:
    baseline.ENGINE = engine
    async with baseline.fixture() as (store, meter):
        await baseline.write(store, KEEP + REMOVE)
        await meter.measure("base", store.rebuild())
        await inspect(store, "base")
        removed = await store.delete(paths=[Path(p) for p, _ in REMOVE], authority=baseline.SYSTEM)
        assert removed.success, removed.errors
        await inspect(store, "deleted")
        await meter.measure("after_delete", store.rebuild())
        await inspect(store, "deleted_rebuilt")
        for path, _ in REMOVE:
            destroyed = await store.destroy(path=Path("/.vfs/trash" + path), authority=baseline.SYSTEM)
            assert destroyed.success, destroyed.errors
        await inspect(store, "destroyed")
        await meter.measure("after_destroy", store.rebuild())
        await inspect(store, "destroyed_rebuilt")
        await meter.measure("refresh", store.refresh())
        await inspect(store, "refreshed")
        with patch.object(indexing, "_work_pending", return_value=True):
            await meter.measure("forced", store.rebuild())
        await inspect(store, "forced")
    async with baseline.fixture() as (store, meter):
        await baseline.write(store, KEEP)
        await meter.measure("fresh", store.rebuild())
        await inspect(store, "fresh")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
