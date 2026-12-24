"""How each engine keeps the signature beside the words: pages a nomination reads, bytes a write logs, by column setting.

    uv run --no-sync python run_storage.py sqlite|postgres
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

from data import RESULTS
from kit import FORM, Tier, engines, postgres_test, timed
from signature import sqlite_test, tag, wanted

ROWS, WRITES = 10_000, 200
COLUMNS = ("entry", "stamp", "tag", "bits", "words")
KEYS = "entry {big} PRIMARY KEY, stamp INTEGER NOT NULL, tag {big} NOT NULL"

POSTGRES = {
    "defaults": [],
    "bits MAIN, words default": ["ALTER {t} ALTER bits SET STORAGE MAIN"],
    "bits MAIN, words EXTERNAL": ["ALTER {t} ALTER bits SET STORAGE MAIN, ALTER words SET STORAGE EXTERNAL"],
    "bits EXTERNAL, words default": ["ALTER {t} ALTER bits SET STORAGE EXTERNAL"],
    "bits MAIN, words lz4": ["ALTER {t} ALTER bits SET STORAGE MAIN, ALTER words SET COMPRESSION lz4"],
    "bits MAIN, words out at 256": ["ALTER {t} ALTER bits SET STORAGE MAIN", "ALTER {t} SET (toast_tuple_target = 256)"],
}


def split_rows(rows: list[tuple]) -> tuple[list[tuple], list[tuple]]:
    return [r[:4] for r in rows], [(r[0], r[1], r[4]) for r in rows]


async def postgres(tier: Tier, rows: list[tuple], again: list[tuple], test: str) -> dict[str, Any]:
    db, out = await engines.Pg.open(), {"default_toast_compression": None}
    try:
        out["default_toast_compression"] = await db.db.fetchval("SHOW default_toast_compression")
        for name, alters in [*POSTGRES.items(), ("two tables", [])]:
            two = name == "two tables"
            keys = KEYS.format(big="BIGINT")
            await db.run("DROP TABLE IF EXISTS fresh, fresh_words")
            await db.run(f"CREATE TABLE fresh ({keys}, bits BYTEA NOT NULL{'' if two else ', words BYTEA NOT NULL'}) WITH (autovacuum_enabled = off)")
            if two:
                await db.run("ALTER TABLE fresh ALTER bits SET STORAGE MAIN")
                await db.run("CREATE TABLE fresh_words (entry BIGINT PRIMARY KEY, stamp INTEGER NOT NULL, words BYTEA NOT NULL) WITH (autovacuum_enabled = off)")
            for alter in alters:
                await db.run(alter.format(t="TABLE fresh"))
            tables = [("fresh", COLUMNS[:4]), ("fresh_words", ("entry", "stamp", "words"))] if two else [("fresh", COLUMNS)]
            parts = split_rows(rows) if two else (rows,)
            start = time.perf_counter()
            for (table, columns), part in zip(tables, parts, strict=True):
                await db.insert(table, columns, part)
            load_ms = (time.perf_counter() - start) * 1e3
            await db.run("VACUUM ANALYZE")
            here = out[name] = {"load_ms": round(load_ms)}
            for table, _ in tables:
                here[table] = dict(await db.db.fetchrow(
                    "SELECT pg_relation_size(c.oid) / 8192 AS heap_pages, COALESCE(pg_relation_size(NULLIF(c.reltoastrelid, 0)) / 8192, 0) AS toast_pages,"
                    " pg_indexes_size(c.oid) / 8192 AS index_pages FROM pg_class c WHERE relname = $1", table))  # fmt: skip
            here["bits out of line"] = await db.db.fetchval("SELECT count(pg_column_toast_chunk_id(bits)) FROM fresh")
            here["bits compressed"] = await db.db.fetchval("SELECT count(pg_column_compression(bits)) FROM fresh")
            words = "fresh_words" if two else "fresh"
            here["words out of line"] = await db.db.fetchval(f"SELECT count(pg_column_toast_chunk_id(words)) FROM {words}")
            here["words stored MB"] = round(await db.db.fetchval(f"SELECT sum(pg_column_size(words)) FROM {words}") / 1e6, 1)
            nominate = f"SELECT entry FROM fresh s WHERE {test}"
            await db.db.fetch(nominate)
            explained = json.loads(await db.db.fetchval(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {nominate}"))[0]["Plan"]
            here["nominate pages"] = explained["Shared Hit Blocks"] + explained["Shared Read Blocks"]
            here["nominate ms"], got = await timed(7, lambda: db.db.fetch(nominate))
            here["nominated"] = len(got)
            here["read all words ms"], _ = await timed(3, lambda: db.db.fetch(f"SELECT entry, words FROM {words}"))
            writes = []
            for (table, columns), part in zip(tables, split_rows(again) if two else (again,), strict=True):
                marks, sets = ",".join(f"${i + 1}" for i in range(len(columns))), ",".join(f"{c}=EXCLUDED.{c}" for c in columns[1:])
                writes.append((await db.db.prepare(f"INSERT INTO {table} VALUES ({marks}) ON CONFLICT (entry) DO UPDATE SET {sets}"), part))
            for kind, move in (("insert", 1_000_000), ("replace", 0)):
                took, (before, _) = [], await db.log_mark()
                images = (await db.log_mark())[1]
                for at in range(WRITES):
                    start = time.perf_counter()
                    async with db.db.transaction():
                        for statement, part in writes:
                            await statement.fetch(part[at][0] + move, *part[at][1:])
                    took.append((time.perf_counter() - start) * 1e3)
                after, images_after = await db.log_mark()
                here[f"{kind} WAL"] = round((after - before - (images_after - images)) / WRITES)
                here[f"{kind} ms"] = round(statistics.median(took), 3)
            print(name, here, flush=True)
        # PLAIN never leaves the page, so a row wider than the page is refused.
        await db.run("DROP TABLE IF EXISTS fresh, fresh_words")
        await db.run(f"CREATE TABLE fresh ({KEYS.format(big='BIGINT')}, bits BYTEA NOT NULL, words BYTEA NOT NULL)")
        await db.run("ALTER TABLE fresh ALTER bits SET STORAGE PLAIN")
        try:
            await db.db.execute("INSERT INTO fresh VALUES (1, 1, 1, $1, $2)", b"\1" * 9_000, b"")
            out["PLAIN, 9000 bytes"] = "stored"
        except Exception as error:  # noqa: BLE001
            out["PLAIN, 9000 bytes"] = str(error)
        print(out["PLAIN, 9000 bytes"])
    finally:
        await db.close()
    return out


def read_bytes() -> int:
    return int(next(line for line in Path("/proc/self/io").read_text().splitlines() if line.startswith("rchar")).split()[1])


async def sqlite(tier: Tier, rows: list[tuple], again: list[tuple], test: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    shapes = {"bits then words": COLUMNS, "words then bits": ("entry", "stamp", "tag", "words", "bits"), "two tables": COLUMNS[:4]}
    for name, columns in shapes.items():
        db, two = engines.Lite("storage"), name == "two tables"
        types = {"bits": "bits BLOB NOT NULL", "words": "words BLOB NOT NULL"}
        await db.run(f"CREATE TABLE fresh ({KEYS.format(big='INTEGER')}, {', '.join(types[c] for c in columns[3:])})")
        tables = [("fresh", columns)]
        if two:
            await db.run("CREATE TABLE fresh_words (entry INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, words BLOB NOT NULL)")
            tables.append(("fresh_words", ("entry", "stamp", "words")))
        place = {c: i for i, c in enumerate(COLUMNS)}
        def shaped(part: list[tuple], columns: tuple[str, ...]) -> list[tuple]:
            return [tuple(r[place[c]] for c in columns) for r in part]
        await db.begin()
        for table, cols in tables:
            await db.insert(table, cols, shaped(rows, cols))
        await db.commit()
        await db.settle()
        here = out[name] = {}
        for table, _ in tables:
            got = db.db.execute("SELECT pagetype, count(*) FROM dbstat WHERE name = ? GROUP BY 1", (table,)).fetchall()
            here[table] = dict(got)
        nominate = f"SELECT entry FROM fresh s WHERE {test}"
        cold = engines.sqlite3.connect(db.path)
        cold.execute("PRAGMA mmap_size=0")
        cold.execute("SELECT count(*) FROM sqlite_schema").fetchone()
        before = read_bytes()
        got = cold.execute(nominate).fetchall()
        here["nominate pages"] = round((read_bytes() - before) / 16_384)
        cold.close()
        here["nominated"] = len(got)
        here["nominate ms"], _ = await timed(7, lambda: db.fetch(nominate))
        words = "fresh_words" if two else "fresh"
        here["read all words ms"], _ = await timed(3, lambda: db.fetch(f"SELECT entry, words FROM {words}"))
        for kind, move in (("insert", 1_000_000), ("replace", 0)):
            took = []
            await db.settle()
            for at in range(WRITES):
                start = time.perf_counter()
                await db.begin()
                for table, cols in tables:
                    (row,) = shaped([again[at]], cols)
                    db.db.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(cols))}) ON CONFLICT (entry) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in cols[1:])}", (row[0] + move, *row[1:]))  # fmt: skip
                await db.commit()
                took.append((time.perf_counter() - start) * 1e3)
            here[f"{kind} WAL"] = round(os.path.getsize(f"{db.path}-wal") / WRITES)
            here[f"{kind} ms"] = round(statistics.median(took), 3)
        print(name, here, flush=True)
        await db.close()
    return out


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    tier = Tier()
    tests = wanted(next(p["groups"] for p in tier.patterns if p["class"] == "identifier"), FORM.k)
    rows = [(i, 1, tag(), b, tier.words[i]) for i, b in enumerate(tier.bits(0, ROWS))]
    again = [(i, 2, tag(), b, tier.words[i]) for i, b in enumerate(tier.bits(0, WRITES))]
    run, test = (postgres, postgres_test(tests)) if engine == "postgres" else (sqlite, sqlite_test(tests))
    out = {"rows": ROWS, "bits MB": round(sum(len(r[3]) for r in rows) / 1e6, 2), "words MB": round(sum(len(r[4]) for r in rows) / 1e6, 2)}
    out |= await run(tier, rows, again, test)
    RESULTS.joinpath(f"storage-{engine}.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
