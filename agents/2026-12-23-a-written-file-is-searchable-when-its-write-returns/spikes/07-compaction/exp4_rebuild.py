"""Rebuild as compaction: re-extract every live body, or merge the live segments' rows and touch no body.

    uv run --no-sync python exp4_rebuild.py sqlite 40000

A base of N files, then eight segments that each rewrite N/160 base files (same entry row, new chunk rows) and add
N/160 new ones; then 1% of the base is deleted. ``reextract`` streams the stored bodies and chunks of what is live
through the tree's builders and writes a segment, the shape of ``build_epoch``. ``merge`` reads the nine segments in
key ranges, k-way merges each range in the prototype kernel, drops an id wherever a newer segment posted its entry
or the entry is deleted, recomputes df, idf, N, the mean length and every block bound, and writes a segment. The
two outputs are compared row by row. ``merge_tail`` merges the eight small segments alone, as a tiering fold does.
"""

from __future__ import annotations

import asyncio
import ctypes
import sys
import time
from array import array

from sqlalchemy import insert, text

from common import KIT, Answer, Store, chunks_of, ends, ptr, save
from corpus07 import documents
from tiers import ROWS, segment_path, ulid
from vfs.models.lexical import BM25_B, BM25_K1
from vfs.models.rows import ENCODING_DELTA_VARINT
from vfs.storage.backends.database.bulk import bulk_insert_tuples
from vfs.storage.backends.database.indexing import _POSTING_COLUMNS
from vfs.storage.backends.database.lexical import _BLOCK_COLUMNS, _DF_COLUMNS, _DOC_COLUMNS

SMALL = 8
RANGES = 16


async def raw_insert(store: Store, session, table: str, columns: list[str], rows: list) -> None:  # noqa: ANN001
    connection = await session.connection()
    if store.kind == "sqlite":
        await connection.exec_driver_sql(f"INSERT INTO {table} VALUES ({','.join('?' * len(columns))})", rows)
        return
    await connection.exec_driver_sql("SELECT 1")
    driver = (await connection.get_raw_connection()).driver_connection
    await driver.copy_records_to_table(table, records=rows, columns=columns)


