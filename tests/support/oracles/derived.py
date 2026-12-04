"""The derived verbs as the compositions they are derived from: ``tree`` is ``ls`` repeated.

A storage answers ``tree`` with a push-down of its own, one subtree read.
This module states what that answer means, in the seam's own verbs and
nothing cleverer: list the path, list every directory beneath it, each
listing drained a page at a time, and sort the rows by path::

    expected = await tree(storage, Path("/t"), max_depth=2, authority=bob)
    actual = await storage.tree(path=Path("/t"), max_depth=2, authority=bob)

One difference stands between the two at a partial view under a depth
bound, and :func:`without_roads_past_the_bound` states it as an exact rule.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs.results import Result

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.authority import Authority
    from vfs.models import Observation
    from vfs.paths import Path
    from vfs.storage import SupportsRead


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
    top = await drained_ls(storage, path, limit=limit, columns=columns, authority=authority)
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
            listed = await drained_ls(storage, row.path, limit=limit, columns=columns, authority=authority)
            if not listed.success:
                return Result(ops=("tree",), errors=listed.errors)
            waiting += [(child, depth + 1) for child in listed.observations]
    return Result(ops=("tree",), observations=sorted(kept, key=lambda row: str(row.path)))


async def drained_ls(
    storage: SupportsRead,
    path: Path,
    *,
    limit: int | None,
    columns: frozenset[str] | None,
    authority: Authority | None,
) -> Result:
    """``ls`` of *path* asked whole when *limit* is ``None``, else page after page until ``next_after`` is ``None``."""
    if limit is None:
        return await storage.ls(path=path, columns=columns, authority=authority)
    rows: list[Observation] = []
    after: Path | None = None
    while True:
        page = await storage.ls(path=path, after=after, limit=limit, columns=columns, authority=authority)
        if not page.success:
            return page
        rows += page.observations
        if page.next_after is None:
            return Result(ops=("ls",), observations=rows)
        after = page.next_after


# ---------------------------------------------------------------------------
# The one difference: a road that leads only past the depth bound
# ---------------------------------------------------------------------------


def without_roads_past_the_bound(rows: list[Observation], held: Callable[[Path], bool]) -> list[Observation]:
    """*rows* less each directory the caller does not hold whose rows beneath, in *rows*, are none of them held.

    ``ls`` names a hidden directory that is the road to a row the caller
    is shown at any depth; ``tree`` under ``max_depth`` names it only as
    the road to a row within the bound. *held* says whether the caller
    holds ``list`` or more on a path. With no depth bound it drops nothing.
    """
    return [
        row
        for row in rows
        if row.kind != "directory"
        or held(row.path)
        or any(held(other.path) for other in rows if str(other.path).startswith(str(row.path) + "/"))
    ]
