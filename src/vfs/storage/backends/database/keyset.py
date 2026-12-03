"""Keyset pages of the listing verbs: the fill rule, and the keys a page may resume from.

A listing page seeks strictly after a key, in path order, and never
counts an offset. The key it hands back is always the path of a row on
the page, so it names nothing the caller was not shown. Python drops
some fetched rows (a row the caller may not name, a candidate the
compiled pattern refuses), so the last row fetched cannot be the key.
:func:`filled` fetches until the page is known:

1. The first batch is ``limit + 1`` rows from each stream.
2. While fewer than ``limit + 1`` rows are shown at or before the
   frontier and a stream has more, each such stream fetches again from
   its own last row, the batch twice the last, up to
   :data:`LISTING_FILL_CEILING`.
3. It stops at ``limit + 1`` shown rows or when every stream ran out.

A stream is one statement in path order: the children of one directory,
one subtree, one chunk of a glob's arms, or one clause of a view's
pushdown. With nothing dropped, a page is one statement per stream.
The fill bounds one statement's working set, and it is not a cap: the
page keeps filling until it is whole.

A live row and a deleted one can share a stored path, and a listing
that shows both sides orders them by :func:`page_order`: the live row
first, its trash-view twin just after. A position and a key carry that
side, so a page that ends between the two resumes at the twin, and
:func:`seek` turns a position into the bound one side's statement reads
after.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from sqlalchemy import select

from vfs.paths import TRASH_ROOT, Path, address_of, trash_path_of
from vfs.results import ErrorKind, Result, classified
from vfs.results.paging import FOREIGN_KEY, PAGE_BESIDE_MAX_COUNT, frontier_page, resumes

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Sequence

    from sqlalchemy import ColumnElement, Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models import Observation

    # One stream: the rows strictly after a path, in path order, at most a batch of them (``None`` for all).
    Fetch = Callable[[str | None, int | None], Awaitable[Sequence[RowMapping]]]
    # The rows shown from one fetched batch, in path order.
    Emit = Callable[[Sequence[RowMapping]], Awaitable[list[Observation]]]

# The most rows one fill statement fetches after the first: grep's verify pass reads as many at once.
LISTING_FILL_CEILING: Final = 10_000

# Marks a position on the deleted side: no path holds this byte, so it sorts just after its stored path.
_TRASH_TIE: Final = "\x00"

# ---------------------------------------------------------------------------
# The fill rule
# ---------------------------------------------------------------------------


class Filled(NamedTuple):
    """The rows a fill showed, in path order, and its frontier: ``None`` once every stream ran out."""

    rows: list[Observation]
    frontier: str | None


async def filled(
    streams: Sequence[Fetch],
    emit: Emit,
    *,
    after: str | None,
    limit: int | None,
    cut: Callable[[], str | None] = lambda: None,
) -> Filled:
    """Fetch from ``streams`` until ``limit + 1`` shown rows lie at or before the frontier, or none has more.

    ``emit`` turns one batch of fetched rows into the rows shown from it,
    in path order. A row two streams both return is shown once. With
    ``limit=None`` each stream is read whole in one statement. The
    frontier is the last path the slowest unfinished stream fetched;
    every row at or before it is in hand. A fill after the first batch
    asks only the streams at the frontier. ``cut`` names the first path
    the batch ``emit`` last handled left unjudged, as when its judge ran
    out of time, or ``None``. Once a batch is cut, the fill ends with the
    round: its stream stands at the last row it showed before that path,
    every other is finished or stands where it last read, as with no cut,
    and the frontier is the least of them, so the next page reads again
    what was not judged and loses no row of another stream. A stop that leaves no row past ``after`` safe ends the fill
    with no row and no frontier, and the caller's warning says the
    listing was cut short.
    """
    after = None if after is None else page_order(after)
    positions: list[str | None] = [after] * len(streams)
    unfinished = list(range(len(streams)))
    shown: dict[str, Observation] = {}
    wanted = None if limit is None else limit + 1
    batch = wanted
    frontier: str | None = None
    due = list(unfinished)
    halted = False
    while due:
        for index in due:
            rows = await streams[index](positions[index], batch)
            got = await emit(rows)
            for row in got:
                shown.setdefault(row.path, row)
            if (unjudged := cut()) is not None:
                # The stream stands before the first row its batch left unjudged; the next page reads on from there.
                halted = True
                before = (page_order(row.path) for row in got if page_order(row.path) < unjudged)
                positions[index] = max(before, default=positions[index])
            elif batch is None or len(rows) < batch:
                unfinished.remove(index)
            else:
                positions[index] = mapping_order(rows[-1])
        if halted:
            return _held(shown, positions, unfinished, after)
        frontier = min((position for index in unfinished if (position := positions[index]) is not None), default=None)
        within = sum(page_order(path) <= frontier for path in shown) if frontier is not None else 0
        if wanted is None or batch is None or frontier is None or within >= wanted:
            break
        batch = min(2 * batch, LISTING_FILL_CEILING)
        # Only the streams at the frontier hold it back; one further ahead has nothing to add yet.
        due = [index for index in unfinished if positions[index] == frontier]
    return Filled([shown[path] for path in sorted(shown, key=page_order)], frontier if unfinished else None)


def _held(
    shown: dict[str, Observation], positions: list[str | None], unfinished: list[int], after: str | None
) -> Filled:
    """The rows a cut fill can serve: those at or before the least position of every stream with rows left.

    Each stream whose batch was cut is among them. When that least
    position is no further than ``after``, nothing can be served safely.
    """
    bounds = [positions[index] for index in unfinished]
    frontier = None if None in bounds else min(bound for bound in bounds if bound is not None)
    if frontier is None or (after is not None and frontier <= after):
        return Filled([], None)
    held = [path for path in sorted(shown, key=page_order) if page_order(path) <= frontier]
    return Filled([shown[path] for path in held], frontier)


async def merged_statements(
    session: AsyncSession, columns: Sequence[ColumnElement[Any]], wheres: Sequence[ColumnElement[bool]]
) -> list[RowMapping]:
    """Every row of each statement over *wheres*, once, in the listing's order.

    Statements that overlap yield a row once each; the merge keeps one
    by :func:`mapping_order`, a live row and its trash twin apart, and
    one Python sort restores the order, since codepoint order equals the
    binary-collated byte order.
    """
    merged: dict[str, RowMapping] = {}
    for where in wheres:
        result = await session.execute(select(*columns).where(where))
        merged.update({mapping_order(mapping): mapping for mapping in result.mappings()})
    return [merged[order] for order in sorted(merged)]


def statement_streams(
    session: AsyncSession,
    entry: Table,
    columns: Sequence[ColumnElement[Any]],
    builders: Sequence[Callable[[str | None], ColumnElement[bool]]],
    twinned: Sequence[bool],
) -> list[Fetch]:
    """One stream for each statement, in path order, its position read inside the statement each builder makes.

    A statement *twinned* holds both sides, so a stored path can return
    a live row and a deleted one; the generation, 0 on the live row,
    puts the live row first, as :func:`page_order` does.
    """

    def stream(build: Callable[[str | None], ColumnElement[bool]], twins: bool) -> Fetch:
        order = (entry.c.path, entry.c.name_generation) if twins else (entry.c.path,)

        async def fetch(position: str | None, batch: int | None) -> Sequence[RowMapping]:
            stmt = select(*columns).where(build(position)).order_by(*order)
            return (await session.execute(stmt if batch is None else stmt.limit(batch))).mappings().all()

        return fetch

    return [stream(build, twins) for build, twins in zip(builders, twinned, strict=True)]


def first_unjudged(cut: str | None, rows: Sequence[RowMapping], verdicts: Sequence[int | None]) -> str | None:
    """The least of ``cut`` and the order of the first of ``rows`` its judge left unjudged, a ``None`` verdict.

    One batch is judged a side of the tombstone at a time, so its cut is
    the least such position over both calls, as :func:`page_order` ranks it.
    """
    first = next((mapping_order(row) for row, verdict in zip(rows, verdicts, strict=True) if verdict is None), None)
    return cut if first is None else first if cut is None else min(cut, first)


def keyed(
    rows: Iterable[Observation],
    frontier: str | None,
    *,
    after: str | None,
    limit: int | None,
) -> tuple[list[Observation], Path | None]:
    """Return the page of ``rows`` under ``frontier`` and its key, by the frontier rule of :mod:`vfs.results.paging`.

    Rows are ordered and the page cut by :func:`page_order`, a deleted
    row's trash path read beneath the head and just after a live twin.
    The key is handed back as the path its row reports: a trash path
    for a position on the deleted side, so a cursor resumes on its side.
    """
    after = None if after is None else page_order(after)
    page, key = frontier_page(rows, [frontier], after=after, limit=limit, path_of=_path)
    if key is None:
        return page, None
    stored, trashed = _split(key)
    return page, Path._brand(trash_path_of(stored) if trashed else stored)


def reported_path(mapping: RowMapping) -> str:
    """The path a fetched row reports: its own, or for a deleted row its trash path."""
    return mapping["path"] if mapping.get("deleted_at") is None else trash_path_of(mapping["path"])


def reported_rows(rows: list[Observation], *, trashed: bool) -> list[Observation]:
    """*rows* of one side as reported: a trash-view row at its trash path, a live row as it is."""
    if not trashed:
        return rows
    return [row.model_copy(update={"path": Path._brand(trash_path_of(row.path))}) for row in rows]


def stored_order(path: str) -> str:
    """The stored path a shown row's *path* sorts by: a trash path read beneath the head, the head as itself."""
    return path if path == TRASH_ROOT else address_of(path).stored


