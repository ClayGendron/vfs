"""A session's row and its audience: found by one read, made under its set's point, removed and expired in steps.

Each test runs on a SQLite file and on a store in memory unless it names
a place, and a test marked for both engines runs on a SQLite file and on
the Postgres leg behind ``VFS_TEST_POSTGRES_URL``. Time moves only when a
test steps the store's clock. Every count is of statements the store's
engine sent, rows read back, or calls of an ending, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, insert, select, update

from tests.support.kernel_store import (
    BOTH_ENGINES,
    IN_A_FILE,
    ON_POSTGRES,
    ON_POSTGRES_PSYCOPG,
    SQLITE_PLACES,
    START,
    HeldWriter,
    SteppedClock,
    begins,
    count_rows,
    records,
    sqlite_file_of,
    statements_of,
    without_waiting,
)
from tests.support.lock_waits import LOCK_WAITERS
from vfs.authority import Authority, Principal
from vfs.exceptions import NotFoundError, ValidationError, VFSError, WriteConflictError
from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.kernel_store import sessions as sessions_module
from vfs.kernel_store.sessions import (
    SESSION_TOUCH,
    EndReport,
    SessionEndings,
    audiences_ended,
    change_audience,
    end_sessions,
    find,
    life_of,
    open_session,
    place,
    reclaim_markers,
    remove_session,
    resolve,
    sessions_page,
)
from vfs.results import ErrorKind, classified
from vfs.session_records import (
    AUDIENCE_END_CHUNK,
    SESSION_CLOSE_GRACE,
    SessionRef,
    audience_digest,
    audience_id,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from vfs import RecordPlace
    from vfs.kernel_store import Transaction
    from vfs.session_records import SessionScope

WINDOW = timedelta(hours=1)
LIFETIME = timedelta(days=10)
HOUR = 3600.0
DAY = 24 * HOUR
NO_ENDINGS = SessionEndings()

on_sqlite = pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
on_a_file = pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
on_both_engines = pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
on_postgres = pytest.mark.parametrize("place", [ON_POSTGRES, ON_POSTGRES_PSYCOPG], indirect=True)

# How many times a test asks the server whether a statement waits on a lock before it gives up.
LOCK_WAIT_POLLS = 600


def people(*names: str, actor: str = "bot") -> Authority:
    """The authority of *actor* working for *names*; no name is the system authority."""
    if not names:
        return Authority.system()
    return Authority.on_behalf_of({Principal(name) for name in names}, actor=Principal(actor, kind="service"))


async def fetch(store: KernelStore, statement: Any) -> list[Any]:
    async def read(transaction: Transaction) -> list[Any]:
        return list(await transaction.execute(statement))

    return await store.query(read)


async def send(store: KernelStore, statement: Any) -> None:
    async def write(transaction: Transaction) -> None:
        await transaction.execute(statement)

    await store.commit(write)


async def session_rows(store: KernelStore) -> list[Any]:
    sessions = store.tables.sessions
    return await fetch(store, select(sessions).order_by(sessions.c.session_key))


async def names_of(store: KernelStore) -> list[tuple[str, str | None]]:
    return [(row.owner_id, row.id) for row in await session_rows(store)]


def sent_after(sent: list[Any], start: int = 0) -> list[str]:
    """The first word of each statement sent after *start* that is no ``BEGIN``."""
    return [item.sql.split()[0] for item in sent[start:] if not item.sql.startswith("BEGIN")]


def one_error(raised: pytest.ExceptionInfo[VFSError]) -> Any:
    assert raised.value.result is not None
    [error] = raised.value.result.errors
    return error


class Ending:
    """An ending that keeps what each call handed it, answers some as not ended, or raises."""

    def __init__(self, *, not_ended: Sequence[Any] = (), raises: BaseException | None = None) -> None:
        self.calls: list[list[Any]] = []
        self.not_ended = set(not_ended)
        self.raises = raises
        self.seen: list[Any] = []
        self.look: Callable[[], Any] | None = None

    async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
        self.calls.append(list(handed))
        if self.look is not None:
            seen = self.look()
            self.seen.append(await seen if inspect.isawaitable(seen) else seen)
        if self.raises is not None:
            raise self.raises
        return frozenset(item for item in handed if item in self.not_ended)


class Children:
    """A stand-in for a later part's dependent rows: a count a session's key holds, deleted a limit at a time."""

    def __init__(self, held: dict[int, int] | None = None) -> None:
        self.held = dict(held or {})
        self.calls: list[tuple[int, int]] = []

    async def __call__(self, _store: KernelStore, _transaction: Transaction, key: int, limit: int) -> int:
        self.calls.append((key, limit))
        removed = min(limit, self.held.get(key, 0))
        self.held[key] = self.held.get(key, 0) - removed
        return removed


async def _aged(stores: Callable[..., KernelStore], ids: Sequence[str]) -> tuple[KernelStore, SteppedClock]:
    """A store with one session of ``ann`` for each of *ids*, made a day apart, and its clock."""
    clock = SteppedClock()
    store = stores(clock=clock)
    for id in ids:
        await open_session(store, people("ann"), id, window=WINDOW)
        clock.step(DAY)
    return store, clock


# ---------------------------------------------------------------------------
# Find or make
# ---------------------------------------------------------------------------


@on_sqlite
async def test_a_session_that_is_there_and_fresh_is_one_read_and_no_write(stores: Callable[..., KernelStore]) -> None:
    """Guards a find that writes, or reads twice, on the call every request makes."""
    store = stores(clock=SteppedClock())
    made = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    sent = statements_of(store)
    found = await open_session(store, people("bob", "ann", actor="other"), "c", window=WINDOW)
    assert sent_after(sent) == ["SELECT"]
    assert (found.ref.scope, found.life, found.ref.actor) == (made.ref.scope, made.life, "other")
    await store.drain()
    assert sent_after(sent) == ["SELECT"]


@on_both_engines
async def test_the_first_call_of_several_people_writes_one_audience_its_members_and_one_session(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    opened = await open_session(store, people("bob", "ann"), "c", window=WINDOW)
    [audience] = await fetch(store, select(store.tables.audiences))
    members = await fetch(store, select(store.tables.audience_members))
    [session] = await session_rows(store)
    assert audience.member_digest == audience_digest(["ann", "bob"]) and audience.check_at is None
    assert sorted((row.audience_key, row.principal_id) for row in members) == [
        (audience.audience_key, "ann"),
        (audience.audience_key, "bob"),
    ]
    assert opened.ref == SessionRef(
        audience_id(audience.audience_key), "c", audience.audience_key, ("ann", "bob"), "bot"
    )
    assert (session.owner_id, session.id, session.audience_key, session.actor, session.removed_at) == (
        opened.ref.owner_id,
        "c",
        audience.audience_key,
        "bot",
        None,
    )
    assert session.life == opened.life and len(opened.life) == 26


@on_sqlite
async def test_a_second_session_of_the_same_people_joins_their_audience(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    first = await open_session(store, people("ann", "bob"), "a", window=WINDOW)
    second = await open_session(store, people("bob", "ann"), "b", window=WINDOW)
    assert first.ref.owner_id == second.ref.owner_id
    assert first.life != second.life
    assert await count_rows(store, store.tables.audiences) == 1
    assert await count_rows(store, store.tables.audience_members) == 2
    assert await names_of(store) == [(first.ref.owner_id, "a"), (first.ref.owner_id, "b")]


@on_sqlite
async def test_one_principal_and_the_system_have_no_audience(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    own = await open_session(store, people("ann"), "c", window=WINDOW)
    system = await open_session(store, people(), "c", window=WINDOW)
    assert own.ref == SessionRef("ann", "c", None, ("ann",), "bot")
    assert system.ref == SessionRef("system", "c", None, (), "system")
    assert await count_rows(store, store.tables.audiences) == 0
    assert await names_of(store) == [("ann", "c"), ("system", "c")]
    assert (await open_session(store, people(), "c", window=WINDOW)).life == system.life


@on_sqlite
async def test_a_touch_is_put_behind_once_a_window_and_the_call_sends_one_read(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a use that writes in the call, or a use written on every call."""
    clock = SteppedClock()
    store = stores(clock=clock)
    store.register_behind(SESSION_TOUCH)
    await open_session(store, people("ann"), "c", window=WINDOW)
    clock.step(HOUR - 1)
    sent = statements_of(store)
    await open_session(store, people("ann"), "c", window=WINDOW)
    await store.drain()
    assert sent_after(sent) == ["SELECT"]
    clock.step(1)
    await open_session(store, people("ann"), "c", window=WINDOW)
    assert sent_after(sent) == ["SELECT", "SELECT"]
    await store.drain()
    assert sent_after(sent) == ["SELECT", "SELECT", "UPDATE"]
    [row] = await session_rows(store)
    assert row.last_used_at.replace(tzinfo=START.tzinfo) == START + timedelta(hours=1)
    start = len(sent)
    await open_session(store, people("ann"), "c", window=WINDOW)
    await store.drain()
    assert sent_after(sent, start) == ["SELECT"]


