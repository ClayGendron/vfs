"""Ten rewrites of a file inside one tier, and the fold's reclaim of 2,500 files with callers beside it.

    uv run python run_churn.py sqlite|postgres [shape ...]

**Rewrites.** A tier of 2,500 files; 100 of them are edited ten times, everything the file stores replaced. An edit is
one transaction: the guarded entry update, the body, a version row, the chunk rows, the signature, the lexical rows.
``B`` is run two ways, its old blocks left and its old blocks found by the terms of the old text; ``B+ix`` finds them
by an index. ``run_edits.py`` measures the rule that keeps unchanged chunks.
**Reclaim.** The exact rows of the 2,500 files are deleted, 256 files a transaction, while another connection writes
files and a third searches. Each one's slowest call is set beside the same loop with no reclaim.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import threading
import time
from typing import Any

import asyncpg
from data import EDITED, RESULTS, TIER, load
from kit import DSN, NOW, VERSION, Mint, Pg, Statements, Write, chunk_rows, fill, opened, rows_of, schema, settle, ulid
from run_tier import query_sets, searched
from shapes import SHAPES, Shape, remove

ENGINE = sys.argv[1]
HELD, SLICE = 2_500, 256
SEND = Statements()


def version_row(new: Write, number: int) -> tuple[str, tuple, list[tuple]]:
    now = NOW.strftime("%Y-%m-%d %H:%M:%S.%f") if ENGINE == "sqlite" else NOW
    f = new.file
    row = (ulid(new.entry, ENGINE), number, "live", f.digest, 1, len(f.body), "user-1", "session", 7, now, "text")
    return "vfs_versions", tuple(VERSION), [row]


async def begin_edit(db: Any, shape: Shape, old: Write, new: Write, version: int) -> None:
    """The statements every edit pays: the guarded entry row, the body, and the gram signature."""
    f, eid = new.file, ulid(new.entry, ENGINE)
    await execute(
        db,
        "UPDATE vfs_entries SET version = $1, body_version = $1, content_hash = $2, chunk_source_hash = $2,"
        " size_bytes = $3, lines = $4, index_stamp = $5, chunk_count = $6, encoded = false, indexed_epoch = 0"
        " WHERE id = $7 AND index_stamp = $8",
        version, f.digest, len(f.body.encode()), f.body.count("\n"), new.stamp, len(f.pieces), new.entry, old.stamp,
    )  # fmt: skip
    await execute(db, "UPDATE vfs_content SET content = $1 WHERE entry_id = $2", f.body, eid)
    if not shape.merged:
        sql = "UPDATE fresh_grams SET stamp = $1, lg = $2, bits = $3 WHERE entry = $4"
        await execute(db, sql, new.stamp, f.lg, f.bits, new.entry)


async def execute(db: Any, sql: str, *args: Any) -> None:
    if ENGINE == "sqlite":
        for i in range(len(args), 0, -1):
            sql = sql.replace(f"${i}", f"?{i}")
        db.db.execute(sql, args)
    else:
        await db.db.execute(sql, *args)


async def drop_blocks(db: Any, old: Write, terms: list[str]) -> None:
    """Shape B's old rows by (term, write): the caller has tokenized the old text to know the terms."""
    if ENGINE == "postgres":
        await db.db.execute("DELETE FROM fresh_block WHERE term = ANY($1::varchar[]) AND seq = $2", terms, old.stamp)
    else:
        sql = "DELETE FROM fresh_block WHERE seq = ? AND term IN (SELECT value FROM json_each(?))"
        db.db.execute(sql, (old.stamp, json.dumps(terms)))


async def transaction(db: Any, work: Any) -> float:
    if ENGINE == "sqlite":
        db.db.execute("BEGIN IMMEDIATE")
        begun = time.perf_counter()
        await work()
        db.db.execute("COMMIT")
    else:
        begun = time.perf_counter()
        async with db.db.transaction():
            await work()
    return (time.perf_counter() - begun) * 1e3