def page_order(path: str) -> str:
    """Where a reported *path* sorts in a listing: its stored path, a trash path just after its live twin."""
    if path == TRASH_ROOT:
        return path
    address = address_of(path)
    return address.stored + _TRASH_TIE if address.trashed else address.stored


def mapping_order(mapping: RowMapping) -> str:
    """Where a fetched row sorts in a listing, as :func:`page_order` ranks the path it reports."""
    return mapping["path"] if mapping.get("deleted_at") is None else mapping["path"] + _TRASH_TIE


def seek(column: ColumnElement[str], position: str, *, trashed: bool) -> ColumnElement[bool]:
    """The term that reads *column* strictly after *position* for the rows of one side of the tombstone.

    A deleted row sorts just after a live row at its stored path, so the
    deleted side reads from a live position's own stored path onward.
    """
    stored, beside = _split(position)
    return column >= stored if trashed and not beside else column > stored


# ---------------------------------------------------------------------------
# The pages a listing may serve
# ---------------------------------------------------------------------------


def page_refused(
    op: Literal["ls", "tree", "glob"],
    targets: Sequence[Path],
    *,
    after: Path | None,
    limit: int | None,
    max_depth: int | None = None,
    max_count: int | None = None,
) -> Result | None:
    """Return the ``invalid`` refusal of a listing call the storage cannot serve, before it reads a row, or ``None``.

    A page holds at least one row and lists one target, and a ``glob``
    page takes no ``max_count``. The key of ``ls`` names a child of the
    directory, and the key of ``tree`` a path strictly beneath its root,
    both at the stored address, so a target under the trash view's head
    is read as the row it names. The head itself lists rows at every
    depth and takes any key, and so does ``glob``, whose rows are in one
    global order. A ``tree`` reaches at least one level.
    """
    detail = None
    if max_depth is not None and max_depth < 1:
        detail = f"max_depth must be >= 1, got {max_depth}"
    elif after is None and limit is None:
        return None
    elif limit is not None and limit < 1:
        detail = f"limit must be >= 1, got {limit}"
    elif max_count is not None:
        detail = PAGE_BESIDE_MAX_COUNT
    elif op != "glob" and len(targets) != 1:
        detail = "a page lists one directory"
    elif after is not None and op != "glob" and not resumes(op, str(targets[0]), after):
        detail = FOREIGN_KEY
    return None if detail is None else Result(ops=(op,), errors=[classified(ErrorKind.invalid, detail=detail)])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _path(row: Observation) -> str:
    """Return where a shown row sorts."""
    return page_order(row.path)


def _split(position: str) -> tuple[str, bool]:
    """A listing *position*'s stored path, and whether it lies on the deleted side."""
    if position.endswith(_TRASH_TIE):
        return position[: -len(_TRASH_TIE)], True
    return position, False
