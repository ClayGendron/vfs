"""A session's row, its audience, and every statement that finds, makes, lists, removes or expires one.

A session is stored under its owner id and its id. :func:`open_session` finds it with one read, or
makes it in one transaction under its set's point, so two first calls of one set of people leave one
audience and one session. A handle holds a :class:`~vfs.session_records.SessionRef` and never the
row's key: a later record takes the key from :func:`resolve` in the transaction that writes it, so no
row is ever written under a dead key.

A row is live, then closing, then a marker, then gone. The close sets ``removed_at`` and keeps the
name, so nothing is made under the name while what it finds is ended. The free sets ``id`` to null
and names the close it follows. The reclaim deletes a marker's dependent rows, then the marker.
:func:`remove_session` runs those steps for one session, and :func:`end_sessions` runs them for every
session past its lifetime and for every row an earlier call left.

    opened = await open_session(store, authority, "thread-7", window=use_window(lifetime))
    keys = await store.commit(lambda transaction: resolve(store, transaction, [opened.ref]))
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, NamedTuple, TypeAlias

from sqlalchemy import and_, delete, insert, or_, select, tuple_, update

from vfs.authority import SYSTEM_NAME
from vfs.exceptions import VFSError
from vfs.kernel_store.behind import BehindKind
from vfs.kernel_store.destroy import DESTROY_CHUNK
from vfs.kernel_store.session_children import remove_stamps, remove_turns
from vfs.kernel_store.store import KernelStoreUnavailable, StaleSnapshot, as_utc
from vfs.results import ErrorKind, classified
from vfs.session_ids import new_session_life, session_error
from vfs.session_records import (
    AUDIENCE_END_CHUNK,
    SESSION_CLOSE_GRACE,
    SESSION_EXPIRY_CHUNK,
    AudienceChange,
    SessionInfo,
    SessionPage,
    SessionParent,
    SessionRef,
    audience_bound_refusal,
    audience_digest,
    audience_id,
    not_found,
    unavailable,
)
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
    from datetime import datetime, timedelta

    from sqlalchemy import Select, Table

    from vfs.authority import Authority
    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.session_records import EndingByLife, EndingByName, SessionScope

AUDIENCE_POINT: Final = "vfs.audience:"
"""How the name of a set's serialization point begins; the set digest follows."""

SessionChild: TypeAlias = "Callable[[KernelStore, Transaction, int, int], Awaitable[int]]"
"""Deletes at most its limit of one session's dependent rows, by the session's key, and says how many."""

SESSION_CHILDREN: tuple[SessionChild, ...] = (remove_stamps, remove_turns)
"""The reclaim's order: the rows that name other rows of a session first, and the marker after them all."""

_log: Final = logging.getLogger(__name__)

# Where a transaction keeps the keys it resolved, for the rest of its try.
_RESOLVED: Final = "vfs.sessions"
_FOUND: Final = "vfs.sessions.found"

_BEING_REMOVED: Final = "the session is being made or removed; call fs.session again"
_STUCK: Final = (
    "the session's making or removal could not finish; the system's fs.remove_session(owner, id) ends it or raises why"
)
_BUSY: Final = "the session is being made or removed by another call or by fs.destroy(); call again"
_NAME_NOT_ENDED: Final = "the session is removed and what its name holds is not yet ended; fs.destroy() ends it"
_LIFE_NOT_ENDED: Final = "the session is removed and its rows are not yet reclaimed; fs.destroy() reclaims them"
_AUDIENCE_GONE: Final = "the audience is not stored: its last session was removed"
_COULD_NOT_FINISH: Final = "an ending could not finish"
_LEFT_CLOSING: Final = "sessions left closing because an ending could not finish: "
_MARKERS_KEPT: Final = "%d markers kept because an ending by life could not finish"
# The four columns that name a fork's parent and its cut, in the order of a ``SessionParent``'s fields.
_LINEAGE: Final = ("parent_owner_id", "parent_id", "fork_before", "fork_number")


class OpenedSession(NamedTuple):
    """A session found or made: what its handle holds, and the life of its row."""

    ref: SessionRef
    life: str


class MarkersAnswered(NamedTuple):
    """What one call of :func:`reclaim_markers` settled of the keys it was handed."""

    reclaimed: frozenset[int]
    """Markers whose every dependent row is gone, and keys whose row is gone."""
    not_markers: frozenset[int]
    """Keys whose row stands and is no marker; nothing of them was deleted."""


@dataclass(frozen=True, slots=True)
class SessionEndings:
    """What ends the things a session keeps outside its own row, in the order the kernel registered them."""

    by_name: Sequence[EndingByName] = ()
    by_life: Sequence[EndingByLife] = ()
    behind: Sequence[BehindKind] = ()
    """Each kind a session's rows are written behind as; a removal discards its session's waiting rows."""


@dataclass(slots=True)
class EndReport:
    """What one pass of :func:`end_sessions` left: the rows still closing, the markers kept, and why."""

    closing: list[SessionScope] = field(default_factory=list)
    markers_kept: int = 0
    first_failure: str | None = None

    @property
    def left(self) -> int:
        """The sessions past their lifetime or removed that the pass did not end."""
        return len(self.closing) + self.markers_kept

    def note(self, failure: str) -> None:
        """Keep *failure* as the pass's first, when it is."""
        if self.first_failure is None:
            self.first_failure = failure


