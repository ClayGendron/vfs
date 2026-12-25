"""Six states the first review of part 9 named, run on SQLite: pending binaries beneath /tmp, a phase that raises,
a damaged chunk row, a rendering with no stored bytes, the words of read, and a write inside a slice.

States and counts only. Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import tempfile
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from tests.support.documents import pdf_bytes
from vfs import Authority, Entry, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database import maintenance
from vfs.storage.backends.database.render import unrendered_records
from vfs.storage.backends.database.seams import clear, install

SYSTEM = Authority.system()
OF = "(SELECT entry_id FROM vfs_entries WHERE path = :path)"
BODY = f"UPDATE vfs_content SET content = CAST(:data AS TEXT) WHERE entry_id = {OF}"
CHUNK = f"UPDATE vfs_chunks SET content = CAST(:data AS TEXT) WHERE entry_id = {OF}"
AWAITS = "UPDATE vfs_entries SET encoded = 0, indexed_epoch = NULL WHERE path = :path"
BACK = (
    "UPDATE vfs_entries SET chunked = 1, encoded = 0, indexable = 0, indexed_epoch = NULL, chunk_source_hash = NULL, "
    "link_source_hash = NULL{more} WHERE path = :path"
)
WAITS = ", render_status = 'pending', render_source_hash = NULL, render_generation = NULL"
ROW = "SELECT chunked, encoded, indexable, render_status FROM vfs_entries WHERE path = :path"
scans: list[str] = []
inner_scan = grep_module.entries_for_scan


async def scan(*args: Any, **named: Any) -> Any:
    named["fetched"] = named["fetched"] | {"render_status"}
    nominated = await inner_scan(*args, **named)
    which = "second" if named.get("kept_out") else "first"
    counted = sum(r.data["unrendered"] for r in unrendered_records(nominated.rows, exact=True) if r.data)
    scans.append(f"{which} scan holds {counted} pending")
    return nominated


def store(**named: Any) -> SQLiteStorage:
    return SQLiteStorage(path=tempfile.mkdtemp() + "/v.db", **named)


async def run(storage: SQLiteStorage, *statements: str, **binds: Any) -> None:
    async with storage._host.session_factory() as session:
        for each in statements:
            await session.execute(text(each), {k: v for k, v in binds.items() if f":{k}" in each})
        await session.commit()


async def row(storage: SQLiteStorage, path: str) -> str:
    async with storage._host.session_factory() as session:
        found = (await session.execute(text(ROW), {"path": path})).one()
    return "chunked={} encoded={} indexable={} render={}".format(*found)


async def write(storage: SQLiteStorage, files: dict[str, str | bytes]) -> Any:
    entries = [Entry(path=p, content=b) if isinstance(b, str) else Entry(path=p, data=b) for p, b in files.items()]
    return await storage.write(entries=entries, parents=True, authority=SYSTEM)


async def tell(label: str, call: Any) -> None:
    try:
        answer = await call
    except Exception as exc:
        print(f"- {label}: RAISED {type(exc).__name__}: {str(exc)[:70]!r}")
        return
    said = [(str(e.path), e.message[:90]) for e in answer.errors if e.severity != "info"]
    rows = [str(r.path) for r in getattr(answer, "rows", [])]
    print(f"- {label}: success={answer.success} rows={rows} errors={said}")


async def beneath_tmp() -> None:
    print("\n## Pending binaries where the store keeps session folders")
    grep_module.entries_for_scan = scan
    storage = store()
    storage.keep_session_folders()
    await write(storage, {"/ok.md": "needle\n"})
    assert (await storage.rebuild()).success
    await write(storage, {"/a.pdf": pdf_bytes(["one"]), "/tmp/ada/s1/b.pdf": pdf_bytes(["two"])})

    async def ask(label: str) -> None:
        for how in ({}, {"allow_scan": True, "pattern": "n"}):
            scans.clear()
            await storage.grep(**{"pattern": "needle", "authority": SYSTEM, **how})
            print(f"- {label}, grep {'by scan' if how else 'by index'}: {scans}")
        said = [e.data for e in (await storage.search(query="needle", authority=SYSTEM)).errors]
        print(f"- {label}, search: {said}")

    await ask("one outside /tmp and one beneath")
    real = maintenance._chunk_slices

    async def late(*args: Any, **named: Any) -> Any:
        maintenance._chunk_slices = real
        assert (await write(storage, {"/tmp/ada/s1/c.pdf": pdf_bytes(["three"])})).success
        return await real(*args, **named)

    maintenance._chunk_slices = late
    passed = await storage.refresh()
    print(f"- a third is written between the renderings and the chunk pass: refresh success={passed.success}")
    print(f"  - the row it leaves: {await row(storage, '/tmp/ada/s1/c.pdf')}")
    await ask("after that pass")
    grep_module.entries_for_scan = inner_scan
    await storage.close()


async def raised() -> None:
    print("\n## A phase that raises after the publish")
    storage = store(embedder=HashEmbeddingProvider())
    await write(storage, {"/ok.md": "needle\n"})
    real = maintenance._embed_step

    async def broken(*args: Any, **named: Any) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("disk I/O error"))

    maintenance._embed_step = broken
    await tell("rebuild, its embed step meets a driver's error", storage.rebuild())
    maintenance._embed_step = real
    print(f"- the row: {await row(storage, '/ok.md')}")
    await storage.close()


async def chunk_row() -> None:
    print("\n## A damaged chunk row of a file whose body is healthy")
    storage = store()
    await write(storage, {"/bad.md": "zebracorn healthy\n", "/ok.md": "plain\n"})
    assert (await storage.rebuild()).success
    await run(storage, CHUNK, path="/bad.md", data=b"zebracorn \xff\n")
    await tell("search over it", storage.search(query="zebracorn", authority=SYSTEM))
    await tell("grep over it", storage.grep(pattern="zebracorn", authority=SYSTEM))
    await tell("read with verify", storage.read(paths=["/bad.md"], authority=SYSTEM))
    await tell("rebuild with no work", storage.rebuild())
    await write(storage, {"/new.md": "new\n"})
    await tell("refresh with another file to index", storage.refresh())
    await write(storage, {"/newer.md": "newer\n"})
    await tell("rebuild with another file to index", storage.rebuild())
    await write(storage, {"/bad.md": "zebracorn healthy\n"})
    await tell("rebuild after the same text is written again", storage.rebuild())
    await write(storage, {"/bad.md": "zebracorn healthier\n"})
    await tell("rebuild after another text is written", storage.rebuild())
    await storage.close()


async def no_bytes() -> None:
    print("\n## A damaged rendering whose file has lost its bytes")
    for label, more, gone in (
        ("put back to pending", WAITS, [f"DELETE FROM vfs_content WHERE entry_id = {OF}"]),
        ("stamped as a damaged text", "", []),
    ):
        storage = store()
        await write(storage, {"/a.pdf": pdf_bytes(["zebracorn in a pdf"])})
        assert (await storage.rebuild()).success
        await run(storage, BODY, path="/a.pdf", data=b"zebracorn \xff\n")
        dropped = [f"DELETE FROM {name} WHERE entry_id = {OF}" for name in ("vfs_blobs", "vfs_chunks", "vfs_fresh")]
        await run(storage, BACK.format(more=more), *dropped, *gone, path="/a.pdf")
        print(f"- {label}")
        for n in (1, 2):
            await write(storage, {f"/new{n}.md": "new\n"})
            await tell(f"pass {n}", storage.rebuild())
        print(f"  - the row: {await row(storage, '/a.pdf')}")
        await tell("grep, by count", storage.grep(pattern="zebracorn", output_mode="count", authority=SYSTEM))
        await storage.close()


async def words() -> None:
    print("\n## What read says")
    storage = store()
    await write(storage, {"/bad.md": "zebracorn healthy\n", "/a.pdf": pdf_bytes(["zebracorn in a pdf"])})
    assert (await storage.rebuild()).success
    for path in ("/bad.md", "/a.pdf"):
        await run(storage, BODY, path=path, data=b"zebracorn \xff\n")
        await tell(f"read {path}", storage.read(paths=[path], authority=SYSTEM))
    await storage.close()


async def race() -> None:
    print("\n## A write inside a slice, and one before the publish")
    for seam in ("rebuild:before-chunk-split", "rebuild:before-publish"):
        storage = store()
        await write(storage, {"/a.md": "zebracorn\n"})
        said: list[Any] = []

        async def rival(seam: str = seam, storage: SQLiteStorage = storage, said: list[Any] = said) -> None:
            clear(seam)
            answer = await write(storage, {"/a.md": "zebracorn again\n"})
            said.append((answer.success, [str(e.kind) for e in answer.errors]))

        install(seam, rival)
        passed = await storage.rebuild()
        clear(seam)
        print(f"- at {seam}: the write {said}; rebuild success={passed.success}; {await row(storage, '/a.md')}")
        await storage.close()


async def main() -> None:
    print("# What the review asked to be run")
    for part in (beneath_tmp, raised, chunk_row, no_bytes, words, race):
        await part()


asyncio.run(main())
