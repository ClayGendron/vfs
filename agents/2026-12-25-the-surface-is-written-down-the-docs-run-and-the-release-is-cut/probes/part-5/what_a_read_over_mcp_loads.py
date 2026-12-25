"""What a read with no columns loads and answers over MCP, in a tool, on a storage that cuts no range, and past the guard.

Bodies are counted as each point fetch hands them back. SQLite in memory; ten rendered documents of 128 KiB, under a
read ceiling set to 512 KiB so that few bytes show the cut. Run: ``timeout 300 uv run python <this file>``, on the
tree, and with ``PYTHONPATH`` naming a copy that holds the change.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from sqlalchemy import event, text

from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Entry, EntryRow, InMemoryStorage, Principal, Rows, tool
from vfs.deadline import verb_ceilings
from vfs.mcp import verb_tool
from vfs.mcp.verb_tool import VerbCall
from vfs.paths import Path
from vfs.storage.backends.database import reads
from vfs.storage.slicing import read_through

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SIZE = 128 * 1024
CEILING = 512 * 1024
PNG = b"\x89PNG\r\n\x1a\n" + bytes(56)
DOCS = [f"/doc/{n}.pdf" for n in range(10)]

loaded: list[int] = []
sent: list[str] = []


def spy_on_bodies() -> None:
    real = reads.rows_by_path

    async def counting(*args: Any, **kwargs: Any) -> Any:
        rows = await real(*args, **kwargs)
        loaded.append(sum(len(row.get("data") or b"") for row in rows.values()))
        return rows

    reads.rows_by_path = counting


async def wire(fs: AsyncVirtualFileSystem, label: str, **asked: Any) -> None:
    loaded.clear()
    sent.clear()
    call = VerbCall.parse("read", asked, authority=ANN)
    answer = await call.run(fs)
    reply = call.reply(answer, revision="2025-11-25")
    joins = sum("vfs_blobs" in statement for statement in sent)
    print(
        f"- {label}: rows={len(answer.rows)}, with text={sum(bool(r.content) for r in answer.rows)}, "
        f"bytes in the rows={sum(len(r.data or b'') for r in answer.rows)}, "
        f"bytes loaded={sum(loaded)}, statements naming vfs_blobs={joins}, blocks={[b.type for b in reply.content]}, "
        f"errors={[str(e.kind) for e in answer.errors]}"
    )


class Counted(Sequence):
    def __init__(self, *items: str) -> None:
        self.items, self.walks = items, 0

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, at: Any) -> Any:
        return self.items[at]

    def __iter__(self) -> Any:
        self.walks += 1
        return iter(self.items)


class Plain:
    """A storage that cuts no range and declares no trait, and returns whatever body it was asked for."""

    def __init__(self) -> None:
        self.asked: list[Any] = []

    async def read(self, *, path: Any = None, columns: Any = None, version: Any = None, **_: Any) -> Rows[EntryRow]:
        self.asked.append("none" if columns is None else f"{len(columns)} names, data={'data' in columns}")
        named = columns is None or "data" in columns
        shown = {"path", "kind", "content"} | ({"data"} if named else set())
        row = EntryRow(path=path, kind="file", content="text", data=b"\x80" if named else None, populated=shown)
        return Rows[EntryRow](ops=("read",), rows=[row])


async def main() -> None:
    spy_on_bodies()
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)

    async def peek(ctx: AsyncToolContext) -> str:
        """Read one document as a tool."""
        row = (await ctx.read(DOCS[0])).one()
        return "no bytes" if row.data is None else f"{len(row.data)} bytes"

    fs.add_tool(tool(peek))
    entries = [Entry(path=p, data=b"%PDF-1.4\n" + bytes(SIZE)) for p in DOCS]
    entries += [Entry(path="/pixel.png", data=PNG), Entry(path="/a.md", content="ship it")]
    assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    engine = storage._host.engine
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO vfs_content (entry_id, content, created_at) "
                "SELECT entry_id, 'page text', created_at FROM vfs_entries WHERE path LIKE '/doc/%.pdf'"
            )
        )
        await conn.execute(text("UPDATE vfs_entries SET render_status = 'ok' WHERE path LIKE '/doc/%.pdf'"))
    event.listen(engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2]))
    verb_tool.WIRE_READ_BYTES = CEILING

    print("\n## over MCP\n")
    await wire(fs, "ten documents, no columns", paths=DOCS)
    await wire(fs, "one document, no columns", path=DOCS[0])
    await wire(fs, "ten documents, data named", paths=DOCS, columns=["path", "data"])
    await wire(fs, "an image, no columns", path="/pixel.png")
    await wire(fs, "an image, data named", path="/pixel.png", columns=["path", "data"])
    await wire(fs, "an image at version 1, no columns", path="/pixel.png", version=1)

    print("\n## in process\n")
    row = (await fs.read(DOCS[0], authority=ANN)).one()
    print(f"- one document, no columns: data={None if row.data is None else len(row.data)}, content={row.content!r}")
    with verb_tool.wire_ceilings():
        run = await fs.exec("/bin/peek", authority=ANN)
    print(f"- a tool called under the wire's ceilings reads one document: {run.stdout!r}, {[e.message for e in run.errors]}")

    print("\n## a range with no columns, on a profile with no body_slice\n")
    tuned = storage._host._profile
    storage._host._profile = replace(storage._host.profile, body_slice=None)
    loaded.clear()
    with verb_ceilings(read_bytes=CEILING):
        many = await fs.read(paths=DOCS, range=(0, 4), authority=ANN)
    print(f"- ten documents under a program's kind of ceiling: rows={len(many.rows)}, bytes loaded={sum(loaded)}")
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE vfs_entries SET content_hash = :h WHERE path = '/doc/0.pdf'"), {"h": "0" * 64})
    one = await fs.read(DOCS[0], range=(0, 4), authority=ANN)
    print(
        f"- a document whose bytes are damaged: {[(r.content, r.range_verified) for r in one.rows]}, "
        f"errors={[str(e.kind) for e in one.errors]}"
    )
    storage._host._profile = tuned

    print("\n## a storage of another kind, through read_through\n")
    plain = Plain()
    for label, asked, ceilings in (
        ("in process, whole", {}, {}),
        ("in process, a range", {"range": (0, 2)}, {}),
        ("over MCP, whole", {}, None),
        ("over MCP, version 1", {"version": 1}, None),
    ):
        with verb_tool.wire_ceilings() if ceilings is None else verb_ceilings():
            row = (await read_through(plain, ANN, {"path": Path("/x"), "columns": None, **asked})).one()
        print(f"- {label}: columns handed={plain.asked[-1]}, content={row.content!r}, data={row.data!r}")

    print("\n## how often a caller's sequence is walked\n")
    session = await fs.session(authority=ANN)
    await session.read("/a.md")
    for face, who, old, new in ((session, {}, "ship", "shop"), (fs, {"authority": ANN}, "shop", "ship")):
        paths = Counted("/a.md")
        done = await face.edit(old=old, new=new, paths=paths, **who)
        print(f"- {type(face).__name__}.edit: walks={paths.walks}, errors={[str(e.kind) for e in done.errors]}")
    paths = Counted("/a.md")
    await session.read("/a.md")
    done = await session.delete(paths=paths)
    print(f"- {type(session).__name__}.delete: walks={paths.walks}, errors={[str(e.kind) for e in done.errors]}")
    seen: list[str] = []
    real = storage.traverse

    async def spy(**asked: Any) -> Any:
        seen.append(type(asked["edge_types"]).__name__)
        return await real(**asked)

    storage.traverse = spy
    walked = await fs.traverse("neighborhood", "/pixel.png", edge_types=deque(["cites"]), authority=ANN)
    print(f"- traverse with a deque of edge_types: the storage is handed {seen}, errors={[str(e.kind) for e in walked.errors]}")
    await fs.close()

    print("\n## when the guard on unreadable bodies stops\n")
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.set_posture("/", "list", authority=SYSTEM)
    files = [f"/d/{n}.md" for n in range(300)]
    await fs.write([Entry(path=p, content="x") for p in files], parents=True, authority=SYSTEM)
    for path in files[:150]:
        await fs.grant(path, "ann", "read", authority=SYSTEM)
    guard, told = reads._read_body_guard, []

    def watching(*args: Any, **kwargs: Any) -> Any:
        made = guard(*args, **kwargs)
        told.append((made[0] is not None, made[1]))
        return made

    reads._read_body_guard = watching
    for label, asked in (("150 readable and 150 not", files), ("100 readable and 150 not", files[50:]), ("150 not", files[150:])):
        for columns in ({"content"}, {"content", "data"}):
            await fs.read(paths=asked, columns=columns, authority=ANN)
            print(f"- {label}, {len(columns)} body tables: guard on={told[-1][0]}, its binds={told[-1][1]}")
    await fs.close()


asyncio.run(main())
