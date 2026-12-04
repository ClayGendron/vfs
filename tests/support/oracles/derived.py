"""The derived verbs as the compositions they are derived from: ``tree`` is ``ls`` repeated, ``edit`` a guarded rewrite.

A storage answers ``tree`` with a push-down of its own, one subtree read.
This module states what that answer means, in the seam's own verbs and
nothing cleverer: list the path, list every directory beneath it, each
listing drained a page at a time, and sort the rows by path::

    expected = await tree(storage, Path("/t"), max_depth=2, authority=bob)
    actual = await storage.tree(path=Path("/t"), max_depth=2, authority=bob)

Two differences stand between the two at a partial view, each a road
directory ``ls`` names and ``tree`` does not, and each stated as an exact
rule over the oracle's rows: :func:`without_roads_through_deleted_grants`,
a road to a granted row since deleted, and :func:`without_roads_past_the_bound`,
a road that leads only past a depth bound. A comparison applies the first,
then the second.

A storage answers ``edit`` in one transaction of its own. :func:`edit` states
what that answer means: read the file, apply the edits to its text, and
write the result back requiring the vid the read returned::

    expected = await edit(
        storage, Path("/a.txt"), [EditOperation("old", "new")], authority=ada
    )
    actual = await storage.edit(
        path=Path("/a.txt"), edits=[EditOperation("old", "new")], authority=ada
    )

The two agree at a caller who holds ``read_write``. Below it the native
``edit`` refuses at the rung before it reads anything, where the oracle's
``read`` passes; no seam verb judges a write's rights without writing.

The oracle applies the edits through the same shared edit semantics the
native ``edit`` uses, so a defect there moves both sides alike and parity
cannot see it. Those semantics are the oracle's starting assumption, not
what it defines: the cases that use it pin them with the body each edit
must leave, written out by hand, and with an ``old`` that matches twice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from vfs.results import ErrorKind, Result, ResultError, classified, stale_vid
from vfs.storage import SupportsMutation, SupportsRead
from vfs.storage.editing import edited_entry

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from vfs.authority import Authority
    from vfs.models import Observation
    from vfs.paths import Path
    from vfs.storage.replace import EditOperation
    from vfs.vid import VidOrAbsent


# ---------------------------------------------------------------------------
# The definition of tree
# ---------------------------------------------------------------------------


async def tree(
    storage: SupportsRead,
    path: Path,
    *,
    max_depth: int | None = None,
    limit: int | None = None,
    columns: frozenset[str] | None = None,
    authority: Authority | None = None,
) -> Result:
    """``ls`` of *path* and of every directory beneath it, to *max_depth* levels, sorted by path.

    A refusal of any ``ls`` is the answer. ``ls`` of a file lists the file,
    and that one row is the answer. Otherwise a row at depth ``k`` is kept,
    and listed in turn when it is a directory and ``k`` is below *max_depth*;
    a bare road directory is listed like any other. Every ``ls`` is drained
    at *limit*. The sort is by ``str(path)``, whose code-point order is the
    UTF-8 byte order of the binary-collated ``path`` column.
    """
    top = await _ls(storage, path, limit=limit, columns=columns, authority=authority)
    if not top.success:
        return Result(ops=("tree",), errors=top.errors)
    if [(row.path, row.kind == "directory") for row in top.observations] == [(path, False)]:
        return Result(ops=("tree",), observations=top.observations)
    kept: list[Observation] = []
    waiting = [(row, 1) for row in top.observations]
    while waiting:
        row, depth = waiting.pop()
        kept.append(row)
        if row.kind == "directory" and (max_depth is None or depth < max_depth):
            listed = await _ls(storage, row.path, limit=limit, columns=columns, authority=authority)
            if not listed.success:
                return Result(ops=("tree",), errors=listed.errors)
            waiting += [(child, depth + 1) for child in listed.observations]
    return Result(ops=("tree",), observations=sorted(kept, key=lambda row: str(row.path)))


async def drain(listing: Callable[..., Awaitable[Result]], limit: int | None) -> Result:
    """*listing* asked whole when *limit* is ``None``, else page after page until ``next_after`` is ``None``.

    *listing* takes ``after`` and ``limit``. A refused page is the answer.
    Every page holds at most *limit* rows and moves the key forward, so a
    cursor that repeats a key fails at once instead of looping.
    """
    if limit is None:
        return await listing()
    rows: list[Observation] = []
    after: Path | None = None
    while True:
        page = await listing(after=after, limit=limit)
        if not page.success:
            return page
        assert len(page.observations) <= limit, (after, len(page.observations))
        rows += page.observations
        if page.next_after is None:
            return Result(ops=page.ops, observations=rows)
        assert after is None or page.next_after > after, (after, page.next_after)
        after = page.next_after


# ---------------------------------------------------------------------------
# The definition of edit
# ---------------------------------------------------------------------------

BINARY_DETAIL = "binary body; replace the bytes through write"
"""The words of the refusal of a bytes file: its text is a rendering, never its body."""


class ReadWrite(SupportsRead, SupportsMutation, Protocol):
    """The two verb families ``edit`` is composed of."""


async def edit(
    storage: ReadWrite,
    path: Path,
    edits: list[EditOperation],
    *,
    if_vid: VidOrAbsent | None = None,
    between: Callable[[], Awaitable[object]] | None = None,
    authority: Authority | None = None,
) -> Result:
    """``read`` of *path*, *edits* applied to its text, and a ``write`` that requires the vid the read returned.

    A refusal of the read is the answer. The vid required is *if_vid*, or
    the read row's; one that is not the read row's is ``conflict`` before
    the text is looked at, and ``ABSENT``, never a vid, always is. A bytes
    file is ``wrong_kind``: its text is a rendering, and written back it
    would turn the bytes into text. The edits run through the shared edit
    semantics, whose refusal is the answer. The entry keeps the row's media
    type, which a replacing write would otherwise drop. *between*, when
    given, runs after the read and before the write, as a rival would.
    """
    read = await storage.read(path=path, authority=authority)
    if not read.success:
        return Result(ops=("edit",), errors=read.errors)
    row = read.observations[0]
    assert row.vid is not None and row.kind is not None, row
    required = row.vid if if_vid is None else if_vid
    if required != row.vid:
        return _refused(stale_vid(path, row.version, row.vid))
    if row.source == "bytes":
        return _refused(classified(ErrorKind.wrong_kind, path, detail=BINARY_DETAIL))
    entry = edited_entry(path, kind=row.kind, content=row.content, edits=edits)
    if isinstance(entry, ResultError):
        return _refused(entry)
    entry = entry.model_copy(update={"mime_type": row.mime_type})
    if between is not None:
        await between()
    return await storage.write(entries=[entry], if_vids={path: required}, authority=authority)


# ---------------------------------------------------------------------------
# The two differences: roads ls draws and tree does not
# ---------------------------------------------------------------------------


def without_roads_through_deleted_grants(
    rows: list[Observation], held: Callable[[Path], bool], roots: Mapping[str, bool]
) -> list[Observation]:
    """*rows* less each road directory whose only reason is a grant on a row since deleted.

    ``ls`` names a hidden directory above every grant root the caller
    holds whose row is stored, deleted or not; ``tree`` names one only above
    a row it returns. *roots* maps each grant root the caller holds at
    ``list`` or more to whether its row is live. A directory is dropped when
    the caller does not hold it, no row beneath it in *rows* is held, and
    every root beneath it is a deleted row, at least one.
    """
    return [row for row in rows if not (_road_with_nothing_held(row, rows, held) and _only_deleted(row, roots))]


def without_roads_past_the_bound(
    rows: list[Observation], held: Callable[[Path], bool], root: Path, max_depth: int | None
) -> list[Observation]:
    """*rows* less each road directory that leads only to rows deeper than *max_depth* below *root*.

    ``ls`` names a hidden directory that is the road to a row the caller
    is shown at any depth; ``tree`` under ``max_depth`` names it only as the
    road to a row within the bound. A directory is dropped when the caller
    does not hold it, no row beneath it in *rows* is held, and it or a row
    beneath it sits at the bound, where the oracle stopped listing. With
    no bound it drops nothing.
    """
    if max_depth is None:
        return rows

    def at_the_bound(row: Observation) -> bool:
        return any(_depth(other.path, root) == max_depth for other in [row, *_beneath(row, rows)])

    return [row for row in rows if not (_road_with_nothing_held(row, rows, held) and at_the_bound(row))]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _ls(
    storage: SupportsRead,
    path: Path,
    *,
    limit: int | None,
    columns: frozenset[str] | None,
    authority: Authority | None,
) -> Result:
    def listing(*, after: Path | None = None, limit: int | None = None) -> Awaitable[Result]:
        return storage.ls(path=path, after=after, limit=limit, columns=columns, authority=authority)

    return await drain(listing, limit)


def _refused(error: ResultError) -> Result:
    return Result(ops=("edit",), errors=[error])


def _beneath(row: Observation, rows: list[Observation]) -> list[Observation]:
    return [other for other in rows if str(other.path).startswith(str(row.path) + "/")]


def _road_with_nothing_held(row: Observation, rows: list[Observation], held: Callable[[Path], bool]) -> bool:
    return row.kind == "directory" and not held(row.path) and not any(held(o.path) for o in _beneath(row, rows))


def _only_deleted(row: Observation, roots: Mapping[str, bool]) -> bool:
    under = [live for root, live in roots.items() if root.startswith(str(row.path) + "/")]
    return bool(under) and not any(under)


def _depth(path: Path, root: Path) -> int:
    below = str(path)[len(str(root)) :] if str(root) != "/" else str(path)
    return below.count("/")
