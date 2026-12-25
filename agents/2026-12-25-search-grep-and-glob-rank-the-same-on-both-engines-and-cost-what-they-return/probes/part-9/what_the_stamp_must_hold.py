"""What the state a pass leaves on a damaged file must hold, tried by writing that state by hand on SQLite.

States and counts only. Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import tempfile
from typing import Any

from sqlalchemy import text

from tests.support.documents import pdf_bytes
from vfs import Authority, Entry, SQLiteStorage
from vfs.models import chunking
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import indexing
from vfs.storage.backends.database import search as search_module

SYSTEM = Authority.system()
OF = "(SELECT entry_id FROM vfs_entries WHERE path = :path)"
PLANT = f"UPDATE vfs_content SET content = CAST(:data AS TEXT) WHERE entry_id = {OF}"
STAMP = "UPDATE vfs_entries SET chunked = 1, encoded = 0, indexable = 0, indexed_epoch = NULL{more} WHERE path = :path"
FORGET = ", chunk_source_hash = NULL, link_source_hash = NULL"
AGAIN = ", render_status = 'pending', render_source_hash = NULL, render_generation = NULL"
ROW = (
    "SELECT e.chunked, e.encoded, e.indexable, e.render_status, "
    "(SELECT count(*) FROM vfs_chunks c WHERE c.entry_id = e.entry_id), "
    "(SELECT count(*) FROM vfs_fresh f WHERE f.entry_id = e.entry_id) FROM vfs_entries e WHERE e.path = :path"
)
fetched: list[int] = []


def spy(module: Any) -> None:
    inner = module.content_for_entries

    async def spied(session: Any, tables: Any, profile: Any, budget: int, ids: Any) -> Any:
        fetched.append(len(ids))
        return await inner(session, tables, profile, budget, ids)

    module.content_for_entries = spied


async def run(storage: SQLiteStorage, *statements: str, **binds: Any) -> None:
    async with storage._host.session_factory() as session:
        for each in statements:
            await session.execute(text(each), {k: v for k, v in binds.items() if f":{k}" in each})
        await session.commit()


async def row(storage: SQLiteStorage, path: str) -> str:
    async with storage._host.session_factory() as session:
        found = (await session.execute(text(ROW), {"path": path})).one()
    return "chunked={} encoded={} indexable={} render={} chunks={} fresh={}".format(*found)


async def ask(storage: SQLiteStorage, verb: str, word: str) -> str:
    fetched.clear()
    named = {"pattern": word} if verb == "grep" else {"query": word}
    try:
        answer = await getattr(storage, verb)(**named, authority=SYSTEM, **({"output_mode": "count"} if verb == "grep" else {}))
    except Exception as exc:
        return f"RAISED {type(exc).__name__}"
    said = [e.message for e in answer.errors if e.severity != "info"]
    return f"rows={[str(r.path) for r in answer.rows]} bodies fetched={sum(fetched)} errors={said}"


async def write(storage: SQLiteStorage, files: dict[str, str | bytes]) -> None:
    entries = [Entry(path=p, content=b) if isinstance(b, str) else Entry(path=p, data=b) for p, b in files.items()]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success


async def damaged(more: str, *, drop_fresh: bool = True) -> SQLiteStorage:
    """A store with one indexed file, damaged and stamped by hand, its chunk rows gone."""
    storage = SQLiteStorage(path=tempfile.mkdtemp() + "/v.db")
    await write(storage, {"/ok.md": "plain here\n", "/bad.md": "zebracorn healthy\n"})
    assert (await storage.rebuild()).success
    if not drop_fresh:
        await write(storage, {"/bad.md": "zebracorn healthier\n"})
    await run(storage, PLANT, path="/bad.md", data=b"zebracorn quagga \xff\n")
    gone = [f"DELETE FROM vfs_chunks WHERE entry_id = {OF}"]
    gone += [f"DELETE FROM vfs_fresh WHERE entry_id = {OF}"] if drop_fresh else []
    await run(storage, STAMP.format(more=more), *gone, path="/bad.md")
    return storage


async def main() -> None:
    spy(grep_module)
    spy(search_module)
    print("# What the stamp must hold\n\n## Written again with the text it had, then a refresh")
    for label, more in (("its chunk hash is kept", ""), ("its chunk hash is cleared", FORGET)):
        storage = await damaged(more)
        await write(storage, {"/bad.md": "zebracorn healthy\n"})
        passed = await storage.refresh()
        print(f"- {label}: refresh success={passed.success}; {await row(storage, '/bad.md')}")
        print(f"  - search zebracorn: {await ask(storage, 'search', 'zebracorn')}")
        await storage.close()

    print("\n## The stamped file, before it is written again")
    storage = await damaged(FORGET)
    for verb, word in (("grep", "zebracorn"), ("grep", "quagga"), ("grep", "absentword"), ("search", "quagga")):
        print(f"- {verb} {word}: {await ask(storage, verb, word)}")
    for verb in ("refresh", "rebuild"):
        passed = await getattr(storage, verb)()
        print(f"- {verb}: success={passed.success} errors={len(passed.errors)}; {await row(storage, '/bad.md')}")
    await write(storage, {"/new.md": "something new\n"})
    passed = await storage.rebuild()
    print(f"- rebuild with work to do: success={passed.success}; {await row(storage, '/bad.md')}")
    real = indexing.chunk_generation
    indexing.chunk_generation = lambda: real() + "x"
    passed = await storage.rebuild()
    print(f"- rebuild under a new chunk generation meets the body again: success={passed.success} (today it fails there)")
    indexing.chunk_generation = real
    await storage.close()

    print("\n## The signature of the text the file had, kept or removed")
    for label, drop in (("kept", False), ("removed", True)):
        storage = await damaged(FORGET, drop_fresh=drop)
        print(f"- {label}: {await row(storage, '/bad.md')}")
        for word in ("zebracorn", "quagga", "absentword"):
            print(f"  - grep {word}: {await ask(storage, 'grep', word)}")
        await storage.close()

    print("\n## A damaged rendering put back to wait")
    storage = SQLiteStorage(path=tempfile.mkdtemp() + "/v.db")
    await write(storage, {"/a.pdf": pdf_bytes(["zebracorn in a pdf"])})
    assert (await storage.rebuild()).success
    await run(storage, PLANT, path="/a.pdf", data=b"zebracorn \xff\n")
    gone = [f"DELETE FROM {name} WHERE entry_id = {OF}" for name in ("vfs_chunks", "vfs_fresh", "vfs_content")]
    await run(storage, STAMP.format(more=FORGET + AGAIN), *gone, path="/a.pdf")
    print(f"- before: {await row(storage, '/a.pdf')}")
    print(f"- search zebracorn: {await ask(storage, 'search', 'zebracorn')}")
    passed = await storage.refresh()
    print(f"- refresh: success={passed.success} rendering={passed.rendering}; {await row(storage, '/a.pdf')}")
    print(f"- grep zebracorn: {await ask(storage, 'grep', 'zebracorn')}")
    await storage.close()


assert chunking.chunk_generation() == indexing.chunk_generation()
asyncio.run(main())
