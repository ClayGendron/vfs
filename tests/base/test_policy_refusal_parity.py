"""A refused change answers the same errors whether or not a policy is registered for its verb."""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs import AsyncVirtualFileSystem, Authority, Decision, Edge, Entry, Principal, Step, policy
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from vfs.decisions import Policy
    from vfs.results import Outcome

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
ANON = Authority.anonymous()


@policy
async def allow_all(step: Step) -> Decision:
    return Decision.allow()


async def _closed_folder(policies: list[Policy]) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.mkdir("/d", authority=SYSTEM)).success
    rows = [Entry(path="/d/a.txt", content="a", owner_id="alice"), Entry(path="/d/b.txt", content="b", owner_id="bob")]
    assert (await fs.write(rows, authority=SYSTEM)).success
    return fs


def _errors(answer: Outcome) -> list[tuple[str, str | None]]:
    return [(str(e.kind), None if e.path is None else str(e.path)) for e in answer.errors]


async def _mkedge_both_ways(policies: list[Policy]) -> list[tuple[str, str | None]]:
    fs = await _closed_folder(policies)
    try:
        edges = [
            Edge(source="/d/b.txt", target="/d/a.txt", edge_type="x"),
            Edge(source="/d/a.txt", target="/d/b.txt", edge_type="x"),
        ]
        return _errors(await fs.mkedge(edges, authority=BOB))
    finally:
        await fs.close()


async def _chained_copy(policies: list[Policy]) -> list[tuple[str, str | None]]:
    fs = await _closed_folder(policies)
    try:
        return _errors(await fs.copy(copies=[("/d/b.txt", "/d/c1.txt"), ("/d/c1.txt", "/d/c2.txt")], authority=ANON))
    finally:
        await fs.close()


async def test_a_refused_batch_mkedge_lists_each_error_once_under_a_policy() -> None:
    without = await _mkedge_both_ways([])
    assert await _mkedge_both_ways([allow_all]) == without


async def test_a_refused_chained_copy_lists_each_error_once_under_a_policy() -> None:
    without = await _chained_copy([])
    assert await _chained_copy([allow_all]) == without
