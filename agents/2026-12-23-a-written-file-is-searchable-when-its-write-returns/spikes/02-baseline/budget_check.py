"""A grep whose index side fills the shared budget never reads the files awaiting the index.

    uv run python budget_check.py

The budget is 25,000; here it is lowered to 100 in the grep module so 300 files show the path.
"""

from __future__ import annotations

import asyncio

from corpus import corpus

from vfs import Entry, InMemoryStorage, Path
from vfs.storage.backends.database import grep


async def main() -> None:
    store = InMemoryStorage()
    await store.write(entries=[Entry(path=Path(p), content=t) for p, t in corpus(300)], parents=True)
    assert (await store.rebuild()).success
    await store.write(entries=[Entry(path=Path("/aaa/fresh.md"), content="the zqfreshword\n")], parents=True)
    grep.SCAN_TIER_BUDGET = 100
    for pattern in ("the", "zqfreshword"):
        found = await store.grep(pattern=pattern, output_mode="files")
        hit = "/aaa/fresh.md" in [str(row.path) for row in found]
        print(f"grep {pattern!r}: {len(list(found))} files, the fresh file found: {hit}")
        print("  ", [f"{e.severity}: {e.message} {e.data}" for e in found.errors])
    await store.close()


asyncio.run(main())
