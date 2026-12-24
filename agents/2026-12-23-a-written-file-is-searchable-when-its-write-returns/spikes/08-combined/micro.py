"""How an engine finds one term inside a forward blob: the candidate encodings and searches, over 2,500 files.

    uv run python micro.py

One table per encoding, one row a chunk (and one row a file for the last), a three-term query of common words and one
of rare words. Milliseconds are the middle of seven runs, result rows included, parallel query off on Postgres.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import statistics
import time

import asyncpg
from data import RESULTS, SCRATCH, load

DSN = "postgresql://vfs:vfs@localhost:15419/"
COMMON, RARE = ("the", "is", "to"), ("zqnone", "heartbeats", "lanterns")


def middle(run) -> float:
    took = []
    for _ in range(7):
        start = time.perf_counter()
        run()
        took.append((time.perf_counter() - start) * 1e3)
    return round(statistics.median(took), 2)


async def amiddle(run) -> float:
    took = []
    for _ in range(7):
        start = time.perf_counter()
        await run()
        took.append((time.perf_counter() - start) * 1e3)
    return round(statistics.median(took), 2)


def blob(tfs: dict[str, int]) -> str:
    return "\x01" + "".join(f"{t}\x02{n}\x01" for t, n in sorted(tfs.items()))


async def main() -> None:
    files = load()[:2_500]
    chunks = [(i, p.dl, p.tfs) for i, p in enumerate((p for f in files for p in f.pieces), 1)]
    out: dict[str, dict] = {"chunks": len(chunks), "blob_bytes": sum(len(blob(t).encode()) for _, _, t in chunks)}

    path = SCRATCH / "micro.db"
    path.unlink(missing_ok=True)
    lite = sqlite3.connect(path)
    lite.execute("PRAGMA page_size=16384")
    lite.execute("CREATE TABLE b (id INTEGER PRIMARY KEY, dl INTEGER, terms BLOB)")
    lite.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, dl INTEGER, terms TEXT)")
    lite.executemany("INSERT INTO b VALUES (?,?,?)", [(i, dl, blob(t).encode()) for i, dl, t in chunks])
    lite.executemany("INSERT INTO t VALUES (?,?,?)", [(i, dl, blob(t)) for i, dl, t in chunks])
    lite.commit()
    for name, terms in (("common", COMMON), ("rare", RARE)):
        for table, cast in (("b", bytes), ("t", str)):
            needles = [f"\x01{t}\x02".encode() if cast is bytes else f"\x01{t}\x02" for t in terms]
            tests = " OR ".join("instr(terms, ?) > 0" for _ in needles)
            slices = ",".join(f"substr(terms, nullif(instr(terms, ?), 0) + {len(n)}, 4)" for n in needles)
            whole = lambda t=table: lite.execute(f"SELECT id, dl, terms FROM {t}").fetchall()  # noqa: E731
            engine = lambda t=table, x=tests, s=slices, n=needles: lite.execute(  # noqa: E731
                f"SELECT id, dl, {s} FROM {t} WHERE {x}", n + n
            ).fetchall()
            out[f"sqlite {table} {name}"] = {"whole": middle(whole), "engine": middle(engine), "rows": len(engine())}
    lite.close()
    path.unlink()

    admin = await asyncpg.connect(DSN + "vfs")
    await admin.execute("DROP DATABASE IF EXISTS spike_08 WITH (FORCE)")
    await admin.execute("CREATE DATABASE spike_08")
    pg = await asyncpg.connect(DSN + "spike_08")
    await pg.execute("SET max_parallel_workers_per_gather = 0")
    for table, kind in (("b", "bytea"), ("t", "text"), ("c", 'text COLLATE "C"'), ("j", "jsonb")):
        await pg.execute(f"CREATE TABLE {table} (id bigint PRIMARY KEY, dl int, terms {kind} NOT NULL)")
        make = {"b": lambda t: blob(t).encode(), "j": json.dumps}.get(table, blob)
        await pg.copy_records_to_table(table, records=[(i, dl, make(t)) for i, dl, t in chunks])
        await pg.execute(f"VACUUM ANALYZE {table}")
        size = await pg.fetchval(f"SELECT pg_total_relation_size('{table}')")
        for name, terms in (("common", COMMON), ("rare", RARE)):
            needles = [f"\x01{t}\x02" for t in terms]
            marks = range(1, len(terms) + 1)
            if table == "b":
                needles = [n.encode() for n in needles]
                tests = " OR ".join(f"position(${i} IN terms) > 0" for i in marks)
                slices = ",".join(
                    f"substring(terms FROM nullif(position(${i} IN terms), 0) + {len(needles[i - 1])} FOR 4)"
                    for i in marks
                )
            elif table == "j":
                needles = list(terms)
                tests = " OR ".join(f"terms ? ${i}" for i in marks)
                slices = ",".join(f"terms ->> ${i}" for i in marks)
            else:
                tests = " OR ".join(f"strpos(terms, ${i}) > 0" for i in marks)
                slices = ",".join(f"substr(split_part(terms, ${i}, 2), 1, 4)" for i in marks)
            sql = f"SELECT id, dl, {slices} FROM {table} WHERE {tests}"
            engine = await amiddle(lambda s=sql, n=needles: pg.fetch(s, *n))
            whole = await amiddle(lambda t=table: pg.fetch(f"SELECT id, dl, terms FROM {t}"))
            rows = len(await pg.fetch(sql, *needles))
            out[f"postgres {table} {name}"] = {"whole": whole, "engine": engine, "rows": rows, "size": size}
        await pg.execute(f"DROP TABLE {table}")
    await pg.close()
    await admin.execute("DROP DATABASE spike_08 WITH (FORCE)")
    await admin.close()
    (RESULTS / "micro.json").write_text(json.dumps(out, indent=1) + "\n")
    for name, value in out.items():
        print(name, value)


if __name__ == "__main__":
    asyncio.run(main())
