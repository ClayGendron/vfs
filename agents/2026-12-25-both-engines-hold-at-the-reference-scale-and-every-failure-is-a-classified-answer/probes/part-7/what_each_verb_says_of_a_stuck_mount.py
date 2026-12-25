"""What each verb answers while one of two mounts never answers, and what it leaves running. Counts and states only.

Run from the repository root, on the tree as it is:
    timeout 200 uv run python <this file>
and on a copy of `src/` that carries the trial patch of this directory:
    PYTHONPATH=<copy>/src timeout 200 uv run python <this file> trial
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

sys.path.insert(0, os.getcwd())

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority  # noqa: E402

SYSTEM = Authority.system()
TRIAL = len(sys.argv) > 1
STATES = {"asked": 0, "cancelled": 0}


class Stuck(BindableStorage):
    """A mount whose reads never answer."""

    stuck = frozenset({"stat", "tree", "ls", "glob", "grep", "search"})

    async def _held(self, op: str, call: Any) -> Any:
        if op not in self.stuck:
            return await call
        call.close()
        STATES["asked"] += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            STATES["cancelled"] += 1
            raise

    async def stat(self, **kw: Any) -> Any:
        return await self._held("stat", super().stat(**kw))

    async def ls(self, **kw: Any) -> Any:
        return await self._held("ls", super().ls(**kw))

    async def tree(self, **kw: Any) -> Any:
        return await self._held("tree", super().tree(**kw))

    async def glob(self, **kw: Any) -> Any:
        return await self._held("glob", super().glob(**kw))

    async def grep(self, **kw: Any) -> Any:
        return await self._held("grep", super().grep(**kw))

    async def search(self, **kw: Any) -> Any:
        return await self._held("search", super().search(**kw))


class StuckPager(Stuck):
    """The same, on a storage that declares it pages its own listings, as both databases do."""

    def traits(self) -> Any:
        return {"listing_cursor": "keyset"}


async def main() -> None:
    print(f"# What each verb says of a stuck mount, {'on the trial' if TRIAL else 'at `0b0dbfda`'}\n")
    print("`/fast` holds one file, `/dead` never answers a read. The probe gives up on a call after its own limit.\n")
    for name, args, kwargs in (
        ("ls", ("/",), {}),
        ("ls", ("/",), {"limit": 50}),
        ("ls", ("/dead",), {}),
        ("tree", ("/",), {}),
        ("tree", ("/",), {"limit": 500}),
        ("tree", ("/",), {"limit": 500, "pager": True}),
        ("glob", ("**/*.md",), {}),
        ("glob", ("*.md",), {"paths": ("/fast",)}),
        ("glob", ("*.md",), {"paths": ("/dead",)}),
        ("grep", ("hay",), {}),
        ("grep", ("hay",), {"paths": ("/fast", "/dead")}),
        ("search", ("hay",), {}),
    ):
        dead = StuckPager if kwargs.pop("pager", False) else Stuck
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), **({"mount_timeout": 0.5} if TRIAL else {}))
        await fs.add_mount(InMemoryStorage(), "/fast", authority=SYSTEM)
        await fs.add_mount(dead(), "/dead", authority=SYSTEM)
        assert (await fs.write(path="/fast/a.md", content="hay\n", authority=SYSTEM)).success
        for turn in (1, 2) if TRIAL else (1,):
            STATES.update(asked=0, cancelled=0)
            call = asyncio.create_task(getattr(fs, name)(*args, authority=SYSTEM, **kwargs))
            await asyncio.wait({call}, timeout=6 if TRIAL else 3)
            shown = ("a mount that pages itself, " if dead is StuckPager else "") + f"{name} {args[0]} {kwargs or ''}".rstrip() + (f", call {turn}" if TRIAL else "")
            if not call.done():
                asked = STATES["asked"]
                call.cancel()
                await asyncio.wait({call}, timeout=5)
                print(f"- {shown}: NO ANSWER, nothing returned from /fast, calls on /dead={asked}")
                continue
            found = call.result()
            rows = [str(r.path) for r in found.rows if str(r.path).startswith(("/fast", "/dead"))]
            errors = [
                f"{e.kind.value}/{e.severity.value} path={e.path} source={e.source} {e.message!r}"
                + (" has retry_after_ms" if "retry_after_ms" in (e.data or {}) else "")
                for e in found.errors
                if str(e.source) == "/dead" or str(e.path) == "/dead"
            ]
            await asyncio.sleep(0)
            print(f"- {shown}: success={found.success} rows={rows} asked={STATES['asked']} cancelled={STATES['cancelled']}")
            for error in errors:
                print(f"  - {error}")
        await asyncio.wait_for(fs.close(), 20)


asyncio.run(main())
