"""The record of what a session changed: the wrapper every changing body runs in, and the record's statements.

A change made through a session carries a filing, and its body runs
inside :func:`recorded`. The wrapper asks the life's point, awaits the
filing's confirm, runs the body, and writes one row for each entry the
body noted, all in the change's own transaction::

    body = recorded(fn, filing, op="write", answer=Rows[Change], host=host)

    notes = notes_of(session)  # in a builder: None with no filing
    if notes is not None:
        notes.append(ChangeNote("made", "file", entry_id, "/a.md", version_after=1))

A builder asks :func:`notes_of` once and appends a note for each entry
whose version it set or ended, in the order its changes take effect: a
parent before what is made beneath it, and a replaced file before the
move or the copy that replaced it. The notes are of one attempt, kept on
the attempt's session, so a retry starts with none.

The point is taken before the body and held to the commit. An ending of
the same life takes it whole, so it waits for every change of that life
still in flight and then removes the rows they committed. The point and
the confirm come before the body's first statement, so a change the
confirm refuses has sent nothing of its body and holds no lock another
caller needs on Postgres. On SQLite the mount's one writer is the point.

A rewind that puts files back reads where each entry of the record
stands with :func:`find_rows`, and what goes with a directory with
:func:`beneath_page`; neither takes a lock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import and_, column, delete, func, literal, or_, select, true, tuple_, values

from vfs.call_ids import current_call_id
from vfs.models.rows import vid_at
from vfs.results import refused
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.core import advisory_key
from vfs.storage.backends.database.descent import descendant_bounds, tombstone_side
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.session_changes import (
    END_CHUNK,
    LIFE_POINT,
    Beneath,
    ChangeCursor,
    ChangePage,
    EntryNow,
    PathNow,
    SessionChange,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from sqlalchemy import Delete, Select, Table
    from sqlalchemy.engine import CursorResult, Row, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.results import A
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.rights import Visibility
    from vfs.storage.session_changes import ChangeWhat, Filing

    # One transaction's body: the session in, its verb's answer out.
    Body = Callable[[AsyncSession], Awaitable[A]]

NOTES_KEY: Final = "vfs_session_changes"
"""Where one attempt's notes are kept on its SQLAlchemy session; absent for a change with no filing."""


class ChangeNote(NamedTuple):
    """One entry a builder changed in one attempt, with what it was before; a row's columns from ``what`` on.

    An attempt holds every note until its insert, about 200 bytes an
    entry, so a restore or a destroy of a directory of a million
    entries holds about 200 MB of them. That is the profile of this
    shape and no limit; the direction is one ``INSERT ... SELECT`` of
    the members into the record, which holds none in memory.
    """

    what: ChangeWhat
    kind: str
    entry_id: str
    path: str
    path_before: str | None = None
    version_before: int | None = None
    version_after: int | None = None
    mime_before: str | None = None
    executable_before: bool | None = None
    target_id: str | None = None
    edge_type: str | None = None
    weight_before: float | None = None
    distance_before: float | None = None
    provenance_before: str | None = None
    context_before: str | None = None


# ---------------------------------------------------------------------------
# The wrapper and its notes
# ---------------------------------------------------------------------------


def notes_of(session: AsyncSession) -> list[ChangeNote] | None:
    """The list this attempt's builders append their notes to, or ``None`` for a change with no filing."""
    return session.info.get(NOTES_KEY)


