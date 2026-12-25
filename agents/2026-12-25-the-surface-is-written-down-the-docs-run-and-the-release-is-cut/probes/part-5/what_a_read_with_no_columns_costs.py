"""Statements, bound values and body bytes of a ``read``, with no columns and with the bytes named, on each engine.

Files: 100 of bytes (4,096 each) and 9,900 of text. The bodies are counted from the rows the storage answered.
Run: ``timeout 300 uv run python <this file>``. The Postgres leg makes a schema of its own and drops it.
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, PostgresStorage, Principal
from vfs.mcp.reply import to_call_tool_result

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
PNG = b"\x89PNG\r\n\x1a\n" + bytes(56)


async def leg(label: str, storage: InMemoryStorage | PostgresStorage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    raw = [f"/raw/{n}.bin" for n in range(100)]
    plain = [f"/txt/{n}.md" for n in range(9_900)]
    entries = [Entry(path=p, data=b"\x80" * 4096) for p in raw] + [Entry(path=p, content="ship\n") for p in plain]
    entries += [Entry(path="/pixel.png", data=PNG), Entry(path="/r.pdf", data=b"%PDF-1.4\n" + bytes(4096))]
    done = await fs.write(entries=entries, parents=True, authority=SYSTEM)
    print(f"\n## {label}\n\n- written: success={done.success}, rows={len(done.rows)}")
    await fs.set_posture("/", "read", authority=SYSTEM)
    seen: list[tuple[str, int]] = []

    def on_exec(_c: object, _cur: object, statement: str, params: object, _ctx: object, _many: bool) -> None:
        seen.append((statement, len(params or ())))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", on_exec)
    for who_label, who in (("system", SYSTEM), ("a named caller", ANN)):
        for what, asked in (
            ("one bytes file", {"path": raw[0]}),
            ("one text file", {"path": plain[0]}),
            ("one bytes file, columns={'data'}", {"path": raw[0], "columns": {"data"}}),
            ("10,000 files", {"paths": raw + plain}),
        ):
            seen.clear()
            answer = await fs.read(authority=who, **asked)
            reads = [s for s in seen if s[0].lstrip().upper().startswith("SELECT")]
            bodies = [s for s in reads if "vfs_blobs" in s[0] or "vfs_content" in s[0]]
            print(
                f"- {who_label}, {what}: selects={len(reads)}, of them on a body table={len(bodies)}, "
                f"joining the bytes table={sum('vfs_blobs' in s[0] for s in bodies)}, "
                f"largest bind count={max(b for _, b in reads)}, rows={len(answer.rows)}, "
                f"bytes bodies={sum(len(r.data or b'') for r in answer.rows)}, "
                f"rows whose mask names data={sum('data' in r.populated for r in answer.rows)}"
            )
    event.remove(engine, "before_cursor_execute", on_exec)
    for path in ("/pixel.png", "/r.pdf"):
        reply = to_call_tool_result(await fs.read(path, authority=ANN), revision="2025-11-25")
        rows = reply.structured_content["rows"]
        kinds = [e["kind"] for e in reply.structured_content["errors"]]
        print(f"- over MCP, {path}: blocks={[b.type for b in reply.content]}, 'data' in the row={'data' in rows[0]}, errors={kinds}")
    counted = await fs.grep("ship", paths=["/txt/0.md"], output_mode="count", authority=ANN)
    print(f"- over MCP, a grep count prints: {to_call_tool_result(counted, revision='2025-11-25').content[0].text!r}")
    await fs.close()


async def main() -> None:
    await leg("SQLite", InMemoryStorage())
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    try:
        await leg("Postgres 16", PostgresStorage(url=URL, schema=schema))
    finally:
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await engine.dispose()


asyncio.run(main())
