"""What a write, a refresh and a grep cost on the real path, counted: run once under each tree.

    costs.py sqlite|postgres <scratch dir> <out.json>
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import statistics
import sys
import time

from corpus import document
from meter import POOL, Meter
from sqlalchemy import event, func, select

import vfs
from vfs import AsyncVirtualFileSystem, Entry, Path, PostgresStorage, SQLiteStorage
from vfs.storage.backends.database import bulk
from vfs.storage.backends.database import grep as grep_module

URL = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_10"
LEVELS = (100, 1_000, 2_500, 10_000)
WORDS = {"rare": "zqraregrepword", "common": "return", "absent": "zqabsentword", "phrase": "maintenance"}
FETCHED = [0, 0]
BINDS = [0, 0]


def entries_of(start: int, count: int, seed: int, tail: str = "") -> list[Entry]:
    return [Entry(path=Path(p), content=t + tail) for p, t in (document(i, seed) for i in range(start, start + count))]


def spy() -> None:
    inner = grep_module.content_for_entries

    async def counted(session, tables, profile, budget, ids):
        found = await inner(session, tables, profile, budget, ids)
        FETCHED[0] += len(ids)
        FETCHED[1] += sum(len(body) for body in found.values())
        return found

    grep_module.content_for_entries = counted
    copy = bulk._exec_copy

    async def copied(session, table, statement, records, page):
        await copy(session, table, statement, records, page)
        BINDS[1] += len(records) * len(statement.names)

    bulk._exec_copy = copied


async def main() -> None:
    engine, scratch, out = sys.argv[1:4]
    print(vfs.__file__, flush=True)
    spy()
    path = f"{scratch}/costs.db" if engine == "sqlite" else None
    args = {"pool_size": POOL, "max_overflow": 0}
    if path:
        for old in pathlib.Path(scratch).glob("costs.db*"):
            old.unlink()
        store = SQLiteStorage(path=path, engine_arguments=args)
    else:
        store = PostgresStorage(url=URL, schema="costs", engine_arguments=args)
    meter = Meter(store, path)
    fs = AsyncVirtualFileSystem(storage=store)
    result: dict = {"engine": engine, "tree": vfs.__file__, "writes": {}, "passes": {}, "greps": {}}

    @event.listens_for(store.engine.sync_engine, "after_cursor_execute")
    def bound(conn, cursor, sql, parameters, context, executemany):
        if meter.cost is not None:
            sets = parameters if executemany else [parameters or ()]
            BINDS[0] = max(BINDS[0], 0 if executemany else len(sets[0]))
            BINDS[1] += sum(len(one) for one in sets)

    async def write(label: str, batches: list[list[Entry]]) -> None:
        rows = []
        for entries in batches:
            BINDS[:] = [0, 0]
            async with meter.call() as cost:
                answer = await store.write(entries=entries, parents=True)
            assert answer.success, answer.errors
            got = cost.report()
            by_table = {k: v for k, v in got["rows_written_by_table"].items() if "signatures" in k}
            rows.append([got["statements"], got["rows_written"], BINDS[1], BINDS[0], sum(by_table.values()),
                         got["wal"]["wal_bytes"], got["wal"].get("wal_fpi_bytes", 0), got["seconds"]])  # fmt: skip
        names = ("statements", "rows", "values_bound", "widest_statement", "signature_rows", "wal", "wal_fpi", "seconds")
        result["writes"][label] = {n: statistics.median(r[i] for r in rows) for i, n in enumerate(names)} | {"runs": len(rows)}
        print(label, result["writes"][label], flush=True)

    async def one_pass(verb: str, label: str) -> None:
        async with meter.call() as cost:
            answer = await getattr(store, verb)()
        assert answer.success, answer.errors
        got = cost.report()
        kept = ("statements", "rows_written", "rows_read", "seconds", "wal")
        result["passes"][label] = {k: got[k] for k in kept} | {
            "signature_rows": sum(v for k, v in got["rows_written_by_table"].items() if "signatures" in k)
        }
        print(label, result["passes"][label], flush=True)

    await store.write(entries=entries_of(0, 500, 0), parents=True)
    await one_pass("rebuild", "rebuild 500")
    # One file whose directory stands already, made, then written over, then edited.
    files = [e.path for e in entries_of(0, 500, 0)]
    fresh = [[Entry(path=Path(str(files[i]) + ".new.md"), content=document(i, 3)[1])] for i in range(40)]
    await write("create 1", fresh)
    await write("overwrite 1", [[Entry(path=b[0].path, content=b[0].content + "one more line\n")] for b in fresh])
    await write("unchanged 1", [[Entry(path=b[0].path, content=b[0].content + "one more line\n")] for b in fresh[:10]])
    await write("create 100", [entries_of(i * 100, 100, 4) for i in range(5)])
    await one_pass("refresh", "refresh 540")
    # The pending tier, grown level by level; a rare word stands in three files of the first hundred.
    held = 0
    for level in LEVELS:
        batch = entries_of(held, level - held, 1)
        if held == 0:
            for i in (10, 50, 90):
                batch[i] = Entry(path=batch[i].path, content=batch[i].content + "zqraregrepword stands here\n")
        for at in range(0, len(batch), 2_000):
            assert (await store.write(entries=batch[at : at + 2_000], parents=True)).success
        held = level
        entry = store._host.tables.entry
        async with store.engine.connect() as conn:
            pending = select(func.count()).where(~entry.c.encoded, entry.c.kind == "file")
            stands = (await conn.execute(pending)).scalar_one()
        at = result["greps"][str(level)] = {"pending": stands}
        for name, word in WORDS.items():
            seconds = []
            for _ in range(7):
                FETCHED[:] = [0, 0]
                began = time.perf_counter()
                answer = await fs.grep(word, output_mode="files")
                seconds.append(time.perf_counter() - began)
                assert answer.success and not answer.errors, answer.errors
            async with meter.call(wal=False) as cost:
                await fs.grep(word, output_mode="files")
            at[name] = {
                "hits": len(answer.rows), "statements": cost.statements, "bodies": FETCHED[0],
                "body_chars": FETCHED[1], "rows_read": cost.rows_read, "bytes_read": cost.bytes_read,
                "ms": round(statistics.median(seconds) * 1000, 1),
            }  # fmt: skip
            at[name]["bodies"] //= 2  # the last timed call and the counted one
            at[name]["body_chars"] //= 2
            print(level, name, at[name], flush=True)
        pathlib.Path(out).write_text(json.dumps(result, indent=1))
    await write("create 10000", [entries_of(0, 10_000, 6)])
    await write("overwrite 10000", [entries_of(0, 10_000, 6, "one more line\n")])
    pathlib.Path(out).write_text(json.dumps(result, indent=1))
    await store.close()


asyncio.run(main())
