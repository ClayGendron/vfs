"""A fork as the kernel stores it: a new session that holds its parent's turns below a cut.

A fork is made in several short commits around a row no call finds
until the last of them: a read, the making of a forming row, the copy
in chunks, and the opening.

    opened = await fork_session(store, parent, authority, "thread-8", None)

The forming row is written closed with its name kept, so a find, a
record and a listing pass it and a second making of the name is told
it is busy. Each chunk holds that row and the parent's, so a free of
either waits for the chunk and a rewind of the parent is wholly before
a chunk or wholly after it. No read waits for any of it. A fork that
stops before its opening frees the name itself, and the pass that ends
sessions reclaims what it copied.

People who were all in the parent get a whole copy: the turns with
their shell states, the row outside every turn, and every stamp below
the cut. Anyone else gets the turns alone, with no state and no stamp.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, NamedTuple

from sqlalchemy import select, update

from vfs.kernel_store.sessions import (
    OpenedSession,
    closing_refusal,
    locking,
    look,
    place,
    resolve,
    take_point,
)
from vfs.kernel_store.stamps import copy_stamps
from vfs.kernel_store.turns import SESSION_NOT_STORED, copy_turns
from vfs.result_errors import ErrorKind, classified
from vfs.session_ids import new_session_life, session_error
from vfs.session_records import FORK_CHUNK, SessionParent, SessionRef, audience_digest, not_found, unavailable
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from datetime import datetime
    from typing import Any

    from sqlalchemy import ColumnElement

    from vfs.authority import Authority
    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.session_records import SessionScope

NAME_HELD: Final = "the new owner already holds a session of that id; nothing was forked"
"""What a fork to a name its new owner holds is told. The id is not repeated."""

BEING_MADE: Final = "a session of that name is being made or removed; fork again"
"""What a fork to a name whose row is forming or closing is told."""

NO_SUCH_TURN: Final = "the session has no turn of that id; nothing was forked"
"""What a fork cut before a turn the parent does not have is told. The id is in the error's data."""

PEOPLE_CHANGED: Final = (
    "the session's people changed after this handle was made; make the handle again with fs.session and fork again"
)
"""What a fork is told when the parent's stored people are not the handle's, at its start or during the copy."""

REWOUND: Final = "the session was rewound while it was being forked; nothing was forked; fork again"
"""What a fork is told when a rewind removed a turn it had copied."""

ENDED_BEFORE_MADE: Final = "the fork was ended before it was made; fork again"
"""What a fork is told when its forming row was taken on and freed before its opening."""

_OP: Final = "fork"


# ---------------------------------------------------------------------------
# The fork
# ---------------------------------------------------------------------------


async def fork_session(
    store: KernelStore, parent: SessionRef, authority: Authority, id: str, before_turn: str | None
) -> OpenedSession:
    """Fork *parent*'s session to the name *id* of *authority*'s people; the fork's ref and its life.

    The turns below the cut are copied, each under its own id and
    number: the cut is the number of *before_turn*, or one more than the
    parent's counter. The fork's counter is the cut less one. People who
    were all in the parent are also given each turn's shell state, the
    row outside every turn and every stamp below the cut.

    What waits behind for the parent in this process is stored first.
    Then one read, one commit that makes the forming row, one commit of
    four statements for each :data:`~vfs.session_records.FORK_CHUNK`
    rows, and one commit that opens the row. No row comes into this
    process, and no statement grows with the session.

    Raises ``vfs.not_found`` for a parent that is not stored or a turn
    it does not have, ``vfs.exists`` for a name the new owner holds,
    ``vfs.conflict`` when the parent's people changed or it was rewound
    below what was copied, and ``vfs.unavailable`` for a name being made
    or removed. A fork that is refused, fails or is cancelled before
    its opening commits frees the name before it raises, and a session
    never opens holding part of a copy. An opening that committed and
    whose answer was lost leaves the fork standing, open and whole: a
    second call then answers ``vfs.exists`` and says it is the same fork.
    """
    people = authority.subject_names
    fork = _Fork(
        parent=parent,
        authority=authority,
        people=people,
        digest=audience_digest(people) if people else None,
        id=id,
        before_turn=before_turn,
        whole=set(people) <= set(parent.members),
        life=new_session_life(),
        made_at=store.now(),
    )
    await store.drain(parent.scope)
    await store.query(lambda transaction: _read(store, transaction, fork))
    attempt = _Attempt()
    try:
        made = await store.commit(lambda transaction: _make(store, transaction, fork, attempt))
    except BaseException:
        if attempt.scope is not None:
            scope = attempt.scope
            await store.record_after(
                lambda transaction: free_fork_by_life(store, transaction, scope, fork.life, fork.made_at)
            )
        raise
    try:
        await _copy(store, fork, made)
        await store.commit(lambda transaction: _open(store, transaction, fork, made))
    except BaseException:
        await store.record_after(lambda transaction: free_fork(store, transaction, made.key, fork.made_at))
        raise
    actor = str.__str__(authority.actor.sub)
    lineage = SessionParent(parent.owner_id, parent.id, before_turn, made.cut)
    return OpenedSession(SessionRef(made.owner_id, id, made.audience_key, people, actor, lineage), fork.life)


