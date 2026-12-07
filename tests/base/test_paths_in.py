"""A step hands the next its paths: no verb takes rows, and a batch is named by ``paths``."""

from __future__ import annotations

import inspect
from typing import Any

import pytest

from vfs import AsyncSession, AsyncVirtualFileSystem, InMemoryStorage, Session, VirtualFileSystem
from vfs.models import GrepHit
from vfs.ops import ALL_OPS
from vfs.params import PARAMS
from vfs.results import ErrorKind
from vfs.storage import protocol

_FACES = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session)
# The verbs that take more than one entry by ``paths``, beside the one they take by ``path``.
_BATCHED = frozenset({"read", "stat", "ls", "edit", "delete", "restore", "chmod", "traverse"})
# The verbs whose ``paths`` are roots to look beneath.
_ROOTED = frozenset({"glob", "grep", "search"})


class Counting(InMemoryStorage):
    """A real in-memory storage that counts the calls of each verb it serves."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def grep(self, **kwargs: Any) -> Any:
        self.calls.append(("grep", kwargs))
        return await super().grep(**kwargs)

    async def read(self, **kwargs: Any) -> Any:
        self.calls.append(("read", kwargs))
        return await super().read(**kwargs)

    async def stat(self, **kwargs: Any) -> Any:
        self.calls.append(("stat", kwargs))
        return await super().stat(**kwargs)


async def _two_mounts() -> AsyncVirtualFileSystem:
    """A file system of two storages, each holding a directory of two files."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/m")
    for path in ("/d/a.txt", "/d/b.txt", "/m/e/c.txt", "/m/e/f.txt"):
        assert (await fs.write(path=path, content=f"body of {path}\n", parents=True)).success
    return fs


# ---------------------------------------------------------------------------
# No verb takes rows
# ---------------------------------------------------------------------------


def test_no_verb_takes_rows() -> None:
    """Breaks if a verb, a twin or a storage method takes rows again, or a batch verb loses ``paths``."""
    for face in _FACES:
        for op in sorted(ALL_OPS):
            names = set(inspect.signature(getattr(face, op)).parameters)
            assert "observations" not in names, (face.__name__, op)
            assert ("paths" in names) == (op in _BATCHED | _ROOTED), (face.__name__, op)
    stored = {
        (shape.__name__, name)
        for shape in vars(protocol).values()
        if inspect.isclass(shape) and getattr(shape, "_is_protocol", False)
        for name, method in vars(shape).items()
        if inspect.isfunction(method) and "observations" in inspect.signature(method).parameters
    }
    assert stored == set()
    assert {op for op, specs in PARAMS.items() if any(spec.name == "observations" for spec in specs)} == set()
    assert {op for op, specs in PARAMS.items() if any(spec.name == "paths" for spec in specs)} == _BATCHED | _ROOTED


# ---------------------------------------------------------------------------
# A batch by paths
# ---------------------------------------------------------------------------


async def test_a_batch_by_paths_is_what_the_batch_by_rows_was() -> None:
    """Breaks if a batch named by paths skips a mount, answers out of the paths' order, or needs a row."""
    fs = await _two_mounts()
    files = ["/d/a.txt", "/m/e/c.txt", "/d/b.txt"]
    read = await fs.read(paths=files)
    assert [(str(row.path), row.content) for row in read.rows] == [(p, f"body of {p}\n") for p in sorted(files)]
    stat = await fs.stat(paths=tuple(files))
    assert (stat.success, sorted(map(str, stat.paths))) == (True, sorted(files))
    assert all(row.content is None for row in stat.rows)
    listed = await fs.ls(paths=["/d", "/m/e"])
    assert sorted(map(str, listed.paths)) == ["/d/a.txt", "/d/b.txt", "/m/e/c.txt", "/m/e/f.txt"]
    # An answer's paths are handed on as they are: a tuple of the rows' paths.
    again = await fs.stat(paths=listed.paths)
    assert sorted(map(str, again.paths)) == sorted(map(str, listed.paths))
    edited = await fs.edit(paths=files, old="body", new="text")
    assert (edited.success, sorted(map(str, edited.paths))) == (True, sorted(files))
    assert {row.content for row in (await fs.read(paths=files)).rows} == {f"text of {p}\n" for p in files}
    bits = await fs.chmod(paths=files, executable=True)
    assert (bits.success, {row.executable for row in (await fs.stat(paths=files)).rows}) == (True, {True})
    gone = await fs.delete(paths=files)
    assert (gone.success, sorted(map(str, gone.paths))) == (True, sorted(files))
    assert [e.kind for e in (await fs.stat(paths=files)).errors] == [ErrorKind.not_found] * 3
    back = await fs.restore(paths=files)
    assert (back.success, sorted(map(str, (await fs.stat(paths=files)).paths))) == (True, sorted(files))
    assert (await fs.mkedge(source="/d/a.txt", target="/d/b.txt", edge_type="ref")).success
    assert (await fs.mkedge(source="/m/e/c.txt", target="/m/e/f.txt", edge_type="ref")).success
    walked = await fs.traverse("outbound", paths=["/d/a.txt", "/m/e/c.txt"])
    nodes = sorted(str(row.path) for row in walked.rows if row.edge_target is None)
    assert nodes == ["/d/a.txt", "/d/b.txt", "/m/e/c.txt", "/m/e/f.txt"]
    assert (await fs.read(paths=[])).rows == ()


