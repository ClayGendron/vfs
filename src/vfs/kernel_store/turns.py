"""A session's turns as the kernel stores them: the start, the page, and what the session's shell keeps.

A turn is one row of ``vfs_session_turns``: a session, the number vfs
gave the turn, the id the host named it by, and when it was first
stored. A number is taken from the session's own counter, so it is never
given twice in a session, a removed turn included. The row of number 0
has no id: it holds what the session's shell kept outside every turn.

    turn = await start_turn(store, ref, "msg_4")
    page = await turns_page(store, ref, after=None, limit=None)

A start is one read when the turn is stored, and one read and one commit
when it is not. A page is two reads, the session's key and at most a
page and one row of its turns, whatever the session holds. A line of the
session's shell reads its state with :func:`read_shell_state` and stores
it with :func:`write_shell_state`, each one statement beside the read of
the session's key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import and_, exists, or_, select, update

from vfs.kernel_store.sessions import find, resolve
from vfs.kernel_store.store import as_utc
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.session_records import checked_turns_page, not_found
from vfs.turns import NO_TURN, Turn, TurnPage

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.models.kernel_rows import KernelTables
    from vfs.result_errors import ResultError
    from vfs.session_records import SessionRef

SESSION_NOT_STORED: Final = "the session is not stored: it was removed or it expired; make it again with fs.session"
"""What a start says of a session with no live row."""

STATE_NOT_KEPT: Final = "the shell's directory and variables were not kept: the session is not stored"
"""What a line's result is warned of when its session was removed before the line ended."""

# ---------------------------------------------------------------------------
# The start
# ---------------------------------------------------------------------------


async def start_turn(store: KernelStore, ref: SessionRef, turn_id: str) -> Turn:
    """The turn *turn_id* of *ref*'s session, stored before this returns: the one there, or a new one.

    A turn that is stored is one read and no write, so starting it again
    carries it on. A new turn is one commit: the session's key, the next
    number of its counter, and the row. Two starts of one id at once
    leave one turn, and the loser answers the winner's row; the number
    it took is given to no turn. A session that is not stored raises
    ``vfs.not_found`` and nothing is written.
    """
    stored = await store.query(lambda transaction: find_turn(store, transaction, ref, turn_id))
    if stored is not None:
        return stored
    return await store.commit(lambda transaction: _store_turn(store, transaction, ref, turn_id))


async def find_turn(store: KernelStore, transaction: Transaction, ref: SessionRef, turn_id: str) -> Turn | None:
    """The turn *turn_id* of *ref*'s session when the session is live and holds it, read with no lock."""
    sessions, turns = store.tables.sessions, store.tables.session_turns
    live = and_(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id, sessions.c.removed_at.is_(None))
    joined = turns.join(sessions, sessions.c.session_key == turns.c.session_key)
    read = select(turns.c.turn_id, turns.c.number, turns.c.started_at).select_from(joined)
    row = (await transaction.execute(read.where(live, turns.c.turn_id == turn_id))).first()
    return None if row is None else _turn(row)


def turn_is_live(tables: KernelTables, session_key: Any, number: Any) -> ColumnElement[bool]:
    """Whether what was filed under *number* in the session *session_key* still counts: 0, or a turn with a row."""
    turns = tables.session_turns
    stored = exists().where(turns.c.session_key == session_key, turns.c.number == number)
    return or_(number == NO_TURN, stored)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


async def turns_page(store: KernelStore, ref: SessionRef, *, after: object, limit: object) -> TurnPage:
    """One page of the turns of *ref*'s session, lowest number first, past the number *after* names.

    *after* and *limit* are checked before a statement is sent, and the
    first unlawful one raises ``vfs.invalid``. The page reads the
    session's key and then at most *limit* turns and one, by the key of
    the table, so its cost is the page's whatever the session holds. A
    session that is not stored answers an empty page.
    """
    past, size = checked_turns_page(after, limit)
    turns = store.tables.session_turns

    async def read(transaction: Transaction) -> list[Any]:
        key = await find(store, transaction, ref)
        if key is None:
            return []
        within = and_(turns.c.session_key == key, turns.c.number > max(past, NO_TURN))
        page = select(turns.c.turn_id, turns.c.number, turns.c.started_at).where(within)
        return list(await transaction.execute(page.order_by(turns.c.number).limit(size + 1)))

    rows = await store.query(read)
    shown = tuple(_turn(row) for row in rows[:size])
    return TurnPage(shown, str(shown[-1].number) if len(rows) > size else None)


