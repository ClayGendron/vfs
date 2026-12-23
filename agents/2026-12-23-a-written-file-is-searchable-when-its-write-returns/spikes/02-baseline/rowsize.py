"""What one loose row really takes on disk, key order and page overhead included, on both engines.

    uv run python rowsize.py <scratch dir>     # writes rowsize.json; scratch tables in spike_02 are dropped

500 files' gram rows ``(gram_key, doc_id)`` and term rows ``(term, chunk_id, tf)``, inserted one file at a time
into a table keyed the way a reader seeks it. SQLite uses vfs's 16 KB page and WITHOUT ROWID.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import sqlite3
import sys
from collections import Counter

import asyncpg
from corpus import corpus
from kernels import file_grams, split

from vfs.models.lexical import tokenize
from vfs.paths import Path

FILES = 500
SHAPES = {
    "gram": ("gram_key INTEGER NOT NULL, doc_id BIGINT NOT NULL, PRIMARY KEY (gram_key, doc_id)", 2),
    "term": ("term TEXT NOT NULL, chunk_id BIGINT NOT NULL, tf INTEGER NOT NULL, PRIMARY KEY (term, chunk_id)", 3),
}


def rows() -> dict[str, list[list[tuple]]]:
    grams, terms, chunk = [], [], 0
    for doc, (path, text) in enumerate(corpus(FILES), 1):
        grams.append([(gram, doc) for gram in file_grams(text)])
        held = []
        for piece in split([(Path(path), path.rsplit(".", 1)[1], text)])[0]:
            chunk += 1
            held += [(term, chunk, tf) for term, tf in Counter(tokenize(piece.content)).items()]
        terms.append(held)
    return {"gram": grams, "term": terms}


def on_sqlite(scratch: str, name: str, files: list[list[tuple]]) -> int:
    path = f"{scratch}/rowsize-{name}.db"
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.execute("PRAGMA page_size = 16384")
    columns, width = SHAPES[name]
    db.execute(f"CREATE TABLE t ({columns}) WITHOUT ROWID")
    for held in files:
        db.executemany(f"INSERT INTO t VALUES ({','.join('?' * width)})", held)
    db.commit()
    db.close()
    size = os.path.getsize(path)
    os.remove(path)
    return size


async def on_postgres(name: str, files: list[list[tuple]]) -> tuple[int, int]:
    conn = await asyncpg.connect("postgresql://vfs:vfs@localhost:15419/spike_02", timeout=20)
    await conn.execute(f"DROP TABLE IF EXISTS rowsize; CREATE UNLOGGED TABLE rowsize ({SHAPES[name][0]})")
    for held in files:
        await conn.copy_records_to_table("rowsize", records=held)
    heap, index = await conn.fetchrow("SELECT pg_relation_size('rowsize'), pg_indexes_size('rowsize')")
    await conn.execute("DROP TABLE rowsize")
    await conn.close()
    return heap, index


async def main() -> None:
    out = {}
    for name, files in rows().items():
        count = sum(map(len, files))
        heap, index = await on_postgres(name, files)
        out[name] = {
            "rows": count,
            "sqlite_bytes_per_row": round(on_sqlite(sys.argv[1], name, files) / count, 1),
            "postgres_heap_bytes_per_row": round(heap / count, 1),
            "postgres_index_bytes_per_row": round(index / count, 1),
        }
    pathlib.Path(__file__).with_name("rowsize.json").write_text(json.dumps(out, indent=1))
    print(out)


asyncio.run(main())
