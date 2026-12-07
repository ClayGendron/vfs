"""Probe: the highest rung a caller holds at a path under /.vfs/bin, by where its grant sits.

Nothing is stored at the path. Run from the root of the checkout: ``uv run python <this file>``.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.paths import Path

TOOL = "/.vfs/bin/publish"
RUNGS = ("list", "read", "add", "contribute", "read_write")
SYSTEM = Authority.system()


async def top_rung(fs: AsyncVirtualFileSystem, who: Authority | None) -> str:
    storage = fs._match_mount(Path(TOOL)).storage
    top = "none"
    for rung in RUNGS:
        result = await storage.holds(path=Path(TOOL), level=rung, authority=who)
        if result.success:
            top = rung
    return top


async def case(label: str, setup: list[tuple[str, tuple[str, ...]]]) -> None:
    fs = AsyncVirtualFileSystem()
    for verb, arguments in setup:
        result = await getattr(fs, verb)(*arguments, authority=SYSTEM)
        if not result.success:
            print(f"  setup {verb}{arguments} failed: {[e.message[:100] for e in result.errors]}")
    ada = Authority.of(Principal("ada"))
    print(f"{label}: ada holds {await top_rung(fs, ada)!r}, anonymous holds {await top_rung(fs, Authority.anonymous())!r}")
    await fs.close()


async def main() -> None:
    await case("a default file system", [])
    await case("root posture none, no grant", [("set_posture", ("/", "none"))])
    await case(
        "root posture none, ada read_write at /work",
        [("set_posture", ("/", "none")), ("mkdir", ("/work",)), ("grant", ("/work", "ada", "read_write"))],
    )
    await case(
        "root posture none, ada read_write at /",
        [("set_posture", ("/", "none")), ("grant", ("/", "ada", "read_write"))],
    )
    await case(
        "root posture none, ada read_write at /, posture read at /.vfs/bin",
        [("set_posture", ("/", "none")), ("grant", ("/", "ada", "read_write")), ("set_posture", ("/.vfs/bin", "read"))],
    )
    await case(
        "root posture none, ada read at /, ada contribute at the tool",
        [("set_posture", ("/", "none")), ("grant", ("/", "ada", "read")), ("grant", (TOOL, "ada", "contribute"))],
    )
    await case(
        "root posture none, ada read_write at /, ada list at /.vfs/bin",
        [("set_posture", ("/", "none")), ("grant", ("/", "ada", "read_write")), ("grant", ("/.vfs/bin", "ada", "list"))],
    )
    await case("default root, posture none at /.vfs/bin", [("set_posture", ("/.vfs/bin", "none"))])
    await case("default root, posture read at /.vfs/bin", [("set_posture", ("/.vfs/bin", "read"))])
    await case(
        "default root, posture read at /.vfs/bin, ada contribute at the tool",
        [("set_posture", ("/.vfs/bin", "read")), ("grant", (TOOL, "ada", "contribute"))],
    )
    await case(
        "root posture read, posture none at /.vfs/bin, ada read_write at /work",
        [("set_posture", ("/", "read")), ("set_posture", ("/.vfs/bin", "none")), ("mkdir", ("/work",)), ("grant", ("/work", "ada", "read_write"))],
    )


asyncio.run(main())
