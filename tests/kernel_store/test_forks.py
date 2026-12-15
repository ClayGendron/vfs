"""A fork in the kernel's store: what it copies, what it refuses, what it sends, and what races it.

Each test marked for both engines runs on a SQLite file and on the
Postgres leg behind ``VFS_TEST_POSTGRES_URL``, and the tests of what
waits run on Postgres alone. A fork is held between two of its commits
at the store's seams. Every count is of statements the store's engine
sent, of rows read back, or of locks that wait, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DatabaseError

from tests.kernel_store.test_rewind import SHOWN, Open, of_four_turns, rewound
from tests.kernel_store.test_stamps import REQUEST, Statements, current, leave, stored, vid
from tests.kernel_store.test_turns import (
    NO_ENDINGS,
    NO_WAIT_SECONDS,
    NOT_STORED,
    WINDOW,
    counter_of,
    keep_state,
    key_of,
    on_both_engines,
    on_postgres,
    opened,
    people,
    remove_turn_rows,
    turn_rows,
    until_a_lock_waits,
)
from tests.support.kernel_store import IN_A_FILE, START, Gate, SteppedClock
from vfs.exceptions import NotFoundError, VFSError, WriteConflictError
from vfs.kernel_store import KernelStore, KernelStoreUnavailable, forks
from vfs.kernel_store.forks import (
    BEING_MADE,
    ENDED_BEFORE_MADE,
    NAME_HELD,
    NO_SUCH_TURN,
    PEOPLE_CHANGED,
    REWOUND,
    fork_session,
    free_fork,
    free_fork_by_life,
)
from vfs.kernel_store.sessions import (
    SessionEndings,
    change_audience,
    end_sessions,
    find,
    life_of,
    open_session,
    remove_session,
    resolve,
    sessions_page,
)
from vfs.kernel_store.stamps import STAMPS, stamp_row
from vfs.kernel_store.turns import start_turn
from vfs.results import ErrorKind
from vfs.session_records import FORK_CHUNK, SESSION_CLOSE_GRACE, SessionParent, SessionRef
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.dialects import StaleSnapshot

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from vfs.authority import Authority
    from vfs.kernel_store import Transaction

# The tries of a whole fork of a session under one chunk: the read, the making, two chunks, the opening.
THE_MAKING, FIRST_CHUNK, SECOND_CHUNK, THE_OPENING = 2, 3, 4, 5
ADVISORY_WAITERS = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")


async def forked(
    store: KernelStore, parent: SessionRef, id: str = "d", before_turn: str | None = None, *names: str
) -> SessionRef:
    """The fork *id* of *parent*, for *names* or for the parent's own people."""
    return (await fork_session(store, parent, people(*(names or parent.members)), id, before_turn)).ref


@contextlib.asynccontextmanager
async def held_fork(
    store: KernelStore,
    parent: SessionRef,
    who: Authority,
    id: str = "d",
    before_turn: str | None = None,
    *,
    before_try: int,
    seam: str = "kernel-store:before-try",
) -> AsyncGenerator[asyncio.Task[Any]]:
    """A fork held before the try numbered *before_try* of its own, or inside its commit at another *seam*.

    The block's own calls pass the seam. Leaving the block lets the
    fork go on and waits for it; the task then holds what it returned
    or raised.
    """
    gate = Gate(skip=before_try - 1)
    with seams.installed(seam, gate):
        task = asyncio.create_task(fork_session(store, parent, who, id, before_turn))
        async with asyncio.timeout(NO_WAIT_SECONDS):
            await asyncio.wait([task, asyncio.ensure_future(gate.reached.wait())], return_when=asyncio.FIRST_COMPLETED)
        assert not task.done(), "the fork ended before the try it was to be held at"
        try:
            yield task
        finally:
            gate.open()
            await asyncio.wait([task])


async def row_of(store: KernelStore, owner_id: str, id: str | None) -> Any | None:
    """The row of the name, live, forming or closing; ``None`` when no row holds it."""
    sessions = store.tables.sessions
    named = select(sessions).where(sessions.c.owner_id == owner_id, sessions.c.id == id)
    return (await store.query(lambda transaction: transaction.execute(named))).first()


async def rows_by_key(store: KernelStore, key: int) -> tuple[int, int, int]:
    """How many rows stand under *key*: of sessions, of turns and of stamps."""
    tables = store.tables
    counts = [
        select(func.count()).select_from(tables.sessions).where(tables.sessions.c.session_key == key),
        select(func.count()).select_from(tables.session_turns).where(tables.session_turns.c.session_key == key),
        select(func.count()).select_from(tables.stamps).where(tables.stamps.c.session_key == key),
    ]

    async def read(transaction: Transaction) -> tuple[int, int, int]:
        found = [(await transaction.execute(count)).scalar_one() for count in counts]
        return found[0], found[1], found[2]

    return await store.query(read)


async def forming_key(store: KernelStore, owner_id: str, id: str = "d") -> int:
    row = await row_of(store, owner_id, id)
    assert row is not None and row.removed_at is not None, "no forming row holds the name"
    return row.session_key


