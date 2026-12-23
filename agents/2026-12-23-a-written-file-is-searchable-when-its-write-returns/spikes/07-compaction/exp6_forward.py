"""The third path for a small write: one packed row a file and one a chunk, tested whole by a read.

    uv run --no-sync python exp6_forward.py sqlite

Study 03 and study 04 choose the fresh tier's shape. This cell exists because the batch threshold is a comparison
with whatever that shape is, and one row a file is the shape their counts favour. ``writes`` meters one call of n
files; ``reads`` reads all L rows for one query, which is what the shape costs a grep, and tests them in a kernel.
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import time
from array import array

from sqlalchemy import text

from common import KIT, Answer, Store, ends, explode, gram_blobs, ptr, save, term_rows
from exp2_live_segments import plans
from exp3_threshold import REPEATS, Feed, middle
from exp4_rebuild import raw_insert
from vfs.storage.backends.database.grep import _plan_groups

SIZES = (1, 10, 30, 100, 300, 1000, 3000, 10_000)


def packed(docs, pieces):  # noqa: ANN001, ANN201
    keys, ids = explode(gram_blobs(docs))
    answer = Answer(KIT.pack_files(len(keys), ptr(keys), ptr(ids)))
    files = list(zip(answer.column(0), answer.blobs(3, 6), strict=True))
    answer.free()
    words: dict[int, list[tuple[str, int]]] = {}
    terms, lengths = term_rows([(i, c) for i, c, _e in pieces])
    for term, chunk, tf in terms:
        words.setdefault(chunk, []).append((term, tf))
    chunks = [(i, dl, " ".join(t if tf == 1 else f"{t} {tf}" for t, tf in words.get(i, ())).encode())
              for (i, _c, _e), dl in zip(pieces, lengths, strict=True)]
    return files, chunks


async def main(engine: str) -> None:
    store = await Store(engine, "exp6").open()
    blob = "BLOB" if engine == "sqlite" else "bytea"
    async with store.begin() as session:
        await session.execute(text(f"CREATE TABLE fwd_files (entry_row bigint PRIMARY KEY, grams {blob})"))
        await session.execute(text(f"CREATE TABLE fwd_chunks (chunk_id bigint PRIMARY KEY, dl int, terms {blob})"))
    feed, out = Feed(), {"engine": engine, "writes": [], "reads": []}
    grams = [[array("q", sorted(g + 1 for g in group)) for group in _plan_groups(plan)] for plan in plans()]
    for n in SIZES:
        cells = []
        for _ in range(REPEATS.get(n, 1)):
            docs, pieces = feed.take(n)
            got: dict = {}
            async with store.meter(got, "cell") as cell:
                files, chunks = packed(docs, pieces)
                async with store.begin() as session:
                    await raw_insert(store, session, "fwd_files", ["entry_row", "grams"], files)
                    await raw_insert(store, session, "fwd_chunks", ["chunk_id", "dl", "terms"], chunks)
                cell["rows"] = len(files) + len(chunks)
                cell["blob_bytes"] = sum(len(r[1]) for r in files) + sum(len(r[2]) for r in chunks)
            got["cell"]["body_bytes"] = sum(len(b.encode()) for _i, b in docs)
            cells.append(got["cell"])
        out["writes"].append({"files": n, **middle(cells)})
        print(out["writes"][-1], file=sys.stderr)
    await store.run("ANALYZE")
    for held in (100, 300, 1000, 2500, 10_000):
        spent = {"grep_fetch": [], "grep_test": [], "search_fetch": []}
        for _turn in range(5):
            async with store.begin() as session:
                mark = time.perf_counter()
                rows = (await session.execute(text(f"SELECT entry_row, grams FROM fwd_files WHERE entry_row <= {held}"))).all()
                spent["grep_fetch"].append(time.perf_counter() - mark)
                mark = time.perf_counter()
                cuts, data = ends([r[1] for r in rows])
                for groups in grams:
                    for want in groups:
                        KIT.files_holding(len(rows), ptr(cuts), data, len(data), ptr(want), len(want))
                spent["grep_test"].append((time.perf_counter() - mark) / len(grams))
                last = await store.scalar(f"SELECT max(chunk_id) FROM fwd_chunks WHERE chunk_id <= {held * 6}")
                mark = time.perf_counter()
                words = (await session.execute(text(f"SELECT chunk_id, dl, terms FROM fwd_chunks WHERE chunk_id <= {last}"))).all()
                spent["search_fetch"].append(time.perf_counter() - mark)
        out["reads"].append({
            "files": held, "grep_rows": len(rows), "grep_bytes": len(data), "search_rows": len(words),
            "search_bytes": sum(len(r[2]) for r in words), **{f"{k}_ms": round(statistics.median(v) * 1000, 2) for k, v in spent.items()}})
        print(out["reads"][-1], file=sys.stderr)
    out["stored"] = {n: await store.size(n) for n in ("fwd_files", "fwd_chunks")}
    out["files_stored"] = feed.file
    save(f"exp6-{engine}", out)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite"))
