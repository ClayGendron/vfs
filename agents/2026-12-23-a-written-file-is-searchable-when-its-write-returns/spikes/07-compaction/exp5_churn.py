"""What insert-then-delete churn does to each engine: whole epochs replaced, and a loose tier filled and folded.

    uv run --no-sync python exp5_churn.py sqlite

``epochs``: a 10,000-file epoch is built beside the last one, then the last one is deleted, for ``ROUNDS`` rounds. ``mixed``:
the same with a loose tier of ``FILLS`` files filled and folded (deleted under a WHERE, as a fold with rivals must)
several times between epochs. Then the store is compacted (VACUUM) and one more epoch is built. Each cell carries the
build's seconds and WAL, the delete's, and the table and file sizes. Postgres adds dead tuples, and the cost of a
plain VACUUM of the loose tables; autovacuum is left at the server's own setting.
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import time

from sqlalchemy import text

from common import Store, save
from exp3_threshold import Feed
from tiers import loose_path, segment_path

INDEX = ("vfs_grams_posting_list", "vfs_lex_docs", "vfs_lex_df", "vfs_lex_postings", "vfs_lex_stats")
LOOSE = ("fresh_grams", "fresh_terms", "fresh_docs")
ROUNDS = {"sqlite": 8, "postgresql": 4}
FILLS = {"sqlite": (3, 1250), "postgresql": (2, 300)}


async def drop_epoch(store: Store, epoch: int) -> None:
    async with store.begin() as session:
        for name in INDEX:
            await session.execute(text(f"DELETE FROM {name} WHERE epoch = {epoch}"))


async def fold_loose(store: Store, docs, pieces) -> None:  # noqa: ANN001
    async with store.begin() as session:
        await session.execute(text(f"DELETE FROM fresh_grams WHERE entry_row <= {docs[-1][0]}"))
        await session.execute(text(f"DELETE FROM fresh_terms WHERE chunk_id <= {pieces[-1][0]}"))
        await session.execute(text(f"DELETE FROM fresh_docs WHERE chunk_id <= {pieces[-1][0]}"))


async def main(engine: str) -> None:
    out: dict = {"engine": engine}
    rounds, (times, files) = ROUNDS[engine], FILLS[engine]
    for label in ("epochs", "mixed"):
        store = await Store(engine, f"exp5-{label}").open()
        feed, cells = Feed(), []
        docs, pieces = feed.take(10_000)
        epoch = 1
        async with store.begin() as session:
            await segment_path(store, session, epoch, None, docs, pieces, {})
        for turn in range(rounds + 1):
            cell: dict = {"round": turn + 1}
            if turn == rounds:
                mark = time.perf_counter()
                if engine == "postgresql":
                    for name in (*INDEX, *LOOSE):
                        await store.run(f"VACUUM FULL {name}")
                else:
                    await store.host.engine.dispose()
                    raw = sqlite3.connect(store.file, isolation_level=None)
                    raw.execute("VACUUM")
                    raw.close()
                cell["after_full_vacuum_seconds"] = round(time.perf_counter() - mark, 2)
            if label == "mixed" and turn < rounds:
                fills = []
                for _ in range(times):
                    some = feed.take(files)
                    got: dict = {}
                    async with store.meter(got, "fill"):
                        async with store.begin() as session:
                            await loose_path(store, session, *some, {})
                    async with store.meter(got, "fold_delete"):
                        await fold_loose(store, *some)
                    fills.append({k: (v["seconds"], v["wal_bytes"]) for k, v in got.items()})
                cell["loose"] = fills
                cell["loose_bytes"] = await store.size(*LOOSE)
                if engine == "postgresql":
                    cell["loose_dead"] = await store.scalar("SELECT sum(n_dead_tup)::bigint FROM pg_stat_user_tables WHERE relname LIKE 'fresh_%'")
                    mark = time.perf_counter()
                    for name in LOOSE:
                        await store.run(f"VACUUM {name}")
                    cell["loose_vacuum_seconds"] = round(time.perf_counter() - mark, 2)
            got = {}
            async with store.meter(got, "build"):
                async with store.begin() as session:
                    await segment_path(store, session, epoch + 1, None, docs, pieces, {})
            async with store.meter(got, "drop"):
                await drop_epoch(store, epoch)
            epoch += 1
            cell |= {f"{k}_{m}": v[m] for k, v in got.items() for m in ("seconds", "client_cpu", "wal_bytes")}
            cell["index_bytes"] = await store.size(*INDEX)
            if engine == "sqlite":
                cell["file_bytes"] = store.file.stat().st_size
                cell["free_pages"] = await store.scalar("PRAGMA freelist_count")
            cells.append(cell)
            print(label, cell, file=sys.stderr)
        out[label] = cells
        save(f"exp5-{engine}", out)
        await store.close()
    save(f"exp5-{engine}", out)


if __name__ == "__main__":
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite"))