# ---------------------------------------------------------------------------
# Find or make
# ---------------------------------------------------------------------------


async def open_session(store: KernelStore, authority: Authority, id: str, *, window: timedelta) -> OpenedSession:
    """Find the session *id* of *authority*'s people, or make it, and return its ref and its life.

    A session that is there is one read, or two for one principal whose
    session belongs to an audience that shrank to it, and writes nothing.
    One found whose last use is older than *window* has a touch put
    behind. A session that is not there is made in one ``commit`` under
    its set's point: the read again, the oldest audience of the set or a
    new one with a row for each member, and the session's row. A row that
    is closing refuses the call with ``vfs.unavailable``, retryable until
    it has been closing longer than the grace.
    """
    people = authority.subject_names
    digest = audience_digest(people) if people else None
    found = await store.query(lambda transaction: look(store, transaction, people, digest, id))
    if found is None:
        found = await store.commit(lambda transaction: _make(store, transaction, authority, people, digest, id))
    if found.removed_at is not None:
        raise closing_refusal(store, found, _BEING_REMOVED)
    actor = str.__str__(authority.actor.sub)
    ref = SessionRef(found.owner_id, id, found.audience_key, people, actor, parent_of(found))
    if as_utc(found.last_used_at) <= store.now() - window:
        store.put_behind(SESSION_TOUCH, [{"session_key": found.session_key, "window": window}], scope=ref.scope)
    return OpenedSession(ref, found.life)


async def write_touches(store: KernelStore, transaction: Transaction, rows: Sequence[Mapping[str, object]]) -> None:
    """Move ``last_used_at`` of the sessions *rows* name that are live and were last used a window ago."""
    sessions = store.tables.sessions
    now = store.now()
    by_window: dict[Any, list[Any]] = {}
    for row in rows:
        by_window.setdefault(row["window"], []).append(row["session_key"])
    for window, keys in by_window.items():
        for chunk in store.key_chunks(keys):
            due = and_(
                sessions.c.session_key.in_(chunk),
                sessions.c.removed_at.is_(None),
                sessions.c.last_used_at <= now - window,
            )
            await transaction.execute(update(sessions).where(due).values(last_used_at=now))


SESSION_TOUCH: Final = BehindKind(name="session_touch", write=write_touches, key=("session_key",))
"""A session's use, written behind at most once a window; a touch that is lost is sent by the next call."""


# ---------------------------------------------------------------------------
# A making, for a find-or-make and for a fork
# ---------------------------------------------------------------------------


def parent_of(row: Any) -> SessionParent | None:
    """Where the session of *row* was forked from, read from the row's four lineage columns."""
    if row.parent_id is None:
        return None
    return SessionParent(row.parent_owner_id, row.parent_id, row.fork_before, row.fork_number)


def closing_refusal(store: KernelStore, row: Any, busy: str, *, op: str = "session") -> Exception:
    """What a call is raised for the forming or closing *row* its name found: *busy*, or stuck past the grace.

    A row closed for no longer than the grace is being made or removed
    by another call, and the refusal is retryable. One closed for longer
    is answered with the words that name the system's removal.
    """
    stuck = as_utc(row.removed_at) <= store.now() - SESSION_CLOSE_GRACE
    return unavailable(_STUCK if stuck else busy, retryable=not stuck, op=op)


def locking(store: KernelStore, statement: Select[Any], *, shared: bool = False) -> Select[Any]:
    """*statement* with its rows locked to the transaction's end on Postgres, and as it is where one writer runs.

    A *shared* lock is ``FOR KEY SHARE``: it waits for no other reader, and a change of the row's key waits for it.
    """
    if store.dialect_name != "postgresql":
        return statement
    return statement.with_for_update(read=shared, key_share=shared)  # pragma: no cover - the Postgres leg runs it


async def take_point(store: KernelStore, transaction: Transaction, digest: str | None) -> None:
    """Take the point of the set whose digest is *digest*, as a making's first statement; the system has none."""
    if digest is not None:
        await store.serialize_on(transaction, AUDIENCE_POINT + digest)


async def look(
    store: KernelStore, transaction: Transaction, people: tuple[str, ...], digest: str | None, id: str
) -> Any | None:
    """The row of the session *id* of *people*, live, forming or closing.

    It is read by its one owner, then by the oldest audience of the set
    that holds the id.
    """
    sessions, audiences = store.tables.sessions, store.tables.audiences
    columns = _row_columns(sessions)
    if len(people) <= 1:
        owner = people[0] if people else SYSTEM_NAME
        own = select(*columns).where(sessions.c.owner_id == owner, sessions.c.id == id)
        row = await _first(transaction, own)
        if row is not None or not people:
            return row
    held = audiences.join(sessions, and_(sessions.c.audience_key == audiences.c.audience_key, sessions.c.id == id))
    oldest = select(*columns).select_from(held).where(audiences.c.member_digest == digest)
    return await _first(transaction, oldest.order_by(audiences.c.audience_key).limit(1))


