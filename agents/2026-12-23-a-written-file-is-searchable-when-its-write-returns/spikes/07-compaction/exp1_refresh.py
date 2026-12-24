"""Refresh as compaction: one delta segment from stored loose rows, and the same segment from the bodies.

    uv run --no-sync python exp1_refresh.py sqlite 1250

A store holds a published base of 2,000 files. N files are written and chunked. Their loose rows are filled in
write-sized calls (path A's cost is exp3's subject; here it is setup, metered all the same). Then a segment's rows
are made three ways, each in one transaction:

- ``bodies``: the tree's own ``build_delta``.
- ``loose_python``: loose rows streamed in key order, encoded by the pure-Python codec.
- ``loose_kernel``: the same stream, packed and encoded by the prototype Rust kernel.
- ``loose_grouped``: the engine groups the ids of a key, so one row a key crosses the wire; then the kernel.

``fold_delete`` is the removal of the folded loose rows, which every loose-row path then owes.
"""

from __future__ import annotations

import asyncio
import sys
import time
from array import array
from itertools import groupby
from operator import itemgetter

from sqlalchemy import insert, select, text

from common import KIT, Answer, Store, chunks_of, explode, gram_blobs, ptr, save, term_rows
from vfs.models.lexical import BM25_B, BM25_K1, encode_block, encode_summary, idf, term_weight
from vfs.models.postings import encode_postings
from vfs.models.rows import ENCODING_DELTA_VARINT
from vfs.offload import offload_pool
from vfs.storage.backends.database.bulk import bulk_insert_tuples
from vfs.storage.backends.database.indexing import _POSTING_COLUMNS, ChunkCursor, DeltaState, build_delta, chunk_dirty
from vfs.storage.backends.database.lexical import _BLOCK_COLUMNS, _DF_COLUMNS

BASE = 2000
PAGE = 20_000
FRESH_COLUMNS = {"fresh_grams": ("gram_key", "entry_row"), "fresh_terms": ("term", "chunk_id", "tf"), "fresh_docs": ("chunk_id", "entry_id", "dl")}


async def chunk_all(store: Store) -> None:
    cursor, host = ChunkCursor(), store.host
    while not cursor.done:
        async with store.begin() as session:
            await chunk_dirty(session, store.tables, host.profile, host.parameter_budget, host.membership_budget,
                              offload_pool(), cursor=cursor, verb="refresh", seek=True)
        cursor.adopt()


async def load_loose(store: Store, session, table: str, rows: list) -> None:  # noqa: ANN001
    connection = await session.connection()
    driver = (await connection.get_raw_connection()).driver_connection
    columns = FRESH_COLUMNS[table]
    if store.kind == "sqlite":
        marks = ",".join("?" * len(columns))
        for at in range(0, len(rows), 5000):
            await connection.exec_driver_sql(f"INSERT INTO {table} VALUES ({marks})", rows[at : at + 5000])
        return
    await connection.exec_driver_sql("SELECT 1")
    for at in range(0, len(rows), PAGE):
        await driver.copy_records_to_table(table, records=rows[at : at + PAGE], columns=list(columns))


