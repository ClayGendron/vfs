"""How many read sessions an index pass opens through ``_rows``, by the files it covers, with batches of one size.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio
from collections import Counter

import amended  # noqa: F401  puts the probes' own modules on the path
from world import SYSTEM, bulk, ok, store

from vfs.models import Entry
from vfs.paths import Path


async def main() -> None:
    print("| verb | files | read sessions opened through `_rows`, by the label each passes |\n|---|---|---|")
    for files in (10, 400):
        async with store("sqlite") as storage:
            seen: Counter[str] = Counter()
            real = type(storage)._rows

            async def noted(op, fn, _real=real, _storage=storage, _seen=seen):
                _seen[op] += 1
                return await _real(_storage, op, fn)

            storage._rows = noted
            entries = [Entry(path=Path(f"/p/f{at:04d}.txt"), content=f"word{at}") for at in range(files)]
            for verb, change in (("rebuild", entries), ("refresh", entries[: files // 2])):
                changed = [Entry(path=e.path, content=e.content + " " + verb) for e in change]
                ok(await storage.write(entries=changed, parents=True, authority=SYSTEM))
                seen.clear()
                ok(await getattr(storage, verb)())
                print(f"| {verb} | {len(changed)} | {dict(seen)} |")


asyncio.run(main())