def bitmap(ids, highest: int) -> bytes:  # noqa: ANN001
    out = bytearray(highest // 8 + 1)
    for i in ids:
        out[i >> 3] |= 1 << (i & 7)
    return bytes(out)


async def merge(store: Store, epochs: list[int], target: int, dead: dict[int, set[int]], high: int, cell: dict) -> None:
    listed, t = ",".join(map(str, epochs)), store.tables
    spent = {"read_cpu": 0.0, "kernel_cpu": 0.0, "write_cpu": 0.0}
    rows_read = bytes_read = rows_out = 0
    async with store.begin() as session:
        maps = [bitmap(dead[e], high) for e in epochs]
        map_ends, map_data = ends(maps)
        order = {e: at for at, e in enumerate(epochs)}
        cuts = await quantiles(session, "gram_key", "vfs_grams_posting_list", epochs[0])
        for low, top in zip([None, *cuts], [*cuts, None], strict=True):
            mark = time.process_time()
            got = (await session.execute(text(
                f"SELECT gram_key, epoch, postings FROM vfs_grams_posting_list WHERE epoch IN ({listed})"
                f"{'' if low is None else f' AND gram_key >= {low}'}{'' if top is None else f' AND gram_key < {top}'} ORDER BY gram_key, epoch"))).all()
            spent["read_cpu"] += time.process_time() - mark
            mark = time.process_time()
            grams, epochs_of, blobs = zip(*got, strict=True)
            keys, segments = array("I", grams), array("I", [order[e] for e in epochs_of])
            row_ends, data = ends(blobs)
            a = Answer(KIT.merge_grams(len(got), ptr(keys), ptr(segments), ptr(row_ends), data, len(data), len(maps), ptr(map_ends), map_data, len(map_data)))
            spent["kernel_cpu"] += time.process_time() - mark
            rows_read, bytes_read = rows_read + len(got), bytes_read + len(data)
            mark = time.process_time()
            out = [(target, g, b, ENCODING_DELTA_VARINT, n, len(b)) for g, b, n in zip(a.column(0), a.blobs(3, 6), a.column(2), strict=True)]
            a.free()
            for at in range(0, len(out), ROWS):
                await bulk_insert_tuples(session, t.posting_list, _POSTING_COLUMNS, out[at : at + ROWS])
            rows_out += len(out)
            spent["write_cpu"] += time.process_time() - mark
        await lexical(store, session, epochs, target, spent, cell)
    cell |= {k: round(v, 3) for k, v in spent.items()}
    cell |= {"rows_read": cell["rows_read"] + rows_read, "bytes_read": cell["bytes_read"] + bytes_read, "rows_out": cell["rows_out"] + rows_out}


async def quantiles(session, column: str, table: str, epoch: int) -> list:  # noqa: ANN001
    sql = f"SELECT {column} FROM (SELECT {column}, ntile({RANGES}) OVER (ORDER BY {column}) AS part FROM {table} WHERE epoch = {epoch}) s"
    return sorted((await session.execute(text(f"SELECT min({column}) FROM ({sql.replace(f'SELECT {column} FROM', f'SELECT {column}, part FROM')}) q GROUP BY part"))).scalars())[1:]


async def lexical(store: Store, session, epochs: list[int], target: int, spent: dict, cell: dict) -> None:  # noqa: ANN001
    """Terms by range. A chunk is dead when no live segment holds its doc row, the rule a delta publish keeps today."""
    listed, t = ",".join(map(str, epochs)), store.tables
    mark = time.process_time()
    docs = (await session.execute(text(
        f"SELECT d.chunk_id, d.entry_id, d.dl FROM vfs_lex_docs d WHERE d.epoch IN ({listed}) ORDER BY d.chunk_id"))).all()
    n_docs, avg_dl = len(docs), sum(r[2] for r in docs) / len(docs)
    highest = docs[-1][0]
    alive = bytearray(highest // 8 + 1)
    for row in docs:
        alive[row[0] >> 3] |= 1 << (row[0] & 7)
    gone = bytes(b ^ 0xFF for b in alive)
    spent["read_cpu"] += time.process_time() - mark
    mark = time.process_time()
    connection = await session.connection()
    held = [(target, r[0], r[1], r[2]) for r in docs]
    if store.kind == "sqlite":
        for at in range(0, n_docs, ROWS):
            await connection.exec_driver_sql("INSERT INTO vfs_lex_docs (epoch, chunk_id, entry_id, dl) VALUES (?,?,?,?)", held[at : at + ROWS])
    else:
        driver = (await connection.get_raw_connection()).driver_connection
        await driver.copy_records_to_table("vfs_lex_docs", records=held, columns=list(_DOC_COLUMNS))
    await session.execute(insert(t.lex_stats), [{"epoch": target, "n_docs": n_docs, "avg_dl": avg_dl, "k1": BM25_K1, "b": BM25_B}])
    spent["write_cpu"] += time.process_time() - mark
    cell |= {"rows_read": n_docs, "bytes_read": 0, "rows_out": n_docs}
    cuts = await quantiles(session, "term", "vfs_lex_df", epochs[0])
    for low, top in zip([None, *cuts], [*cuts, None], strict=True):
        mark = time.process_time()
        where = ("" if low is None else " AND term >= :low") + ("" if top is None else " AND term < :top")
        binds = ({} if low is None else {"low": low}) | ({} if top is None else {"top": top})
        got = (await session.execute(text(
            f"SELECT term, doc_ids, tfs, dls FROM vfs_lex_postings WHERE epoch IN ({listed}){where} ORDER BY term, epoch, block_no"), binds)).all()
        spent["read_cpu"] += time.process_time() - mark
        mark = time.process_time()
        terms, keys = [], array("I")
        for row in got:
            if not terms or terms[-1] != row[0]:
                terms.append(row[0])
            keys.append(len(terms) - 1)
        packed = [ends([row[i] for row in got]) for i in (1, 2, 3)]
        columns = [arg for cut, data in packed for arg in (ptr(cut), data, len(data))]
        b = Answer(KIT.merge_terms(len(got), ptr(keys), *columns, gone, len(gone), ctypes.c_double(avg_dl), ctypes.c_double(n_docs)))
        spent["kernel_cpu"] += time.process_time() - mark
        cell["rows_read"] += len(got)
        cell["bytes_read"] += sum(len(data) for _c, data in packed)
        mark = time.process_time()
        summaries = [(target, terms[k], df, w, m, blob) for k, df, w, m, blob in zip(b.column(9), b.column(10), b.column(11), b.column(12), b.blobs(13, 14), strict=True)]
        blocks = [(target, terms[k], no, n, i, tf, dl) for k, no, n, i, tf, dl in zip(b.column(0), b.column(1), b.column(2), b.blobs(3, 6), b.blobs(4, 7), b.blobs(5, 8), strict=True)]
        b.free()
        for table, names, rows in ((t.lex_df, _DF_COLUMNS, summaries), (t.lex_postings, _BLOCK_COLUMNS, blocks)):
            for at in range(0, len(rows), ROWS):
                await bulk_insert_tuples(session, table, names, rows[at : at + ROWS])
            cell["rows_out"] += len(rows)
        spent["write_cpu"] += time.process_time() - mark


async def reextract(store: Store, target: int, where: str, cell: dict) -> None:
    """The live bodies and chunks streamed from the store into the builders: ``build_epoch``'s shape and feeds."""
    from vfs.models.lexical import lexical_builder
    from vfs.models.postings import postings_builder
    t, rows_out, bytes_read = store.tables, 0, 0
    async with store.begin() as session:
        grams = postings_builder()
        result = await session.stream(text(f"SELECT id, body FROM bodies WHERE {where.format('id')} ORDER BY id").execution_options(yield_per=256))
        async for part in result.partitions(256):
            docs = [(r[0], r[1]) for r in part]
            bytes_read += sum(len(b) for _i, b in docs)
            grams.add_raw_docs(docs)
        while (batch := grams.next_posting_rows(target, ENCODING_DELTA_VARINT, 1 << 20)) is not None:
            await bulk_insert_tuples(session, t.posting_list, _POSTING_COLUMNS, batch)
            rows_out += len(batch)
        del grams
        words, last, total, count = lexical_builder(), 0, 0, 0
        while page := (await session.execute(text(f"SELECT id, body, owner FROM pieces WHERE id > {last} AND {where.format('entry')} ORDER BY id LIMIT 4096"))).all():
            lengths = words.add_docs([(r[0], r[1]) for r in page])
            await bulk_insert_tuples(session, t.lex_docs, _DOC_COLUMNS, [(target, r[0], r[2], dl) for r, dl in zip(page, lengths, strict=True)])
            bytes_read += sum(len(r[1]) for r in page)
            count, total, last = count + len(page), total + sum(lengths), page[-1][0]
        n_docs, avg_dl = words.finish()
        await session.execute(insert(t.lex_stats), [{"epoch": target, "n_docs": n_docs, "avg_dl": avg_dl, "k1": BM25_K1, "b": BM25_B}])
        while (summaries := words.next_df_rows(target, ROWS)) is not None:
            await bulk_insert_tuples(session, t.lex_df, _DF_COLUMNS, summaries)
            rows_out += len(summaries)
        while (blocks := words.next_block_rows(target, ROWS)) is not None:
            await bulk_insert_tuples(session, t.lex_postings, _BLOCK_COLUMNS, blocks)
            rows_out += len(blocks)
    cell |= {"rows_out": rows_out + count, "bytes_read": bytes_read}


async def main(engine: str, count: int) -> None:
    store = await Store(engine, "exp4").open()
    out: dict = {"engine": engine, "base_files": count}
    async with store.begin() as session:
        await session.execute(text("CREATE TABLE bodies (id bigint PRIMARY KEY, body text)"))
        await session.execute(text("CREATE TABLE pieces (id bigint PRIMARY KEY, body text, owner text, entry bigint)"))
        await session.execute(text("CREATE INDEX pieces_entry ON pieces (entry)"))
    part, chunk, posted = count // 160, 0, {}
    groups = [(1, list(range(1, count + 1)))]
    for s in range(SMALL):
        rewritten = [1 + (i * 7 + s) % count for i in range(s * 1000, s * 1000 + part)]
        groups.append((2 + s, sorted(set(rewritten)) + list(range(count + 1 + s * part, count + 1 + (s + 1) * part))))
    at = 0
    for epoch, rows in groups:
        for from_ in range(0, len(rows), 5000 if epoch > 1 else count):
            batch = rows[from_ : from_ + count]
            files = documents(at, at + len(batch))
            at += len(batch)
            docs = [(row, body) for row, (_p, body) in zip(batch, files, strict=True)]
            pieces = []
            for (row, _b), chunks in zip(docs, chunks_of(files), strict=True):
                for content in chunks:
                    chunk += 1
                    pieces.append((chunk, content, ulid(row)))
            async with store.begin() as session:
                replaced = [r for r in batch if r in posted]
                for lo in range(0, len(replaced), 500):
                    ids = replaced[lo : lo + 500]
                    names = ",".join(map(str, ids))
                    await session.execute(text(f"DELETE FROM bodies WHERE id IN ({names})"))
                    await session.execute(text(f"DELETE FROM pieces WHERE entry IN ({names})"))
                    docs_table = store.tables.lex_docs
                    await session.execute(docs_table.delete().where(docs_table.c.entry_id.in_([ulid(r) for r in ids])))
                await raw_insert(store, session, "bodies", ["id", "body"], docs)
                owner = {ulid(r): r for r in batch}
                await raw_insert(store, session, "pieces", ["id", "body", "owner", "entry"], [(i, c, o, owner[o]) for i, c, o in pieces])
                await segment_path(store, session, epoch, None if epoch == 1 else 1, docs, pieces, {})
            posted |= dict.fromkeys(batch, epoch)
    deleted = set(range(3, count, 100))
    async with store.begin() as session:
        ids = sorted(deleted)
        docs_table = store.tables.lex_docs
        for lo in range(0, len(ids), 500):
            names = ",".join(map(str, ids[lo : lo + 500]))
            await session.execute(text(f"DELETE FROM bodies WHERE id IN ({names})"))
            await session.execute(text(f"DELETE FROM pieces WHERE entry IN ({names})"))
            await session.execute(docs_table.delete().where(docs_table.c.entry_id.in_([ulid(r) for r in ids[lo : lo + 500]])))
    if engine == "postgresql":
        await store.run("VACUUM ANALYZE")
    epochs = [e for e, _r in groups]
    dead = {e: {r for r in rows if posted[r] != e or r in deleted} for e, rows in groups}
    out["dead_postings_rows"] = {e: len(d) for e, d in dead.items()}
    async with store.meter(out, "reextract") as cell:
        await reextract(store, 500, "{} > 0", cell)
    async with store.meter(out, "merge") as cell:
        await merge(store, epochs, 501, dead, max(posted), cell)
    out["identical"] = {}
    await store.run("ANALYZE")
    for table, key, columns in (
        ("vfs_grams_posting_list", ("gram_key",), ("postings", "doc_count")),
        ("vfs_lex_postings", ("term", "block_no"), ("doc_ids", "tfs", "dls")),
        ("vfs_lex_df", ("term",), ("df", "idf", "max_weight", "blocks")),
        ("vfs_lex_docs", ("chunk_id",), ("dl",)),
    ):
        on = " AND ".join(f"a.{c} = b.{c}" for c in (*key, *columns))
        out["identical"][table] = [
            await store.scalar(f"SELECT count(*) FROM {table} WHERE epoch = 500"),
            await store.scalar(f"SELECT count(*) FROM {table} WHERE epoch = 501"),
            await store.scalar(f"SELECT count(*) FROM {table} a JOIN {table} b ON {on} WHERE a.epoch = 500 AND b.epoch = 501"),
        ]
    async with store.meter(out, "merge_tail") as cell:
        await merge(store, epochs[1:], 502, dead, max(posted), cell)
    tail = [r for r, e in posted.items() if e > 1 and r not in deleted]
    async with store.begin() as session:
        await session.execute(text("CREATE TABLE tail (id bigint PRIMARY KEY)"))
        await raw_insert(store, session, "tail", ["id"], [(r,) for r in tail])
    async with store.meter(out, "reextract_tail") as cell:
        await reextract(store, 503, "{} IN (SELECT id FROM tail)", cell)
    out["tail_files"] = len(tail)
    save(f"exp4-{engine}-{count}", out)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite", int(sys.argv[2])))