async def fill_loose(store: Store, call: int) -> dict:
    """The loose rows of every dirty entry, in calls of *call* files."""
    t, counts = store.tables, {"grams": 0, "terms": 0, "docs": 0, "row_build_cpu": 0.0, "insert_seconds": 0.0}
    async with store.begin() as session:
        picked = select(t.entry.c.id, t.entry.c.entry_id).where(~t.entry.c.encoded, t.entry.c.chunked, t.entry.c.indexable)
        entries = (await session.execute(picked.order_by(t.entry.c.id))).all()
    for at in range(0, len(entries), call):
        group = entries[at : at + call]
        low, high = group[0].id, group[-1].id
        async with store.begin() as session:
            body = select(t.entry.c.id, t.content.c.content).join_from(t.entry, t.content, t.entry.c.entry_id == t.content.c.entry_id)
            docs = [tuple(r) for r in await session.execute(body.where(t.entry.c.id.between(low, high)).order_by(t.entry.c.id))]
            piece = select(t.chunks.c.id, t.chunks.c.content, t.chunks.c.entry_id)
            piece = piece.join_from(t.entry, t.chunks, t.entry.c.entry_id == t.chunks.c.entry_id)
            chunks = [tuple(r) for r in await session.execute(piece.where(t.entry.c.id.between(low, high)).order_by(t.chunks.c.id))]
            cpu = time.process_time()
            keys, ids = explode(gram_blobs(docs))
            grams = list(zip(keys, ids, strict=True))
            terms, lengths = term_rows([(i, c) for i, c, _e in chunks])
            lens = [(i, str(e).encode(), dl) for (i, _c, e), dl in zip(chunks, lengths, strict=True)]
            counts["row_build_cpu"] += time.process_time() - cpu
            wall = time.perf_counter()
            await load_loose(store, session, "fresh_grams", grams)
            await load_loose(store, session, "fresh_terms", terms)
            await load_loose(store, session, "fresh_docs", lens)
            counts["insert_seconds"] += time.perf_counter() - wall
        counts["grams"] += len(grams)
        counts["terms"] += len(terms)
        counts["docs"] += len(lens)
    return counts


async def corpus_stats(store: Store, session) -> tuple[float, float]:  # noqa: ANN001
    s = store.tables.lex_stats
    row = (await session.execute(select(s.c.n_docs, s.c.avg_dl).order_by(s.c.epoch))).first()
    return row.n_docs, row.avg_dl


async def stream(session, sql: str, page: int = 50_000):  # noqa: ANN001, ANN201
    result = await session.stream(text(sql).execution_options(yield_per=page))
    async for part in result.partitions(page):
        yield part


async def insert_segment(store: Store, session, epoch: int, postings: list, summaries: list, blocks: list) -> None:  # noqa: ANN001
    t = store.tables
    await bulk_insert_tuples(session, t.posting_list, _POSTING_COLUMNS, postings)
    await bulk_insert_tuples(session, t.lex_df, _DF_COLUMNS, summaries)
    await bulk_insert_tuples(session, t.lex_postings, _BLOCK_COLUMNS, blocks)
    del epoch


GRAM_SQL = "SELECT gram_key, entry_row FROM fresh_grams ORDER BY gram_key, entry_row"
TERM_SQL = "SELECT f.term, f.chunk_id, f.tf, d.dl FROM fresh_terms f JOIN fresh_docs d ON d.chunk_id = f.chunk_id ORDER BY f.term, f.chunk_id"
GROUPED = {
    "postgresql": (
        "SELECT gram_key, array_agg(entry_row ORDER BY entry_row) FROM fresh_grams GROUP BY gram_key ORDER BY gram_key",
        "SELECT term, array_agg(chunk_id ORDER BY chunk_id), array_agg(tf ORDER BY chunk_id) FROM fresh_terms GROUP BY term ORDER BY term",
    ),
    "sqlite": (
        "SELECT gram_key, '[' || group_concat(entry_row) || ']' FROM fresh_grams GROUP BY gram_key ORDER BY gram_key",
        "SELECT term, '[' || group_concat(chunk_id) || ']', '[' || group_concat(tf) || ']' FROM fresh_terms GROUP BY term ORDER BY term",
    ),
}