@on_a_file
async def test_a_handle_is_returned_while_the_store_refuses_the_touch(
    stores: Callable[..., KernelStore], place: RecordPlace
) -> None:
    """Guards a find that waits for the write of its use, behind whatever holds the writer."""
    clock = SteppedClock()
    store = stores(clock=clock)
    store.register_behind(SESSION_TOUCH)
    made = await open_session(store, people("ann"), "c", window=WINDOW)
    clock.step(2 * HOUR)
    without_waiting(store)
    writer = HeldWriter(sqlite_file_of(place))
    writer.hold()
    try:
        assert await open_session(store, people("ann"), "c", window=WINDOW) == made
        with pytest.raises(KernelStoreUnavailable):
            await store.drain()
    finally:
        writer.release()
    await store.drain()


@on_sqlite
async def test_a_touch_moves_no_row_that_is_closing_or_was_used_since(stores: Callable[..., KernelStore]) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    store.register_behind(SESSION_TOUCH)
    await open_session(store, people("ann"), "closing", window=WINDOW)
    await open_session(store, people("ann"), "fresh", window=WINDOW)
    sessions = store.tables.sessions
    keys = {row.id: row.session_key for row in await session_rows(store)}
    clock.step(2 * HOUR)
    now = clock()
    await send(store, update(sessions).where(sessions.c.id == "closing").values(removed_at=now))
    await send(store, update(sessions).where(sessions.c.id == "fresh").values(last_used_at=now))
    rows = [{"session_key": key, "window": WINDOW} for key in keys.values()]
    await store.commit(lambda transaction: sessions_module.write_touches(store, transaction, rows))
    used = {row.id: row.last_used_at.replace(tzinfo=START.tzinfo) for row in await session_rows(store)}
    assert used == {"closing": START, "fresh": now}


