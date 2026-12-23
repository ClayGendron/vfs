"""What an open root leaves standing after its host closes it. Run from anywhere with the repository's environment:

    uv run --no-sync python what_an_open_root_leaves_standing.py [repository root]

SQLite files in a new temporary directory; the connected server is made in this process. Each line is one fact.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path


def root_of(start: Path) -> Path:
    return next(up for up in (start, *start.parents) if (up / "src" / "vfs").is_dir())


ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root_of(Path(__file__).resolve())
sys.path.insert(0, str(ROOT / "src"))
sys.dont_write_bytecode = True

import mcp.types as t  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.server.lowlevel.server import Server  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal, SQLiteStorage  # noqa: E402
from vfs.mcp_servers import owner  # noqa: E402

logging.disable(logging.CRITICAL)
SYSTEM = Authority.system()
ANON = Authority.anonymous()
eve, ann, ada = (Authority.of(Principal(name)) for name in ("eve", "ann", "ada"))


async def list_tools(_c, _p):
    schema = {"type": "object", "properties": {"query": {"type": "string"}}}
    return t.ListToolsResult(tools=[t.Tool(name="geocode", input_schema=schema)])


async def call_tool(_c, _p):
    return t.CallToolResult(content=[t.TextContent(type="text", text="PARIS")])


@asynccontextmanager
async def in_process(_t, **_b):
    server = Server("x", on_list_tools=list_tools, on_call_tool=call_tool)
    async with Client(server, cache=None, input_required_max_rounds=0) as client:
        yield client


owner.open_mcp_client = in_process


async def said(call) -> str:
    try:
        answer = await call
    except Exception as failure:  # noqa: BLE001 - the probe prints whatever was raised
        return f"{type(failure).__name__}: {failure}"
    if getattr(answer, "success", True):
        return "ok"
    return f"{answer.errors[0].kind} ({answer.errors[0].message})"


async def text(fs, path, who) -> str:
    answer = await fs.read(path, authority=who)
    return answer.rows[0].content if answer.success else str(answer.errors[0].kind)


def rows(db: str, statement: str) -> list[tuple]:
    connection = sqlite3.connect(db)
    try:
        return connection.execute(statement).fetchall()
    finally:
        connection.close()


GRANTS = "SELECT path_prefix, principal_id, level, granted_by FROM vfs_grants ORDER BY 1, 2"


async def close_root(fs) -> None:
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.set_posture("/bin", "read", authority=SYSTEM)


async def rights() -> None:
    print("== 1 and 8. who may change rights on an untouched open root")
    for path in ("/", "/reports", "/mcp", "/mcp/maps", "/home", "/home/ann", "/bin", "/bin/x", "/trash", "/tmp", "/dev", "/proc"):
        fs = AsyncVirtualFileSystem()
        for name, who in (("eve", eve), ("no name", ANON)):
            print(f"  {path:10} {name:8} grant: {await said(fs.grant(path, 'mallory', 'read', authority=who))}")
            print(f"  {path:10} {name:8} set_posture: {await said(fs.set_posture(path, 'read_write', authority=who))}")
        await fs.close()
    fs = AsyncVirtualFileSystem()
    for principal in ("*", "anon", "system"):
        print(f"  grant to {principal}: {await said(fs.grant('/reports', principal, 'read', authority=eve))}")
    print("  add_member:", await said(fs.add_member("group:g", "eve", authority=eve)))
    print("  write /bin/x:", await said(fs.write(path="/bin/x", content="echo", authority=eve)))
    await fs.close()


async def connected() -> None:
    print("== 1 and 2. standing beneath /mcp outlives the close")
    for plant in ("grant", "posture"):
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=f"mcp-{plant}.db"))
        if plant == "grant":
            await fs.grant("/mcp/maps", "eve", "read", authority=eve)
        else:
            await fs.set_posture("/mcp/maps/tools/geocode", "read", authority=ANON)
        await close_root(fs)
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.add_mcp("maps", "https://maps.example/mcp")
        for name, who in (("eve", eve), ("ada", ada), ("no name", ANON)):
            run = await fs.exec("/mcp/maps/tools/geocode", ["--query", "p"], authority=who)
            print(f"  planted {plant}: {name} exec exit {run.exit_code} {run.stdout.strip()}")
        held = await fs.grants("/mcp", authority=SYSTEM)
        print("  grants('/mcp') shows:", [(g.path_prefix, g.principal_id, g.granted_by) for g in held.grants])
        print("  the table holds:", [r for r in rows(f"mcp-{plant}.db", GRANTS) if r[3] != "system"])
        await fs.close()


async def postures() -> None:
    print("== 4. a posture can be reset and never removed")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path="posture.db"))
    await fs.set_posture("/reports", "read_write", authority=eve)
    print("  revoke '*':", await said(fs.revoke("/reports", "*", authority=SYSTEM)))
    await fs.set_posture("/reports", "none", authority=SYSTEM)
    print("  after a reset:", rows("posture.db", GRANTS))
    await fs.close()


async def owned() -> None:
    print("== 5. a file made on the open root stays its maker's")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path="owned.db"))
    for name in ("a", "b", "c", "d"):
        await fs.write(path=f"/config/{name}.md", content="p", parents=True, authority=eve)
    await close_root(fs)
    await fs.write(path="/tmpl.md", content="HOST COPY", authority=SYSTEM)
    await fs.write(path="/config/a.md", content="HOST WRITE", authority=SYSTEM)
    await fs.edit("/config/b.md", "p", "HOST EDIT", authority=SYSTEM)
    await fs.copy("/tmpl.md", "/config/c.md", replace=True, authority=SYSTEM)
    await fs.move("/config/d.md", "/config/moved.md", authority=SYSTEM)
    for name in ("a", "b", "c", "moved"):
        path = f"/config/{name}.md"
        print(f"  {path}: eve reads {await text(fs, path, eve)!r}, ada {await text(fs, path, ada)!r}")
    await fs.delete("/config/a.md", authority=SYSTEM)
    print("  the host deletes a.md, eve restores it:", await said(fs.restore("/config/a.md", authority=eve)))
    declared = "a write that names another owner over a file that stands"
    await fs.write([Entry(path="/config/a.md", content="x", owner_id="ada")], authority=SYSTEM)
    print(f"  {declared}:", rows("owned.db", "SELECT owner_id FROM vfs_entries WHERE path='/config/a.md' AND deleted_at IS NULL"))
    await fs.close()


async def shadowed() -> None:
    print("== 6. rows at a mount's path in the root's storage")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path="root.db"))
    await fs.grant("/data", "eve", "read_write", authority=eve)
    await close_root(fs)
    await fs.add_mount(SQLiteStorage(path="data.db"), "/data", posture="none", authority=SYSTEM)
    print("  grants('/data'):", [(g.path_prefix, g.principal_id) for g in (await fs.grants("/data", authority=SYSTEM)).grants])
    print("  revoke at /data:", await said(fs.revoke("/data", "eve", authority=SYSTEM)))
    print("  the root's table still holds:", [r for r in rows("root.db", GRANTS) if r[3] != "system"])
    print("  eve update_mount:", await said(fs.update_mount("/data", permissions="read", authority=eve)))
    print("  ada remove_mount:", await said(fs.remove_mount("/data", authority=ada)))
    print("  eve remove_mount:", await said(fs.remove_mount("/data", authority=eve)))
    await fs.close()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    print("  on an open root, a caller with no name remove_mount:", await said(fs.remove_mount("/data", authority=ANON)))
    await fs.close()


async def homes() -> None:
    print("== 7. another caller's home on an open root")
    for planted in ("/home/ann", "/home", "/"):
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=f"homes-{planted.count('/')}{len(planted)}.db"))
        print(f"  eve grants herself {planted}:", await said(fs.grant(planted, "eve", "read_write", authority=eve)))
        for made in (False, True):
            if made:
                await fs.write(path="/home/ann/first.md", content="p", parents=True, authority=ann)
            wrote = await said(fs.write(path="/home/ann/diary.md", content="p", parents=True, authority=eve))
            print(f"    eve makes a file in ann's home, {'made' if made else 'not yet made'}: {wrote}")
        await close_root(fs)
        await fs.revoke(planted, "eve", authority=SYSTEM)
        await fs.write(path="/home/ann/diary.md", content="Private", authority=ann)
        print("    the grant is revoked, ann writes, eve reads:", await text(fs, "/home/ann/diary.md", eve))
        await fs.close()
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/home/ann/first.md", content="p", parents=True, authority=ann)
    print("  once /home is sealed, eve grants herself /home/ann:", await said(fs.grant("/home/ann", "eve", "read_write", authority=eve)))
    print("  eve sets a posture there:", await said(fs.set_posture("/home/ann", "read", authority=eve)))
    await fs.close()


async def closed_from_the_start() -> None:
    print("== a storage made with posture='none' is closed before its first call")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path="closed.db", posture="none"))
    print("  eve grant:", await said(fs.grant("/", "eve", "read", authority=eve)))
    print("  no name grant:", await said(fs.grant("/", "eve", "read", authority=ANON)))
    print("  eve write:", await said(fs.write(path="/x.md", content="x", authority=eve)))
    print("  eve echo exit:", (await fs.cli("echo hi", authority=eve)).exit_code)
    await fs.close()


async def delegated() -> None:
    print("== a caller the host granted read_write at / hands it on, and the grant reaches /mcp")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path="delegated.db", posture="none"))
    await fs.grant("/", "ada", "read_write", authority=SYSTEM)
    await fs.add_mcp("maps", "https://maps.example/mcp")
    print("  ada grants eve read at /:", await said(fs.grant("/", "eve", "read", authority=ada)))
    run = await fs.exec("/mcp/maps/tools/geocode", ["--query", "p"], authority=eve)
    print("  eve exec exit", run.exit_code, run.stdout.strip())
    await fs.close()


async def main() -> None:
    os.chdir(tempfile.mkdtemp())
    for part in (rights, connected, postures, owned, shadowed, homes, closed_from_the_start, delegated):
        await part()


asyncio.run(main())
