"""What rendering the bit tests costs on the real scan statement, as SQL text and as expressions, and what the caches do.

    render.py <scratch dir> <out.json>        # Postgres, slice tree
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time

from corpus import document
from sqlalchemy import BigInteger, Integer, and_, bindparam, cast, event, func, literal_column, or_

from vfs import AsyncVirtualFileSystem, Entry, Path, PostgresStorage
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database.signatures import signature_filter

URL = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_10"


def as_expressions(tables, profile, tests):
    made = signature_filter(tables, profile, tests)
    if made is None:
        return None
    bits = literal_column("signed.bits")

    def one(value: int):
        place = (cast(bindparam(None, value, BigInteger), BigInteger) * func.octet_length(bits)).op(">>")(literal_column("29"))
        return func.get_bit(bits, cast(place, Integer)) == literal_column("1")

    admitted = or_(*(and_(*map(one, branch)) for branch in tests))
    absent = made.predicate.clauses[0]
    return made._replace(predicate=or_(absent, admitted), binds=made.binds + sum(map(len, tests)))


async def main() -> None:
    store = PostgresStorage(url=URL, schema="render")
    texts = [document(i, 1) for i in range(1_000)]
    assert (await store.write(entries=[Entry(path=Path(p), content=t) for p, t in texts], parents=True)).success
    fs = AsyncVirtualFileSystem(storage=store)
    caches: list[str] = []
    began = [0.0]
    spent: list[float] = []

    @event.listens_for(store.engine.sync_engine, "before_execute", retval=False)
    def start(conn, clause, multi, params, options):
        began[0] = time.perf_counter()

    @event.listens_for(store.engine.sync_engine, "before_cursor_execute")
    def ran(conn, cursor, sql, parameters, context, many):
        if "get_bit" in sql:
            spent.append(time.perf_counter() - began[0])
            caches.append(context.compiled.cache_key is not None and str(context.cache_hit.name))

    letters = "bcdfghjklm"
    cases = {
        "one word": lambda n: f"zq{letters[n]}absentword",
        "five words": lambda n: "|".join(f"zq{letters[n]}{letters[m]}bsentw" for m in range(5)),
        "64 words": lambda n: "|".join(f"n{letters[n]}m{m:03d}x" for m in range(64)),
        "one word, again": lambda n: "zqabsentword",
    }
    out: dict = {}
    for form, chosen in {"text": signature_filter, "expressions": as_expressions}.items():
        grep_module.signature_filter = chosen
        for name, pattern in cases.items():
            caches.clear(), spent.clear()
            whole = []
            for n in range(10):
                at = time.perf_counter()
                assert (await fs.grep(pattern(n), output_mode="files")).success
                whole.append(time.perf_counter() - at)
            out[f"{form}: {name}"] = {
                "first_ms": round(spent[0] * 1000, 2),
                "compile_ms": round(statistics.median(spent[1:]) * 1000, 2),
                "grep_ms": round(statistics.median(whole[1:]) * 1000, 1),
                "cache": {hit: caches.count(hit) for hit in set(caches)},
            }
            print(form, name, out[f"{form}: {name}"], flush=True)
    with open(sys.argv[2], "w") as sink:
        json.dump(out, sink, indent=1)
    await store.close()


asyncio.run(main())