async def place(
    store: KernelStore,
    transaction: Transaction,
    authority: Authority,
    people: tuple[str, ...],
    digest: str | None,
    id: str,
    *,
    life: str,
    forming_at: datetime | None = None,
    turn_counter: int = NO_TURN,
    parent: SessionParent | None = None,
) -> Any:
    """Write the audience when the set has none, and the session's row; the row that stands under the name after.

    It runs under the set's point, after a read found no row of the
    name. The insert does nothing where a rival's row stands, so the row
    read back is this making's only when its life is *life*. A row
    written with *forming_at* is closed at that time with its name kept,
    so no call finds it as a session until it is opened.
    """
    sessions, audiences, members = store.tables.sessions, store.tables.audiences, store.tables.audience_members
    now = forming_at or store.now()
    audience_key: int | None = None
    if len(people) <= 1:
        owner = people[0] if people else SYSTEM_NAME
    else:
        oldest = select(audiences.c.audience_key).where(audiences.c.member_digest == digest)
        audience_key = (
            await transaction.execute(oldest.order_by(audiences.c.audience_key).limit(1))
        ).scalar_one_or_none()
        if audience_key is None:
            made = insert(audiences).values(member_digest=digest, created_at=now).returning(audiences.c.audience_key)
            audience_key = (await transaction.execute(made)).scalar_one()
            rows = [{"audience_key": audience_key, "principal_id": person} for person in people]
            await store.insert_rows(transaction, members, rows)
        owner = audience_id(audience_key)
    row = {
        "owner_id": owner,
        "audience_key": audience_key,
        "id": id,
        "actor": str.__str__(authority.actor.sub),
        "created_at": now,
        "last_used_at": now,
        "removed_at": forming_at,
        "life": life,
        "turn_counter": turn_counter,
        **dict(zip(_LINEAGE, _lineage(parent), strict=True)),
    }
    await store.upsert_rows(transaction, sessions, [row], key=("owner_id", "id"), update=())
    written = select(*_row_columns(sessions)).where(sessions.c.owner_id == owner, sessions.c.id == id)
    return (await transaction.execute(written)).one()


# ---------------------------------------------------------------------------
# A session's key, for a record
# ---------------------------------------------------------------------------


async def resolve(store: KernelStore, transaction: Transaction, refs: Iterable[SessionRef]) -> dict[SessionScope, int]:
    """The key of each of *refs* whose session is live, read in a writer transaction; a ref with none is left out.

    On Postgres the rows are held ``FOR KEY SHARE`` to the transaction's
    end, so the free of a removed session waits for every transaction
    that resolved it, and the reclaim that follows removes what they
    wrote. What is found is kept on the transaction for the rest of its try.
    """
    held = _known(transaction, held=True)
    scopes = [ref.scope for ref in refs]
    await _read_keys(store, transaction, sorted(set(scopes) - held.keys()), lock=True)
    return {scope: held[scope] for scope in scopes if scope in held}


async def find(store: KernelStore, transaction: Transaction, ref: SessionRef) -> int | None:
    """The key of *ref*'s session when it is live, read with no lock; safe inside a ``query``.

    A key found here is kept apart from the keys :func:`resolve` holds,
    so a later ``resolve`` in the same transaction still sends its
    locking read.
    """
    held = _known(transaction, held=True)
    if ref.scope in held:
        return held[ref.scope]
    found = _known(transaction, held=False)
    if ref.scope not in found:
        await _read_keys(store, transaction, [ref.scope], lock=False)
    return found.get(ref.scope)


async def life_of(store: KernelStore, transaction: Transaction, scope: SessionScope) -> str | None:
    """The life of the session that stands under the name *scope*, or ``None`` when none is stored."""
    sessions = store.tables.sessions
    owner_id, id = scope
    standing = and_(sessions.c.owner_id == owner_id, sessions.c.id == id, sessions.c.removed_at.is_(None))
    return (await transaction.execute(select(sessions.c.life).where(standing))).scalar_one_or_none()


async def live_lives(
    store: KernelStore, transaction: Transaction, scopes: Sequence[SessionScope]
) -> dict[SessionScope, str]:
    """The life of each live session among *scopes*, read with no lock; safe inside a ``query``.

    A closing row and a marker are not answered, so a life answered is
    the life of a session that stands under the name now.
    """
    sessions = store.tables.sessions
    lives: dict[SessionScope, str] = {}
    for chunk in store.key_chunks(sorted(set(scopes)), width=2):
        named = and_(tuple_(sessions.c.owner_id, sessions.c.id).in_(chunk), sessions.c.removed_at.is_(None))
        read = select(sessions.c.owner_id, sessions.c.id, sessions.c.life).where(named)
        lives.update({(row.owner_id, row.id): row.life for row in await transaction.execute(read)})
    return lives


# ---------------------------------------------------------------------------
# A change of an audience's members
# ---------------------------------------------------------------------------