async def rewrites(shape: Shape, way: str, files: list, edits: list, terms: list) -> dict[str, Any]:
    db = await opened(ENGINE, "churn")
    try:
        await schema(db, shape)
        mint = Mint()
        # The edited files stand first in the tier, then others up to its size.
        tier = [mint.new(f) for f in [*edits[0], *files[: HELD - EDITED]]]
        await fill(db, shape, tier)
        await settle(db)
        count = [(await db.fetch(f"SELECT count(*) FROM {t}"))[0][0] for t in shape.tables]
        size = [await db.size([t]) for t in shape.tables]
        asked = [(await searched(db, shape, q, i))[0] for q, i in terms] if shape.name != "none" else []
        now, took = tier[:EDITED], []
        await settle(db)
        mark = await db.log_mark()
        for turn, version in enumerate(edits[1:], 2):
            coming = [mint.new(f, w.entry) for w, f in zip(now, version, strict=True)]
            for old, new in zip(now, coming, strict=True):
                made = [version_row(new, turn), chunk_rows(ENGINE, shape, new), *shape.rows(new)]
                gone = sorted({t for p in old.file.pieces for t in p.tfs}) if way == "by terms" else []

                async def work(old: Write = old, new: Write = new, made: list = made, gone: list = gone, turn: int = turn) -> None:
                    await begin_edit(db, shape, old, new, turn)
                    await remove(db, "DELETE FROM vfs_chunks WHERE entry_id = $1", ulid(new.entry, ENGINE))
                    if way == "by terms":
                        await drop_blocks(db, old, gone)
                    elif way == "replaced":
                        await shape.drop_entry(db, old)
                    await SEND.send(ENGINE, db.db, [m for m in made if m[2]])

                took.append(await transaction(db, work))
            now = coming
        after = await db.log_mark()
        rows = [(await db.fetch(f"SELECT count(*) FROM {t}"))[0][0] for t in shape.tables]
        later = [(await searched(db, shape, q, i))[0] for q, i in terms] if shape.name != "none" else []
        took.sort()
        n = len(took)
        middle = lambda runs, k: round(statistics.median(r[k] for r in runs), 2) if runs else None  # noqa: E731
        return {
            "edits": n,
            "ms_p50": round(took[n // 2], 3),
            "ms_p95": round(took[n * 95 // 100], 3),
            "wal_per_edit": round((after[0] - mark[0]) / n),
            "wal_images_per_edit": round((after[1] - mark[1]) / n),
            "rows_before_after": [count, rows],
            "size_before_after": [size, [await db.size([t]) for t in shape.tables]],
            "search_ms_before_after": [middle(asked, "total"), middle(later, "total")],
            "search_rows_before_after": [middle(asked, "rows"), middle(later, "rows")],
        }
    finally:
        await db.close()


def statements(shape: Shape, writes: list[Write]) -> list[list[str]]:
    """The reclaim as transactions of statements: exact stamps for a write-keyed shape, exact entries for the rest."""
    listed = lambda values: ",".join(map(str, values))  # noqa: E731
    out = []
    for at in range(0, len(writes), SLICE):
        part = writes[at : at + SLICE]
        entries, stamps = listed(w.entry for w in part), listed(w.stamp for w in part)
        held = [] if shape.merged else [f"DELETE FROM fresh_grams WHERE entry IN ({entries})"]
        if shape.name == "B+ix":
            held.append(f"DELETE FROM fresh_block WHERE seq IN ({stamps})")
        elif shape.name == "Bk16":
            held.append(f"DELETE FROM fresh_bucket WHERE bucket IN ({listed(range(16))}) AND seq IN ({stamps})")
        elif shape.name == "C-col":
            held.append(
                "UPDATE vfs_chunks SET terms = NULL WHERE entry_id IN"
                f" (SELECT entry_id FROM vfs_entries WHERE id IN ({entries}))"
            )
        elif shape.tables and shape.name != "B":
            held.append(f"DELETE FROM {shape.tables[0]} WHERE entry IN ({entries})")
        out.append(held)
    if shape.name == "B":
        # No key leads with the write, so one pass over the table takes them all.
        out.append([f"DELETE FROM fresh_block WHERE seq IN ({listed(w.stamp for w in writes)})"])
    return out


def spread(values: list[float]) -> dict[str, float]:
    return {"n": len(values), "p50": round(statistics.median(values), 2), "max": round(max(values), 2)}


async def reclaim_pg(shape: Shape, files: list, spare: list, query: tuple) -> dict[str, Any]:
    db = await opened(ENGINE)
    try:
        await schema(db, shape)
        mint = Mint()
        tier = [mint.new(f) for f in files[:HELD]]
        await fill(db, shape, tier)
        await settle(db)
        feed = iter([rows_of(ENGINE, shape, mint.new(f)) for f in spare[:3_000]])
        writer, watcher, asker = await asyncpg.connect(DSN), await asyncpg.connect(DSN), await Pg.open(fresh=False)
        locks: list[int] = []

        async def beside(work: Any) -> tuple[float, dict]:
            stop, wrote, read = asyncio.Event(), [], []

            async def writing() -> None:
                send = Statements()
                while not stop.is_set():
                    rows = next(feed)
                    begun = time.perf_counter()
                    async with writer.transaction():
                        await send.send(ENGINE, writer, rows)
                    wrote.append((time.perf_counter() - begun) * 1e3)
                    await asyncio.sleep(0.005)

            async def reading() -> None:
                while not stop.is_set():
                    begun = time.perf_counter()
                    await shape.fetch(asker, query[0])
                    read.append((time.perf_counter() - begun) * 1e3)
                    await asyncio.sleep(0.02)

            async def watching() -> None:
                while not stop.is_set():
                    locks.append(await watcher.fetchval("SELECT count(*) FROM pg_locks WHERE NOT granted"))
                    await asyncio.sleep(0.005)

            tasks = [asyncio.create_task(t()) for t in (writing, reading, watching)]
            await asyncio.sleep(0.2)
            wrote.clear()
            read.clear()
            begun = time.perf_counter()
            await work()
            spent = (time.perf_counter() - begun) * 1e3
            await asyncio.sleep(0.1)
            stop.set()
            await asyncio.gather(*tasks)
            return spent, {"writer": spread(wrote), "reader": spread(read)}

        async def work() -> None:
            for held in statements(shape, tier):
                async with db.db.transaction():
                    for sql in held:
                        await db.db.execute(sql)

        _, quiet = await beside(lambda: asyncio.sleep(2))
        await db.run("CHECKPOINT")
        locks.clear()
        mark = await db.log_mark()
        spent, busy = await beside(work)
        after = await db.log_mark()
        await asyncio.sleep(1.2)
        table = shape.tables[0] if shape.tables else "vfs_chunks"
        dead = await db.db.fetchrow("SELECT n_dead_tup, n_live_tup FROM pg_stat_user_tables WHERE relname = $1", table)
        size = await db.size([table])
        begun = time.perf_counter()
        await db.run(f"VACUUM {table}")
        vacuumed = (time.perf_counter() - begun) * 1e3
        swept = await db.log_mark()
        for conn in (writer, watcher, asker.db):
            await conn.close()
        return {
            "ms": round(spent, 1), "transactions": len(statements(shape, tier)), "wal": after[0] - mark[0],
            "wal_images": after[1] - mark[1], "dead_rows": dead[0], "live_rows": dead[1], "size": size,
            "vacuum_ms": round(vacuumed, 1), "vacuum_wal": swept[0] - after[0],
            "quiet": quiet, "during": busy, "ungranted_locks_seen": sum(locks), "lock_samples": len(locks),
        }  # fmt: skip
    finally:
        await db.close()


async def reclaim_lite(shape: Shape, files: list, spare: list) -> dict[str, Any]:
    db = await opened(ENGINE, "reclaim")
    try:
        await schema(db, shape)
        mint = Mint()
        tier = [mint.new(f) for f in files[:HELD]]
        await fill(db, shape, tier)
        await settle(db)
        feed = [rows_of(ENGINE, shape, mint.new(f)) for f in spare[:1_500]]
        stop, waited = threading.Event(), []

        def writing() -> None:
            conn = db.connect()
            conn.execute("PRAGMA wal_autocheckpoint=0")
            for rows in feed:
                if stop.is_set():
                    break
                begun = time.perf_counter()
                conn.execute("BEGIN IMMEDIATE")
                for table, columns, records in rows:
                    marks = ",".join("?" * len(columns))
                    conn.executemany(f"INSERT INTO {table}({','.join(columns)}) VALUES ({marks})", records)
                conn.execute("COMMIT")
                waited.append((time.perf_counter() - begun) * 1e3)
                time.sleep(0.005)
            conn.close()

        thread = threading.Thread(target=writing)
        thread.start()
        try:
            time.sleep(1.0)
            quiet = spread(waited)
            waited.clear()
            mark, holds, begun = await db.log_mark(), [], time.perf_counter()
            for held in statements(shape, tier):
                db.db.execute("BEGIN IMMEDIATE")
                start = time.perf_counter()
                for sql in held:
                    db.db.execute(sql)
                db.db.execute("COMMIT")
                holds.append((time.perf_counter() - start) * 1e3)
                time.sleep(0.002)
            spent = (time.perf_counter() - begun) * 1e3
            shared = (await db.log_mark())[0] - mark[0]
            time.sleep(0.2)
        finally:
            stop.set()
            thread.join()
        return {
            "ms": round(spent, 1), "hold_max_ms": round(max(holds), 2), "hold_p50_ms": round(statistics.median(holds), 2),
            "wal_with_the_writer": shared, "writer_quiet": quiet, "writer_during": spread(waited),
        }  # fmt: skip
    finally:
        await db.close()


async def main() -> None:
    files, edits = load(), load("edits")
    kinds, idfs = query_sets(files)
    queries = [(q, [idfs[t] for t in q]) for q in kinds["one-rare-3"]]
    kept = RESULTS / f"churn-{ENGINE}.json"
    report = json.loads(kept.read_text()) if kept.exists() else {}
    for name, shape in SHAPES.items():
        if sys.argv[2:] and name not in sys.argv[2:]:
            continue
        out = report[name] = {}
        for way in ("left", "by terms") if name == "B" else ("replaced",):
            out[f"rewrite, {way}"] = await rewrites(shape, way, files[HELD:TIER], edits, queries)
            print(ENGINE, name, way, out[f"rewrite, {way}"], flush=True)
        if name != "none":
            spare = files[TIER:]
            pg = ENGINE == "postgres"
            out["reclaim"] = await (reclaim_pg(shape, files, spare, queries[0]) if pg else reclaim_lite(shape, files, spare))
            print(ENGINE, name, "reclaim", out["reclaim"], flush=True)
        kept.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