async def loose_python(store: Store, epoch: int, cell: dict) -> None:
    async with store.begin() as session:
        n_docs, avg_dl = await corpus_stats(store, session)
        read = encode = 0.0
        pairs: list = []
        mark = time.process_time()
        async for part in stream(session, GRAM_SQL):
            pairs += part
        read += time.process_time() - mark
        mark = time.process_time()
        postings = []
        for gram, group in groupby(pairs, key=itemgetter(0)):
            ids = [row[1] for row in group]
            blob = encode_postings(ids)
            postings.append((epoch, gram, blob, ENCODING_DELTA_VARINT, len(ids), len(blob)))
        encode += time.process_time() - mark
        rows_read = len(pairs)
        pairs = []
        mark = time.process_time()
        async for part in stream(session, TERM_SQL):
            pairs += part
        read += time.process_time() - mark
        rows_read += len(pairs)
        mark = time.process_time()
        summaries, blocks = [], []
        for term, group in groupby(pairs, key=itemgetter(0)):
            held = list(group)
            weight = idf(len(held), n_docs + len(held))
            firsts, maxes = [], []
            for no, at in enumerate(range(0, len(held), 128)):
                block = held[at : at + 128]
                ids, tfs, dls = [r[1] for r in block], [r[2] for r in block], [r[3] for r in block]
                firsts.append(ids[0])
                maxes.append(max(term_weight(tf, dl, avg_dl, weight) for tf, dl in zip(tfs, dls, strict=True)))
                blocks.append((epoch, term, no, len(block), *encode_block(ids, tfs, dls)))
            summaries.append((epoch, term, len(held), weight, max(maxes), encode_summary(firsts, maxes)))
        encode += time.process_time() - mark
        await insert_segment(store, session, epoch, postings, summaries, blocks)
        await session.execute(insert(store.tables.lex_stats), [{"epoch": epoch, "n_docs": 1, "avg_dl": avg_dl, "k1": BM25_K1, "b": BM25_B}])
        cell |= {"rows_read": rows_read, "read_cpu": round(read, 3), "encode_cpu": round(encode, 3)}


async def loose_kernel(store: Store, epoch: int, cell: dict, *, grouped: bool) -> None:
    async with store.begin() as session:
        n_docs, avg_dl = await corpus_stats(store, session)
        read = encode = 0.0
        rows_read = 0
        mark = time.process_time()
        keys, ids = array("I"), array("q")
        terms: list[str] = []
        t_key, t_id, t_tf, t_dl = array("I"), array("q"), array("I"), array("I")
        if grouped:
            import json
            load = (lambda v: v) if store.kind != "sqlite" else json.loads
            async for part in stream(session, GROUPED[store.kind][0], 5000):
                rows_read += len(part)
                for gram, held in part:
                    got = load(held)
                    ids.extend(got)
                    keys.extend([gram] * len(got))
            lens: dict[int, int] = {}
            async for part in stream(session, "SELECT chunk_id, dl FROM fresh_docs"):
                rows_read += len(part)
                lens.update((r[0], r[1]) for r in part)
            async for part in stream(session, GROUPED[store.kind][1], 5000):
                rows_read += len(part)
                for term, held, tfs in part:
                    got = load(held)
                    t_id.extend(got)
                    t_tf.extend(load(tfs))
                    t_dl.extend([lens[i] for i in got])
                    t_key.extend([len(terms)] * len(got))
                    terms.append(term)
        else:
            async for part in stream(session, GRAM_SQL):
                rows_read += len(part)
                got_k, got_i = zip(*part, strict=True)
                keys.extend(got_k)
                ids.extend(got_i)
            async for part in stream(session, TERM_SQL):
                rows_read += len(part)
                for term, chunk, tf, dl in part:
                    if not terms or terms[-1] != term:
                        terms.append(term)
                    t_key.append(len(terms) - 1)
                    t_id.append(chunk)
                    t_tf.append(tf)
                    t_dl.append(dl)
        read += time.process_time() - mark
        mark = time.process_time()
        a = Answer(KIT.encode_grams(len(keys), ptr(keys), ptr(ids)))
        import ctypes
        b = Answer(KIT.encode_terms(len(t_key), ptr(t_key), ptr(t_id), ptr(t_tf), ptr(t_dl), ctypes.c_double(avg_dl), ctypes.c_double(n_docs + len(set(t_id)))))
        encode += time.process_time() - mark
        postings = [(epoch, g, blob, ENCODING_DELTA_VARINT, n, len(blob)) for g, blob, n in zip(a.column(0), a.blobs(3, 6), a.column(2), strict=True)]
        summaries = [(epoch, terms[k], df, w, m, blob) for k, df, w, m, blob in zip(b.column(9), b.column(10), b.column(11), b.column(12), b.blobs(13, 14), strict=True)]
        blocks = [(epoch, terms[k], no, n, i, tf, dl) for k, no, n, i, tf, dl in zip(b.column(0), b.column(1), b.column(2), b.blobs(3, 6), b.blobs(4, 7), b.blobs(5, 8), strict=True)]
        a.free()
        b.free()
        await insert_segment(store, session, epoch, postings, summaries, blocks)
        cell |= {"rows_read": rows_read, "read_cpu": round(read, 3), "encode_cpu": round(encode, 4)}


