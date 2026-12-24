"""Where the bit test should run: inside the scan statement, or in Python over fetched signatures. Slice tree only.

    locus.py sqlite|postgres <scratch dir> <out.json>

Also the Rust extraction's cost a file, and the signature table's size.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import statistics
import sys
import time

from corpus import document
from sqlalchemy import and_, func, select, text

from vfs import Entry, Path, PostgresStorage, SQLiteStorage
from vfs.models.signatures import admits, pack_tests, signature_tests, signatures_of
from vfs.pattern_matching import compile_verifier
from vfs.storage.backends.database.signatures import signature_filter

URL = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_10"
PATTERNS = {
    "rare word": "zqabsentword",
    "common word": "return",
    "long literal": "the quick brown fox jumps over a lazy dog",
    "12 branches": "|".join(f"branch{chr(97 + n)}word" for n in range(12)),
    "64 branches": "|".join(f"name{n:03d}x" for n in range(64)),
}
RUNS = 9


async def main() -> None:
    engine, scratch, out = sys.argv[1:4]
    if engine == "sqlite":
        for old in pathlib.Path(scratch).glob("locus.db*"):
            old.unlink()
        store = SQLiteStorage(path=f"{scratch}/locus.db")
    else:
        store = PostgresStorage(url=URL, schema="locus")
    texts = [document(i, 1) for i in range(10_000)]
    result: dict = {"engine": engine, "files": len(texts), "levels": {}}
    bodies = [body for _, body in texts]
    began = time.perf_counter()
    made = signatures_of(bodies)
    result["extract_ms_per_file"] = round((time.perf_counter() - began) * 1000 / len(bodies), 4)
    began = time.perf_counter()
    for body in bodies[:1000]:
        signatures_of([body])
    result["extract_ms_one_at_a_time"] = round(time.perf_counter() - began, 4)
    sizes = sorted(len(row) for row in made)
    result["bytes"] = {"mean": round(statistics.mean(sizes)), "median": sizes[len(sizes) // 2], "max": sizes[-1],
                       "over_2000": sum(s > 2000 for s in sizes)}  # fmt: skip
    print(result, flush=True)
    held = 0
    for level in (1_000, 2_500, 10_000):
        entries = [Entry(path=Path(p), content=t) for p, t in texts[held:level]]
        for at in range(0, len(entries), 2_000):
            assert (await store.write(entries=entries[at : at + 2_000], parents=True)).success
        held = level
        profile, tables = store._host.profile, store._host.tables
        entry, rows = tables.entry, tables.signatures
        pending = and_(~entry.c.encoded, entry.c.kind == "file", entry.c.deleted_at.is_(None))
        at_level = result["levels"][str(level)] = {}
        for name, pattern in PATTERNS.items():
            verifier = compile_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
            tests = signature_tests(verifier.gram_plan())
            signature = signature_filter(tables, profile, tests)
            packed = pack_tests(tests)
            inside = select(entry.c.id, entry.c.entry_id).select_from(signature.source).where(pending, signature.predicate)
            fetched = (
                select(entry.c.id, entry.c.entry_id, rows.c.bits)
                .select_from(entry.outerjoin(rows, and_(rows.c.entry_id == entry.c.entry_id, rows.c.body_hash == entry.c.content_hash)))
                .where(pending)
            )
            times: dict[str, list[float]] = {"statement": [], "python": []}
            async with store.engine.connect() as conn:
                for _ in range(RUNS):
                    began = time.perf_counter()
                    first = {row.entry_id for row in await conn.execute(inside)}
                    times["statement"].append(time.perf_counter() - began)
                    began = time.perf_counter()
                    found = (await conn.execute(fetched)).all()
                    second = {r.entry_id for r in found if r.bits is None or admits(r.bits, packed)}
                    times["python"].append(time.perf_counter() - began)
                assert first == second, name
            at_level[name] = {k: round(statistics.median(v) * 1000, 2) for k, v in times.items()} | {
                "tests": sum(map(len, tests)), "admitted": len(first), "bytes_fetched": sum(len(r.bits or b"") for r in found),
            }  # fmt: skip
            print(level, name, at_level[name], flush=True)
    async with store.engine.connect() as conn:
        if engine == "postgres":
            size = "SELECT pg_table_size('locus.vfs_signatures'), pg_indexes_size('locus.vfs_signatures')"
            result["table_bytes"], result["index_bytes"] = (await conn.execute(text(size))).one()
        else:
            result["table_bytes"] = (await conn.execute(select(func.sum(func.length(rows.c.bits))))).scalar_one()
    pathlib.Path(out).write_text(json.dumps(result, indent=1))
    print(result["table_bytes"], result.get("index_bytes"))
    await store.close()


asyncio.run(main())