async def change_audience(
    store: KernelStore,
    ref: SessionRef,
    *,
    add: Sequence[str] = (),
    remove: Sequence[str] = (),
    whole: Sequence[str] | None = None,
) -> AudienceChange:
    """Add and remove members of the recorded audience *ref* names, or make its members *whole*.

    The audience's digest and members are read with no lock, and the
    new set is worked out from the stored members, never from the
    handle's. A change that differs in nothing writes nothing and takes
    no writer. Otherwise, in one ``commit``, the members are read again,
    the points of both sets are taken, in the order of their names, the
    audience is read again, and the try starts over when its digest
    moved. A change that would leave two audiences of one set each
    holding a session of one id is refused with ``vfs.exists``.
    """
    key = ref.audience_key
    assert key is not None, "the caller refused a session with no recorded audience"
    audiences, members = store.tables.audiences, store.tables.audience_members

    def planned(now: set[str]) -> tuple[set[str], tuple[str, ...], tuple[str, ...]]:
        then = (now | set(add)) - set(remove) if whole is None else set(whole)
        return then, tuple(sorted(then - now)), tuple(sorted(now - then))

    async def change(transaction: Transaction) -> AudienceChange:
        stored = await _audience(store, transaction, key)
        if stored is None:
            raise not_found(_AUDIENCE_GONE, op="audience")
        digest, now = stored
        then, added, removed = planned(now)
        if not added and not removed:
            return AudienceChange(ref.owner_id, tuple(sorted(now)), (), ())
        audience_bound_refusal(len(then))
        new_digest = audience_digest(then)
        for name in sorted({AUDIENCE_POINT + digest, AUDIENCE_POINT + new_digest}):
            await store.serialize_on(transaction, name)
        again = await _audience(store, transaction, key)
        if again is None:
            raise not_found(_AUDIENCE_GONE, op="audience")
        if again[0] != digest:
            raise StaleSnapshot("an audience's members changed before its points were taken")
        await _refuse_a_twin(store, transaction, key, then, new_digest)
        if removed:
            gone = and_(members.c.audience_key == key, members.c.principal_id.in_(removed))
            await transaction.execute(delete(members).where(gone))
        if added:
            rows = [{"audience_key": key, "principal_id": member} for member in added]
            await store.insert_rows(transaction, members, rows)
        moved = update(audiences).where(audiences.c.audience_key == key).values(member_digest=new_digest)
        await transaction.execute(moved)
        return AudienceChange(ref.owner_id, tuple(sorted(then)), added, removed)

    first = await store.query(lambda transaction: _audience(store, transaction, key))
    if first is None:
        raise not_found(_AUDIENCE_GONE, op="audience")
    _then, adding, removing = planned(first[1])
    if not adding and not removing:
        return AudienceChange(ref.owner_id, tuple(sorted(first[1])), (), ())
    return await store.commit(change)


# ---------------------------------------------------------------------------
# A listing
# ---------------------------------------------------------------------------


async def sessions_page(
    store: KernelStore,
    *,
    owner: str | None,
    subject: str | None,
    after: int,
    limit: int,
    lifetime: timedelta | None,
) -> SessionPage:
    """One page of live sessions past the key *after*, in the key's order: all, one owner's, or one person's.

    A person's page merges two reads by key: the sessions the person owns
    alone, and the sessions of every audience the person is a member of
    now. A page costs one statement more, for the members of its audiences.
    """
    sessions, members = store.tables.sessions, store.tables.audience_members
    columns = (
        sessions.c.session_key,
        sessions.c.owner_id,
        sessions.c.audience_key,
        sessions.c.id,
        sessions.c.actor,
        sessions.c.created_at,
        sessions.c.last_used_at,
        *(sessions.c[name] for name in _LINEAGE),
    )
    live = and_(sessions.c.removed_at.is_(None), sessions.c.session_key > after)

    def paged(statement: Select[Any]) -> Select[Any]:
        return statement.where(live).order_by(sessions.c.session_key).limit(limit + 1)

    async def read(transaction: Transaction) -> tuple[list[Any], dict[int, list[str]]]:
        if subject is None:
            statement = select(*columns)
            if owner is not None:
                statement = statement.where(sessions.c.owner_id == owner)
            rows = list(await transaction.execute(paged(statement)))
        else:
            own = paged(select(*columns).where(sessions.c.owner_id == subject))
            joined = members.join(sessions, sessions.c.audience_key == members.c.audience_key)
            shared = paged(select(*columns).select_from(joined).where(members.c.principal_id == subject))
            both = [*await transaction.execute(own), *await transaction.execute(shared)]
            rows = sorted(both, key=lambda row: row.session_key)[: limit + 1]
        page = rows[:limit]
        people: dict[int, list[str]] = {}
        keys = sorted({row.audience_key for row in page if row.audience_key is not None})
        for chunk in store.key_chunks(keys):
            named = select(members.c.audience_key, members.c.principal_id).where(members.c.audience_key.in_(chunk))
            for row in await transaction.execute(named):
                people.setdefault(row.audience_key, []).append(row.principal_id)
        return rows, people

    rows, people = await store.query(read)
    page = rows[:limit]
    infos = tuple(_info(row, people, lifetime) for row in page)
    return SessionPage(rows=infos, next_after=str(page[-1].session_key) if len(rows) > limit else None)


# ---------------------------------------------------------------------------
# A removal
# ---------------------------------------------------------------------------


