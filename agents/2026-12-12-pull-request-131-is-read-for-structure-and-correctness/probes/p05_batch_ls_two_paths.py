"""P5: does a batch ls answer the same rows on its two code paths?

With a row ceiling set and a caller whose rights are partial, ls_rows lists each directory through
_bounded_visible_children; with no ceiling it lists through the chunked parent_id statements. The probe
builds a tree with hidden files, a hidden directory on the road to a grant, deleted trees and the
metadata root, asks one batch ls as bob on each path with a ceiling far above the row count, and
compares the answers and the statements issued. At the fix commit ebcf5edc the two paths are one;
the first pair of counts includes the statements a storage issues once on its first call.
"""

from __future__ import annotations

import asyncio

from _kit import BOB, SYSTEM, kinds, recorded

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.deadline import row_ceiling


def shape(outcome: object) -> list[tuple[str, str]]:
    return [(str(row.path), str(row.kind)) for row in outcome.rows]  # type: ignore[attr-defined]


async def main() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        for i in range(4):
            assert (await fs.write(path=f"/open/f{i}.txt", content="o", parents=True, authority=SYSTEM)).success
        for i in range(4):
            path = f"/mixed/h{i}.txt"
            assert (await fs.write(path=path, content="h", parents=True, authority=SYSTEM)).success
            assert (await fs.set_posture(path, "none", authority=SYSTEM)).success
        assert (await fs.write(path="/mixed/seen.txt", content="s", authority=SYSTEM)).success
        assert (await fs.write(path="/mixed/closed/deep/mine.txt", content="m", parents=True, authority=SYSTEM)).success
        assert (await fs.set_posture("/mixed/closed", "none", authority=SYSTEM)).success
        assert (await fs.grant("/mixed/closed/deep", "bob", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/gone/a.txt", content="a", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/gone/sub/b.txt", content="b", parents=True, authority=SYSTEM)).success
        assert (await fs.delete(path="/gone", cascade=True, authority=SYSTEM)).success
        assert (await fs.write(path="/open/f0.txt", content="again", authority=SYSTEM)).success
        assert (await fs.delete(path="/open/f3.txt", authority=SYSTEM)).success

        targets = [
            "/open",
            "/mixed",
            "/mixed/closed",
            "/mixed/closed/deep",
            "/open/f1.txt",
            "/nowhere",
            "/",
            "/.vfs",
            "/.vfs/trash",
            "/.vfs/trash/gone",
            "/.vfs/trash/gone/sub",
            "/open",
        ]
        statements = recorded(storage)
        free = await fs.ls(paths=targets, authority=BOB)
        free_count = len(statements)
        statements.clear()
        with row_ceiling(1_000_000):
            bounded = await fs.ls(paths=targets, authority=BOB)
        bounded_count = len(statements)
        print(f"no ceiling : rows={len(free.rows)} errors={kinds(free)} statements={free_count}")
        print(f"ceiling 1e6: rows={len(bounded.rows)} errors={kinds(bounded)} statements={bounded_count}")
        print(f"same rows in the same order: {shape(free) == shape(bounded)}")
        if shape(free) != shape(bounded):
            only_free = [row for row in shape(free) if row not in shape(bounded)]
            only_bounded = [row for row in shape(bounded) if row not in shape(free)]
            print(f"   only without a ceiling: {only_free}")
            print(f"   only with a ceiling   : {only_bounded}")
            print(f"   same set, other order : {sorted(shape(free)) == sorted(shape(bounded))}")

        for count in (10, 40):
            many = [f"/dirs/d{i:03d}" for i in range(count)]
            for path in many:
                assert (await fs.write(path=f"{path}/x.txt", content="x", parents=True, authority=SYSTEM)).success
            statements.clear()
            await fs.ls(paths=many, authority=BOB)
            free_count = len(statements)
            statements.clear()
            with row_ceiling(1_000_000):
                await fs.ls(paths=many, authority=BOB)
            print(f"batch ls of {count} directories as bob: statements no ceiling {free_count}, with ceiling {len(statements)}")
    finally:
        await fs.close()


asyncio.run(main())
