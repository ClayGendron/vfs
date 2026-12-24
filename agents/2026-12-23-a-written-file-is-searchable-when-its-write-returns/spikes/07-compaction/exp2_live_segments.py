"""Query cost against K live segments, and against L files of loose rows.

    uv run --no-sync python exp2_live_segments.py sqlite

Segments, oldest first: a 20,000-file base, three batches of 10,000, then 96 refreshes of 125 files. A live set of
K is the first K of them, so K = 1, 4, 16, 48, 100 holds 20,000, 50,000, 51,500, 55,500 and 62,000 files. The
control ``K = 1, whole`` holds the same 62,000 files in one segment, which separates the cost of segments from the
cost of files. The reads are the tree's own: grep's ``_index_doc_ids`` and search's ``lexical_stats`` with
``chunk_ranking``. Each query runs seven times warm and its median is kept; rows and bytes are what the statements
returned. The loose tables then hold the first L files after the batches, read by one statement a query.
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import time

from sqlalchemy import text

from common import Store, save
from exp3_threshold import Feed
from tiers import loose_path, segment_of_parts
from vfs.models.lexical import tokenize
from vfs.pattern_matching import compile_verifier
from vfs.models.code_grams import gram_query
from vfs.storage.backends.database.grep import _index_doc_ids, _plan_groups
from vfs.storage.backends.database.lexical import chunk_ranking, lexical_stats

BATCHES, SMALL, SMALL_FILES = 3, 96, 125
KS = (1, 4, 16, 48, 100)
WHOLE = 1000
PART = 2500
PATTERNS = ["compareAndSet", "return null", "TODO", "import java.util", "getElementById", "static inline void",
            "segment merge policy", "def __init__", "deadlock", "checkpoint_timeout", "https?://[a-z]+", "NullPointerException"]
QUERIES = ["merge policy segments", "how to configure the write ahead log", "thread pool executor", "vector index recall",
           "license", "return the value of the field", "checkpoint", "parse json response error"]


class Rows(list):
    def all(self):  # noqa: ANN201
        return self

    def one(self):  # noqa: ANN201
        return self[0]


class Counting:
    """A session that materializes each answer and counts statements, rows and blob bytes."""

    def __init__(self, session) -> None:  # noqa: ANN001
        self.session, self.statements, self.rows, self.bytes = session, 0, 0, 0

    async def execute(self, statement):  # noqa: ANN001, ANN201
        rows = Rows((await self.session.execute(statement)).all())
        self.statements += 1
        self.rows += len(rows)
        self.bytes += sum(len(cell) for row in rows for cell in row if isinstance(cell, (bytes, memoryview)))
        return rows


async def timed(store: Store, read) -> dict:  # noqa: ANN001
    seconds = []
    for _ in range(7):
        async with store.begin() as session:
            counting = Counting(session)
            mark = time.perf_counter()
            got = await read(counting)
            seconds.append(time.perf_counter() - mark)
    return {"ms": statistics.median(seconds) * 1000, "statements": counting.statements, "rows": counting.rows, "bytes": counting.bytes, "answer": got}


def spread(cells: list[dict]) -> dict:
    out = {k: round(statistics.mean(c[k] for c in cells), 2) for k in ("ms", "statements", "rows", "bytes", "answer")}
    return out | {"ms_worst": round(max(c["ms"] for c in cells), 2), "rows_worst": max(c["rows"] for c in cells)}


def plans() -> list:
    return [gram_query(compile_verifier(p, fixed_strings=False, word_regexp=False, case_mode="sensitive").gram_plan()) for p in PATTERNS]


async def measure(store: Store, live: tuple[int, ...]) -> dict:
    host, t = store.host, store.tables

    async def grep(plan, session):  # noqa: ANN001, ANN202
        _ids, count = await _index_doc_ids(session, t, host.profile, host.membership_budget, live, plan, None)
        return count

    async def search(query, session):  # noqa: ANN001, ANN202
        terms = tokenize(query)
        stats = await lexical_stats(session, t, host.profile, live, terms, host.membership_budget)
        present = [term for term in terms if term in stats.terms]
        return len(await chunk_ranking(session, t, live, stats, present, 60, None, host.profile, host.membership_budget))

    return {
        "grep": spread([await timed(store, lambda s, p=plan: grep(p, s)) for plan in PLANS]),
        "search": spread([await timed(store, lambda s, q=query: search(q, s)) for query in QUERIES]),
    }


async def measure_loose(store: Store) -> dict:
    async def grep(plan, session):  # noqa: ANN001, ANN202
        found: set[int] = set()
        for group in _plan_groups(plan):
            keys = ",".join(map(str, group))
            sql = f"SELECT entry_row FROM fresh_grams WHERE gram_key IN ({keys}) GROUP BY entry_row HAVING count(*) = {len(group)}"
            found.update(r[0] for r in await session.execute(text(sql)))
        return len(found)

    async def search(query, session):  # noqa: ANN001, ANN202
        keys = ",".join(f"'{term}'" for term in dict.fromkeys(tokenize(query)))
        sql = f"SELECT f.term, f.chunk_id, f.tf, d.dl FROM fresh_terms f JOIN fresh_docs d ON d.chunk_id = f.chunk_id WHERE f.term IN ({keys})"
        return len(await session.execute(text(sql)))

    visited = []
    for plan in PLANS:
        keys = ",".join(str(g) for group in _plan_groups(plan) for g in group)
        visited.append(await store.scalar(f"SELECT count(*) FROM fresh_grams WHERE gram_key IN ({keys})"))
    out = {
        "grep": spread([await timed(store, lambda s, p=plan: grep(p, s)) for plan in PLANS]),
        "search": spread([await timed(store, lambda s, q=query: search(q, s)) for query in QUERIES]),
    }
    out["grep"]["index_rows_visited"] = round(statistics.mean(visited))
    return out


async def main(engine: str) -> None:
    store = await Store(engine, "exp2").open()
    out: dict = {"engine": engine, "live": [], "loose": []}
    feed, body_bytes = Feed(), 0
    sizes = [20_000, *[10_000] * BATCHES, *[SMALL_FILES] * SMALL]

    def parts(files: int):  # noqa: ANN202
        nonlocal body_bytes
        for at in range(0, files, PART):
            docs, pieces = feed.take(min(PART, files - at))
            body_bytes += sum(len(body.encode()) for _i, body in docs)
            yield docs, pieces

    for epoch, files in enumerate(sizes, 1):
        async with store.begin() as session:
            await segment_of_parts(store, session, epoch, None if epoch == 1 else 1, parts(files), {})
    feed, body_bytes = Feed(), 0
    async with store.begin() as session:
        await segment_of_parts(store, session, WHOLE, None, parts(sum(sizes)), {})
    if engine == "postgresql":
        await store.run("VACUUM ANALYZE")
    else:
        await store.run("ANALYZE")
    out["bytes"] = {}
    for label, where in (("base", "= 1"), ("batches", "BETWEEN 2 AND 4"), ("small", "BETWEEN 5 AND 100"), ("whole", f"= {WHOLE}")):
        out["bytes"][label] = {
            "gram_rows": await store.scalar(f"SELECT count(*) FROM vfs_grams_posting_list WHERE epoch {where}"),
            "gram_blob": await store.scalar(f"SELECT sum(byte_size) FROM vfs_grams_posting_list WHERE epoch {where}"),
            "term_rows": await store.scalar(f"SELECT count(*) FROM vfs_lex_df WHERE epoch {where}"),
            "block_rows": await store.scalar(f"SELECT count(*) FROM vfs_lex_postings WHERE epoch {where}"),
            "lex_blob": await store.scalar(f"SELECT sum(length(doc_ids)+length(tfs)+length(dls)) FROM vfs_lex_postings WHERE epoch {where}"),
        }
    out["bytes"]["body_bytes_whole"] = body_bytes
    out["tables"] = {n: await store.size(n) for n in ("vfs_grams_posting_list", "vfs_lex_df", "vfs_lex_postings", "vfs_lex_docs")}
    for k in KS:
        out["live"].append({"segments": k, **await measure(store, tuple(range(1, k + 1)))})
        print(out["live"][-1], file=sys.stderr)
    out["live"].append({"segments": "1, whole", **await measure(store, (WHOLE,))})
    feed = Feed()
    feed.file = held = 50_000
    for size in (100, 500, 1250, 2500) + (() if engine == "postgresql" else (10_000,)):
        for docs, pieces in parts(size - (held - 50_000)):
            async with store.begin() as session:
                await loose_path(store, session, docs, pieces, {})
        held = 50_000 + size
        await store.run("VACUUM ANALYZE" if engine == "postgresql" else "ANALYZE")
        out["loose"].append({"files": size, **await measure_loose(store)})
        print(out["loose"][-1], file=sys.stderr)
    save(f"exp2-{engine}", out)
    await store.close()


if __name__ == "__main__":
    PLANS = plans()
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite"))
