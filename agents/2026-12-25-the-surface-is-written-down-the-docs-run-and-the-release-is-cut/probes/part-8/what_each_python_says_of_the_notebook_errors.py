"""Print the words Python itself gives for the notebook table's errors, on the interpreter that runs this. Needs no vfs."""

from __future__ import annotations

import asyncio
import sys

Rows = type("Rows[EntryRow]", (), {})


async def nothing() -> None:
    return None


async def cell() -> None:
    try:
        await Rows()
    except TypeError as error:
        print("- `await` on an answer:", error)
    waiting = nothing()
    try:
        asyncio.run(waiting)
    except RuntimeError as error:
        print("- `asyncio.run` in a cell:", error)
    waiting.close()
    bare = nothing()
    print("- no `await`:", str(bare).partition(" at ")[0])
    bare.close()


async def make() -> asyncio.Future[None]:
    return asyncio.get_running_loop().create_future()


async def use(kept: asyncio.Future[None]) -> None:
    await kept


print(f"## Python {sys.version.split()[0]}\n")
asyncio.run(cell())
kept = asyncio.run(make())
try:
    asyncio.run(use(kept))
except RuntimeError as error:
    print("- one object under two loops: ...", str(error)[-28:])
print()