async def test_a_batch_requires_a_vid_by_path() -> None:
    """Breaks if ``if_vids`` cannot name a path of the batch, or names one outside it unrefused."""
    fs = await _two_mounts()
    stat = await fs.stat(paths=["/d/a.txt", "/m/e/c.txt"])
    held = {str(row.path): row.vid for row in stat.rows if row.vid is not None}
    assert len(held) == 2
    edited = await fs.edit(paths=list(held), old="body", new="text", if_vids=held)
    assert edited.success, edited.error_message
    stale = await fs.edit(paths=list(held), old="text", new="more", if_vids=held)
    assert [e.kind for e in stale.errors] == [ErrorKind.conflict] * 2
    outside = await fs.delete(paths=["/d/a.txt"], if_vids={"/d/b.txt": held["/d/a.txt"]})
    [error] = outside.errors
    assert error.kind is ErrorKind.invalid
    assert "each key of if_vids must be the path of one of paths" in error.message


@pytest.mark.parametrize("op", sorted(_BATCHED))
async def test_a_batch_verb_takes_one_of_path_and_paths(op: str) -> None:
    """Breaks if a verb takes both forms at once, neither, or a list of anything but text."""
    fs = await _two_mounts()
    extra: dict[str, Any] = {
        "edit": {"old": "a", "new": "b"},
        "chmod": {"executable": True},
        "traverse": {"method": "outbound"},
    }.get(op, {})
    for kwargs in ({"path": "/d/a.txt", "paths": ["/d/b.txt"]}, {}):
        [error] = (await getattr(fs, op)(**kwargs, **extra)).errors
        assert error.kind is ErrorKind.invalid
        assert error.message.endswith("Exactly one of path or paths must be provided"), error.message
    for bad in ("/d/a.txt", [3], [b"/d/a.txt"]):
        [error] = (await getattr(fs, op)(paths=bad, **extra)).errors
        assert (error.kind, f"{op} paths " in error.message) == (ErrorKind.invalid, True), error.message
    paged = await fs.ls(paths=["/d"], limit=1)
    assert paged.errors[0].message.endswith("after and limit page one listing; they take no paths")


# ---------------------------------------------------------------------------
# A hand-off
# ---------------------------------------------------------------------------


async def test_a_hand_off_is_one_call_and_changes_no_row() -> None:
    """Breaks if a step handed paths reads a row of the step before, or filters with no index unasked."""
    storage = Counting()
    fs = AsyncVirtualFileSystem(storage=storage)
    for name, body in (("a.md", "refund within 30 days\n"), ("b.md", "refund never\n"), ("c.md", "30 days of rain\n")):
        assert (await fs.write(path=f"/docs/{name}", content=body, parents=True)).success
    assert (await storage.rebuild()).success
    hits = await fs.search("refund", paths=("/docs",), limit=2)
    assert sorted(map(str, hits.paths)) == ["/docs/a.md", "/docs/b.md"]
    assert all(row.score is not None for row in hits.rows)
    storage.calls.clear()
    lines = await fs.grep("30 days", paths=hits.paths)
    # One probe of all the roots and one grep, however many paths are handed on: no call per path.
    assert [name for name, _kwargs in storage.calls] == ["stat", "grep"]
    # Only the files handed on are looked at: c.md holds the text too, and was not handed on.
    assert [str(row.path) for row in lines.rows] == ["/docs/a.md"]
    # The second step's rows are its own: grep hits, with nothing of the search riding on them.
    assert all(type(row) is GrepHit and row.count is None for row in lines.rows)
    assert all("score" not in row.model_dump() and not row.model_extra for row in lines.rows)
    unindexed = await fs.grep(r"\w+", paths=hits.paths)
    assert [e.kind for e in unindexed.errors] == [ErrorKind.unindexable_pattern]
    scanned = await fs.grep(r"\w+", paths=hits.paths, allow_scan=True)
    assert (scanned.success, sorted(map(str, scanned.paths))) == (True, ["/docs/a.md", "/docs/b.md"])