# ---------------------------------------------------------------------------
# What ends a fork before its opening
# ---------------------------------------------------------------------------


async def free_fork(store: KernelStore, transaction: Transaction, key: int, made_at: datetime) -> int:
    """Free the name of the forming row *key*, made at *made_at*; how many rows it changed, one or none.

    The row is left a marker, whose copied rows the pass that ends
    sessions reclaims. A row opened since, or opened and closed again by
    a removal, was closed later than *made_at* or not at all, and is
    left to whoever holds it.
    """
    sessions = store.tables.sessions
    forming = (sessions.c.session_key == key, sessions.c.id.is_not(None), sessions.c.removed_at <= made_at)
    freed = await transaction.execute(update(sessions).where(*forming).values(id=None))
    return freed.rowcount  # ty: ignore[missing-attribute]


async def free_fork_by_life(
    store: KernelStore, transaction: Transaction, scope: SessionScope, life: str, made_at: datetime
) -> int:
    """Free the name *scope* when its row is the forming row of *life*; how many rows it changed, one or none.

    It is the free of a making whose commit raised or was cancelled, so
    that the fork holds no key. A life is one making's alone, so the
    free never reaches a row another call made.
    """
    sessions = store.tables.sessions
    owner_id, id = scope
    forming = (
        sessions.c.owner_id == owner_id,
        sessions.c.id == id,
        sessions.c.life == life,
        sessions.c.removed_at <= made_at,
    )
    freed = await transaction.execute(update(sessions).where(*forming).values(id=None))
    return freed.rowcount  # ty: ignore[missing-attribute]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Fork:
    """What a fork was asked for and what it holds from before its first statement."""

    parent: SessionRef
    authority: Authority
    people: tuple[str, ...]
    digest: str | None
    id: str
    before_turn: str | None
    whole: bool
    life: str
    made_at: datetime


class _Source(NamedTuple):
    """The parent as one read found it: its key, its audience's stored digest, and the cut."""

    key: int
    digest: str | None
    cut: int


class _Made(NamedTuple):
    """The forming row, and the parent it is made from as the making read it."""

    key: int
    owner_id: str
    audience_key: int | None
    src: int
    digest: str | None
    cut: int


@dataclass(slots=True)
class _Attempt:
    """The name the making's last try wrote its row under, kept for a commit that raises."""

    scope: SessionScope | None = None


async def _read(store: KernelStore, transaction: Transaction, fork: _Fork) -> None:
    """The first read, under no lock: every refusal that needs no write is raised before any."""
    await _source(store, transaction, fork)
    _refuse_a_name_held(store, fork, await look(store, transaction, fork.people, fork.digest, fork.id))


async def _make(store: KernelStore, transaction: Transaction, fork: _Fork, attempt: _Attempt) -> _Made:
    """The making, under the point of the new people's set: the reads again, then the forming row."""
    attempt.scope = None
    await take_point(store, transaction, fork.digest)
    _refuse_a_name_held(store, fork, await look(store, transaction, fork.people, fork.digest, fork.id))
    source = await _source(store, transaction, fork)
    row = await place(
        store,
        transaction,
        fork.authority,
        fork.people,
        fork.digest,
        fork.id,
        life=fork.life,
        forming_at=fork.made_at,
        turn_counter=source.cut - 1,
        parent=SessionParent(fork.parent.owner_id, fork.parent.id, fork.before_turn, source.cut),
    )
    if row.life != fork.life:
        _refuse_a_name_held(store, fork, row)
    attempt.scope = (row.owner_id, fork.id)
    return _Made(row.session_key, row.owner_id, row.audience_key, *source)


async def _copy(store: KernelStore, fork: _Fork, made: _Made) -> None:
    """The copy: the turns, then for a whole copy the stamps, each chunk one commit."""

    async def turns(transaction: Transaction) -> int:
        return await copy_turns(store, transaction, made.src, made.key, made.cut, fork.whole, FORK_CHUNK)

    async def stamps(transaction: Transaction) -> int:
        return await copy_stamps(store, transaction, made.src, made.key, made.cut, FORK_CHUNK)

    for rows in (turns, stamps) if fork.whole else (turns,):
        # A chunk that copies fewer rows than it may is its table's last.
        copied = FORK_CHUNK
        while copied >= FORK_CHUNK:
            copied = await store.commit(lambda transaction, rows=rows: _chunk(store, transaction, fork, made, rows))


async def _chunk(
    store: KernelStore,
    transaction: Transaction,
    fork: _Fork,
    made: _Made,
    rows: Callable[[Transaction], Awaitable[int]],
) -> int:
    """One chunk: the forming row held, the parent taken, and at most a chunk of *rows* copied."""
    sessions = store.tables.sessions
    forming = select(sessions.c.session_key).where(*_forming(store, made.key))
    if (await transaction.execute(locking(store, forming, shared=True))).first() is None:
        raise unavailable(ENDED_BEFORE_MADE, retryable=True, op=_OP)
    await _take_the_parent(store, transaction, fork, made)
    return await rows(transaction)


