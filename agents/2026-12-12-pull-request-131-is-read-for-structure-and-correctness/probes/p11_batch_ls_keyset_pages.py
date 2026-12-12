"""P11: does the one batch ls path keep every row, once, when it has to read a chunk in several pages?

At ebcf5edc a batch ls under a row ceiling reads each chunk of parents in keyset pages, by (parent_id,
name) for live rows and by (path, id) for deleted ones. A page is at least 64 rows and at most
LISTING_FILL_CEILING (10,000), so no small tree reaches a second page. The probe lowers that ceiling to 5,
which makes every page 5 rows, and compares the answer under a row ceiling with the answer under none,
as bob (partial rights: hidden files between visible ones, a hidden directory on the road to a grant) and
as the system actor, over live directories, deleted trees and the metadata root. It then asks under row
ceilings that cut the listing and checks the count, the warning, and that no row is invented or repeated.
"""

from __future__ import annotations

import asyncio

from _kit import BOB, SYSTEM, kinds, recorded

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.deadline import row_ceiling
from vfs.storage.backends.database import listings


def shape(outcome: object) -> list[tuple[str, str]]:
    return [(str(row.path), str(row.kind)) for row in outcome.rows]  # type: ignore[attr-defined]


async def main() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        for folder, count in (("big", 23), ("wide", 17), ("gone", 12)):
            for i in range(count):
                path = f"/{folder}/f{i:02d}.txt"
                assert (await fs.write(path=path, content="x", parents=True, authority=SYSTEM)).success
                if folder == "big" and i % 3 == 0:
                    assert (await fs.set_posture(path, "none", authority=SYSTEM)).success
        assert (await fs.write(path="/big/closed/deep/mine.txt", content="m", parents=True, authority=SYSTEM)).success
        assert (await fs.set_posture("/big/closed", "none", authority=SYSTEM)).success
        assert (await fs.grant("/big/closed/deep", "bob", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/gone/sub/b.txt", content="b", parents=True, authority=SYSTEM)).success
        assert (await fs.delete(path="/gone", cascade=True, authority=SYSTEM)).success
        targets = ["/big", "/wide", "/big/closed", "/", "/.vfs", "/.vfs/trash/gone", "/.vfs/trash/gone/sub"]

        listings.LISTING_FILL_CEILING = 5
        statements = recorded(storage)
        for label, who in (("bob", BOB), ("system", SYSTEM)):
            statements.clear()
            free = await fs.ls(paths=targets, authority=who)
            free_count = len(statements)
            statements.clear()
            with row_ceiling(1_000_000):
                paged = await fs.ls(paths=targets, authority=who)
            same = shape(free) == shape(paged)
            print(
                f"{label}: no ceiling rows={len(free.rows)} statements={free_count}; "
                f"ceiling 1e6 in 5-row pages rows={len(paged.rows)} statements={len(statements)} "
                f"errors={kinds(paged)}; same rows in the same order: {same}"
            )
            if not same:
                print(f"   only without a ceiling: {[row for row in shape(free) if row not in shape(paged)]}")
                print(f"   only with a ceiling   : {[row for row in shape(paged) if row not in shape(free)]}")
            whole = shape(free)
            for ceiling in (1, 7, len(whole) - 1, len(whole)):
                with row_ceiling(ceiling):
                    cut = await fs.ls(paths=targets, authority=who)
                rows = shape(cut)
                print(
                    f"   {label}, row ceiling {ceiling}: rows={len(rows)} errors={kinds(cut)} "
                    f"all in the whole answer: {all(row in whole for row in rows)} "
                    f"none repeated: {len(set(rows)) == len(rows)}"
                )
    finally:
        await fs.close()


asyncio.run(main())