def refused(raised: pytest.ExceptionInfo[Any], kind: ErrorKind, detail: str) -> Any:
    """The one error of a refused fork, checked for its kind, its words and its op."""
    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert (error.kind, error.path) == (kind, None)
    assert error.message.endswith(f": {detail}")
    assert raised.value.result.ops == ("fork",)
    return error


async def a_pass(store: KernelStore, endings: SessionEndings = NO_ENDINGS) -> None:
    await end_sessions(store, lifetime=None, endings=endings)


# ---------------------------------------------------------------------------
# What a fork copies
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_whole_fork_of_every_turn_holds_the_parents_turns_states_ground_row_and_stamps(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    assert await keep_state(store, parent, 0, "/ground") is None

    fork = await forked(store, parent)

    assert fork == SessionRef("ann", "d", None, ("ann",), "bot", SessionParent("ann", "c", None, 5))
    assert await turn_rows(store, fork) == await turn_rows(store, parent)
    assert [number for number, *_ in await turn_rows(store, fork)] == [0, 1, 2, 3, 4]
    assert await stored(store, fork) == await stored(store, parent)
    assert len(await stored(store, fork)) == sum(len(stamps) for stamps in SHOWN.values())
    row = await row_of(store, "ann", "d")
    assert row is not None
    assert (row.removed_at, row.turn_counter, row.actor) == (None, 4, "bot")
    assert (row.parent_owner_id, row.parent_id, row.fork_before, row.fork_number) == ("ann", "c", None, 5)


@on_both_engines
async def test_a_fork_before_a_turn_holds_only_rows_below_its_number(stores: Callable[..., KernelStore]) -> None:
    """Guards a cut written as ``<=``, or stamps copied whatever their turn."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    fork = await forked(store, parent, "d", "msg_3")

    assert fork.parent == SessionParent("ann", "c", "msg_3", 3)
    assert await turn_rows(store, fork) == [(1, "msg_1", None), (2, "msg_2", "/two")]
    assert [(path, turn, shown) for path, turn, shown, *_ in await stored(store, fork)] == [
        ("/notes/a.md", 2, vid(0x2A)),
        ("/notes/c.md", 0, vid(0x0C)),
        ("/notes/d.md", 0, vid(0x0D)),
        ("/notes/e.md", 1, vid(0x1E)),
    ]
    assert await counter_of(store, fork) == 2
    assert len(await turn_rows(store, parent)) == 4 and await counter_of(store, parent) == 4


@on_both_engines
async def test_a_fork_keeps_turn_ids_and_numbers_and_its_counter_is_the_cut_less_one(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards copied turns numbered afresh, which would file every copied stamp under another turn."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    await remove_turn_rows(store, parent, 2)
    turns = store.tables.session_turns

    fork = await forked(store, parent)

    assert [(number, id) for number, id, _state in await turn_rows(store, fork)] == [
        (1, "msg_1"),
        (3, "msg_3"),
        (4, "msg_4"),
    ]
    started = select(turns.c.started_at).where(turns.c.session_key == await key_of(store, fork))
    assert len(set((await store.query(lambda transaction: transaction.execute(started))).scalars())) == 1
    assert await counter_of(store, fork) == 4
    assert (await start_turn(store, fork, "msg_9")).number == 5
    assert (await start_turn(store, fork, "msg_3")).number == 3


@on_both_engines
async def test_a_fork_of_a_parent_with_no_turn_has_a_cut_of_one(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await opened(store)

    fork = await forked(store, parent)

    assert fork.parent == SessionParent("ann", "c", None, 1)
    assert await turn_rows(store, fork) == [] and await counter_of(store, fork) == 0
    assert (await start_turn(store, fork, "msg_1")).number == 1


@on_both_engines
async def test_the_stamps_below_the_cut_are_copied_with_every_column_and_the_current_stamp_of_each_path_is_the_parents_below_the_cut(  # noqa: E501
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a copy that names four columns, or one whose current stamp differs from a rewind's to the same turn."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    await leave(store, parent, ("/notes/k.md", 2, vid(0x2C), REQUEST, vid(0x1C)))
    await leave(store, parent, ("/notes/k.md", 4, vid(0x4C), "b" * 64, vid(0x2C)))

    fork = await forked(store, parent, "d", "msg_3")
    await rewound(store, parent, "msg_3")

    assert await stored(store, fork) == await stored(store, parent)
    assert ("/notes/k.md", 2, vid(0x2C), REQUEST, vid(0x1C)) in await stored(store, fork)
    paths = [*SHOWN, "/notes/k.md"]
    assert await current(store, fork, paths) == await current(store, parent, paths)


@on_both_engines
async def test_a_fork_to_people_not_all_in_the_session_carries_no_stamp_no_state_and_no_ground_row(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards what the old people were shown, and where their shell stood, handed to a person never in the room."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob")
    assert await keep_state(store, parent, 0, "/ground") is None

    bare = await forked(store, parent, "d", None, "ann", "cy")
    whole = await forked(store, parent, "e", None, "ann")

    assert bare.owner_id.startswith("audience:") and bare.owner_id != parent.owner_id
    assert await turn_rows(store, bare) == [(n, f"msg_{n}", None) for n in range(1, 5)]
    assert await stored(store, bare) == []
    assert await counter_of(store, bare) == 4
    assert await turn_rows(store, whole) == await turn_rows(store, parent)
    assert await stored(store, whole) == await stored(store, parent)


@on_both_engines
async def test_a_fork_of_a_fork_names_its_own_parent_and_holds_the_rows_it_was_given(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    first = await forked(store, parent, "d", "msg_4")

    second = await forked(store, first, "e")

    assert second.parent == SessionParent("ann", "d", None, 4)
    assert await turn_rows(store, second) == await turn_rows(store, first)
    assert await stored(store, second) == await stored(store, first)


# ---------------------------------------------------------------------------
# What a fork sends
# ---------------------------------------------------------------------------


class Ended(Statements):
    """The statements a store sends, with a mark where each of its transactions ended."""

    def __init__(self, store: KernelStore) -> None:
        super().__init__(store)
        for ending in ("commit", "rollback"):
            event.listen(store.engine.sync_engine, ending, lambda _connection: self.sent.append(("COMMIT", [])))


def transactions(statements: Statements) -> list[list[tuple[str, list[Any]]]]:
    """The statements sent, cut at each ``COMMIT`` or ``ROLLBACK``, the empty stretches left out."""
    cut: list[list[tuple[str, list[Any]]]] = [[]]
    for sql, values in statements.sent:
        if sql.split()[0] in ("COMMIT", "ROLLBACK"):
            cut.append([])
        else:
            cut[-1].append((sql, values))
    return [stretch for stretch in cut if stretch]


@pytest.mark.slow
@on_both_engines
async def test_a_fork_is_four_statements_a_chunk_and_ends_with_the_first_short_chunk(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a copy in one transaction, a chunk that grows with the session, or a row read into Python."""
    store = stores(clock=SteppedClock())
    parent = await opened(store)
    key = await key_of(store, parent)
    turns: list[dict[str, Any]] = [
        {"session_key": key, "number": n, "turn_id": f"msg_{n}" if n else None, "started_at": START}
        for n in range(10_001)
    ]
    stamps = [{"session_key": key, "path": f"/f/{n:05}.md", "turn_number": n % 7, "vid": vid(n)} for n in range(20_000)]
    sessions = store.tables.sessions

    async def fill(transaction: Transaction) -> None:
        await store.insert_rows(transaction, store.tables.session_turns, turns)
        await store.insert_rows(transaction, store.tables.stamps, stamps)
        await transaction.execute(sessions.update().where(sessions.c.session_key == key).values(turn_counter=10_000))

    await store.commit(fill)
    statements = Ended(store)

    fork = await forked(store, parent)

    sent = transactions(statements)
    chunks = [stretch for stretch in sent if any(sql.startswith("INSERT") and "SELECT" in sql for sql, _ in stretch)]
    assert [len(stretch) for stretch in chunks] == [4] * 8
    assert ["vfs_session_stamps" in stretch[-1][0] for stretch in chunks] == [False] * 3 + [True] * 5
    assert len(sent) == 1 + 1 + 8 + 1
    assert [stretch[-1][0].split()[0] for stretch in sent[1:]] == ["SELECT", *["INSERT"] * 8, "UPDATE"]
    assert len(await turn_rows(store, fork)) == 10_001
    assert len(await stored(store, fork)) == 20_000
    assert FORK_CHUNK == 5_000


@on_both_engines
async def test_no_statement_of_a_fork_binds_more_than_thirteen_values(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob")
    statements = Statements(store)

    await forked(store, parent, "d", "msg_4", "ann", "bob")
    await forked(store, parent, "e", None, "ann", "cy")

    assert max(len(values) for _sql, values in statements.sent) <= 13
    assert not any("vfs_session_stamps" in sql and sql.startswith("SELECT s") for sql, _ in statements.sent)


@on_both_engines
async def test_a_chunk_run_twice_copies_no_row_twice(stores: Callable[..., KernelStore]) -> None:
    """Guards progress kept in memory: a try the store runs again must find where the copy stands."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    reached = 0

    async def fail_each_chunk_once() -> None:
        nonlocal reached
        reached += 1
        if reached in (2, 4):
            raise StaleSnapshot("a chunk's commit was lost to a rival")

    with seams.installed("kernel-store:before-commit", fail_each_chunk_once):
        fork = await forked(store, parent)

    assert reached == 6
    assert await turn_rows(store, fork) == await turn_rows(store, parent)
    assert await stored(store, fork) == await stored(store, parent)


# ---------------------------------------------------------------------------
# What a fork refuses
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_fork_before_a_turn_the_parent_lacks_is_not_found_and_makes_no_row(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    statements = Statements(store)

    with pytest.raises(NotFoundError) as raised:
        await forked(store, parent, "d", "msg_9")

    assert refused(raised, ErrorKind.not_found, NO_SUCH_TURN).data == {"before_turn": "msg_9"}
    assert await row_of(store, "ann", "d") is None
    assert not any(sql.split()[0] in ("INSERT", "UPDATE", "DELETE") for sql, _ in statements.sent)


@on_both_engines
async def test_a_fork_of_a_parent_that_is_not_stored_is_not_found_and_makes_no_row(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True

    with pytest.raises(NotFoundError) as raised:
        await forked(store, parent)

    refused(raised, ErrorKind.not_found, NOT_STORED)
    assert await row_of(store, "ann", "d") is None


@on_both_engines
async def test_a_fork_to_a_name_the_new_owner_holds_is_exists_and_says_whether_it_is_this_fork(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a fork that adopts a session that is there, which may have gone its own way."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    await forked(store, parent, "d", "msg_3")
    await opened(store, "e")

    held: dict[tuple[str, str | None], dict[str, Any]] = {}
    for id, before_turn in (("d", "msg_3"), ("d", None), ("e", None)):
        with pytest.raises(WriteConflictError) as raised:
            await forked(store, parent, id, before_turn)
        held[id, before_turn] = dict(refused(raised, ErrorKind.exists, NAME_HELD).data)

    assert held == {
        ("d", "msg_3"): {"owner_id": "ann", "id": "d", "same_fork": True},
        ("d", None): {"owner_id": "ann", "id": "d", "same_fork": False},
        ("e", None): {"owner_id": "ann", "id": "e", "same_fork": False},
    }
    assert len(await turn_rows(store, SessionRef("ann", "d", None, ("ann",), "bot"))) == 2


@on_both_engines
async def test_the_exists_refusal_names_no_lineage_of_the_session_found(stores: Callable[..., KernelStore]) -> None:
    """Guards the name of another conversation's parent shown to a caller who only named a taken id."""
    store = stores(clock=SteppedClock())
    theirs = await of_four_turns(store, "secret-thread", "ann", "bob")
    await forked(store, theirs, "d", "msg_2", "ann")
    mine = await opened(store, "mine")

    with pytest.raises(WriteConflictError) as raised:
        await forked(store, mine, "d")

    error = refused(raised, ErrorKind.exists, NAME_HELD)
    assert dict(error.data) == {"owner_id": "ann", "id": "d", "same_fork": False}
    assert "secret-thread" not in error.message and "msg_2" not in error.message


@on_both_engines
async def test_a_fork_to_a_forming_name_is_busy_and_retryable(stores: Callable[..., KernelStore]) -> None:
    """Guards two forks of one name that both succeed, or a half-copied session answered as a session."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=FIRST_CHUNK) as first:
        with pytest.raises(VFSError) as raised:
            await forked(store, parent)
        error = refused(raised, ErrorKind.unavailable, BEING_MADE)
        assert error.retryable is True

    assert (await first).ref.id == "d"


@on_both_engines
async def test_a_fork_may_keep_the_id_under_a_new_owner(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    fork = await forked(store, parent, "c", None, "ann", "bob")

    assert fork.id == "c" and fork.owner_id.startswith("audience:")
    assert fork.parent == SessionParent("ann", "c", None, 5)
    assert len(await turn_rows(store, fork)) == 4 and await stored(store, fork) == []
    assert len(await turn_rows(store, parent)) == 4


@on_both_engines
async def test_a_fork_after_the_parents_members_changed_is_conflict_and_makes_no_row(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a set judged from the handle when the store no longer holds it."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob")
    await change_audience(store, parent, add=["cy"])

    with pytest.raises(WriteConflictError) as raised:
        await forked(store, parent, "d", None, "ann")

    refused(raised, ErrorKind.conflict, PEOPLE_CHANGED)
    assert await row_of(store, "ann", "d") is None


# ---------------------------------------------------------------------------
# What races a fork
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_start_turn_on_the_parent_after_the_making_is_not_copied(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=FIRST_CHUNK) as forking:
        assert (await start_turn(store, parent, "msg_5")).number == 5

    fork = (await forking).ref
    assert [number for number, *_ in await turn_rows(store, fork)] == [1, 2, 3, 4]
    assert await counter_of(store, fork) == 4 and fork.parent == SessionParent("ann", "c", None, 5)


@on_both_engines
async def test_a_rewind_above_what_was_copied_leaves_a_fork_equal_to_the_rewound_parent(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    monkeypatch.setattr(forks, "FORK_CHUNK", 2)

    async with held_fork(store, parent, people("ann"), before_try=SECOND_CHUNK) as forking:
        await rewound(store, parent, "msg_4")

    fork = (await forking).ref
    assert await turn_rows(store, fork) == await turn_rows(store, parent)
    assert [number for number, *_ in await turn_rows(store, fork)] == [1, 2, 3]
    assert await stored(store, fork) == await stored(store, parent)


@on_both_engines
async def test_a_rewind_below_what_was_copied_ends_the_fork_with_conflict(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a fork that opens holding turns its parent no longer has."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    monkeypatch.setattr(forks, "FORK_CHUNK", 2)

    async with held_fork(store, parent, people("ann"), before_try=SECOND_CHUNK + 1) as forking:
        key = await forming_key(store, "ann")
        await rewound(store, parent, "msg_2")

    with pytest.raises(WriteConflictError) as raised:
        await forking
    refused(raised, ErrorKind.conflict, REWOUND)
    assert await row_of(store, "ann", "d") is None
    await a_pass(store)
    assert await rows_by_key(store, key) == (0, 0, 0)


@on_both_engines
async def test_a_parent_removed_before_the_opening_ends_the_fork_as_not_found(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=THE_OPENING) as forking:
        assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True

    with pytest.raises(NotFoundError) as raised:
        await forking
    refused(raised, ErrorKind.not_found, NOT_STORED)
    assert await row_of(store, "ann", "d") is None


@on_both_engines
async def test_a_parent_removed_after_the_opening_leaves_the_fork_whole(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    before = await turn_rows(store, parent), await stored(store, parent)
    fork = await forked(store, parent)

    assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True
    await a_pass(store)

    assert (await turn_rows(store, fork), await stored(store, fork)) == before
    row = await row_of(store, "ann", "d")
    assert row is not None and (row.parent_owner_id, row.parent_id) == ("ann", "c")


@on_both_engines
async def test_a_member_removed_from_the_parents_audience_during_the_copy_ends_the_fork_with_conflict(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a later chunk that carries what was shown after a member left."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob", "cy")

    async with held_fork(store, parent, people("ann", "bob"), before_try=FIRST_CHUNK) as forking:
        await change_audience(store, parent, remove=["cy"])

    with pytest.raises(WriteConflictError) as raised:
        await forking
    refused(raised, ErrorKind.conflict, PEOPLE_CHANGED)
    sessions = store.tables.sessions
    named = select(func.count()).select_from(sessions).where(sessions.c.id == "d")
    assert (await store.query(lambda transaction: transaction.execute(named))).scalar_one() == 0


# ---------------------------------------------------------------------------
# What ends a fork before its opening
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_refusal_after_the_making_frees_the_name_and_the_pass_leaves_no_row_under_the_key(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a name left busy for an hour by a fork that was refused, or its copied rows left for good."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=SECOND_CHUNK) as forking:
        key = await forming_key(store, "ann")
        assert (await rows_by_key(store, key))[1] == 4
        assert await remove_session(store, "ann", "c", endings=NO_ENDINGS) is True

    with pytest.raises(NotFoundError):
        await forking
    assert await row_of(store, "ann", "d") is None
    assert (await rows_by_key(store, key))[0] == 1
    assert (await opened(store, "d")).parent is None
    await a_pass(store)
    assert await rows_by_key(store, key) == (0, 0, 0)


@on_both_engines
async def test_a_making_whose_commit_raised_frees_its_row_by_name_and_life(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    statements = Statements(store)
    reached = 0

    async def fail_the_making() -> None:
        nonlocal reached
        reached += 1
        if reached == 1:
            raise DatabaseError("COMMIT", {}, RuntimeError("the connection was lost at the commit"))

    with (
        seams.installed("kernel-store:before-commit", fail_the_making),
        pytest.raises(KernelStoreUnavailable) as raised,
    ):
        await forked(store, parent)

    assert raised.value.error.kind == ErrorKind.unavailable
    frees = [(sql, values) for sql, values in statements.sent if sql.startswith("UPDATE") and "life" in sql]
    assert len(frees) == 1 and "ann" in frees[0][1] and "d" in frees[0][1]
    assert await row_of(store, "ann", "d") is None


@on_both_engines
async def test_step_6_frees_no_row_opened_or_opened_and_closed_again_since_its_making(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a free that reaches a fork whose opening landed, or one a removal has since closed and holds."""
    clock = SteppedClock()
    store = stores(clock=clock)
    parent = await of_four_turns(store)
    made_at = store.now()
    opened_fork = await fork_session(store, parent, people("ann"), "d", None)
    key = await key_of(store, opened_fork.ref)

    async def frees() -> tuple[int, int]:
        by_key = await store.commit(lambda transaction: free_fork(store, transaction, key, made_at))
        by_life = await store.commit(
            lambda transaction: free_fork_by_life(store, transaction, ("ann", "d"), opened_fork.life, made_at)
        )
        return by_key, by_life

    assert await frees() == (0, 0)
    clock.step(1)
    sessions = store.tables.sessions
    close = sessions.update().where(sessions.c.session_key == key).values(removed_at=store.now())
    await store.commit(lambda transaction: transaction.execute(close))
    assert await frees() == (0, 0)
    row = await row_of(store, "ann", "d")
    assert row is not None and row.removed_at is not None


@on_both_engines
async def test_a_fork_cancelled_between_chunks_frees_the_name_before_the_cancellation_is_raised(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=SECOND_CHUNK) as forking:
        key = await forming_key(store, "ann")
        forking.cancel()

    assert forking.cancelled()
    assert await row_of(store, "ann", "d") is None
    assert (await rows_by_key(store, key))[0] == 1


@on_both_engines
async def test_a_forming_row_past_the_grace_is_ended_by_the_pass_and_its_opening_refused(
    stores: Callable[..., KernelStore],
) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=THE_OPENING) as forking:
        key = await forming_key(store, "ann")
        clock.step(SESSION_CLOSE_GRACE.total_seconds())
        await a_pass(store)
        assert await rows_by_key(store, key) == (0, 0, 0)

    with pytest.raises(VFSError) as raised:
        await forking
    assert refused(raised, ErrorKind.unavailable, ENDED_BEFORE_MADE).retryable is True
    assert await row_of(store, "ann", "d") is None


@on_both_engines
@pytest.mark.parametrize("held_at", [FIRST_CHUNK, THE_OPENING], ids=["a chunk", "the opening"])
async def test_a_forming_row_freed_under_a_fork_ends_it_at_its_next_commit_and_nothing_opens(
    stores: Callable[..., KernelStore], held_at: int
) -> None:
    """Guards a chunk written under a freed key, or an opening that reports a fork whose row it never opened."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=held_at) as forking:
        key = await forming_key(store, "ann")
        copied = await rows_by_key(store, key)
        assert await store.commit(lambda transaction: free_fork(store, transaction, key, store.now())) == 1

    with pytest.raises(VFSError) as raised:
        await forking
    assert refused(raised, ErrorKind.unavailable, ENDED_BEFORE_MADE).retryable is True
    assert await rows_by_key(store, key) == copied
    assert await row_of(store, "ann", "d") is None
    await a_pass(store)
    assert await rows_by_key(store, key) == (0, 0, 0)


@on_both_engines
async def test_a_making_that_finds_a_rivals_row_under_its_name_answers_it_and_frees_nothing(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a making that takes a row another call wrote between its look and its insert as its own."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    theirs = await opened(store, "d")

    async def sees_no_row(*_arguments: Any) -> None:
        return None

    monkeypatch.setattr(forks, "look", sees_no_row)
    statements = Statements(store)

    with pytest.raises(WriteConflictError) as raised:
        await forked(store, parent)

    assert dict(refused(raised, ErrorKind.exists, NAME_HELD).data) == {"owner_id": "ann", "id": "d", "same_fork": False}
    assert not any(sql.startswith("UPDATE") for sql, _ in statements.sent)
    row = await row_of(store, "ann", "d")
    assert row is not None and (row.removed_at, row.parent_id) == (None, None)
    assert await key_of(store, theirs) == row.session_key


@on_both_engines
async def test_a_fork_whose_forming_row_the_pass_took_on_opens_whole_when_the_opening_commits_first(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a pass that frees, and then reclaims, a fork that opened after the pass read its row."""
    clock = SteppedClock()
    store = stores(clock=clock)
    parent = await of_four_turns(store)
    taken_on: list[Any] = []

    async with contextlib.AsyncExitStack() as stack:
        forking = await stack.enter_async_context(held_fork(store, parent, people("ann"), before_try=THE_OPENING))
        clock.step(SESSION_CLOSE_GRACE.total_seconds())

        async def open_the_fork(names: Any) -> frozenset[Any]:
            taken_on.extend(names)
            await stack.aclose()
            return frozenset()

        await a_pass(store, SessionEndings(by_name=[open_the_fork]))

    assert taken_on == [("ann", "d")]
    fork = (await forking).ref
    assert await turn_rows(store, fork) == await turn_rows(store, parent)
    assert await stored(store, fork) == await stored(store, parent)
    await a_pass(store)
    assert len(await turn_rows(store, fork)) == 4


@on_both_engines
async def test_a_fork_whose_forming_row_the_pass_freed_first_is_ended_before_it_was_made_and_leaves_no_row(
    stores: Callable[..., KernelStore],
) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=THE_OPENING) as forking:
        key = await forming_key(store, "ann")
        clock.step(SESSION_CLOSE_GRACE.total_seconds())
        await a_pass(store)

    with pytest.raises(VFSError) as raised:
        await forking
    refused(raised, ErrorKind.unavailable, ENDED_BEFORE_MADE)
    assert await rows_by_key(store, key) == (0, 0, 0)
    assert len(await turn_rows(store, parent)) == 4


