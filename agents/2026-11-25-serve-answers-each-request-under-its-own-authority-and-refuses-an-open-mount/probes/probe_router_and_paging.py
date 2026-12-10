"""Probe 4: Router facts at dev@4cfbc4a (mounts, capabilities, default_authority, deny_ops, paging, mkedge)."""

from __future__ import annotations

import asyncio
import inspect

from vfs import AsyncVirtualFileSystem, Authority, DatabaseStorage, InMemoryStorage, Principal
from vfs.ops import ALL_OPS, DEVELOPER_OPS, READ_OPS
from vfs.results.cut import RENDER_CHARACTER_BUDGET


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url="sqlite+aiosqlite:///:memory:", posture="read"))
    print("mounts:", [(str(m.path), type(m.storage).__name__, m.permissions, m.deny_ops) for m in fs.mounts()])
    caps = fs.capabilities()
    agent_ops = ALL_OPS - DEVELOPER_OPS
    print("DB caps count:", len(caps), "missing from ALL_OPS:", sorted(ALL_OPS - caps))
    print("AGENT_OPS count:", len(agent_ops), "AGENT_OPS & DB caps count:", len(agent_ops & caps))
    print("Generic floor (without search) AGENT_OPS count:", len((agent_ops & caps) - {"search"}))
    print("_default_authority attr exists:", hasattr(fs, "_default_authority"), "value:", fs._default_authority)
    print("RENDER_CHARACTER_BUDGET:", RENDER_CHARACTER_BUDGET)

    # Check if deny_ops can mask 'read'
    for op in ("read", "stat", "write"):
        try:
            AsyncVirtualFileSystem(deny_ops=(op,))
            print(f"deny_ops=({op!r},): allowed")
        except ValueError as exc:
            print(f"deny_ops=({op!r},): ValueError: {exc}")

    # Check mkedge default provenance
    sig = inspect.signature(AsyncVirtualFileSystem.mkedge)
    print("mkedge provenance default:", sig.parameters["provenance"].default)

    # Check ls / tree / glob cursor paging & glob(max_count=...) incompatibility
    sys_auth = Authority.system()
    for i in range(5):
        assert (await fs.write(path=f"/f{i}.txt", content=f"body {i}", authority=sys_auth)).success

    r_ls = await fs.ls("/", limit=2, authority=sys_auth)
    print("ls(limit=2):", len(r_ls.rows), "next_after:", r_ls.next_after)
    r_ls2 = await fs.ls("/", after=r_ls.next_after, limit=2, authority=sys_auth)
    print("ls(after=..., limit=2):", [str(r.path) for r in r_ls2.rows], "next_after:", r_ls2.next_after)

    r_tree = await fs.tree("/", limit=2, authority=sys_auth)
    print("tree(limit=2):", len(r_tree.rows), "next_after:", r_tree.next_after)

    r_glob_page = await fs.glob("*.txt", limit=2, authority=sys_auth)
    print("glob(limit=2):", len(r_glob_page.rows), "next_after:", r_glob_page.next_after)

    r_glob_mc = await fs.glob("*.txt", max_count=2, authority=sys_auth)
    print("glob(max_count=2):", len(r_glob_mc.rows), "next_after:", r_glob_mc.next_after)

    r_glob_both = await fs.glob("*.txt", max_count=2, limit=2, authority=sys_auth)
    print("glob(max_count=2, limit=2):", r_glob_both.success, [(e.kind, e.message) for e in r_glob_both.errors])

    # Check InMemoryStorage capabilities & traits
    mem = InMemoryStorage()
    print("InMemoryStorage caps count:", len(mem.capabilities()), "has grants:", "grants" in mem.capabilities())
    print("InMemoryStorage traits:", dict(mem.traits()))

    # Check closed router behavior
    await fs.close()
    print("after close(): mounts() =", fs.mounts(), "capabilities() =", fs.capabilities())


if __name__ == "__main__":
    asyncio.run(main())
