"""List the public verb calls three shell lines make, in order.

Run from a checkout with its environment: uv run python <this file>.
"""

from __future__ import annotations

import asyncio
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.ops import ALL_OPS


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    for path in ("/a", "/c"):
        assert (await fs.write(path=path, content="x", authority=system)).success
    scout = Authority.of(Principal("scout"))
    calls: list[str] = []
    for op in sorted(ALL_OPS):
        verb = getattr(fs, op)

        async def recorded(*args: Any, _verb: Any = verb, _op: str = op, **kwargs: Any) -> Any:
            calls.append(_op)
            return await _verb(*args, **kwargs)

        setattr(fs, op, recorded)
    for line in ("cat /a; echo x > /b; rm /c", "echo hi", "cat /missing || echo fallback"):
        calls.clear()
        result = await fs.cli(line, authority=scout)
        print(f"{line!r}: exit {result.exit_code}, calls {calls}, warnings {len(result.errors)}")
    await fs.close()


asyncio.run(main())