async def remove_session(store: KernelStore, owner: str, id: str, *, endings: SessionEndings) -> bool:
    """Remove the session *id* of *owner* for good; ``False`` when no session holds the name.

    The read, then the close by the key read, the endings by name while
    the row is closing, the free, the reclaim of the marker's dependent
    rows, the endings by life, the delete of the marker, and the end of
    its audience when it held the last session. A row another call or the
    pass is removing raises ``vfs.unavailable``, retryable, unless it was
    left closing longer than the grace, when this call takes it on. A
    step that fails after the close raises, and the pass finishes it.
    """
    sessions = store.tables.sessions
    named = and_(sessions.c.owner_id == owner, sessions.c.id == id)
    columns = (sessions.c.session_key, sessions.c.life, sessions.c.audience_key, sessions.c.removed_at)
    row = await store.query(lambda transaction: _first(transaction, select(*columns).where(named)))
    if row is None:
        return False
    key: int = row.session_key
    closed_by = store.now()
    live = and_(sessions.c.session_key == key, sessions.c.removed_at.is_(None))
    closed = await store.commit(lambda t: _changed(t, update(sessions).where(live).values(removed_at=closed_by)))
    if not closed:
        standing = await _state(store, key)
        if standing is None:
            return False
        closed_by = store.now() - SESSION_CLOSE_GRACE
        left_by_a_stopped_call = standing.id is not None and standing.removed_at is not None
        if not left_by_a_stopped_call or as_utc(standing.removed_at) > closed_by:
            raise _busy()
    for kind in endings.behind:
        store.discard_behind(kind, scope=(owner, id))
    stage = _NAME_NOT_ENDED
    try:
        await _end_or_raise(endings.by_name, (owner, id), _NAME_NOT_ENDED)
        closing = and_(sessions.c.session_key == key, sessions.c.id.is_not(None), sessions.c.removed_at <= closed_by)
        freed = await store.commit(lambda t: _changed(t, update(sessions).where(closing).values(id=None)))
        if not freed:
            standing = await _state(store, key)
            if standing is not None and standing.id is not None:
                raise _busy()
        stage = _LIFE_NOT_ENDED
        while True:
            answered = await store.commit(lambda t: reclaim_markers(store, t, [key], DESTROY_CHUNK))
            if key in answered.not_markers:
                raise _busy()
            if key in answered.reclaimed:
                break
        await _end_or_raise(endings.by_life, row.life, _LIFE_NOT_ENDED)
        audience_keys = [] if row.audience_key is None else [row.audience_key]
        await store.commit(lambda t: _delete_markers(store, t, [key], audience_keys))
        if audience_keys:
            await store.commit(lambda t: audiences_ended(store, t, audience_keys))
    except KernelStoreUnavailable as failure:
        # The close is committed: the session is gone, and the pass finishes what this call could not.
        error = classified(ErrorKind.unavailable, detail=f"{stage}: {failure}")
        raise session_error(error, op="remove_session") from failure
    return True


# ---------------------------------------------------------------------------
# The pass: the expiry, the reclaim, and the end of an audience
# ---------------------------------------------------------------------------


async def end_sessions(
    store: KernelStore, *, lifetime: timedelta | None, endings: SessionEndings, expire: bool = True
) -> EndReport:
    """One pass: close and free what is past *lifetime*, reclaim every marker, and end each audience left empty.

    The expiry runs only with a *lifetime* and only when *expire*, which
    is false when the rows written behind could not be stored first. An
    ending that raises :class:`~vfs.exceptions.VFSError` is counted as
    answering everything it was handed, and the pass goes on past it. A
    store failure stops the pass and is raised. The pass logs one
    ``WARNING`` when it leaves a row closing or keeps a marker. A pass
    that finds nothing to end sends reads alone and takes no writer.
    """
    report = EndReport()
    if expire and lifetime is not None:
        await _expire(store, store.now() - lifetime, endings, report)
    await _reclaim(store, endings, report)
    audiences = store.tables.audiences
    flagged = select(audiences.c.audience_key).where(audiences.c.check_at.is_not(None)).limit(1)
    while await store.query(lambda transaction: _first(transaction, flagged)) is not None:
        await store.commit(lambda transaction: audiences_ended(store, transaction))
    _warn(report)
    return report


async def reclaim_markers(
    store: KernelStore, transaction: Transaction, keys: Sequence[int], limit: int
) -> MarkersAnswered:
    """Delete at most *limit* dependent rows of the markers among *keys*, and answer the keys it settled.

    The markers are read first, ``FOR UPDATE`` on Postgres, so two
    reclaimers of one marker take turns. A key with no row is answered as
    reclaimed. A key whose row stands and is no marker is answered so,
    and nothing of it is deleted. A marker is answered as reclaimed when
    every function of :data:`SESSION_CHILDREN` returned fewer rows than it
    was asked for. Each call deletes a row or answers a key.
    """
    sessions = store.tables.sessions
    markers: list[int] = []
    for chunk in store.key_chunks(sorted(keys)):
        marker = and_(sessions.c.session_key.in_(chunk), sessions.c.id.is_(None), sessions.c.removed_at.is_not(None))
        read = select(sessions.c.session_key).where(marker).order_by(sessions.c.session_key)
        markers.extend((await transaction.execute(locking(store, read))).scalars())
    missing = sorted(set(keys) - set(markers))
    standing: set[int] = set()
    for chunk in store.key_chunks(missing):
        read = select(sessions.c.session_key).where(sessions.c.session_key.in_(chunk))
        standing.update((await transaction.execute(read)).scalars())
    reclaimed = set(missing) - standing
    left = limit
    for key in markers:
        emptied = left > 0
        for child in SESSION_CHILDREN if emptied else ():
            removed = await child(store, transaction, key, left)
            emptied = removed < left
            left -= removed
            if not emptied:
                break
        if not emptied:
            break
        reclaimed.add(key)
    return MarkersAnswered(frozenset(reclaimed), frozenset(standing))