async def _open(store: KernelStore, transaction: Transaction, fork: _Fork, made: _Made) -> None:
    """The opening: the copy is compared with the parent as it stands, and the forming row is made live."""
    sessions, turns, audiences = store.tables.sessions, store.tables.session_turns, store.tables.audiences
    await _take_the_parent(store, transaction, fork, made)
    # Turns alone are compared: a ground row the parent gains beside the copy is no rewind.
    top = select(turns.c.number).where(turns.c.number > NO_TURN).order_by(turns.c.number.desc()).limit(1)
    kept = top.where(turns.c.session_key == made.src, turns.c.number < made.cut)
    copied = top.where(turns.c.session_key == made.key)
    tops = (await transaction.execute(select(kept.scalar_subquery(), copied.scalar_subquery()))).one()
    if tops[0] != tops[1]:
        # A pass that freed the row has reclaimed what was copied: the fork was ended, and nothing was rewound.
        if (
            await transaction.execute(select(sessions.c.session_key).where(*_forming(store, made.key)))
        ).first() is None:
            raise unavailable(ENDED_BEFORE_MADE, retryable=True, op=_OP)
        raise session_error(classified(ErrorKind.conflict, detail=REWOUND), op=_OP)
    if fork.parent.audience_key is not None:
        stored = select(audiences.c.member_digest).where(audiences.c.audience_key == fork.parent.audience_key)
        if (await transaction.execute(stored)).scalar_one_or_none() != made.digest:
            raise session_error(classified(ErrorKind.conflict, detail=PEOPLE_CHANGED), op=_OP)
    opening = update(sessions).where(*_forming(store, made.key)).values(removed_at=None, last_used_at=store.now())
    if (await transaction.execute(opening)).rowcount == 0:  # ty: ignore[missing-attribute]
        raise unavailable(ENDED_BEFORE_MADE, retryable=True, op=_OP)


async def _source(store: KernelStore, transaction: Transaction, fork: _Fork) -> _Source:
    """The parent's key, its audience's stored digest and the cut; raises when the fork cannot be made from it."""
    sessions, turns, audiences = store.tables.sessions, store.tables.session_turns, store.tables.audiences
    parent = fork.parent
    live = (sessions.c.owner_id == parent.owner_id, sessions.c.id == parent.id, sessions.c.removed_at.is_(None))
    row = (await transaction.execute(select(sessions.c.session_key, sessions.c.turn_counter).where(*live))).first()
    if row is None:
        raise not_found(SESSION_NOT_STORED, op=_OP)
    digest: str | None = None
    if parent.audience_key is not None:
        stored = select(audiences.c.member_digest).where(audiences.c.audience_key == parent.audience_key)
        digest = (await transaction.execute(stored)).scalar_one_or_none()
        if digest != audience_digest(parent.members):
            raise session_error(classified(ErrorKind.conflict, detail=PEOPLE_CHANGED), op=_OP)
    if fork.before_turn is None:
        return _Source(row.session_key, digest, row.turn_counter + 1)
    named = select(turns.c.number).where(turns.c.session_key == row.session_key, turns.c.turn_id == fork.before_turn)
    cut = (await transaction.execute(named)).scalar_one_or_none()
    if cut is None:
        data = {"before_turn": fork.before_turn}
        raise session_error(classified(ErrorKind.not_found, detail=NO_SUCH_TURN, data=data), op=_OP)
    return _Source(row.session_key, digest, cut)


async def _take_the_parent(store: KernelStore, transaction: Transaction, fork: _Fork, made: _Made) -> None:
    """Take the parent as every writer of its records does; raises when it is no longer the session forked."""
    held = await resolve(store, transaction, [fork.parent])
    if held.get(fork.parent.scope) != made.src:
        raise not_found(SESSION_NOT_STORED, op=_OP)


def _refuse_a_name_held(store: KernelStore, fork: _Fork, row: Any | None) -> None:
    """Raise for the *row* the fork's name found: a session that stands, or one being made or removed."""
    if row is None:
        return
    if row.removed_at is not None:
        raise closing_refusal(store, row, BEING_MADE, op=_OP)
    data = {"owner_id": row.owner_id, "id": fork.id, "same_fork": _same_fork(fork, row)}
    raise session_error(classified(ErrorKind.exists, detail=NAME_HELD, data=data), op=_OP)


def _same_fork(fork: _Fork, row: Any) -> bool:
    """Whether the lineage of *row* names this parent and this cut's turn."""
    named = (row.parent_owner_id, row.parent_id, row.fork_before)
    return named == (fork.parent.owner_id, fork.parent.id, fork.before_turn)


def _forming(store: KernelStore, key: int) -> tuple[ColumnElement[bool], ...]:
    """The row *key* while it is forming: closed, with its name kept."""
    sessions = store.tables.sessions
    return (sessions.c.session_key == key, sessions.c.removed_at.is_not(None), sessions.c.id.is_not(None))
