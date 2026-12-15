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

from sqlalchemy import and_, delete, exists, insert, literal, null, or_, select, tuple_, update

from vfs.kernel_store.sessions import find, resolve
from vfs.kernel_store.store import as_utc
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.session_records import checked_turns_page, not_found
from vfs.turns import NO_TURN, Turn, TurnPage

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import ColumnElement

    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.models.kernel_rows import KernelTables
    from vfs.result_errors import ResultError
    from vfs.session_records import SessionRef

SESSION_NOT_STORED: Final = "the session is not stored: it was removed or it expired; make it again with fs.session"
"""What a start says of a session with no live row."""

STATE_NOT_KEPT: Final = "the shell's directory and variables were not kept: the session is not stored"
"""What a line's result is warned of when its session was removed before the line ended."""

STATE_TURN_REMOVED: Final = "the shell's directory and variables were not kept: a rewind removed this turn"
"""What a line's result is warned of when a rewind removed its turn before the line ended."""

TURN_REMOVED: Final = (
    "the turn this handle is in was removed by a rewind; nothing was changed; "
    "start the turn of the message being answered"
)
"""What a change is refused with when the handle it came through is in a turn a rewind removed."""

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


async def live_numbers(
    store: KernelStore, transaction: Transaction, pairs: Sequence[tuple[int, int]]
) -> set[tuple[int, int]]:
    """Those of *pairs*, each a session's key and a turn's number, that a row of ``vfs_session_turns`` holds.

    One probe of the table's key for each pair, in one statement for
    each chunk of pairs an engine takes. Number 0 is live with or
    without a row, so a caller sends no pair of it.
    """
    turns = store.tables.session_turns
    found: set[tuple[int, int]] = set()
    for chunk in store.key_chunks(pairs, width=2):
        read = select(turns.c.session_key, turns.c.number).where(tuple_(turns.c.session_key, turns.c.number).in_(chunk))
        found.update((row.session_key, row.number) for row in await transaction.execute(read))
    return found


async def find_in_turn(
    store: KernelStore, transaction: Transaction, ref: SessionRef, number: int
) -> tuple[int | None, bool]:
    """The key of *ref*'s session when it is live, and whether it holds a turn numbered *number*; no lock.

    One statement: a probe of the session's name and one of the turns'
    key. A session that is not stored answers ``(None, False)``.
    """
    sessions, turns = store.tables.sessions, store.tables.session_turns
    stored = exists().where(turns.c.session_key == sessions.c.session_key, turns.c.number == number)
    live = and_(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id, sessions.c.removed_at.is_(None))
    row = (await transaction.execute(select(sessions.c.session_key, stored.label("stored")).where(live))).first()
    return (None, False) if row is None else (row.session_key, bool(row.stored))


async def remove_turns_from(store: KernelStore, transaction: Transaction, session_key: int, number: int) -> int:
    """Delete the turns of the session *session_key* numbered *number* or more; return how many went.

    One statement over a range of the table's key, so only the rows
    removed are visited. The states those turns held go with them.
    """
    turns = store.tables.session_turns
    gone = delete(turns).where(turns.c.session_key == session_key, turns.c.number >= number)
    return (await transaction.execute(gone)).rowcount  # ty: ignore[missing-attribute]


async def copy_turns(
    store: KernelStore, transaction: Transaction, src: int, new: int, cut: int, whole: bool, limit: int
) -> int:
    """Copy at most *limit* more turns of the session *src* numbered below *cut* to the session *new*.

    Two statements: the highest number *new* holds, then one ``INSERT …
    SELECT`` of the rows above it in the order of their numbers, so no
    row comes into this process and a try run again copies no row twice.
    A turn keeps its id, its number and its start. A *whole* copy takes
    the row outside every turn and each row's shell state; any other
    copy takes neither. Returns how many rows were copied, which is
    fewer than *limit* when none is left.
    """
    turns = store.tables.session_turns
    last = select(turns.c.number).where(turns.c.session_key == new).order_by(turns.c.number.desc()).limit(1)
    after = (await transaction.execute(last)).scalar_one_or_none()
    if after is None:
        after = NO_TURN - 1 if whole else NO_TURN
    state = turns.c.shell_state if whole else null().label("shell_state")
    rows = (
        select(literal(new), turns.c.number, turns.c.turn_id, state, turns.c.started_at)
        .where(turns.c.session_key == src, turns.c.number > after, turns.c.number < cut)
        .order_by(turns.c.number)
        .limit(limit)
    )
    names = ["session_key", "number", "turn_id", "shell_state", "started_at"]
    # Not every driver counts the rows of an insert unless it is asked to.
    copy = insert(turns).from_select(names, rows).execution_options(preserve_rowcount=True)
    return (await transaction.execute(copy)).rowcount  # ty: ignore[missing-attribute]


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
) -> str | None:
    """Store *state* under the turn *number* of *ref*'s session; ``None``, or the words for why nothing was kept.

    A turn's state is an update of its row, so a turn whose row a rewind
    removed stores nothing and is not made again. Number 0 has no turn:
    its row is made the first time a state is kept there and replaced
    after. A session that is not stored keeps nothing.
    """
    key = (await resolve(store, transaction, [ref])).get(ref.scope)
    if key is None:
        return STATE_NOT_KEPT
    turns = store.tables.session_turns
    if number == NO_TURN:
        row = {"session_key": key, "number": NO_TURN, "turn_id": None, "shell_state": state, "started_at": store.now()}
        await store.upsert_rows(transaction, turns, [row], key=("session_key", "number"), update=("shell_state",))
        return None
    kept = update(turns).where(turns.c.session_key == key, turns.c.number == number)
    stored = (await transaction.execute(kept.values(shell_state=state))).rowcount  # ty: ignore[missing-attribute]
    return None if stored else STATE_TURN_REMOVED


async def line_state(store: KernelStore, ref: SessionRef, number: int) -> str | None:
    """What a line of *ref*'s session at the turn *number* starts from, in one read; ``None`` when nothing is kept.

    A store that cannot be reached raises :class:`~vfs.kernel_store.store.KernelStoreUnavailable`.
    """
    return await store.query(lambda transaction: read_shell_state(store, transaction, ref, number))


async def keep_line_state(store: KernelStore, ref: SessionRef, number: int, state: str) -> ResultError | None:
    """Store *state* as a line of *ref*'s session left it, before the line returns; ``None``, or one warning.

    The line has run, so nothing is raised. A store that cannot be
    written answers the warning of a record that was not written. A
    session that is no longer stored, and a turn a rewind removed, each
    answer one of ``vfs.not_found`` that says which.
    """
    lost: list[str | None] = []

    async def write(transaction: Transaction) -> None:
        lost[:] = [await write_shell_state(store, transaction, ref, number, state)]

    warning = await store.record_after(write)
    why = lost[0] if lost else None
    if warning is not None or why is None:
        return warning
    return classified(ErrorKind.not_found, severity=Severity.warning, detail=why)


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