async def audiences_ended(store: KernelStore, transaction: Transaction, keys: Sequence[int] | None = None) -> int:
    """End each of at most a chunk of flagged audiences that holds no session, and keep the others; the count read.

    With *keys* it settles those audiences, flagged or not. The points
    of the audiences' sets are taken before any write, in the order of
    their names, and the audiences are read again, ``FOR UPDATE`` on
    Postgres: one whose row is gone is left out, and one whose digest
    moved starts the try over. An audience with no row of a session,
    live, closing or marker, loses its members and its row. Any other has
    its flag cleared. It runs in a ``commit`` at READ COMMITTED, so the
    read after a point sees what the point's last holder committed.
    """
    audiences, members, sessions = store.tables.audiences, store.tables.audience_members, store.tables.sessions
    columns = (audiences.c.audience_key, audiences.c.member_digest)
    if keys is None:
        flagged = select(*columns).where(audiences.c.check_at.is_not(None))
        read = flagged.order_by(audiences.c.check_at, audiences.c.audience_key).limit(AUDIENCE_END_CHUNK)
    else:
        read = select(*columns).where(audiences.c.audience_key.in_(keys))
    first = {row.audience_key: row.member_digest for row in await transaction.execute(read)}
    if not first:
        return 0
    for name in sorted({AUDIENCE_POINT + digest for digest in first.values()}):
        await store.serialize_on(transaction, name)
    again = select(*columns).where(audiences.c.audience_key.in_(sorted(first))).order_by(audiences.c.audience_key)
    for row in list(await transaction.execute(locking(store, again))):
        key = row.audience_key
        if row.member_digest != first[key]:
            raise StaleSnapshot("an audience's members changed before its point was taken")
        holds = select(sessions.c.session_key).where(sessions.c.audience_key == key).limit(1)
        if (await transaction.execute(holds)).first() is None:
            await transaction.execute(delete(members).where(members.c.audience_key == key))
            await transaction.execute(delete(audiences).where(audiences.c.audience_key == key))
        else:
            await transaction.execute(update(audiences).where(audiences.c.audience_key == key).values(check_at=None))
    return len(first)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _lineage(parent: SessionParent | None) -> tuple[object, ...]:
    """The values of a row's four lineage columns: a parent's fields in the columns' order, or four nulls."""
    if parent is None:
        return (None,) * len(_LINEAGE)
    return (parent.owner_id, parent.id, parent.before_turn, parent.number)


def _row_columns(sessions: Table) -> tuple[Any, ...]:
    """What a find or a making reads of a session's row: its key, its owner, its state, its life and its lineage."""
    return (
        sessions.c.session_key,
        sessions.c.owner_id,
        sessions.c.audience_key,
        sessions.c.last_used_at,
        sessions.c.removed_at,
        sessions.c.life,
        *(sessions.c[name] for name in _LINEAGE),
    )


async def _make(
    store: KernelStore,
    transaction: Transaction,
    authority: Authority,
    people: tuple[str, ...],
    digest: str | None,
    id: str,
) -> Any:
    """Under the set's point: the read again, then the audience when the set has none, and the session's row."""
    await take_point(store, transaction, digest)
    found = await look(store, transaction, people, digest, id)
    if found is not None:
        return found
    return await place(store, transaction, authority, people, digest, id, life=new_session_life())


def _known(transaction: Transaction, *, held: bool) -> dict[SessionScope, int]:
    """The keys the transaction read: those it holds by a locking read, or those it found with no lock."""
    return transaction.info.setdefault(_RESOLVED if held else _FOUND, {})


async def _read_keys(
    store: KernelStore, transaction: Transaction, scopes: Sequence[SessionScope], *, lock: bool
) -> None:
    """Read the keys of the live sessions among *scopes* into what the transaction knows."""
    sessions = store.tables.sessions
    known = _known(transaction, held=lock)
    for chunk in store.key_chunks(scopes, width=2):
        named = and_(tuple_(sessions.c.owner_id, sessions.c.id).in_(chunk), sessions.c.removed_at.is_(None))
        read = select(sessions.c.session_key, sessions.c.owner_id, sessions.c.id).where(named)
        for row in await transaction.execute(locking(store, read, shared=True) if lock else read):
            known[(row.owner_id, row.id)] = row.session_key


async def _audience(store: KernelStore, transaction: Transaction, key: int) -> tuple[str, set[str]] | None:
    """The digest and the members of the audience *key* as stored, or ``None`` when its row is gone."""
    audiences, members = store.tables.audiences, store.tables.audience_members
    read = select(audiences.c.member_digest).where(audiences.c.audience_key == key)
    digest = (await transaction.execute(read)).scalar_one_or_none()
    if digest is None:
        return None
    named = select(members.c.principal_id).where(members.c.audience_key == key)
    return digest, set((await transaction.execute(named)).scalars())


