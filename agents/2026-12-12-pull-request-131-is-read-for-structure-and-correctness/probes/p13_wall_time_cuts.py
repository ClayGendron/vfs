"""P13: when the wall-time budget ends a listing, a history or a walk part way, is the cut always announced?

No test in the pull request runs the wall-time branches of ls, versions or traverse (the coverage report
of its CI run lists them as missed). vfs.deadline reads one clock, so the probe replaces it: the clock
stands still for the first n reads and is past every deadline from then on. For each verb and each n the
probe checks that nothing is raised, that the rows are a subset of the whole answer, and that an answer
short of the whole one carries a warning.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from _kit import BOB, SYSTEM, kinds

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs import deadline as deadline_module
from vfs.deadline import row_ceiling
from vfs.storage.backends.database import listings

REAL_CLOCK = deadline_module.monotonic


class StopsAfter:
    """A clock that reads 0 for its first *reads* reads and far past every deadline afterwards."""

    def __init__(self, reads: int) -> None:
        self.left = reads
        self.asked = 0

    def __call__(self) -> float:
        self.asked += 1
        self.left -= 1
        return 0.0 if self.left >= 0 else 1_000_000.0


def keys(outcome: Any) -> list[str]:
    if hasattr(outcome, "nodes"):
        return sorted(str(node.path) for node in outcome.nodes)
    return [f"{row.path}@{getattr(row, 'version_number', '')}" for row in outcome.rows]


async def drive(name: str, call: Callable[[], Awaitable[Any]]) -> None:
    whole = await call()
    whole_keys = keys(whole)
    cut = silent = raised = strangers = 0
    reads_needed = None
    examples: list[str] = []
    for n in range(0, 400):
        clock = StopsAfter(n)
        deadline_module.monotonic = clock
        try:
            answer = await call()
        except BaseException as error:  # noqa: BLE001
            raised += 1
            examples.append(f"n={n}: raised {type(error).__name__}: {error}")
            continue
        finally:
            deadline_module.monotonic = REAL_CLOCK
        got = keys(answer)
        if clock.left >= 0:
            reads_needed = clock.asked
            break
        if not set(got) <= set(whole_keys):
            strangers += 1
        short = len(got) < len(whole_keys)
        warned = any("budget_exhausted" in kind for kind in kinds(answer))
        if short:
            cut += 1
            if not warned:
                silent += 1
                examples.append(f"n={n}: {len(got)} of {len(whole_keys)} with errors {kinds(answer)}")
        elif len(examples) < 1 and warned:
            examples.append(f"n={n}: whole answer, yet warned {kinds(answer)}")
    print(
        f"{name}: whole={len(whole_keys)} clock reads in a whole call={reads_needed}; cut answers={cut}, "
        f"cut with no warning={silent}, raised={raised}, rows outside the whole answer={strangers}"
    )
    for line in examples[:3]:
        print(f"      {line}")


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    listings.LISTING_FILL_CEILING = 5
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        for d in range(4):
            for i in range(12):
                path = f"/d{d}/f{i:02d}.txt"
                assert (await fs.write(path=path, content="one", parents=True, authority=SYSTEM)).success
                if i % 4 == 0:
                    assert (await fs.set_posture(path, "none", authority=SYSTEM)).success
                if i % 3 == 0:
                    assert (await fs.write(path=path, content="two", authority=SYSTEM)).success
        for i in range(9):
            assert (await fs.write(path=f"/gone{i}/a.txt", content="a", parents=True, authority=SYSTEM)).success
            assert (await fs.delete(path=f"/gone{i}", cascade=True, authority=SYSTEM)).success
        chain = [f"/chain/n{i}.md" for i in range(8)]
        for path in chain:
            assert (await fs.write(path=path, content="c", parents=True, authority=SYSTEM)).success
        for near, far in zip(chain, chain[1:], strict=False):
            assert (await fs.mkedge(source=near, target=far, edge_type="cites", authority=SYSTEM)).success

        dirs = [f"/d{d}" for d in range(4)]
        files = [f"/d{d}/f{i:02d}.txt" for d in range(4) for i in range(12) if i % 4]

        async def ls_free() -> Any:
            return await fs.ls(paths=dirs, authority=BOB)

        async def ls_capped() -> Any:
            with row_ceiling(1_000_000):
                return await fs.ls(paths=dirs, authority=BOB)

        async def ls_trash_capped() -> Any:
            with row_ceiling(1_000_000):
                return await fs.ls(paths=["/.vfs/trash", "/d0"], authority=BOB)

        async def ls_trash_system() -> Any:
            with row_ceiling(1_000_000):
                return await fs.ls(paths=["/.vfs/trash", "/d0"], authority=SYSTEM)

        async def versions_batch() -> Any:
            with row_ceiling(1_000_000):
                return await fs.versions(paths=files, authority=BOB)

        async def versions_one() -> Any:
            return await fs.versions(path=files[1], authority=BOB)

        async def walk() -> Any:
            return await fs.traverse("outbound", chain[0], depth=None, authority=BOB)

        async def meet() -> Any:
            return await fs.traverse("meet", paths=[chain[0], chain[-1]], depth=None, authority=BOB)

        for name, call in (
            ("batch ls, no row ceiling      ", ls_free),
            ("batch ls, row ceiling         ", ls_capped),
            ("ls of the trash head, bob     ", ls_trash_capped),
            ("ls of the trash head, system  ", ls_trash_system),
            ("batch versions, row ceiling   ", versions_batch),
            ("versions of one file          ", versions_one),
            ("traverse outbound, depth=None ", walk),
            ("traverse meet, depth=None     ", meet),
        ):
            try:
                await drive(name, call)
            except BaseException as error:  # noqa: BLE001
                deadline_module.monotonic = REAL_CLOCK
                print(f"{name}: the whole call itself failed: {type(error).__name__}: {error}")
    finally:
        deadline_module.monotonic = REAL_CLOCK
        await fs.close()


asyncio.run(main())