def recorded(fn: Body[A], filing: Filing | None, *, op: str, answer: type[A], host: EngineHost) -> Body[A]:
    """*fn* itself with no *filing*; otherwise *fn* behind its life's point and confirm, with its rows after it.

    The returned body asks the life's point shared and without a wait,
    then awaits the confirm. A try that was refused means an ending of
    the life holds the point or waits for it; the confirm then reads no
    life and the change is refused at once. Only where two lives' keys
    meet does the confirm pass after a refused try, and the change then
    waits for the point and confirms once more under it. A change the
    confirm refuses answers that error as the *answer* of its verb, with
    no statement of *fn* sent. A body that succeeded and noted anything
    writes its rows, one bulk insert, as its last statements.
    """
    if filing is None:
        return fn
    key, undoes = advisory_key(LIFE_POINT + filing.life), filing.undoes

    async def run(session: AsyncSession) -> A:
        connection = await session.connection()
        granted = await host.try_shared_point(connection, key)
        error = await filing.stands()
        if error is None and not granted:
            await host.shared_point(connection, key)
            error = await filing.stands()
        if error is not None:
            return refused(op, error, answer=answer)
        notes: list[ChangeNote] = []
        session.info[NOTES_KEY] = notes
        result = await fn(session)
        if result.success and notes:
            filed = {"life": filing.life, "turn_number": filing.turn_number, "call_id": current_call_id()}
            rows = [filed | note._asdict() | {"undoes": undoes.get(note.entry_id)} for note in notes]
            await bulk_insert(session, host.tables.session_changes, rows)
        return result

    return run


# ---------------------------------------------------------------------------
# The read: one page of one life, newest first
# ---------------------------------------------------------------------------


def page_statement(
    table: Table, profile: DialectProfile, *, life: str, from_turn: int, after: ChangeCursor | None, limit: int
) -> Select[tuple[object, ...]]:
    """One page of *life*'s rows in turns *from_turn* and later, newest first, and one row past *limit*.

    The keyset is a row value where the profile declares one, so the
    page is one range of the life's index; elsewhere it is spelled out.
    """
    columns = table.c
    statement = select(*(columns[name] for name in SessionChange._fields)).where(
        columns.life == life, columns.turn_number >= from_turn
    )
    if after is not None and profile.tuple_in:
        cursor = tuple_(literal(after.turn_number), literal(after.id))
        statement = statement.where(tuple_(columns.turn_number, columns.id) < cursor)
    elif after is not None:
        same_turn = and_(columns.turn_number == after.turn_number, columns.id < after.id)
        statement = statement.where(or_(columns.turn_number < after.turn_number, same_turn))
    return statement.order_by(columns.turn_number.desc(), columns.id.desc()).limit(limit + 1)


def page_of(rows: Sequence[Row[tuple[object, ...]]], limit: int) -> ChangePage:
    """The page *rows* make: at most *limit* of them, and a cursor when one more was read."""
    kept = tuple(SessionChange._make(row) for row in rows[:limit])
    cursor = ChangeCursor(kept[-1].turn_number, kept[-1].id) if len(rows) > limit else None
    return ChangePage(kept, cursor)


# ---------------------------------------------------------------------------
# What a rewind reads: where each entry stands, and what goes with a directory
# ---------------------------------------------------------------------------


async def find_rows(
    session: AsyncSession,
    host: EngineHost,
    view: Visibility | None,
    entries: Sequence[tuple[str, int]],
    paths: Sequence[str],
) -> tuple[dict[str, EntryNow], dict[str, PathNow]]:
    """Each entry of *entries* as it stands, and the live entry at each of *paths*, as *view* may list them.

    Three statements for each membership chunk, each on an index the
    table has: the entries by their id, each deleted one with the
    deleted row next in front of it at its path, whoever may list that
    row; the live entry at each path; and one grouped count of the
    live children of each live directory. An entry or a path *view*
    may not list is answered as absent. No body is read.
    """
    entry, profile, budget, mint = host.tables.entry, host.profile, host.membership_budget, host.mint
    asked = dict(entries)
    wanted = [entry.c.entry_id, entry.c.kind, entry.c.version, entry.c.deleted_at, entry.c.trash_root_id]
    stands: dict[str, RowMapping] = {}
    for chunk in chunked(sorted(asked), budget):
        by_id = select(*wanted, _in_front(entry), *_judged(entry)).where(membership(entry.c.entry_id, chunk, profile))
        stands.update({row["entry_id"]: row for row in (await session.execute(by_id)).mappings() if _shown(view, row)})
    live = await _live_at(session, host, view, paths)
    directories = sorted(key for key, row in stands.items() if row["kind"] == "directory" and row["deleted_at"] is None)
    children = await _live_children(session, host, directories)
    found = {
        key: EntryNow(
            entry_id=key,
            path=row["path"],
            kind=row["kind"],
            version=row["version"],
            vid=vid_at(mint, key, row["version"]),
            before_vid=vid_at(mint, key, asked[key]),
            deleted=row["deleted_at"] is not None,
            buried_by=row["buried_by"],
            set_root=row["trash_root_id"],
            live_children=children.get(key, 0),
        )
        for key, row in stands.items()
    }
    at_paths = {path: _path_now(path, live.get(path), host) for path in paths}
    return found, at_paths