async def _refuse_a_twin(
    store: KernelStore, transaction: Transaction, key: int, then: set[str], new_digest: str
) -> None:
    """Refuse a change that would leave two audiences of one set each holding a session of one id."""
    sessions, audiences = store.tables.sessions, store.tables.audiences
    mine, other = sessions.alias("mine"), sessions.alias("other")
    twins = select(audiences.c.audience_key).where(
        audiences.c.member_digest == new_digest, audiences.c.audience_key != key
    )
    shared = and_(other.c.id == mine.c.id, other.c.audience_key.in_(twins))
    held = select(mine.c.id, other.c.owner_id).select_from(mine.join(other, shared))
    row = await _first(transaction, held.where(mine.c.audience_key == key).limit(1))
    if row is None and len(then) == 1:
        (person,) = then
        own = and_(other.c.owner_id == person, other.c.id == mine.c.id)
        held = select(mine.c.id, other.c.owner_id).select_from(mine.join(other, own))
        row = await _first(transaction, held.where(mine.c.audience_key == key).limit(1))
    if row is not None:
        detail = f"{row.owner_id} has the same members and also holds {row.id}"
        raise session_error(classified(ErrorKind.exists, detail=detail), op="audience")


def _info(row: Any, people: Mapping[int, list[str]], lifetime: timedelta | None) -> SessionInfo:
    if row.audience_key is not None:
        members = tuple(sorted(people.get(row.audience_key, ())))
    else:
        members = () if row.owner_id == SYSTEM_NAME else (row.owner_id,)
    last_used_at = as_utc(row.last_used_at)
    return SessionInfo(
        owner_id=row.owner_id,
        id=row.id,
        actor=row.actor,
        members=members,
        created_at=as_utc(row.created_at),
        last_used_at=last_used_at,
        expires_at=None if lifetime is None else last_used_at + lifetime,
        parent=parent_of(row),
    )


async def _first(transaction: Transaction, statement: Any) -> Any | None:
    return (await transaction.execute(statement)).first()


async def _changed(transaction: Transaction, statement: Any) -> int:
    """Send *statement* and return the rows it changed, read before the cursor closes."""
    counted = statement.execution_options(preserve_rowcount=True)
    return (await transaction.execute(counted)).rowcount  # ty: ignore[missing-attribute]


async def _state(store: KernelStore, key: int) -> Any | None:
    """The id and the close of the row *key*, read by its key, or ``None`` when the row is gone."""
    sessions = store.tables.sessions
    read = select(sessions.c.id, sessions.c.removed_at).where(sessions.c.session_key == key)
    return await store.query(lambda transaction: _first(transaction, read))


def _busy() -> Exception:
    return unavailable(_BUSY, retryable=True, op="remove_session")


async def _end_or_raise(endings: Sequence[Callable[[Any], Awaitable[frozenset[Any]]]], what: Any, detail: str) -> None:
    """Run each of *endings* with the one name or life *what*; raise when one could not end it."""
    for ending in endings:
        try:
            not_ended = await ending([what])
        except VFSError as failure:
            error = classified(ErrorKind.unavailable, detail=f"{detail}: {failure}")
            raise session_error(error, op="remove_session") from failure
        if not_ended:
            raise session_error(classified(ErrorKind.unavailable, detail=detail), op="remove_session")


async def _run_endings(
    endings: Sequence[Callable[[Any], Awaitable[frozenset[Any]]]], handed: Sequence[Any], report: EndReport
) -> set[Any]:
    """Run each of *endings* with what is left of *handed*, and return what any of them could not end."""
    not_ended: set[Any] = set()
    for ending in endings:
        left = [item for item in handed if item not in not_ended]
        if not left:
            break
        try:
            answered = await ending(left)
        except KernelStoreUnavailable:
            raise
        except VFSError as failure:
            report.note(str(failure))
            not_ended.update(left)
        else:
            if answered:
                report.note(_COULD_NOT_FINISH)
            not_ended.update(answered)
    return not_ended


async def _expire(store: KernelStore, cutoff: datetime, endings: SessionEndings, report: EndReport) -> None:
    """Close, end and free the live rows last used at or before *cutoff*, oldest first, a round at a time."""
    sessions = store.tables.sessions
    past = and_(sessions.c.removed_at.is_(None), sessions.c.last_used_at <= cutoff)
    order = (sessions.c.last_used_at, sessions.c.session_key)
    after: tuple[datetime, int] | None = None
    while True:
        read = select(sessions.c.session_key, sessions.c.last_used_at).where(past)
        if after is not None:
            read = read.where(tuple_(*order) > tuple_(*after))
        read = read.order_by(*order).limit(SESSION_EXPIRY_CHUNK)
        rows = await store.query(lambda transaction, read=read: _all(transaction, read))
        if not rows:
            return
        now = store.now()
        keys = [row.session_key for row in rows]

        async def close(transaction: Transaction, keys: list[int] = keys, now: datetime = now) -> list[Any]:
            closed: list[Any] = []
            for chunk in store.key_chunks(keys):
                due = and_(past, sessions.c.session_key.in_(chunk))
                statement = update(sessions).where(due).values(removed_at=now)
                returning = statement.returning(sessions.c.session_key, sessions.c.owner_id, sessions.c.id)
                closed.extend(await transaction.execute(returning))
            return closed

        closed = await store.commit(close)
        names = {(row.owner_id, row.id): row.session_key for row in closed}
        not_ended = await _run_endings(endings.by_name, list(names), report)
        report.closing.extend(sorted(not_ended))
        free = [key for name, key in names.items() if name not in not_ended]
        if free:
            await store.commit(lambda transaction, free=free, now=now: _free(store, transaction, free, now))
        after = (rows[-1].last_used_at, rows[-1].session_key)
        if len(rows) < SESSION_EXPIRY_CHUNK:
            return


