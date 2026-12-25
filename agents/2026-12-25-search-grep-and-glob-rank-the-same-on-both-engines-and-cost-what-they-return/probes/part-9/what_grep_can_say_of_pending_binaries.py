"""Whether the rows a grep already fetches hold every pending binary of its scope, on both engines.

`entries_for_scan` is wrapped to ask for one more column, and `unrendered_records` is run over the live rows
it answered, inside the globs and roots the call gave. Counts only.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.statements import recorded
from vfs import Authority, Entry, PostgresStorage, Principal, SQLiteStorage
from vfs.paths import Path
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database.render import unrendered_records

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
counted: list[Any] = []
extra: list[frozenset[str]] = [frozenset()]
inner = grep_module.entries_for_scan


async def wrapped(*args: Any, **named: Any) -> Any:
    named["fetched"] = named["fetched"] | extra[0]
    nominated = await inner(*args, **named)
    if extra[0]:
        counted.extend(unrendered_records(nominated.rows, exact=not nominated.overflow))
    return nominated


async def ask(storage: Any, label: str, statements: list[str], **named: Any) -> None:
    sent = []
    # One call first, so that both counted calls find the caller's rights already read.
    await storage.grep(pattern="needle", columns=frozenset({"path"}), **named)
    for more in (frozenset(), frozenset({"render_status"})):
        extra[0] = more
        counted.clear()
        statements.clear()
        answer = await storage.grep(pattern="needle", columns=frozenset({"path"}), **named)
        sent.append(len(statements))
        assert answer.success, answer.errors
    grepped = [record.data for record in counted]
    searched = await storage.search(query="needle", **{k: v for k, v in named.items() if k in ("authority", "globs")})
    said = [e.data for e in searched.errors if (e.data or {}).get("reason") == "pending_rendering"]
    print(f"- {label}: statements {sent[0]} before, {sent[1]} with the column; grep {grepped}; search {said}")


async def world(storage: Any) -> None:
    grep_module.entries_for_scan = wrapped
    texts = [Entry(path="/pub/a.md", content="needle\n"), Entry(path="/hr/a.md", content="needle\n")]
    assert (await storage.write(entries=texts, parents=True, authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    statements = recorded(storage)
    await ask(storage, "no pending binary", statements, authority=SYSTEM)
    binaries = [Entry(path=f"/pub/p{n}.bin", data=b"\x00\xff opaque %d" % n) for n in range(2)]
    binaries += [Entry(path=f"/hr/h{n}.bin", data=b"\x00\xff hidden %d" % n) for n in range(3)]
    assert (await storage.write(entries=binaries, authority=SYSTEM)).success
    await ask(storage, "five pending, the system actor", statements, authority=SYSTEM)
    await ask(storage, "five pending, beneath /pub", statements, authority=SYSTEM, globs=("/pub/**",))
    assert (await storage.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)).success
    await ask(storage, "five pending, three hidden from ada", statements, authority=ADA)
    assert (await storage.rebuild()).success
    await ask(storage, "after a pass", statements, authority=SYSTEM)


async def main() -> None:
    print("# What grep can say of pending binaries\n\n## SQLite")
    storage: Any = SQLiteStorage(path=tempfile.mkdtemp() + "/v.db")
    await world(storage)
    await storage.close()
    print("\n## Postgres 16")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    url = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        storage = PostgresStorage(url=url, schema=schema)
        await world(storage)
        await storage.close()
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


assert search_module.unrendered_records is unrendered_records
asyncio.run(main())
