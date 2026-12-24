"""One write call of n files: its index rows as loose rows, or as a segment of its own.

    uv run --no-sync python exp3_threshold.py sqlite

The store already holds a 10,000-file base segment and 1,250 files of loose rows, so inserts land in B-trees of
ordinary depth. Each cell is one transaction, metered from bodies and chunks in memory to its commit; the write's
own rows are the same on both paths and are left out. Small n repeat and the median is kept. On Postgres each cell
runs twice: straight on, and right after a CHECKPOINT, when every page first touched goes to the WAL whole.
"""

from __future__ import annotations

import asyncio
import statistics
import sys

from common import Store, chunks_of, save
from corpus07 import documents
from tiers import loose_path, segment_path, ulid

SIZES = {"sqlite": [1, 10, 30, 100, 300, 1000, 3000, 10_000], "postgresql": [1, 10, 30, 100, 300, 1000, 3000, 10_000]}
LOOSE_MOST = {"sqlite": 10_000, "postgresql": 1000}
REPEATS = {1: 9, 10: 5, 30: 5, 100: 3}


class Feed:
    """Files in order, under entry row ids and chunk ids that only grow; the same files can be taken twice."""

    def __init__(self) -> None:
        self.file = self.row = self.chunk = 0

    def take(self, n: int, *, again: bool = False):  # noqa: ANN201
        at = self.file - n if again else self.file
        files = documents(at, at + n)
        docs, pieces = [], []
        for (_p, body), chunks in zip(files, chunks_of(files), strict=True):
            self.row += 1
            docs.append((self.row, body))
            for content in chunks:
                self.chunk += 1
                pieces.append((self.chunk, content, ulid(self.row)))
        self.file = at + n
        return docs, pieces


def middle(cells: list[dict]) -> dict:
    return {k: round(statistics.median(c[k] for c in cells), 4) for k in cells[0]}


async def main(engine: str) -> None:
    store = await Store(engine, "exp3").open()
    feed, out = Feed(), {"engine": engine, "cells": []}
    docs, pieces = feed.take(10_000)
    async with store.begin() as session:
        await segment_path(store, session, 1, None, docs, pieces, {})
    docs, pieces = feed.take(1250)
    async with store.begin() as session:
        await loose_path(store, session, docs, pieces, {})
    epoch = 1
    for n in SIZES[engine]:
        for checkpoint in (False, True) if engine == "postgresql" else (False,):
            cells: dict[str, list[dict]] = {"loose": [], "segment": []}
            for _ in range(REPEATS.get(n, 1)):
                for path in cells:
                    if path == "loose" and n > LOOSE_MOST[engine]:
                        feed.take(n)
                        continue
                    docs, pieces = feed.take(n, again=path == "segment")
                    got: dict = {}
                    if checkpoint:
                        await store.run("CHECKPOINT")
                    async with store.meter(got, "cell") as cell:
                        async with store.begin() as session:
                            if path == "loose":
                                await loose_path(store, session, docs, pieces, cell)
                            else:
                                epoch += 1
                                await segment_path(store, session, epoch, 1, docs, pieces, cell)
                    got["cell"]["body_bytes"] = sum(len(b.encode()) for _i, b in docs)
                    cells[path].append(got["cell"])
            for path, held in cells.items():
                if held:
                    out["cells"].append({"files": n, "path": path, "after_checkpoint": checkpoint, **middle(held)})
                    print(out["cells"][-1], file=sys.stderr)
    out["stored"] = {name: await store.size(name) for name in ("fresh_grams", "fresh_terms", "fresh_docs", "vfs_grams_posting_list", "vfs_lex_df", "vfs_lex_postings", "vfs_lex_docs")}
    out["loose_rows"] = {name: await store.scalar(f"SELECT count(*) FROM {name}") for name in ("fresh_grams", "fresh_terms", "fresh_docs")}
    save(f"exp3-{engine}", out)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite"))