@on_sqlite
async def test_two_owners_that_say_one_id_have_two_rows(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ann = await open_session(store, people("ann"), "c", window=WINDOW)
    bob = await open_session(store, people("bob"), "c", window=WINDOW)
    both = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    assert len({ann.life, bob.life, both.life}) == 3
    assert await names_of(store) == [("ann", "c"), ("bob", "c"), (both.ref.owner_id, "c")]


@on_sqlite
async def test_a_call_for_other_people_reaches_no_session_of_the_first(stores: Callable[..., KernelStore]) -> None:
    """The leak test: a set with one person more holds another owner id and another, empty session."""
    store = stores(clock=SteppedClock())
    first = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    wider = await open_session(store, people("ann", "bob", "cy"), "c", window=WINDOW)
    narrower = await open_session(store, people("ann"), "c", window=WINDOW)
    assert len({first.ref.owner_id, wider.ref.owner_id, narrower.ref.owner_id}) == 3
    assert len({first.life, wider.life, narrower.life}) == 3
    assert await count_rows(store, store.tables.audiences) == 2


@on_both_engines
async def test_eight_first_calls_of_one_set_at_once_leave_one_audience_and_one_session(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a first call that makes its audience outside the set's point: two audiences of one first message."""
    store = stores(clock=SteppedClock())
    await count_rows(store, store.tables.sessions)
    calls = [open_session(store, people("ann", "bob", "cy"), "c", window=WINDOW) for _ in range(8)]
    opened = await asyncio.gather(*calls)
    assert len({(one.ref, one.life) for one in opened}) == 1
    assert await count_rows(store, store.tables.audiences) == 1
    assert await count_rows(store, store.tables.audience_members) == 3
    assert await count_rows(store, store.tables.sessions) == 1


@on_sqlite
async def test_a_row_that_is_closing_refuses_the_call_and_past_the_grace_says_who_ends_it(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a session made under a name whose old rows are not yet ended."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    sessions = store.tables.sessions
    await send(store, update(sessions).values(removed_at=clock()))
    with pytest.raises(VFSError, match=r"being made or removed; call fs.session again") as soon:
        await open_session(store, people("ann"), "c", window=WINDOW)
    assert (one_error(soon).kind, one_error(soon).retryable) == (ErrorKind.unavailable, True)
    clock.step(SESSION_CLOSE_GRACE.total_seconds())
    with pytest.raises(VFSError, match=r"could not finish; the system's fs.remove_session\(owner, id\)") as late:
        await open_session(store, people("ann"), "c", window=WINDOW)
    assert (one_error(late).kind, one_error(late).retryable) == (ErrorKind.unavailable, False)
    assert await count_rows(store, sessions) == 1


@on_both_engines
async def test_a_forming_row_is_refused_by_session_and_remove_session_as_being_made_or_removed(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a session half made that a find-or-make answers as a session, or a removal ends under its maker."""
    clock = SteppedClock()
    store = stores(clock=clock)
    who = people("ann")
    made_at = store.now()

    async def form(transaction: Transaction) -> Any:
        return await place(
            store, transaction, who, ("ann",), audience_digest(["ann"]), "c", life="l" * 26, forming_at=made_at
        )

    row = await store.commit(form)
    assert (row.life, row.removed_at is not None) == ("l" * 26, True)

    with pytest.raises(VFSError, match=r"being made or removed; call fs.session again") as found:
        await open_session(store, who, "c", window=WINDOW)
    assert (one_error(found).kind, one_error(found).retryable) == (ErrorKind.unavailable, True)
    with pytest.raises(
        VFSError, match=r"being made or removed by another call or by fs.destroy\(\); call again"
    ) as removed:
        await remove_session(store, "ann", "c", endings=NO_ENDINGS)
    assert (one_error(removed).kind, one_error(removed).retryable) == (ErrorKind.unavailable, True)
    ref = SessionRef("ann", "c", None, ("ann",), "bot")
    assert await store.query(lambda transaction: find(store, transaction, ref)) is None
    assert await count_rows(store, store.tables.sessions) == 1

    clock.step(SESSION_CLOSE_GRACE.total_seconds())
    with pytest.raises(VFSError, match=r"could not finish; the system's fs.remove_session\(owner, id\)") as late:
        await open_session(store, who, "c", window=WINDOW)
    assert one_error(late).retryable is False
    assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True
    assert (await open_session(store, who, "c", window=WINDOW)).life != "l" * 26


# ---------------------------------------------------------------------------
# A change of an audience's members
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_member_added_is_found_by_the_new_people_and_not_by_the_old(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    opened = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    change = await change_audience(store, opened.ref, add=("cy",))
    assert (change.id, change.members, change.added, change.removed) == (
        opened.ref.owner_id,
        ("ann", "bob", "cy"),
        ("cy",),
        (),
    )
    wider = await open_session(store, people("cy", "ann", "bob"), "c", window=WINDOW)
    assert (wider.ref.owner_id, wider.life) == (opened.ref.owner_id, opened.life)
    old = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    assert old.ref.owner_id != opened.ref.owner_id and old.life != opened.life


@on_sqlite
async def test_a_member_removed_leaves_two_audiences_of_one_set_and_each_session_is_found_by_its_id(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    three = await open_session(store, people("ann", "bob", "cy"), "a", window=WINDOW)
    two = await open_session(store, people("ann", "bob"), "b", window=WINDOW)
    change = await change_audience(store, three.ref, remove=("cy", "nobody"))
    assert (change.members, change.removed) == (("ann", "bob"), ("cy",))
    assert await count_rows(store, store.tables.audiences) == 2
    assert (await open_session(store, people("ann", "bob"), "a", window=WINDOW)).life == three.life
    assert (await open_session(store, people("ann", "bob"), "b", window=WINDOW)).life == two.life


@on_sqlite
async def test_a_new_session_goes_to_the_oldest_audience_of_its_set(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    two = await open_session(store, people("ann", "bob"), "b", window=WINDOW)
    three = await open_session(store, people("ann", "bob", "cy"), "a", window=WINDOW)
    await change_audience(store, three.ref, remove=("cy",))
    assert two.ref.audience_key is not None and three.ref.audience_key is not None
    assert two.ref.audience_key < three.ref.audience_key
    made = await open_session(store, people("ann", "bob"), "new", window=WINDOW)
    assert made.ref.owner_id == two.ref.owner_id


@on_sqlite
async def test_a_change_that_would_leave_one_id_in_two_audiences_of_one_set_is_refused_and_writes_nothing(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards two sessions one call could find: the set and the id would no longer name one session."""
    store = stores(clock=SteppedClock())
    three = await open_session(store, people("ann", "bob", "cy"), "x", window=WINDOW)
    two = await open_session(store, people("ann", "bob"), "x", window=WINDOW)
    sent = statements_of(store)
    with pytest.raises(WriteConflictError) as refused:
        await change_audience(store, three.ref, remove=("cy",))
    assert one_error(refused).kind is ErrorKind.exists
    assert f"{two.ref.owner_id} has the same members and also holds x" in str(refused.value)
    assert [word for word in sent_after(sent) if word != "SELECT"] == []
    assert await count_rows(store, store.tables.audience_members) == 5


@on_sqlite
async def test_a_shrink_to_one_member_is_refused_when_that_principal_holds_the_id(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "x", window=WINDOW)
    await open_session(store, people("ann"), "x", window=WINDOW)
    with pytest.raises(WriteConflictError, match="ann has the same members and also holds x"):
        await change_audience(store, room.ref, whole=("ann",))
    assert (await change_audience(store, room.ref, whole=("bob",))).members == ("bob",)


@on_sqlite
async def test_an_audience_shrunk_to_one_is_found_by_that_principal(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "y", window=WINDOW)
    await change_audience(store, room.ref, remove=("bob",))
    sent = statements_of(store)
    found = await open_session(store, people("ann"), "y", window=WINDOW)
    assert sent_after(sent) == ["SELECT", "SELECT"]
    assert (found.ref.owner_id, found.ref.audience_key, found.life) == (
        room.ref.owner_id,
        room.ref.audience_key,
        room.life,
    )
    own = await open_session(store, people("ann"), "z", window=WINDOW)
    assert (own.ref.owner_id, own.ref.audience_key) == ("ann", None)


@on_sqlite
async def test_set_members_writes_only_the_difference(stores: Callable[..., KernelStore]) -> None:
    """Guards a change that deletes every member and writes them all again."""
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob", "cy"), "c", window=WINDOW)
    sent = statements_of(store)
    same = await change_audience(store, room.ref, whole=("cy", "bob", "ann"))
    assert (same.members, same.added, same.removed) == (("ann", "bob", "cy"), (), ())
    assert [word for word in sent_after(sent) if word != "SELECT"] == []
    start = len(sent)
    change = await change_audience(store, room.ref, whole=("ann", "bob", "dee"))
    assert (change.members, change.added, change.removed) == (("ann", "bob", "dee"), ("dee",), ("cy",))
    assert [word for word in sent_after(sent, start) if word != "SELECT"] == ["DELETE", "INSERT", "UPDATE"]
    [audience] = await fetch(store, select(store.tables.audiences))
    assert audience.member_digest == audience_digest(["ann", "bob", "dee"])


@on_a_file
async def test_a_change_that_differs_in_nothing_takes_no_writer(stores: Callable[..., KernelStore]) -> None:
    """Guards a change of nothing that queues behind every writer of the store, and holds them behind it."""
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    sent = statements_of(store)
    same = await change_audience(store, room.ref, add=("ann",), remove=("cy",))
    assert (same.members, same.added, same.removed) == (("ann", "bob"), (), ())
    assert [begin for begin in begins(sent) if "IMMEDIATE" in begin] == []
    assert sent_after(sent) == ["SELECT", "SELECT"]
    await change_audience(store, room.ref, add=("cy",))
    assert [begin for begin in begins(sent) if "IMMEDIATE" in begin] == ["BEGIN IMMEDIATE"]


@on_sqlite
async def test_a_change_works_from_the_stored_members_and_never_the_handles(stores: Callable[..., KernelStore]) -> None:
    """Guards a change through an old handle that puts back a member another change removed."""
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob", "cy"), "c", window=WINDOW)
    await change_audience(store, room.ref, remove=("cy",))
    change = await change_audience(store, room.ref, add=("dee",))
    assert room.ref.members == ("ann", "bob", "cy")
    assert (change.members, change.added) == (("ann", "bob", "dee"), ("dee",))


@on_sqlite
async def test_a_change_through_a_handle_whose_audience_is_gone_is_not_found(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    assert await remove_session(store, room.ref.owner_id, "c", endings=NO_ENDINGS) is True
    with pytest.raises(NotFoundError, match="the audience is not stored: its last session was removed") as gone:
        await change_audience(store, room.ref, add=("cy",))
    assert one_error(gone).kind is ErrorKind.not_found


@on_sqlite
@pytest.mark.parametrize("rival", ["removes the session", "adds the same member"])
async def test_a_change_reads_its_audience_again_in_its_commit_and_answers_what_a_rival_left(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch, rival: str
) -> None:
    """Guards a change worked out from the read made with no lock, over an audience a rival removed or changed."""
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    query = store.query
    ran: list[str] = []

    async def read_then_rival(run: Any) -> Any:
        answer = await query(run)
        if not ran:
            ran.append(rival)
            if rival == "removes the session":
                assert await remove_session(store, room.ref.owner_id, "c", endings=NO_ENDINGS) is True
            else:
                await change_audience(store, room.ref, add=("cy",))
        return answer

    monkeypatch.setattr(store, "query", read_then_rival)

    if rival == "removes the session":
        with pytest.raises(NotFoundError, match="the audience is not stored"):
            await change_audience(store, room.ref, add=("cy",))
    else:
        change = await change_audience(store, room.ref, add=("cy",))
        assert (change.members, change.added, change.removed) == (("ann", "bob", "cy"), (), ())
    assert ran == [rival]


@on_sqlite
async def test_a_change_whose_audience_moved_before_its_points_were_taken_starts_over(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a change worked out from members read before the point, over a change another call committed."""
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    audiences, members = store.tables.audiences, store.tables.audience_members
    serialize_on = store.serialize_on
    moves = [
        [insert(members).values(audience_key=room.ref.audience_key, principal_id="dee")],
        [update(audiences).values(member_digest=audience_digest(["ann", "bob", "dee"]))],
    ]
    points: list[str] = []

    async def point_then_move(transaction: Transaction, name: str) -> None:
        await serialize_on(transaction, name)
        points.append(name)
        for statement in moves.pop() if moves and len(points) == 2 else ():
            await transaction.execute(statement)

    monkeypatch.setattr(store, "serialize_on", point_then_move)
    change = await change_audience(store, room.ref, add=("cy",))
    assert (change.members, change.added) == (("ann", "bob", "cy"), ("cy",))
    assert len(points) == 4 and points[:2] == points[2:] == sorted(points[:2])

    points.clear()
    moves.append([delete(members), delete(audiences)])
    with pytest.raises(NotFoundError, match="the audience is not stored"):
        await change_audience(store, room.ref, add=("dee",))
    assert await count_rows(store, audiences) == 1


@on_sqlite
async def test_an_audience_whose_members_changed_before_its_point_was_taken_is_not_ended_under_the_old_point(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards an ending that holds the point of a set the audience no longer has, beside a first call of its new set."""
    clock = SteppedClock()
    store = stores(clock=clock)
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    audiences = store.tables.audiences
    await send(store, update(audiences).values(check_at=clock()))
    serialize_on = store.serialize_on
    points: list[str] = []

    async def point_then_move(transaction: Transaction, name: str) -> None:
        await serialize_on(transaction, name)
        points.append(name)
        if len(points) == 1:
            await transaction.execute(update(audiences).values(member_digest=audience_digest(["ann", "cy"])))

    monkeypatch.setattr(store, "serialize_on", point_then_move)
    assert await store.commit(lambda transaction: audiences_ended(store, transaction)) == 1
    assert len(points) == 2 and points[0] == points[1]
    [audience] = await fetch(store, select(audiences))
    assert (audience.audience_key, audience.check_at) == (room.ref.audience_key, None)


@on_sqlite
async def test_an_audience_is_never_left_empty_or_past_the_bound(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    crowd = tuple(f"p{number}" for number in range(65))
    for change in ({"whole": ()}, {"remove": ("ann", "bob")}, {"whole": crowd}, {"add": crowd}):
        with pytest.raises(ValidationError, match="an audience holds 1 to 64 members"):
            await change_audience(store, room.ref, **change)
    assert await count_rows(store, store.tables.audience_members) == 2
    assert len((await change_audience(store, room.ref, whole=crowd[:64])).members) == 64


# ---------------------------------------------------------------------------
# A session's key, for a record
# ---------------------------------------------------------------------------


@on_both_engines
async def test_resolve_find_and_life_of_return_nothing_for_a_closing_row_or_a_marker(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a record written under the key of a session that is being ended, which nothing would remove."""
    clock = SteppedClock()
    store = stores(clock=clock)
    live = await open_session(store, people("ann"), "live", window=WINDOW)
    closing = await open_session(store, people("ann"), "closing", window=WINDOW)
    marker = await open_session(store, people("ann"), "marker", window=WINDOW)
    never = SessionRef("ann", "never", None, ("ann",), "ann")
    sessions = store.tables.sessions
    await send(store, update(sessions).where(sessions.c.id.in_(["closing", "marker"])).values(removed_at=clock()))
    await send(store, update(sessions).where(sessions.c.id == "marker").values(id=None))
    refs = [live.ref, closing.ref, marker.ref, never, live.ref]
    [key] = [row.session_key for row in await session_rows(store) if row.id == "live"]

    async def resolved(transaction: Transaction) -> tuple[dict[SessionScope, int], dict[SessionScope, int]]:
        first = await resolve(store, transaction, refs)
        return first, await resolve(store, transaction, [live.ref])

    sent = statements_of(store)
    first, second = await store.commit(resolved)
    assert first == {("ann", "live"): key} and second == first
    assert sent_after(sent).count("SELECT") == 1

    async def found(transaction: Transaction) -> list[int | None]:
        return [await find(store, transaction, ref) for ref in (live.ref, closing.ref, marker.ref, live.ref)]

    assert await store.query(found) == [key, None, None, key]

    async def lives(transaction: Transaction) -> list[str | None]:
        return [await life_of(store, transaction, ref.scope) for ref in (live.ref, closing.ref, marker.ref, never)]

    assert await store.query(lives) == [live.life, None, None, None]


@on_both_engines
async def test_a_resolve_after_a_find_of_the_same_session_still_sends_its_locking_read(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a resolve answered from a key read with no lock: the free would not wait for the record under it."""
    store = stores(clock=SteppedClock())
    live = await open_session(store, people("ann"), "live", window=WINDOW)

    async def found_then_resolved(transaction: Transaction) -> tuple[int | None, dict[SessionScope, int], int | None]:
        found = await find(store, transaction, live.ref)
        held = await resolve(store, transaction, [live.ref])
        return found, held, await find(store, transaction, live.ref)

    sent = statements_of(store)
    found, held, again = await store.commit(found_then_resolved)
    assert held == {live.ref.scope: found} and again == found
    reads = [item.sql for item in sent if item.sql.startswith("SELECT")]
    assert len(reads) == 2
    if store.dialect_name == "postgresql":
        assert ["FOR KEY SHARE" in read for read in reads] == [False, True]


@on_sqlite
async def test_a_name_removed_and_made_again_is_a_new_key_and_another_life(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    first = await open_session(store, people("ann"), "c", window=WINDOW)
    [before] = await session_rows(store)
    assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True
    second = await open_session(store, people("ann"), "c", window=WINDOW)
    [after] = await session_rows(store)
    assert first.ref == second.ref
    assert first.life != second.life
    assert after.session_key > before.session_key


@pytest.mark.slow
@on_a_file
async def test_twenty_thousand_refs_resolve_in_the_statements_the_budget_cuts(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a resolve whose one statement grows with the batch past the engine's variables."""
    store = stores(clock=SteppedClock())
    opened = await open_session(store, people("ann"), "s0", window=WINDOW)
    refs = [SessionRef("ann", f"s{number}", None, ("ann",), "ann") for number in range(20_000)]
    chunks = len(list(store.key_chunks([ref.scope for ref in refs], width=2)))
    sent = statements_of(store)
    resolved = await store.commit(lambda transaction: resolve(store, transaction, refs))
    assert list(resolved) == [opened.ref.scope]
    assert chunks > 1 and sent_after(sent) == ["SELECT"] * chunks


# ---------------------------------------------------------------------------
# The expiry
# ---------------------------------------------------------------------------


@on_sqlite
async def test_the_expiry_closes_only_rows_past_the_lifetime_oldest_first_a_round_at_a_time(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards an expiry that closes a live session, or closes every expired session in one transaction."""
    monkeypatch.setattr(sessions_module, "SESSION_EXPIRY_CHUNK", 2)
    store, clock = await _aged(stores, ["s1", "s2", "s3", "s4", "s5"])
    clock.step(7 * DAY)
    by_name = Ending()
    report = await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_name=(by_name,)))
    assert by_name.calls == [[("ann", "s1"), ("ann", "s2")], [("ann", "s3")]]
    assert await names_of(store) == [("ann", "s4"), ("ann", "s5")]
    assert (report.left, report.first_failure) == (0, None)


@on_sqlite
async def test_a_row_touched_before_the_expiry_closes_it_is_not_closed_and_nothing_of_it_is_ended(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a close by the keys read alone: a session used between the read and the close would be ended."""
    store, clock = await _aged(stores, ["old", "used"])
    clock.step(20 * DAY)
    sessions = store.tables.sessions
    query = store.query
    touched = False

    async def query_then_touch(work: Any) -> Any:
        nonlocal touched
        result = await query(work)
        if not touched:
            touched = True
            await send(store, update(sessions).where(sessions.c.id == "used").values(last_used_at=clock()))
        return result

    monkeypatch.setattr(store, "query", query_then_touch)
    by_name = Ending()
    await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_name=(by_name,)))
    assert by_name.calls == [[("ann", "old")]]
    assert await names_of(store) == [("ann", "used")]


@on_sqlite
async def test_no_lifetime_closes_nothing_for_age(stores: Callable[..., KernelStore]) -> None:
    store, clock = await _aged(stores, ["s1", "s2"])
    clock.step(10_000 * DAY)
    by_name = Ending()
    endings = SessionEndings(by_name=(by_name,))
    assert (await end_sessions(store, lifetime=None, endings=endings)).left == 0
    assert (await end_sessions(store, lifetime=LIFETIME, endings=endings, expire=False)).left == 0
    assert by_name.calls == []
    assert await names_of(store) == [("ann", "s1"), ("ann", "s2")]


@on_sqlite
async def test_the_expiry_hands_each_ending_by_name_the_names_it_closed_and_frees_them_after(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a name freed before what it finds is ended: a session made under it would see the old folder."""
    store, clock = await _aged(stores, ["s1"])
    clock.step(20 * DAY)
    first, second, by_life = Ending(), Ending(), Ending()
    first.look = second.look = by_life.look = lambda: session_rows(store)
    endings = SessionEndings(by_name=(first, second), by_life=(by_life,))
    [made] = await session_rows(store)
    await end_sessions(store, lifetime=LIFETIME, endings=endings)
    assert first.calls == second.calls == [[("ann", "s1")]]
    assert by_life.calls == [[made.life]]
    [[closing]], [[still_closing]], [[marker]] = first.seen, second.seen, by_life.seen
    assert (closing.id, closing.removed_at is not None) == ("s1", True)
    assert still_closing.id == "s1"
    assert (marker.id, marker.session_key, marker.life) == (None, made.session_key, made.life)
    assert await session_rows(store) == []


@on_sqlite
async def test_a_pass_goes_on_past_a_name_whose_ending_always_raises(
    stores: Callable[..., KernelStore], caplog: pytest.LogCaptureFixture
) -> None:
    """Guards a pass that one failing folder stops: every other expired session would stand for ever."""
    store, clock = await _aged(stores, ["s1", "s2", "s3"])
    clock.step(20 * DAY)

    class OneFails(Ending):
        async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
            self.calls.append(list(handed))
            return frozenset({("ann", "s2")} & set(handed))

    raising = Ending(raises=VFSError("the folder's mount is closed"))
    fails = OneFails()
    with caplog.at_level(logging.WARNING, logger="vfs.kernel_store"):
        report = await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_name=(fails,)))
    assert report.closing == [("ann", "s2")]
    assert (report.left, report.first_failure) == (1, "an ending could not finish")
    assert await names_of(store) == [("ann", "s2")]
    assert records(caplog, "WARNING") == ["sessions left closing because an ending could not finish: ('ann', 's2')"]

    caplog.clear()
    clock.step(SESSION_CLOSE_GRACE.total_seconds())
    with caplog.at_level(logging.WARNING, logger="vfs.kernel_store"):
        again = await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_name=(raising, fails)))
    assert raising.calls == [[("ann", "s2")]] and len(fails.calls) == 1
    assert (again.closing, again.first_failure) == ([("ann", "s2")], "the folder's mount is closed")
    assert len(records(caplog, "WARNING")) == 1
    with pytest.raises(VFSError, match="could not finish") as stuck:
        await open_session(store, people("ann"), "s2", window=WINDOW)
    assert one_error(stuck).retryable is False


@on_sqlite
async def test_an_exception_that_is_not_a_vfs_error_is_raised_from_the_pass(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass that swallows a bug in an ending as if it were a mount that is away."""
    store, clock = await _aged(stores, ["s1"])
    clock.step(20 * DAY)
    with pytest.raises(RuntimeError, match="a bug"):
        await end_sessions(
            store, lifetime=LIFETIME, endings=SessionEndings(by_name=(Ending(raises=RuntimeError("a bug")),))
        )
    assert await names_of(store) == [("ann", "s1")]
    clock.step(2 * HOUR)
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))
    with pytest.raises(KernelStoreUnavailable, match="the store is away"):
        await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_name=(Ending(raises=away),)))


# ---------------------------------------------------------------------------
# The reclaim
# ---------------------------------------------------------------------------


@on_sqlite
async def test_the_reclaim_deletes_a_markers_children_before_the_marker(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a marker deleted while rows still name its key: nothing would ever remove them."""
    monkeypatch.setattr(sessions_module, "DESTROY_CHUNK", 4)
    store, clock = await _aged(stores, ["s1", "s2"])
    clock.step(20 * DAY)
    keys = [row.session_key for row in await session_rows(store)]
    first, second = Children({keys[0]: 9, keys[1]: 1}), Children({keys[0]: 2})
    monkeypatch.setattr(sessions_module, "SESSION_CHILDREN", (first, second))
    by_life = Ending()
    by_life.look = lambda: (dict(first.held), dict(second.held))
    await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_life=(by_life,)))
    assert first.held == {keys[0]: 0, keys[1]: 0} and second.held == {keys[0]: 0, keys[1]: 0}
    assert by_life.seen == [(first.held, second.held)]
    assert first.calls[:3] == [(keys[0], 4), (keys[0], 4), (keys[0], 4)]
    assert await session_rows(store) == []


@on_both_engines
async def test_the_reclaim_deletes_stamps_then_turns_then_the_marker(stores: Callable[..., KernelStore]) -> None:
    """Guards a marker deleted before its turns, and turns left behind under a key nothing names."""
    store, clock = await _aged(stores, ["s1", "s2"])
    stamps, turns = store.tables.stamps, store.tables.session_turns
    keys = [row.session_key for row in await session_rows(store)]
    held = [{"session_key": key, "path": f"/notes/{n}.md", "turn_number": n} for key in keys for n in range(3)]
    started = [
        {"session_key": key, "number": n, "turn_id": f"msg_{n}" if n else None, "started_at": START}
        for key in keys
        for n in range(4)
    ]
    await store.commit(lambda transaction: store.insert_rows(transaction, stamps, held))
    await store.commit(lambda transaction: store.insert_rows(transaction, turns, started))
    sent = statements_of(store)

    assert await remove_session(store, "ann", "s2", endings=NO_ENDINGS) is True
    clock.step(2 * HOUR)
    await end_sessions(store, lifetime=LIFETIME, endings=NO_ENDINGS)

    deleted = [item.sql.split()[2].rsplit(".", 1)[-1].strip('"') for item in sent if item.sql.startswith("DELETE")]
    assert deleted == ["vfs_session_stamps", "vfs_session_turns", "vfs_sessions"]
    assert await names_of(store) == [("ann", "s1")]
    assert await count_rows(store, stamps) == 3 and await count_rows(store, turns) == 4
    left = await fetch(store, select(turns.c.session_key).distinct())
    assert [row.session_key for row in left] == [keys[0]]


@on_sqlite
async def test_each_life_is_ended_once_a_pass_and_before_its_marker_is_deleted(
    stores: Callable[..., KernelStore], caplog: pytest.LogCaptureFixture
) -> None:
    store, clock = await _aged(stores, ["s1", "s2"])
    clock.step(20 * DAY)
    lives = {row.id: row.life for row in await session_rows(store)}
    by_life = Ending(not_ended=[lives["s2"]])
    by_life.look = lambda: session_rows(store)
    with caplog.at_level(logging.WARNING, logger="vfs.kernel_store"):
        report = await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_life=(by_life,)))
    assert by_life.calls == [[lives["s1"], lives["s2"]]]
    assert [row.id for row in by_life.seen[0]] == [None, None]
    assert [(row.id, row.life) for row in await session_rows(store)] == [(None, lives["s2"])]
    assert (report.markers_kept, report.left, report.closing) == (1, 1, [])
    [line] = records(caplog, "WARNING")
    assert line == "1 markers kept because an ending by life could not finish"
    assert lives["s2"] not in line
    by_life.not_ended.clear()
    assert (await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_life=(by_life,)))).left == 0
    assert by_life.calls[1:] == [[lives["s2"]]]
    assert await session_rows(store) == []


@on_sqlite
async def test_the_reclaim_reads_past_the_markers_an_ending_by_life_kept(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a reclaim that reads the same kept markers again and never reaches the ones behind them."""
    monkeypatch.setattr(sessions_module, "DESTROY_CHUNK", 2)
    store, clock = await _aged(stores, ["s1", "s2", "s3"])
    clock.step(20 * DAY)
    lives = [row.life for row in await session_rows(store)]
    by_life = Ending(not_ended=lives)
    report = await end_sessions(store, lifetime=LIFETIME, endings=SessionEndings(by_life=(by_life,)))
    assert sorted(len(call) for call in by_life.calls) == [1, 2]
    assert sorted(life for call in by_life.calls for life in call) == sorted(lives)
    assert (report.markers_kept, len(await session_rows(store))) == (3, 3)


def test_the_pass_warning_names_what_it_left_closing_and_counts_the_markers(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sessions_module, "SESSION_EXPIRY_CHUNK", 2)
    report = EndReport(closing=[("ann", "a"), ("ann", "b"), ("ann", "c")], markers_kept=2)
    report.note("first")
    report.note("second")
    with caplog.at_level(logging.WARNING, logger="vfs.kernel_store"):
        sessions_module._warn(report)
        sessions_module._warn(EndReport())
    assert (report.left, report.first_failure) == (5, "first")
    assert records(caplog, "WARNING") == [
        "sessions left closing because an ending could not finish: ('ann', 'a'), ('ann', 'b'); and 1 more; "
        "2 markers kept because an ending by life could not finish"
    ]


@on_sqlite
async def test_the_reclaim_takes_on_a_closing_row_only_after_the_grace(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass that frees a row another call closed a moment ago and is still ending."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    sessions = store.tables.sessions
    await send(store, update(sessions).values(removed_at=clock()))
    by_name = Ending()
    endings = SessionEndings(by_name=(by_name,))
    clock.step(SESSION_CLOSE_GRACE.total_seconds() - 1)
    await end_sessions(store, lifetime=None, endings=endings)
    assert by_name.calls == [] and len(await session_rows(store)) == 1
    clock.step(1)
    report = await end_sessions(store, lifetime=None, endings=endings)
    assert len(by_name.calls) == 1 and report.left == 0
    assert await session_rows(store) == []
    assert await count_rows(store, store.tables.audiences) == 0


@on_sqlite
async def test_a_closing_row_whose_ending_fails_again_is_left_closing_by_the_reclaim(
    stores: Callable[..., KernelStore],
) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    await send(store, update(store.tables.sessions).values(removed_at=clock()))
    clock.step(2 * HOUR)
    report = await end_sessions(
        store, lifetime=None, endings=SessionEndings(by_name=(Ending(not_ended=[("ann", "c")]), Ending()))
    )
    assert report.closing == [("ann", "c")]
    assert await names_of(store) == [("ann", "c")]


@on_sqlite
async def test_reclaim_markers_answers_a_key_whose_row_is_not_a_marker_and_deletes_nothing_of_it(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a reclaim by a key read earlier, whose row was since made live again or never freed."""
    clock = SteppedClock()
    store = stores(clock=clock)
    for id in ("live", "closing", "marker", "full"):
        await open_session(store, people("ann"), id, window=WINDOW)
    sessions = store.tables.sessions
    keys = {row.id: row.session_key for row in await session_rows(store)}
    await send(store, update(sessions).where(sessions.c.id != "live").values(removed_at=clock()))
    await send(store, update(sessions).where(sessions.c.id.in_(["marker", "full"])).values(id=None))
    children = Children({keys["live"]: 3, keys["closing"]: 3, keys["marker"]: 1, keys["full"]: 5})
    monkeypatch.setattr(sessions_module, "SESSION_CHILDREN", (children,))
    handed = [*keys.values(), 999_999]
    answered = await store.commit(lambda transaction: reclaim_markers(store, transaction, handed, 3))
    assert answered.not_markers == {keys["live"], keys["closing"]}
    assert answered.reclaimed == {keys["marker"], 999_999}
    assert children.held == {keys["live"]: 3, keys["closing"]: 3, keys["marker"]: 0, keys["full"]: 3}
    nothing = await store.commit(lambda transaction: reclaim_markers(store, transaction, [keys["full"]], 0))
    assert nothing.reclaimed == frozenset() and children.held[keys["full"]] == 3
    assert len(await session_rows(store)) == 4


# ---------------------------------------------------------------------------
# The end of an audience
# ---------------------------------------------------------------------------


@on_both_engines
async def test_an_audience_ends_with_its_last_session_and_not_before(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "a", window=WINDOW)
    await open_session(store, people("ann", "bob"), "b", window=WINDOW)
    assert await remove_session(store, room.ref.owner_id, "a", endings=NO_ENDINGS) is True
    [audience] = await fetch(store, select(store.tables.audiences))
    assert audience.check_at is None
    assert await count_rows(store, store.tables.audience_members) == 2
    assert await remove_session(store, room.ref.owner_id, "b", endings=NO_ENDINGS) is True
    assert await count_rows(store, store.tables.audiences) == 0
    assert await count_rows(store, store.tables.audience_members) == 0
    again = await open_session(store, people("ann", "bob"), "a", window=WINDOW)
    assert again.ref.owner_id != room.ref.owner_id


@on_sqlite
async def test_a_call_of_audiences_ended_ends_at_most_sixty_four_and_a_pass_goes_on_past_one_that_only_keeps(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a pass that stops when a call ended nothing, with flagged audiences still behind it."""
    clock = SteppedClock()
    store = stores(clock=clock)
    for number in range(AUDIENCE_END_CHUNK + 6):
        await open_session(store, people(f"p{number}", "ann"), "c", window=WINDOW)
    audiences, sessions = store.tables.audiences, store.tables.sessions
    await send(store, update(audiences).values(check_at=clock()))
    assert await store.commit(lambda transaction: audiences_ended(store, transaction)) == AUDIENCE_END_CHUNK
    flagged = select(audiences).where(audiences.c.check_at.is_not(None))
    assert len(await fetch(store, flagged)) == 6
    await send(store, update(audiences).values(check_at=clock()))
    await end_sessions(store, lifetime=None, endings=NO_ENDINGS)
    assert await fetch(store, flagged) == []
    assert await count_rows(store, audiences) == AUDIENCE_END_CHUNK + 6
    assert await count_rows(store, sessions) == AUDIENCE_END_CHUNK + 6
    assert await store.commit(lambda transaction: audiences_ended(store, transaction)) == 0
    assert await store.commit(lambda transaction: audiences_ended(store, transaction, [999_999])) == 0


# ---------------------------------------------------------------------------
# A removal
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_removed_session_leaves_no_row_in_any_table_when_the_call_returns(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    store = stores(clock=SteppedClock())
    store.register_behind(SESSION_TOUCH)
    room = await open_session(store, people("ann", "bob"), "c", window=WINDOW)
    [made] = await session_rows(store)
    children = Children({made.session_key: 3})
    monkeypatch.setattr(sessions_module, "SESSION_CHILDREN", (children,))
    monkeypatch.setattr(sessions_module, "DESTROY_CHUNK", 2)
    by_name, by_life = Ending(), Ending()
    by_name.look = by_life.look = lambda: session_rows(store)
    endings = SessionEndings(by_name=(by_name,), by_life=(by_life,), behind=(SESSION_TOUCH,))
    assert await remove_session(store, room.ref.owner_id, "c", endings=endings) is True
    assert by_name.calls == [[(room.ref.owner_id, "c")]] and by_life.calls == [[room.life]]
    [[closing]], [[marker]] = by_name.seen, by_life.seen
    assert (closing.id, closing.removed_at is not None) == ("c", True)
    assert marker.id is None and children.held == {made.session_key: 0}
    for table in (store.tables.sessions, store.tables.audiences, store.tables.audience_members):
        assert await count_rows(store, table) == 0
    assert await remove_session(store, room.ref.owner_id, "c", endings=endings) is False


@on_sqlite
async def test_a_removal_of_no_session_answers_false_in_one_statement(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    await open_session(store, people("ann"), "c", window=WINDOW)
    sent = statements_of(store)
    assert await remove_session(store, "ann", "other", endings=NO_ENDINGS) is False
    assert await remove_session(store, "bob", "c", endings=NO_ENDINGS) is False
    assert sent_after(sent) == ["SELECT", "SELECT"]


@on_sqlite
async def test_a_removal_whose_ending_by_name_raises_leaves_the_row_closing_and_frees_nothing(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a name freed over a folder that still stands: the next session of the name would read it."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    raising = Ending(raises=VFSError("the mount is closed"))
    with pytest.raises(VFSError, match=r"what its name holds is not yet ended.*the mount is closed") as failed:
        await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(raising,)))
    assert one_error(failed).kind is ErrorKind.unavailable
    refusing = Ending(not_ended=[("ann", "c")])
    clock.step(2 * HOUR)
    with pytest.raises(VFSError, match=r"what its name holds is not yet ended; fs.destroy\(\) ends it$"):
        await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(refusing,)))
    [row] = await session_rows(store)
    assert (row.id, row.removed_at is not None) == ("c", True)
    with pytest.raises(VFSError, match="could not finish"):
        await open_session(store, people("ann"), "c", window=WINDOW)
    assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True
    assert await session_rows(store) == []


@on_sqlite
async def test_a_removal_whose_ending_by_life_fails_keeps_the_marker_and_the_pass_finishes_it(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    opened = await open_session(store, people("ann"), "c", window=WINDOW)
    refusing = Ending(not_ended=[opened.life])
    with pytest.raises(VFSError, match=r"its rows are not yet reclaimed; fs.destroy\(\) reclaims them"):
        await remove_session(store, "ann", "c", endings=SessionEndings(by_life=(refusing,)))
    assert await names_of(store) == [("ann", None)]
    again = await open_session(store, people("ann"), "c", window=WINDOW)
    assert again.life != opened.life
    assert (await end_sessions(store, lifetime=None, endings=NO_ENDINGS)).left == 0
    assert await names_of(store) == [("ann", "c")]


@on_sqlite
async def test_a_removal_beside_another_removal_of_the_same_session_is_told_to_call_again(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards two removals that both end one session's rows, or a second that frees what the first is ending."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    await send(store, update(store.tables.sessions).values(removed_at=clock()))
    by_name = Ending()
    with pytest.raises(VFSError, match=r"by another call or by fs.destroy\(\); call again") as busy:
        await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(by_name,)))
    assert (one_error(busy).kind, one_error(busy).retryable) == (ErrorKind.unavailable, True)
    assert by_name.calls == []


@on_sqlite
async def test_a_removal_takes_on_a_row_left_closing_only_after_the_grace(stores: Callable[..., KernelStore]) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    await send(store, update(store.tables.sessions).values(removed_at=clock()))
    clock.step(SESSION_CLOSE_GRACE.total_seconds() - 1)
    with pytest.raises(VFSError, match="call again"):
        await remove_session(store, "ann", "c", endings=NO_ENDINGS)
    clock.step(1)
    by_name = Ending()
    assert await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(by_name,))) is True
    assert by_name.calls == [[("ann", "c")]]
    assert await session_rows(store) == []


@on_sqlite
async def test_a_removal_that_meets_a_marker_or_a_row_gone_since_its_read_ends_nothing(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a removal that read a row, lost it to another removal, and ends a session made again under the name."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    sessions = store.tables.sessions
    query = store.query
    after_the_read: list[Any] = [update(sessions).values(removed_at=clock(), id=None)]

    async def query_then_change(work: Any) -> Any:
        result = await query(work)
        if after_the_read:
            await send(store, after_the_read.pop())
        return result

    monkeypatch.setattr(store, "query", query_then_change)
    by_name = Ending()
    with pytest.raises(VFSError, match="call again"):
        await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(by_name,)))
    assert by_name.calls == []

    await open_session(store, people("ann"), "d", window=WINDOW)
    after_the_read.append(sessions.delete().where(sessions.c.id == "d"))
    assert await remove_session(store, "ann", "d", endings=SessionEndings(by_name=(by_name,))) is False
    assert by_name.calls == []


@on_sqlite
async def test_a_removal_whose_row_is_opened_again_before_its_free_is_busy_and_deletes_nothing(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a free or a reclaim by the key alone, of a row that is live again since the close."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    sessions = store.tables.sessions
    [made] = await session_rows(store)
    children = Children({made.session_key: 2})
    monkeypatch.setattr(sessions_module, "SESSION_CHILDREN", (children,))

    class Opens(Ending):
        async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
            await send(store, update(sessions).values(removed_at=None))
            return await super().__call__(handed)

    with pytest.raises(VFSError, match="call again"):
        await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(Opens(),)))
    assert await names_of(store) == [("ann", "c")]
    assert children.held == {made.session_key: 2}

    class Deletes(Ending):
        async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
            await send(store, sessions.delete())
            return await super().__call__(handed)

    assert await remove_session(store, "ann", "c", endings=SessionEndings(by_name=(Deletes(),))) is True
    assert children.held == {made.session_key: 2}


@on_sqlite
async def test_a_removal_whose_marker_is_live_again_before_its_reclaim_is_busy_and_deletes_nothing(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a reclaim by a key freed a moment ago, of a row a later step has since made a session again."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    sessions = store.tables.sessions
    [made] = await session_rows(store)
    children = Children({made.session_key: 2})
    monkeypatch.setattr(sessions_module, "SESSION_CHILDREN", (children,))
    commit = store.commit
    commits = 0

    async def commit_then_open(work: Any) -> Any:
        nonlocal commits
        result = await commit(work)
        commits += 1
        if commits == 2:
            await commit(lambda transaction: transaction.execute(update(sessions).values(removed_at=None)))
        return result

    monkeypatch.setattr(store, "commit", commit_then_open)
    by_life = Ending()
    with pytest.raises(VFSError, match="call again"):
        await remove_session(store, "ann", "c", endings=SessionEndings(by_life=(by_life,)))
    assert by_life.calls == [] and children.held == {made.session_key: 2}
    assert len(await session_rows(store)) == 1


@on_sqlite
async def test_a_removal_that_took_on_a_row_opened_and_closed_again_since_frees_nothing_and_is_busy(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a free of any closing row of the key: it would free a row another call closed a moment ago."""
    clock = SteppedClock()
    store = stores(clock=clock)
    await open_session(store, people("ann"), "c", window=WINDOW)
    sessions = store.tables.sessions
    await send(store, update(sessions).values(removed_at=clock()))
    clock.step(SESSION_CLOSE_GRACE.total_seconds())

    class ClosesAgain(Ending):
        async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
            await send(store, update(sessions).values(removed_at=clock()))
            return await super().__call__(handed)

    by_life = Ending()
    endings = SessionEndings(by_name=(ClosesAgain(),), by_life=(by_life,))
    with pytest.raises(VFSError, match="call again") as busy:
        await remove_session(store, "ann", "c", endings=endings)
    assert one_error(busy).retryable is True
    [row] = await session_rows(store)
    assert (row.id, row.removed_at is not None, by_life.calls) == ("c", True, [])


@on_sqlite
async def test_a_round_reclaims_only_the_keys_its_free_returned_and_the_markers_it_read(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a round that reclaims every key it handed the free: the rows of one closed again since would go."""
    clock = SteppedClock()
    store = stores(clock=clock)
    opened = {id: await open_session(store, people("ann"), id, window=WINDOW) for id in ("a", "b", "m")}
    sessions = store.tables.sessions
    keys = {row.id: row.session_key for row in await session_rows(store)}
    children = Children(dict.fromkeys(keys.values(), 1))
    monkeypatch.setattr(sessions_module, "SESSION_CHILDREN", (children,))
    await send(store, update(sessions).values(removed_at=clock()))
    await send(store, update(sessions).where(sessions.c.id == "m").values(id=None))
    clock.step(SESSION_CLOSE_GRACE.total_seconds())

    class ClosesOneAgain(Ending):
        async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
            await send(store, update(sessions).where(sessions.c.id == "b").values(removed_at=clock()))
            return await super().__call__(handed)

    by_name, by_life = ClosesOneAgain(), Ending()
    await end_sessions(store, lifetime=None, endings=SessionEndings(by_name=(by_name,), by_life=(by_life,)))
    assert by_name.calls == [[("ann", "a"), ("ann", "b")]]
    assert sorted({key for key, _limit in children.calls}) == sorted([keys["a"], keys["m"]])
    assert children.held == {keys["a"]: 0, keys["b"]: 1, keys["m"]: 0}
    assert sorted(by_life.calls[0]) == sorted([opened["a"].life, opened["m"].life])
    assert await names_of(store) == [("ann", "b")]


@on_sqlite
async def test_a_removal_the_store_refuses_after_the_close_says_which_step_is_left_and_the_pass_finishes_it(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a store failure after the close that leaves the call as the store's own error, of no kind."""
    clock = SteppedClock()
    store = stores(clock=clock)
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))
    commit = store.commit
    refused_at: list[int] = []
    commits = 0

    async def commit_or_refuse(work: Any) -> Any:
        nonlocal commits
        commits += 1
        if refused_at and commits == refused_at[0]:
            raise away
        return await commit(work)

    for id, refused, said in (
        ("free", 2, r"what its name holds is not yet ended; fs.destroy\(\) ends it: .*the store is away"),
        ("reclaim", 3, r"its rows are not yet reclaimed; fs.destroy\(\) reclaims them: .*the store is away"),
    ):
        await open_session(store, people("ann"), id, window=WINDOW)
        monkeypatch.setattr(store, "commit", commit_or_refuse)
        commits, refused_at[:] = 0, [refused]
        with pytest.raises(VFSError, match=said) as failed:
            await remove_session(store, "ann", id, endings=NO_ENDINGS)
        assert one_error(failed).kind is ErrorKind.unavailable
        assert isinstance(failed.value.__cause__, KernelStoreUnavailable)
        monkeypatch.undo()
    [closing, marker] = await names_of(store)
    assert (closing, marker) == (("ann", "free"), ("ann", None))
    clock.step(SESSION_CLOSE_GRACE.total_seconds())
    assert (await end_sessions(store, lifetime=None, endings=NO_ENDINGS)).left == 0
    assert await session_rows(store) == []


@on_postgres
async def test_the_free_waits_for_a_transaction_that_resolved_the_session_and_the_close_does_not(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a free that runs beside a record being written under the key, which no reclaim would then remove."""
    store = stores(clock=SteppedClock())
    live = await open_session(store, people("ann"), "c", window=WINDOW)
    schema = {"schema": f"{store.tables.sessions.schema}."}
    resolved, release = asyncio.Event(), asyncio.Event()

    async def record(transaction: Transaction) -> dict[SessionScope, int]:
        held = await resolve(store, transaction, [live.ref])
        resolved.set()
        await release.wait()
        return held

    recorder = asyncio.create_task(store.commit(record))
    await resolved.wait()
    removal = asyncio.create_task(remove_session(store, "ann", "c", endings=NO_ENDINGS))
    for _ in range(LOCK_WAIT_POLLS):
        if (await store.query(lambda transaction: transaction.execute(LOCK_WAITERS, schema))).scalar_one():
            break
        await asyncio.sleep(0.05)
    else:
        pytest.fail("the free never waited for the transaction that resolved the session")
    [row] = await session_rows(store)
    assert (row.id, row.removed_at is not None, removal.done()) == ("c", True, False)
    release.set()
    assert list(await recorder) == [("ann", "c")]
    assert await removal is True
    assert await session_rows(store) == []


@on_sqlite
async def test_a_removal_cancelled_after_the_close_is_raised_its_cancellation(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    await open_session(store, people("ann"), "c", window=WINDOW)
    with pytest.raises(asyncio.CancelledError):
        await remove_session(
            store, "ann", "c", endings=SessionEndings(by_name=(Ending(raises=asyncio.CancelledError()),))
        )
    [row] = await session_rows(store)
    assert (row.id, row.removed_at is not None) == ("c", True)


# ---------------------------------------------------------------------------
# A listing
# ---------------------------------------------------------------------------


async def _listed(store: KernelStore, **filters: Any) -> list[tuple[str, str]]:
    """Every row of a listing, walked two at a time."""
    rows: list[tuple[str, str]] = []
    after = 0
    while True:
        call = {"owner": None, "subject": None, "after": after, "limit": 2, "lifetime": LIFETIME, **filters}
        page = await sessions_page(store, **call)
        assert len(page.rows) <= 2
        rows.extend((row.owner_id, row.id) for row in page.rows)
        if page.next_after is None:
            return rows
        after = int(page.next_after)


@on_both_engines
async def test_a_page_walks_every_session_in_key_order_and_shows_no_marker(stores: Callable[..., KernelStore]) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    room = await open_session(store, people("ann", "bob"), "room", window=WINDOW)
    for id in ("a", "b", "c", "gone"):
        await open_session(store, people("ann"), id, window=WINDOW)
    await open_session(store, people(), "sys", window=WINDOW)
    sessions = store.tables.sessions
    await send(store, update(sessions).where(sessions.c.id == "gone").values(removed_at=clock()))
    assert await _listed(store) == [
        (room.ref.owner_id, "room"),
        ("ann", "a"),
        ("ann", "b"),
        ("ann", "c"),
        ("system", "sys"),
    ]
    page = await sessions_page(store, owner=None, subject=None, after=0, limit=100, lifetime=LIFETIME)
    assert page.next_after is None
    first, last = page.rows[0], page.rows[-1]
    assert (first.members, first.actor, first.created_at, first.expires_at) == (
        ("ann", "bob"),
        "bot",
        START,
        START + LIFETIME,
    )
    assert (last.owner_id, last.members, page.rows[1].members) == ("system", (), ("ann",))
    unbounded = await sessions_page(store, owner=None, subject=None, after=0, limit=1, lifetime=None)
    assert unbounded.rows[0].expires_at is None and unbounded.next_after is not None


@on_both_engines
async def test_a_page_of_one_subject_holds_that_persons_own_sessions_and_its_audiences(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "room", window=WINDOW)
    await open_session(store, people("bob"), "bobs", window=WINDOW)
    await open_session(store, people("ann"), "anns", window=WINDOW)
    other = await open_session(store, people("bob", "cy"), "other", window=WINDOW)
    wide = await open_session(store, people("ann", "cy", "dee"), "wide", window=WINDOW)
    assert await _listed(store, subject="ann") == [
        (room.ref.owner_id, "room"),
        ("ann", "anns"),
        (wide.ref.owner_id, "wide"),
    ]
    assert await _listed(store, subject="cy") == [(other.ref.owner_id, "other"), (wide.ref.owner_id, "wide")]
    assert await _listed(store, subject="nobody") == []
    await change_audience(store, wide.ref, remove=("ann",))
    assert (wide.ref.owner_id, "wide") not in await _listed(store, subject="ann")


@on_sqlite
async def test_a_page_of_one_owner_holds_only_that_owners(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    room = await open_session(store, people("ann", "bob"), "room", window=WINDOW)
    for id in ("a", "b", "c"):
        await open_session(store, people("ann"), id, window=WINDOW)
    await open_session(store, people("bob"), "a", window=WINDOW)
    assert await _listed(store, owner="ann") == [("ann", "a"), ("ann", "b"), ("ann", "c")]
    assert await _listed(store, owner=room.ref.owner_id) == [(room.ref.owner_id, "room")]
    assert await _listed(store, owner="system") == []