async def _reclaim(store: KernelStore, endings: SessionEndings, report: EndReport) -> None:
    """Reclaim every marker, and every row left closing past the grace, a round at a time."""
    sessions = store.tables.sessions
    now = store.now()
    grace = now - SESSION_CLOSE_GRACE
    due = and_(
        sessions.c.removed_at.is_not(None),
        sessions.c.removed_at <= now,
        or_(sessions.c.id.is_(None), sessions.c.removed_at <= grace),
    )
    columns = (
        sessions.c.session_key,
        sessions.c.owner_id,
        sessions.c.id,
        sessions.c.life,
        sessions.c.audience_key,
        sessions.c.removed_at,
    )
    order = (sessions.c.removed_at, sessions.c.session_key)
    after: tuple[datetime, int] | None = None
    while True:
        read = select(*columns).where(due)
        if after is not None:
            read = read.where(tuple_(*order) > tuple_(*after))
        read = read.order_by(*order).limit(DESTROY_CHUNK)
        rows = await store.query(lambda transaction, read=read: _all(transaction, read))
        if not rows:
            return
        by_key = {row.session_key: row for row in rows}
        markers = [row.session_key for row in rows if row.id is None]
        closing = {(row.owner_id, row.id): row.session_key for row in rows if row.id is not None}
        if closing:
            not_ended = await _run_endings(endings.by_name, list(closing), report)
            report.closing.extend(sorted(not_ended))
            free = [key for name, key in closing.items() if name not in not_ended]
            if free:
                freed = await store.commit(lambda transaction, free=free: _free(store, transaction, free, grace))
                markers.extend(freed)
        pending = set(markers)
        skipped: set[int] = set()
        while pending:
            handed = sorted(pending)
            answered = await store.commit(lambda t, handed=handed: reclaim_markers(store, t, handed, DESTROY_CHUNK))
            pending -= answered.reclaimed | answered.not_markers
            skipped |= answered.not_markers
        reclaimed = [key for key in markers if key not in skipped]
        kept = await _run_endings(endings.by_life, [by_key[key].life for key in reclaimed], report)
        report.markers_kept += sum(1 for key in reclaimed if by_key[key].life in kept)
        gone = [key for key in reclaimed if by_key[key].life not in kept]
        audience_keys = sorted({by_key[key].audience_key for key in gone if by_key[key].audience_key is not None})
        if gone:
            await store.commit(lambda t, gone=gone, keys=audience_keys: _delete_markers(store, t, gone, keys))
        after = (rows[-1].removed_at, rows[-1].session_key)
        if len(rows) < DESTROY_CHUNK:
            return


async def _free(store: KernelStore, transaction: Transaction, keys: Sequence[int], closed_by: datetime) -> list[int]:
    """Free the names of the closing rows among *keys* that were closed at or before *closed_by*; the keys freed."""
    sessions = store.tables.sessions
    freed: list[int] = []
    for chunk in store.key_chunks(keys):
        closing = and_(
            sessions.c.session_key.in_(chunk), sessions.c.id.is_not(None), sessions.c.removed_at <= closed_by
        )
        statement = update(sessions).where(closing).values(id=None).returning(sessions.c.session_key)
        freed.extend((await transaction.execute(statement)).scalars())
    return freed


async def _delete_markers(
    store: KernelStore, transaction: Transaction, keys: Sequence[int], audience_keys: Sequence[int]
) -> None:
    """Delete the markers among *keys*, and flag the audiences they named as possibly holding no session."""
    sessions, audiences = store.tables.sessions, store.tables.audiences
    for chunk in store.key_chunks(keys):
        marker = and_(sessions.c.session_key.in_(chunk), sessions.c.id.is_(None), sessions.c.removed_at.is_not(None))
        await transaction.execute(delete(sessions).where(marker))
    now = store.now()
    for chunk in store.key_chunks(audience_keys):
        await transaction.execute(update(audiences).where(audiences.c.audience_key.in_(chunk)).values(check_at=now))


async def _all(transaction: Transaction, statement: Any) -> list[Any]:
    return list(await transaction.execute(statement))


def _warn(report: EndReport) -> None:
    """Log the pass's one ``WARNING``: each name left closing, written by ``repr``, and the count of markers kept."""
    kept = _MARKERS_KEPT % report.markers_kept
    if not report.closing:
        if report.markers_kept:
            _log.warning("%s", kept)
        return
    named = report.closing[:SESSION_EXPIRY_CHUNK]
    line = _LEFT_CLOSING + ", ".join(repr(name) for name in named)
    if len(report.closing) > len(named):
        line += f"; and {len(report.closing) - len(named)} more"
    if report.markers_kept:
        line += f"; {kept}"
    _log.warning("%s", line)


__all__ = [
    "AUDIENCE_POINT",
    "SESSION_CHILDREN",
    "SESSION_TOUCH",
    "EndReport",
    "MarkersAnswered",
    "OpenedSession",
    "SessionEndings",
    "audiences_ended",
    "change_audience",
    "end_sessions",
    "find",
    "life_of",
    "open_session",
    "reclaim_markers",
    "remove_session",
    "resolve",
    "sessions_page",
    "write_touches",
]
