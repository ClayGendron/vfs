"""Probe: what the kernel gives a caller with no name, a named caller and an on-behalf-of caller.

Each line printed is one fact. Run: uv run --no-sync python probe_kernel.py
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ALICE = Authority.of(Principal("alice"))
BOB_VIA_MCP = Authority.on_behalf_of({Principal("bob")}, actor=Principal("service:mcp", kind="service"))


def verdict(answer: object) -> str:
    if answer.success:  # type: ignore[attr-defined]
        return "ok"
    return ",".join(sorted({error.kind for error in answer.errors}))  # type: ignore[attr-defined]


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/pub/a.md", content="a\n", parents=True, authority=SYSTEM)

    print("-- a fresh file system, no posture set")
    print("posture rows at /:", [(g.principal, g.level) for g in (await fs.grants("/", authority=SYSTEM)).grants])
    for name, who in (("anonymous", ANON), ("alice", ALICE), ("bob via mcp", BOB_VIA_MCP)):
        read = await fs.read(path="/pub/a.md", authority=who)
        write = await fs.write(path=f"/pub/{name.split()[0]}.md", content="x\n", authority=who)
        delete = await fs.delete(path="/pub/a.md", authority=who) if name == "anonymous" else None
        print(f"{name:12} read={verdict(read)} write-new={verdict(write)}", "" if delete is None else f"delete={verdict(delete)}")
    await fs.restore(path="/pub/a.md", authority=SYSTEM)

    for posture in ("read", "none"):
        await fs.set_posture("/", posture, authority=SYSTEM)
        print(f"-- posture {posture} at /")
        for name, who in (("anonymous", ANON), ("alice", ALICE), ("bob via mcp", BOB_VIA_MCP)):
            read = await fs.read(path="/pub/a.md", authority=who)
            write = await fs.write(path=f"/pub/{name.split()[0]}2.md", content="x\n", authority=who)
            ls = await fs.ls("/pub", authority=who)
            print(f"{name:12} read={verdict(read)} write-new={verdict(write)} ls={verdict(ls)}")

    await fs.grant("/pub", "bob", "contribute", authority=SYSTEM)
    print("-- posture none, bob granted contribute at /pub")
    for name, who in (("anonymous", ANON), ("alice", ALICE), ("bob via mcp", BOB_VIA_MCP)):
        read = await fs.read(path="/pub/a.md", authority=who)
        line = await fs.cli("cat /pub/a.md | wc -c", authority=who)
        print(f"{name:12} read={verdict(read)} cli: exit={line.exit_code} stdout={line.stdout!r} success={line.success}")

    print("-- who a row written over MCP belongs to")
    made = await fs.write(path="/pub/bobs.md", content="b\n", authority=BOB_VIA_MCP)
    stat = await fs.stat("/pub/bobs.md", authority=SYSTEM)
    row = stat.rows[0] if hasattr(stat, "rows") else stat.entries[0]
    print("write:", verdict(made), "| owner fields:", {k: v for k, v in row.model_dump().items() if "owner" in k or "by" in k})

    print("-- the default authority and a call that names nobody")
    plain = AsyncVirtualFileSystem()
    await plain.write(path="/x.md", content="x\n", authority=SYSTEM)
    print("no authority, fresh fs: read =", verdict(await plain.read(path="/x.md")))
    await plain.set_posture("/", "none", authority=SYSTEM)
    print("no authority, posture none: read =", verdict(await plain.read(path="/x.md")))
    await fs.close()
    await plain.close()


asyncio.run(main())