async def set_members(
    session: AsyncSession, host: EngineHost, view: Visibility | None, members: Sequence[tuple[str, str]]
) -> dict[tuple[str, str], str]:
    """The id of the row each trash set of *members* holds at the path asked, as *view* may list it.

    One statement a chunk of pairs, each pair one key of the index of a
    set's rows by their path. A pair whose set holds no row at the path
    is left out.
    """
    pairs = sorted(set(members))
    found: dict[tuple[str, str], str] = {}
    for chunk in chunked(pairs, max(1, min(host.membership_budget, host.parameter_budget // 2))):
        rows = (await session.execute(members_statement(host.tables.entry, host.profile, chunk))).mappings()
        found.update({(row["trash_root_id"], row["path"]): row["entry_id"] for row in rows if _shown(view, row)})
    return found


def members_statement(entry: Table, profile: DialectProfile, pairs: Sequence[tuple[str, str]]) -> Select[Any]:
    """The row each set of *pairs* holds at its path: the values drive one seek of the set's index a pair.

    Only a deleted row names a root, so the root alone puts a row on
    the deleted side, and no other index of the table can serve it.
    The spelling is the profile's driven seek: a plain join, or a
    ``LATERAL`` select fenced by ``OFFSET 0`` where the planner would
    otherwise scan the table.
    """
    root, path = entry.c.trash_root_id, entry.c.path
    shape = (column("root", root.type), column("at", path.type))
    asked = values(*shape, name="asked").data(list(pairs)).cte("asked")
    columns = (root, entry.c.entry_id, *_judged(entry))
    terms = (root == asked.c.root, path == asked.c.at)
    if profile.target_seek == "lateral":
        member = select(*columns).where(*terms).offset(0).lateral("member")
        return select(member).select_from(asked).join(member, true())
    return select(*columns).select_from(asked.join(entry, and_(*terms)))


async def beneath_page(
    session: AsyncSession, host: EngineHost, entry_id: str, after: str | None, limit: int
) -> tuple[tuple[Beneath, ...], str | None]:
    """One page of what goes with the directory *entry_id* when it is deleted, by path, and where the next begins.

    Two statements: the directory's own row by its id, then one range.
    A live directory answers the live entries beneath it at any depth,
    a range of the live path index; a deleted one the rows of its trash
    set beneath its path, a range of the set's index. Every entry is
    answered, whoever may list it. An id the mount does not hold
    answers an empty page.
    """
    entry, mint = host.tables.entry, host.mint
    own = select(entry.c.path, entry.c.deleted_at, entry.c.trash_root_id).where(entry.c.entry_id == entry_id)
    directory = (await session.execute(own)).mappings().one_or_none()
    if directory is None:
        return (), None
    low, high = descendant_bounds(directory["path"])
    wanted = (entry.c.entry_id, entry.c.path, entry.c.kind, entry.c.version)
    page = select(*wanted).where(entry.c.path > (low if after is None else after), entry.c.path < high)
    if directory["deleted_at"] is None:
        page = page.where(tombstone_side(entry, trashed=False))
    else:
        page = page.where(entry.c.trash_root_id == directory["trash_root_id"], tombstone_side(entry, trashed=True))
    rows = (await session.execute(page.order_by(entry.c.path).limit(limit + 1))).all()
    kept = tuple(
        Beneath(row.entry_id, row.path, row.kind, row.version, vid_at(mint, row.entry_id, row.version))
        for row in rows[:limit]
    )
    return kept, (kept[-1].path if len(rows) > limit else None)


# ---------------------------------------------------------------------------
# The ending: one chunk of one life's rows
# ---------------------------------------------------------------------------


async def end_chunk(session: AsyncSession, host: EngineHost, life: str) -> bool:
    """One transaction of an ending: take *life*'s point whole, remove a chunk of its rows; whether more may stand.

    The point is the transaction's first statement, so the ending holds
    nothing while it waits for a change of the life to commit, and the
    delete after it reads what that change wrote. More may stand after a
    full chunk, read from the delete's rowcount where the dialect counts
    matched rows and from a probe for one row elsewhere.
    """
    table = host.tables.session_changes
    await host.serialization_point(await session.connection(), advisory_key(LIFE_POINT + life))
    removed = cast("CursorResult[Any]", await session.execute(ending_statement(table, life, END_CHUNK)))
    if host.engine.dialect.supports_sane_rowcount:
        return removed.rowcount >= END_CHUNK
    return (await session.execute(remaining_statement(table, life))).first() is not None


def ending_statement(table: Table, life: str, chunk: int) -> Delete:
    """Remove at most *chunk* of *life*'s rows, oldest first, read by the life's index under the limit."""
    columns = table.c
    oldest = select(columns.id).where(columns.life == life).order_by(columns.turn_number, columns.id).limit(chunk)
    return delete(table).where(columns.id.in_(oldest))


def remaining_statement(table: Table, life: str) -> Select[tuple[int]]:
    """Whether *life* holds a row: the probe an ending sends where a delete's rowcount cannot be read."""
    return select(table.c.id).where(table.c.life == life).limit(1)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _shown(view: Visibility | None, row: Mapping[Any, Any]) -> bool:
    """Whether *view* may list *row*; a view of the whole mount is ``None`` and lists every row."""
    return view is None or view.shows(row)


def _path_now(path: str, row: RowMapping | None, host: EngineHost) -> PathNow:
    """What stands live at *path*: *row*'s entry and its vid, or nothing."""
    if row is None:
        return PathNow(path, None, None)
    return PathNow(path, row["entry_id"], vid_at(host.mint, row["entry_id"], row["version"]))


def _in_front(entry: Table) -> Any:
    """The id of the deleted row next after a deleted row at its path, a seek of the trashed path index; else null."""
    front = entry.alias("front")
    later = or_(front.c.deleted_at > entry.c.deleted_at, front.c.name_generation > entry.c.name_generation)
    return (
        select(front.c.entry_id)
        .where(front.c.path == entry.c.path, tombstone_side(front, trashed=True))
        .where(front.c.deleted_at >= entry.c.deleted_at, later)
        .order_by(front.c.deleted_at, front.c.name_generation)
        .limit(1)
        .scalar_subquery()
        .label("buried_by")
    )


def _judged(entry: Table) -> list[Any]:
    """The columns a view reads to say whether a row may be listed."""
    return [entry.c.path, entry.c.owner_id, entry.c.everyone_level]


async def _live_at(
    session: AsyncSession, host: EngineHost, view: Visibility | None, paths: Sequence[str]
) -> dict[str, RowMapping]:
    """The live row at each of *paths* that *view* may list, one statement a membership chunk."""
    entry = host.tables.entry
    live: dict[str, RowMapping] = {}
    for chunk in chunked(sorted(set(paths)), host.membership_budget):
        at_path = select(entry.c.entry_id, entry.c.version, *_judged(entry)).where(
            membership(entry.c.path, chunk, host.profile), tombstone_side(entry, trashed=False)
        )
        live.update({row["path"]: row for row in (await session.execute(at_path)).mappings() if _shown(view, row)})
    return live


async def _live_children(session: AsyncSession, host: EngineHost, directories: Sequence[str]) -> dict[str, int]:
    """How many live entries stand directly beneath each of *directories*, one grouped count a membership chunk."""
    entry = host.tables.entry
    children: dict[str, int] = {}
    for chunk in chunked(directories, host.membership_budget):
        counted = (
            select(entry.c.parent_id, func.count())
            .where(membership(entry.c.parent_id, chunk, host.profile), tombstone_side(entry, trashed=False))
            .group_by(entry.c.parent_id)
        )
        children.update((parent, count) for parent, count in await session.execute(counted))
    return children
