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
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import and_, delete, literal, or_, select, tuple_

from vfs.call_ids import current_call_id
from vfs.results import refused
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.core import advisory_key
from vfs.storage.session_changes import END_CHUNK, LIFE_POINT, ChangeCursor, ChangePage, SessionChange

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from sqlalchemy import Delete, Select, Table
    from sqlalchemy.engine import CursorResult, Row
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.results import A
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.session_changes import ChangeWhat, Filing

    # One transaction's body: the session in, its verb's answer out.
    Body = Callable[[AsyncSession], Awaitable[A]]

NOTES_KEY: Final = "vfs_session_changes"
"""Where one attempt's notes are kept on its SQLAlchemy session; absent for a change with no filing."""


class ChangeNote(NamedTuple):
    """One entry a builder changed in one attempt, with what it was before; a row's columns from ``what`` on."""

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
    key = advisory_key(LIFE_POINT + filing.life)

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
            await bulk_insert(session, host.tables.session_changes, [filed | note._asdict() for note in notes])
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