async def main(engine: str, count: int, *, loose: bool) -> None:
    store = await Store(engine, f"exp1-{count}").open()
    out: dict = {"engine": engine, "files": count, "base_files": BASE}
    await store.write(0, BASE)
    assert (await store.storage.rebuild()).success
    await store.write(BASE, BASE + count)
    async with store.meter(out, "chunk_pass"):
        await chunk_all(store)
    t = store.tables
    if store.kind == "postgresql":
        await store.run("VACUUM ANALYZE")
    out["body_bytes"] = await store.scalar(
        "SELECT sum(length(c.content)) FROM vfs_content c JOIN vfs_entries e ON e.entry_id = c.entry_id WHERE NOT e.encoded")
    if loose:
        before = await store.wal()
        out["fill"] = await fill_loose(store, 250)
        out["fill"]["wal_bytes"] = await store.wal() - before
        out["loose_stored"] = {n: await store.size(n) for n in FRESH_COLUMNS}
        if store.kind == "postgresql":
            await store.run("VACUUM ANALYZE")
        if count <= 2500:  # past it the Python tuples of the whole tier pass 2 GB
            async with store.meter(out, "loose_python") as cell:
                await loose_python(store, 900, cell)
        async with store.meter(out, "loose_kernel") as cell:
            await loose_kernel(store, 901, cell, grouped=False)
        async with store.meter(out, "loose_grouped") as cell:
            await loose_kernel(store, 902, cell, grouped=True)
        await store.run("ANALYZE vfs_grams_posting_list")
        same = await store.scalar("SELECT count(*) FROM vfs_grams_posting_list a JOIN vfs_grams_posting_list b ON a.gram_key = b.gram_key AND a.postings = b.postings WHERE a.epoch = 900 AND b.epoch = 901")
        out["python_equals_kernel_grams"] = count > 2500 or same == await store.scalar("SELECT count(*) FROM vfs_grams_posting_list WHERE epoch = 901")
        async with store.meter(out, "fold_delete"):
            async with store.begin() as session:
                for name in FRESH_COLUMNS:
                    await session.execute(text(f"DELETE FROM {name}"))
    host, state = store.host, DeltaState(token="spike")
    async with store.meter(out, "bodies") as cell:
        async with store.begin() as session:
            await build_delta(session, t, state, offload_pool(), host.profile, host.membership_budget)
    assert len(state.posted) >= count * 0.98, len(state.posted)
    epoch = state.epoch
    cell["bytes_read"] = 2 * out["body_bytes"]
    cell["rows_read"] = len(state.posted) + await store.scalar(f"SELECT count(*) FROM vfs_lex_docs WHERE epoch = {epoch}")
    out["segment"] = {
        "gram_rows": await store.scalar(f"SELECT count(*) FROM vfs_grams_posting_list WHERE epoch = {epoch}"),
        "gram_bytes": await store.scalar(f"SELECT sum(byte_size) FROM vfs_grams_posting_list WHERE epoch = {epoch}"),
        "term_rows": await store.scalar(f"SELECT count(*) FROM vfs_lex_df WHERE epoch = {epoch}"),
        "block_rows": await store.scalar(f"SELECT count(*) FROM vfs_lex_postings WHERE epoch = {epoch}"),
        "block_bytes": await store.scalar(f"SELECT sum(length(doc_ids)+length(tfs)+length(dls)) FROM vfs_lex_postings WHERE epoch = {epoch}"),
    }
    if loose:
        await store.run("ANALYZE vfs_grams_posting_list")
        out["bodies_equal_loose_grams"] = out["segment"]["gram_rows"] == await store.scalar(
            f"SELECT count(*) FROM vfs_grams_posting_list a JOIN vfs_grams_posting_list b ON a.gram_key = b.gram_key AND a.postings = b.postings WHERE a.epoch = 901 AND b.epoch = {epoch}")
    save(f"exp1-{engine}-{count}", out)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite", int(sys.argv[2]), loose="--bodies-only" not in sys.argv))