@on_both_engines
async def test_a_removal_that_took_on_a_forming_row_is_busy_once_the_fork_opens(
    stores: Callable[..., KernelStore],
) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    parent = await of_four_turns(store)

    async with contextlib.AsyncExitStack() as stack:
        forking = await stack.enter_async_context(held_fork(store, parent, people("ann"), before_try=THE_OPENING))
        clock.step(SESSION_CLOSE_GRACE.total_seconds())

        async def open_the_fork(_names: Any) -> frozenset[Any]:
            await stack.aclose()
            return frozenset()

        with pytest.raises(VFSError) as raised:
            await remove_session(store, "ann", "d", endings=SessionEndings(by_name=[open_the_fork]))

    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert (error.kind, error.retryable) == (ErrorKind.unavailable, True)
    fork = (await forking).ref
    assert await turn_rows(store, fork) == await turn_rows(store, parent)


@on_both_engines
async def test_a_forming_row_is_found_by_no_resolve_find_life_of_or_listing(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a half-copied session a handle, a record or a listing could reach."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    forming = SessionRef("ann", "d", None, ("ann",), "bot")

    async with held_fork(store, parent, people("ann"), before_try=THE_OPENING):
        assert await store.commit(lambda transaction: resolve(store, transaction, [forming])) == {}
        assert await store.query(lambda transaction: find(store, transaction, forming)) is None
        assert await store.query(lambda transaction: life_of(store, transaction, forming.scope)) is None
        page = await sessions_page(store, owner=None, subject=None, after=0, limit=100, lifetime=None)
        assert [info.id for info in page.rows] == ["c"]
        with pytest.raises(VFSError) as raised:
            await open_session(store, people("ann"), "d", window=WINDOW)
        assert raised.value.result is not None
        assert [error.kind for error in raised.value.result.errors] == [ErrorKind.unavailable]

    page = await sessions_page(store, owner=None, subject=None, after=0, limit=100, lifetime=None)
    assert [(info.id, info.parent) for info in page.rows] == [("c", None), ("d", SessionParent("ann", "c", None, 5))]
    assert (await open_session(store, people("ann"), "d", window=WINDOW)).ref.parent == page.rows[1].parent


# ---------------------------------------------------------------------------
# What waits, and what does not
# ---------------------------------------------------------------------------


@on_postgres
async def test_a_second_making_of_one_set_waits_at_the_point_and_is_then_busy(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob")
    who = people("ann", "bob")

    async with held_fork(store, parent, who, before_try=1, seam="kernel-store:before-commit") as first:
        second = asyncio.create_task(fork_session(store, parent, who, "d", None))
        for _ in range(400):
            if (await store.query(lambda transaction: transaction.execute(ADVISORY_WAITERS))).scalar_one():
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("the second making never waited at the point of its set")
        assert not second.done()

    with pytest.raises(VFSError) as raised:
        await second
    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert (error.kind, error.message.partition(": ")[2]) in (
        (ErrorKind.unavailable, BEING_MADE),
        (ErrorKind.exists, NAME_HELD),
    )
    assert (await first).ref.id == "d"


@on_postgres
async def test_eight_forks_of_one_name_at_once_make_one_row(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob")
    who = people("ann", "bob")

    answers = await asyncio.gather(
        *(fork_session(store, parent, who, "d", None) for _ in range(8)), return_exceptions=True
    )

    made = [answer for answer in answers if not isinstance(answer, BaseException)]
    assert len(made) == 1
    kinds = {
        answer.result.errors[0].kind for answer in answers if isinstance(answer, VFSError) and answer.result is not None
    }
    assert kinds <= {ErrorKind.exists, ErrorKind.unavailable} and len(answers) - len(made) == 7
    sessions = store.tables.sessions
    named = select(func.count()).select_from(sessions).where(sessions.c.id == "d")
    assert (await store.query(lambda transaction: transaction.execute(named))).scalar_one() == 1
    assert len(await turn_rows(store, made[0].ref)) == 4


@on_postgres
@pytest.mark.parametrize("held_at", [1, 2], ids=["the making", "a chunk"])
async def test_no_read_waits_for_a_making_or_a_chunk(stores: Callable[..., KernelStore], held_at: int) -> None:
    """Guards a read, a turn's start or a stamp of the parent queued behind a fork of it."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store, "c", "ann", "bob")
    other = await of_four_turns(store, "other", "ann", "cy")
    who = people("ann", "bob")
    seam = "kernel-store:before-commit"

    async with held_fork(store, parent, who, before_try=held_at, seam=seam), asyncio.timeout(NO_WAIT_SECONDS):
        assert len(await turn_rows(store, parent)) == 4
        assert await current(store, parent, ["/notes/a.md"])
        assert await store.query(lambda transaction: find(store, transaction, parent)) is not None
        assert await store.commit(lambda transaction: resolve(store, transaction, [parent]))
        assert (await start_turn(store, parent, "msg_5")).number == 5
        await leave(store, parent, ("/notes/z.md", 5, vid(0x5A)))
        assert (await fork_session(store, other, people("ann", "cy"), "d", None)).ref.id == "d"
        assert await row_of(store, parent.owner_id, "d") is None or held_at == 2


@on_postgres
async def test_the_free_of_a_forming_row_waits_for_an_open_chunk(stores: Callable[..., KernelStore]) -> None:
    """Guards a row written under a key the free already let go, which no reclaim would then remove."""
    clock = SteppedClock()
    store = stores(clock=clock)
    parent = await of_four_turns(store)
    seam = "kernel-store:before-commit"

    async with held_fork(store, parent, people("ann"), before_try=2, seam=seam) as forking:
        key = await forming_key(store, "ann")
        freeing = asyncio.create_task(store.commit(lambda transaction: free_fork(store, transaction, key, store.now())))
        await until_a_lock_waits(store, "the free never waited for the chunk that holds the forming row")
        assert not freeing.done()

    assert await freeing == 1
    with pytest.raises(VFSError) as raised:
        await forking
    refused(raised, ErrorKind.unavailable, ENDED_BEFORE_MADE)
    await a_pass(store)
    assert await rows_by_key(store, key) == (0, 0, 0)


@on_postgres
async def test_a_rewind_waits_for_an_open_chunk_and_a_chunk_for_an_open_rewind(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    seam = "kernel-store:before-commit"

    async with held_fork(store, parent, people("ann"), before_try=2, seam=seam) as forking:
        rewinding = asyncio.create_task(rewound(store, parent, "msg_4"))
        await until_a_lock_waits(store, "the rewind never waited for the chunk that resolved its session")
        assert not rewinding.done()
    await rewinding
    with pytest.raises(WriteConflictError) as raised:
        await forking
    refused(raised, ErrorKind.conflict, REWOUND)

    async with Open(store, parent, "msg_3") as rewind:
        second = asyncio.create_task(fork_session(store, parent, people("ann"), "e", None))
        await until_a_lock_waits(store, "the chunk never waited for the open rewind")
        assert not second.done()
        rewind.let_go()
    fork = (await second).ref
    assert await turn_rows(store, fork) == await turn_rows(store, parent)
    assert [number for number, *_ in await turn_rows(store, fork)] == [1, 2]


@on_postgres
async def test_a_chunk_of_stamps_visits_its_rows_alone(stores: Callable[..., KernelStore]) -> None:
    """Guards a copy that tests each stamp's turn for a row, planned over a scan of the turns."""
    store = stores(clock=SteppedClock())
    parent = await opened(store)
    key = await key_of(store, parent)
    stamps = [{"session_key": key, "path": f"/f/{n:05}.md", "turn_number": 0, "vid": vid(n)} for n in range(12_000)]
    await store.commit(lambda transaction: store.insert_rows(transaction, store.tables.stamps, stamps))
    statements = Statements(store)
    await forked(store, parent)
    [copy] = [sql for sql, _ in statements.sent if sql.startswith("INSERT") and "vfs_session_stamps" in sql][:1]
    schema = store.tables.stamps.schema

    async def plan(transaction: Transaction) -> str:
        await transaction.execute(text(f"ANALYZE {schema}.vfs_session_stamps"))
        chosen = await transaction.execute(
            text(
                f"EXPLAIN SELECT s.path FROM {schema}.vfs_session_stamps s WHERE s.session_key = :src"
                " AND (s.path, s.turn_number) > ('/f/05000.md', 0) AND s.turn_number < 1"
                " ORDER BY s.path, s.turn_number LIMIT 5000"
            ),
            {"src": key},
        )
        return "\n".join(row[0] for row in chosen)

    planned = await store.commit(plan)
    assert "vfs_session_stamps_pkey" in planned and "Seq Scan" not in planned
    assert "vfs_session_turns" not in copy


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_a_read_does_not_wait_for_an_open_chunk_and_a_second_writer_begins_after_its_commit(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a chunk that holds the file's readers, or a second writer let in beside it."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    seam = "kernel-store:before-commit"

    async with held_fork(store, parent, people("ann"), before_try=2, seam=seam) as forking:
        async with asyncio.timeout(NO_WAIT_SECONDS):
            assert len(await turn_rows(store, parent)) == 4
        writing = asyncio.create_task(start_turn(store, parent, "msg_5"))
        # A hang guard's worth of waiting: a writer let in beside the chunk would end inside it.
        beside, _ = await asyncio.wait([writing], timeout=0.25)
        assert not beside

    assert (await writing).number == 5
    assert len(await turn_rows(store, (await forking).ref)) == 4


# ---------------------------------------------------------------------------
# What the copy is taken from, and what a row written beside it does
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_bare_fork_before_the_first_turn_of_a_parent_with_a_ground_row_opens_with_no_turn(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards an opening that counts the parent's ground row against a bare copy, which never holds one."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    assert await keep_state(store, parent, 0, "/ground") is None

    fork = (await fork_session(store, parent, people("ann", "cy"), "d", "msg_1")).ref

    assert await turn_rows(store, fork) == []
    assert await stored(store, fork) == []


@on_both_engines
@pytest.mark.parametrize("held_at", [FIRST_CHUNK, SECOND_CHUNK, THE_OPENING])
async def test_a_parent_removed_and_made_again_under_its_name_during_the_copy_is_refused_and_no_fork_stands(
    stores: Callable[..., KernelStore], held_at: int
) -> None:
    """Guards a copy that takes its parent by name, and so goes on from the session made again under it."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), before_try=held_at) as forking:
        assert await remove_session(store, parent.owner_id, parent.id, endings=NO_ENDINGS) is True
        again = await open_session(store, people("ann"), parent.id, window=WINDOW)
        assert again.ref.scope == parent.scope

    assert isinstance(forking.exception(), VFSError)
    assert await row_of(store, "ann", "d") is None


@on_both_engines
async def test_a_stamp_waiting_behind_for_the_parent_is_stored_first_and_copied(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a fork that copies what is stored and leaves behind what this process had not yet written."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)
    store.put_behind(STAMPS, [stamp_row(parent, "/waits.md", 3, vid(77))], scope=parent.scope)

    fork = await forked(store, parent)

    assert ("/waits.md", 3, vid(77), None, None) in await stored(store, fork)


@on_both_engines
@pytest.mark.parametrize("before_turn", [None, "msg_1"])
async def test_a_ground_row_written_beside_a_whole_fork_is_no_rewind(
    stores: Callable[..., KernelStore], before_turn: str | None
) -> None:
    """Guards an opening that takes a parent's first ground row, written during the copy, for a rewind."""
    store = stores(clock=SteppedClock())
    parent = await of_four_turns(store)

    async with held_fork(store, parent, people("ann"), "d", before_turn, before_try=THE_OPENING) as forking:
        assert await keep_state(store, parent, 0, "/ground") is None

    fork = (await forking).ref
    assert [number for number, *_ in await turn_rows(store, fork)] == ([1, 2, 3, 4] if before_turn is None else [])