# ---------------------------------------------------------------------------
# What the session's shell keeps
# ---------------------------------------------------------------------------


async def read_shell_state(store: KernelStore, transaction: Transaction, ref: SessionRef, number: int) -> str | None:
    """The state the shell of *ref*'s session holds at the turn *number*: that of the nearest turn at or below it.

    One statement, which names the session by a scalar subquery, so a
    session that is not stored and a session that kept nothing both
    answer ``None``.
    """
    sessions, turns = store.tables.sessions, store.tables.session_turns
    live = and_(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id, sessions.c.removed_at.is_(None))
    key = select(sessions.c.session_key).where(live).scalar_subquery()
    kept = and_(turns.c.session_key == key, turns.c.number <= number, turns.c.shell_state.is_not(None))
    read = select(turns.c.shell_state).where(kept).order_by(turns.c.number.desc()).limit(1)
    return (await transaction.execute(read)).scalar_one_or_none()


async def write_shell_state(
    store: KernelStore, transaction: Transaction, ref: SessionRef, number: int, state: str
) -> bool:
    """Store *state* under the turn *number* of *ref*'s session; ``False`` when the session is not stored.

    A turn's state is an update of its row, so a turn whose row is gone
    stores nothing and is not made again. Number 0 has no turn: its row
    is made the first time a state is kept there and replaced after.
    """
    key = (await resolve(store, transaction, [ref])).get(ref.scope)
    if key is None:
        return False
    turns = store.tables.session_turns
    if number == NO_TURN:
        row = {"session_key": key, "number": NO_TURN, "turn_id": None, "shell_state": state, "started_at": store.now()}
        await store.upsert_rows(transaction, turns, [row], key=("session_key", "number"), update=("shell_state",))
        return True
    kept = update(turns).where(turns.c.session_key == key, turns.c.number == number)
    await transaction.execute(kept.values(shell_state=state))
    return True


async def line_state(store: KernelStore, ref: SessionRef, number: int) -> str | None:
    """What a line of *ref*'s session at the turn *number* starts from, in one read; ``None`` when nothing is kept.

    A store that cannot be reached raises :class:`~vfs.kernel_store.store.KernelStoreUnavailable`.
    """
    return await store.query(lambda transaction: read_shell_state(store, transaction, ref, number))


async def keep_line_state(store: KernelStore, ref: SessionRef, number: int, state: str) -> ResultError | None:
    """Store *state* as a line of *ref*'s session left it, before the line returns; ``None``, or one warning.

    The line has run, so nothing is raised. A store that cannot be
    written answers the warning of a record that was not written, and a
    session that is no longer stored answers one of ``vfs.not_found``.
    """
    kept: list[bool] = []

    async def write(transaction: Transaction) -> None:
        kept[:] = [await write_shell_state(store, transaction, ref, number, state)]

    warning = await store.record_after(write)
    if warning is not None or kept == [True]:
        return warning
    return classified(ErrorKind.not_found, severity=Severity.warning, detail=STATE_NOT_KEPT)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _store_turn(store: KernelStore, transaction: Transaction, ref: SessionRef, turn_id: str) -> Turn:
    """Number and insert the turn *turn_id*, or answer the row a rival start of the same id committed first."""
    key = (await resolve(store, transaction, [ref])).get(ref.scope)
    if key is None:
        raise not_found(SESSION_NOT_STORED, op="start_turn")
    sessions, turns = store.tables.sessions, store.tables.session_turns
    number = await store.next_number(transaction, sessions.c.turn_counter, sessions.c.session_key == key)
    started_at = store.now()
    row = {"session_key": key, "number": number, "turn_id": turn_id, "shell_state": None, "started_at": started_at}
    if await store.upsert_rows(transaction, turns, [row], key=("session_key", "turn_id"), update=()):
        return Turn(turn_id, number, started_at)
    theirs = select(turns.c.turn_id, turns.c.number, turns.c.started_at)
    return _turn(
        (await transaction.execute(theirs.where(turns.c.session_key == key, turns.c.turn_id == turn_id))).one()
    )


def _turn(row: Any) -> Turn:
    return Turn(row.turn_id, row.number, as_utc(row.started_at))
