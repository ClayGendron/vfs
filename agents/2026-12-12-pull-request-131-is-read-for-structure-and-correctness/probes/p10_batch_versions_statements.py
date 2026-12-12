"""P10: how many statements does a batch versions call issue with and without the row ceiling?

Under a ceiling the entries are fetched in chunks of ceiling // (page size + 1); with none, in chunks of
the membership budget. The probe asks the versions of 200 one-version files at limit 1000, as the wire
default ceiling of 32,768 would have it.
"""

from __future__ import annotations

import asyncio

from _kit import ALICE, SYSTEM, kinds, recorded

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.deadline import row_ceiling


async def main() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        paths = [f"/hist/f{i:03d}.txt" for i in range(200)]
        for path in paths:
            assert (await fs.write(path=path, content="v", parents=True, authority=SYSTEM)).success
        statements = recorded(storage)
        free = await fs.versions(paths=paths, limit=1000, authority=ALICE)
        free_count = len(statements)
        statements.clear()
        with row_ceiling(32_768):
            bounded = await fs.versions(paths=paths, limit=1000, authority=ALICE)
        print(f"no ceiling    : rows={len(free.rows)} errors={kinds(free)} statements={free_count}")
        print(f"ceiling 32,768: rows={len(bounded.rows)} errors={kinds(bounded)} statements={len(statements)}")
    finally:
        await fs.close()


asyncio.run(main())
