"""How many plain tools one file system runs at once, which its host sets with ``tool_places``.

A plain tool's call holds a place while its function runs, and a call past
the last place waits for one. The tests count the functions running at once
and never read a clock.
"""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem, Authority, VirtualFileSystem, tool
from vfs.authority import Principal
from vfs.offload import TOOL_WORKERS

if TYPE_CHECKING:
    from vfs.results import Run

ANN = Authority.of(Principal("ann"))

FACES = pytest.mark.parametrize("face", [AsyncVirtualFileSystem, VirtualFileSystem])


async def _ran(fs: AsyncVirtualFileSystem | VirtualFileSystem, path: str) -> Run:
    """``exec`` of *path* on either face, off this loop where the face would block it."""
    if isinstance(fs, VirtualFileSystem):
        return await asyncio.to_thread(fs.exec, path, authority=ANN)
    return await fs.exec(path, authority=ANN)


@FACES
async def test_a_host_sets_how_many_plain_tools_run_at_once(face: Any) -> None:
    """Mutant: the count a host gives is kept and never asked, so every call runs under the default."""
    entered, go, counting = threading.Semaphore(0), threading.Event(), threading.Lock()
    running = most = 0

    @tool
    def counted() -> str:
        nonlocal running, most
        with counting:
            running += 1
            most = max(most, running)
        entered.release()
        go.wait(timeout=60.0)
        with counting:
            running -= 1
        return "done"

    fs = face(tool_places=2)
    fs.add_tool(counted)
    places = (fs._fs if isinstance(fs, VirtualFileSystem) else fs)._tool_places
    calls = [asyncio.create_task(_ran(fs, "/bin/counted")) for _ in range(5)]
    for _ in range(2):
        assert await asyncio.to_thread(entered.acquire, timeout=30.0)
    while places.waiting_count < 3:
        await asyncio.sleep(0.001)
    assert (running, places.held_count) == (2, 2)
    go.set()
    assert [run.stdout for run in await asyncio.gather(*calls)] == ["done"] * 5
    assert (most, places.held_count) == (2, 0)
    closing = fs.close()
    if closing is not None:
        await closing


@FACES
async def test_a_host_that_names_no_count_runs_as_many_as_before(face: Any) -> None:
    """Mutant: a default other than the one the places had before a host could set them."""
    fs = face()
    assert (fs._fs if isinstance(fs, VirtualFileSystem) else fs)._tool_places.limit == TOOL_WORKERS == 32
    closing = fs.close()
    if closing is not None:
        await closing


@FACES
@pytest.mark.parametrize("given", [0, -1, True, 2.0, "4", None])
def test_a_count_of_places_that_is_no_whole_number_from_1_is_refused(face: Any, given: object) -> None:
    """Mutant: a file system no plain tool can run on, or one whose count is a truth value."""
    with pytest.raises(ValueError, match="tool_places is a whole number from 1") as refused:
        face(tool_places=given)
    assert repr(given) in str(refused.value)
