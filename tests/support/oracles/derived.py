"""The derived verbs as the compositions they are derived from: ``tree`` is ``ls`` repeated.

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
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs.results import Result

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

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
