"""A session's turns in the kernel's store: the start, the page, the shell's state, and the removal.

Each test runs on a SQLite file and on a store in memory unless it names
a place, and a test marked for both engines runs on a SQLite file and on
the Postgres leg behind ``VFS_TEST_POSTGRES_URL``. Every count is of
statements the store's engine sent or of rows read back, and none reads
a clock.
"""

from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, literal, select, text, update

from tests.support.kernel_store import (
    BOTH_ENGINES,
    IN_A_FILE,
    ON_POSTGRES,
    ON_POSTGRES_PSYCOPG,
    SQLITE_PLACES,
    START,
    Gate,
    Sent,
    SteppedClock,
    count_rows,
    statements_of,
)
from tests.support.lock_waits import LOCK_WAITERS
from vfs.authority import Authority, Principal
from vfs.exceptions import NotFoundError, ValidationError
from vfs.kernel_store import KernelStore
from vfs.kernel_store.session_children import remove_turns
from vfs.kernel_store.sessions import SESSION_CHILDREN, SessionEndings, find, open_session, remove_session, resolve
from vfs.kernel_store.turns import (
    STATE_NOT_KEPT,
    STATE_TURN_REMOVED,
    find_in_turn,
    find_turn,
    read_shell_state,
    start_turn,
    turn_is_live,
    turns_page,
    write_shell_state,
)
from vfs.results import ErrorKind
from vfs.session_records import SessionRef
from vfs.storage.backends.database import seams
from vfs.turns import NO_TURN, TURNS_PAGE_DEFAULT, Turn

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.kernel_store import Transaction

WINDOW = timedelta(hours=1)
NO_ENDINGS = SessionEndings()
NOT_STORED = "the session is not stored: it was removed or it expired; make it again with fs.session"
LOCK_WAIT_POLLS = 400
# A call that must not wait is given this long before the test fails in place of hanging.
NO_WAIT_SECONDS = 20

on_sqlite = pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
on_both_engines = pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
on_a_file_and_postgres = pytest.mark.parametrize("place", [IN_A_FILE, ON_POSTGRES], indirect=True)
on_postgres = pytest.mark.parametrize("place", [ON_POSTGRES, ON_POSTGRES_PSYCOPG], indirect=True)


def _actual_rows(plan: str, count: int) -> bool:
    """Whether some node of a Postgres plan read back *count* rows; Postgres 18 on prints the count as ``N.00``."""
    return re.search(rf"\(actual [^)]*rows={count}(\.00)? loops=1\)", plan) is not None


def people(*names: str) -> Authority:
    return Authority.on_behalf_of({Principal(name) for name in names}, actor=Principal("bot", kind="service"))


async def opened(store: KernelStore, id: str = "c", *names: str) -> SessionRef:
    return (await open_session(store, people(*(names or ("ann",))), id, window=WINDOW)).ref


def sent_by(sent: list[Sent]) -> list[str]:
    """The first word of each statement sent, the ones that open a transaction left out."""
    return [item.sql.split()[0].upper() for item in sent if not item.sql.upper().startswith("BEGIN")]


async def key_of(store: KernelStore, ref: SessionRef) -> int:
    sessions = store.tables.sessions
    named = select(sessions.c.session_key).where(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id)
    return (await store.query(lambda transaction: transaction.execute(named))).scalar_one()


async def turn_rows(store: KernelStore, ref: SessionRef | None = None) -> list[tuple[Any, ...]]:
    """Every turn row, or those of *ref*'s session: its number, id and state, in key order."""
    turns = store.tables.session_turns
    read = select(turns.c.number, turns.c.turn_id, turns.c.shell_state).order_by(turns.c.session_key, turns.c.number)
    if ref is not None:
        read = read.where(turns.c.session_key == await key_of(store, ref))
    return [tuple(row) for row in await store.query(lambda transaction: transaction.execute(read))]


async def counter_of(store: KernelStore, ref: SessionRef) -> int:
    sessions = store.tables.sessions
    read = select(sessions.c.turn_counter).where(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id)
    return (await store.query(lambda transaction: transaction.execute(read))).scalar_one()


async def state_of(store: KernelStore, ref: SessionRef, number: int) -> str | None:
    return await store.query(lambda transaction: read_shell_state(store, transaction, ref, number))


async def keep_state(store: KernelStore, ref: SessionRef, number: int, state: str) -> str | None:
    return await store.commit(lambda transaction: write_shell_state(store, transaction, ref, number, state))


async def remove_turn_rows(store: KernelStore, ref: SessionRef, *numbers: int) -> None:
    turns = store.tables.session_turns
    key = await key_of(store, ref)
    gone = delete(turns).where(turns.c.session_key == key, turns.c.number.in_(numbers))
    await store.commit(lambda transaction: transaction.execute(gone))


async def close_row(store: KernelStore, ref: SessionRef) -> None:
    """Leave *ref*'s row closing: removed, with its name kept."""
    sessions = store.tables.sessions
    closed = update(sessions).where(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id)
    await store.commit(lambda transaction: transaction.execute(closed.values(removed_at=store.now())))


# ---------------------------------------------------------------------------
# The start
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_new_turn_is_one_read_and_one_commit_of_three_statements(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    sent = statements_of(store)

    turn = await start_turn(store, ref, "msg_4")

    assert turn == Turn("msg_4", 1, START)
    assert sent_by(sent) == ["SELECT", "SELECT", "UPDATE", "INSERT"]
    assert await turn_rows(store, ref) == [(1, "msg_4", None)]
    assert await counter_of(store, ref) == 1


@on_both_engines
async def test_a_turn_that_is_there_is_one_read_and_no_write(stores: Callable[..., KernelStore]) -> None:
    clock = SteppedClock()
    store = stores(clock=clock)
    ref = await opened(store)
    first = await start_turn(store, ref, "msg_4")
    clock.step(60)
    sent = statements_of(store)

    again = await start_turn(store, ref, "msg_4")

    assert again == first and again.started_at == START
    assert sent_by(sent) == ["SELECT"]
    assert await counter_of(store, ref) == 1


@on_a_file_and_postgres
async def test_a_turn_is_stored_when_start_turn_returns(stores: Callable[..., KernelStore]) -> None:
    """Guards a turn put behind: a second process would not see a turn in which nothing else happened."""
    store, other = stores(clock=SteppedClock()), stores(clock=SteppedClock())
    ref = await opened(store)

    turn = await start_turn(store, ref, "msg_4")

    assert await other.query(lambda transaction: find_turn(other, transaction, ref, "msg_4")) == turn
    assert (await turns_page(other, ref, after=None, limit=None)).rows == (turn,)


@on_both_engines
async def test_numbers_rise_from_one_and_a_removed_turns_number_is_not_given_again(
    stores: Callable[..., KernelStore],
) -> None:
    """Mutant: number a turn one past the highest row, and a removed turn's number names a later turn."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    numbers = [(await start_turn(store, ref, f"msg_{n}")).number for n in range(1, 6)]
    assert numbers == [1, 2, 3, 4, 5]

    await remove_turn_rows(store, ref, 4, 5)

    assert (await start_turn(store, ref, "msg_4")).number == 6
    assert (await start_turn(store, ref, "msg_9")).number == 7
    assert [row[:2] for row in await turn_rows(store, ref)] == [
        (1, "msg_1"),
        (2, "msg_2"),
        (3, "msg_3"),
        (6, "msg_4"),
        (7, "msg_9"),
    ]


@on_sqlite
async def test_an_earlier_turn_is_carried_on_and_the_later_one_stays(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    four, five = await start_turn(store, ref, "msg_4"), await start_turn(store, ref, "msg_5")

    assert await start_turn(store, ref, "msg_4") == four

    assert (await turns_page(store, ref, after=None, limit=None)).rows == (four, five)
    assert await counter_of(store, ref) == 2


@on_sqlite
async def test_a_turn_id_is_one_sessions_own(stores: Callable[..., KernelStore]) -> None:
    """Guards a turn found under another session of the same id, or of the same owner."""
    store = stores(clock=SteppedClock())
    ann_c, ann_d, bob_c = await opened(store), await opened(store, "d"), await opened(store, "c", "bob")
    await start_turn(store, ann_c, "first")
    await start_turn(store, ann_c, "msg_4")

    assert (await start_turn(store, ann_d, "msg_4")).number == 1
    assert (await start_turn(store, bob_c, "msg_4")).number == 1

    assert (await start_turn(store, ann_c, "msg_4")).number == 2
    assert await count_rows(store, store.tables.session_turns) == 4


@on_both_engines
async def test_a_start_for_a_session_that_is_not_stored_is_not_found_and_writes_nothing(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    assert await remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS) is True
    sent = statements_of(store)

    with pytest.raises(NotFoundError) as raised:
        await start_turn(store, ref, "msg_4")

    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert (error.kind, error.message) == (ErrorKind.not_found, f"Not found: {NOT_STORED}")
    assert raised.value.result.ops == ("start_turn",)
    assert sent_by(sent)[:2] == ["SELECT", "SELECT"] and set(sent_by(sent)) <= {"SELECT", "ROLLBACK", "COMMIT"}
    assert await count_rows(store, store.tables.session_turns) == 0


@on_both_engines
async def test_a_start_and_a_lines_read_find_nothing_on_a_closing_row(stores: Callable[..., KernelStore]) -> None:
    """Mutant: read a turn or a state with no test of the row's removal, and a closing session still answers."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    await start_turn(store, ref, "msg_4")
    assert await keep_state(store, ref, 1, "kept") is None
    assert await state_of(store, ref, 1) == "kept"

    await close_row(store, ref)

    assert await store.query(lambda transaction: find_turn(store, transaction, ref, "msg_4")) is None
    assert await store.query(lambda transaction: find_in_turn(store, transaction, ref, 1)) == (None, False)
    with pytest.raises(NotFoundError, match="the session is not stored"):
        await start_turn(store, ref, "msg_4")
    assert await state_of(store, ref, 1) is None
    assert await keep_state(store, ref, 1, "late") == STATE_NOT_KEPT
    assert (await turns_page(store, ref, after=None, limit=None)).rows == ()
    assert await count_rows(store, store.tables.session_turns) == 1


@on_both_engines
async def test_sixteen_ids_started_twice_each_at_once_leave_sixteen_turns_with_sixteen_numbers(
    stores: Callable[..., KernelStore],
) -> None:
    """Mutant: insert with no conflict target, and the loser of a race for an id raises or makes a second turn."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    ids = [f"msg_{n:02d}" for n in range(16)] * 2

    answered = await asyncio.gather(*(start_turn(store, ref, id) for id in ids))

    rows = await turn_rows(store, ref)
    assert len(rows) == 16 and len({number for number, _id, _state in rows}) == 16
    stored = {id: number for number, id, _state in rows}
    assert [(turn.id, turn.number) for turn in answered] == [(id, stored[id]) for id in ids]
    assert max(stored.values()) <= await counter_of(store, ref) <= 32


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_page_walks_every_turn_in_number_order_and_never_shows_the_ground_row(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    assert await keep_state(store, ref, NO_TURN, "ground") is None
    started = [await start_turn(store, ref, f"msg_{n}") for n in range(7)]
    sent = statements_of(store)

    first = await turns_page(store, ref, after=None, limit=3)

    assert sent_by(sent) == ["SELECT", "SELECT"]
    assert (first.rows, first.next_after) == (tuple(started[:3]), "3")
    second = await turns_page(store, ref, after=first.next_after, limit=3)
    assert (second.rows, second.next_after) == (tuple(started[3:6]), "6")
    last = await turns_page(store, ref, after=second.next_after, limit=3)
    assert (last.rows, last.next_after) == ((started[6],), None)
    whole = await turns_page(store, ref, after=None, limit=None)
    assert (whole.rows, whole.next_after) == (tuple(started), None)
    assert (await turns_page(store, ref, after=None, limit=7)).next_after is None
    assert (await turns_page(store, ref, after="9223372036854775807", limit=None)).rows == ()


@on_sqlite
async def test_a_page_after_a_removed_turn_holds_the_turns_above_it(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    started = [await start_turn(store, ref, f"msg_{n}") for n in range(6)]
    page = await turns_page(store, ref, after=None, limit=3)

    await remove_turn_rows(store, ref, 3, 4)

    assert (await turns_page(store, ref, after=page.next_after, limit=3)).rows == tuple(started[4:])


# No statement is sent, so where the store keeps its rows cannot matter.
@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
@pytest.mark.parametrize(
    ("argument", "value", "detail"),
    [
        ("after", "9223372036854775808", "after is a value a page returned"),
        ("after", "0", "after is a value a page returned"),
        ("after", "-1", "after is a value a page returned"),
        ("after", "+1", "after is a value a page returned"),
        ("after", "01", "after is a value a page returned"),
        ("after", " 1", "after is a value a page returned"),
        ("after", "1.0", "after is a value a page returned"),
        ("after", "\u0661", "after is a value a page returned"),
        ("after", "", "after is a value a page returned"),
        ("after", "msg_4", "after is a value a page returned"),
        ("after", 3, "after is a value a page returned"),
        ("after", "1" * 400, "after is a value a page returned"),
        ("limit", 0, "limit is an int from 1 to 2147483647"),
        ("limit", -1, "limit is an int from 1 to 2147483647"),
        ("limit", 2147483648, "limit is an int from 1 to 2147483647"),
        ("limit", True, "limit is an int from 1 to 2147483647"),
        ("limit", "3", "limit is an int from 1 to 2147483647"),
        ("limit", 3.0, "limit is an int from 1 to 2147483647"),
    ],
)
async def test_a_bad_after_and_a_bad_limit_are_each_refused_before_a_statement(
    stores: Callable[..., KernelStore], argument: str, value: object, detail: str
) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    sent = statements_of(store)
    arguments: dict[str, Any] = {"after": None, "limit": None, argument: value}

    with pytest.raises(ValidationError) as raised:
        await turns_page(store, ref, **arguments)

    assert sent == []
    assert raised.value.result is not None and raised.value.result.ops == ("turns",)
    [error] = raised.value.result.errors
    assert (error.kind, error.message) == (ErrorKind.invalid, f"Invalid: {detail}")


@on_sqlite
async def test_a_page_of_a_session_that_is_not_stored_is_empty(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    assert (await turns_page(store, ref, after=None, limit=None)).rows == ()
    await start_turn(store, ref, "msg_4")
    assert await remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS) is True
    sent = statements_of(store)

    page = await turns_page(store, ref, after=None, limit=None)

    assert (page.rows, page.next_after) == ((), None)
    assert sent_by(sent) == ["SELECT"]


@pytest.mark.slow
@on_a_file_and_postgres
async def test_a_page_in_a_session_of_ten_thousand_turns_reads_its_limit_and_one_row(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a page that reads every turn of its session and sorts them, at any place in the walk."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    key = await key_of(store, ref)
    turns = store.tables.session_turns
    rows = [{"session_key": key, "number": n, "turn_id": f"msg_{n}", "started_at": START} for n in range(1, 10_001)]
    await store.commit(lambda transaction: store.insert_rows(transaction, turns, rows))
    schema = f"{turns.schema}." if turns.schema else ""
    await store.commit(lambda transaction: transaction.execute(text(f"ANALYZE {schema}vfs_session_turns")))
    sent = statements_of(store)

    page = await turns_page(store, ref, after="5000", limit=None)

    assert [turn.number for turn in page.rows] == list(range(5_001, 5_101)) and page.next_after == "5100"
    read = sent[-1].sql
    assert "LIMIT" in read.upper() and "JOIN" not in read.upper()
    explain = "EXPLAIN (ANALYZE, FORMAT TEXT) " if store.dialect_name == "postgresql" else "EXPLAIN QUERY PLAN "
    binds = {"key": key, "after": 5_000, "limit": TURNS_PAGE_DEFAULT + 1}
    walked = text(
        f"{explain}SELECT number, turn_id, started_at FROM {schema}vfs_session_turns "
        "WHERE session_key = :key AND number > :after ORDER BY number LIMIT :limit"
    )
    plan = "\n".join(str(row[-1]) for row in await store.query(lambda t: t.execute(walked, binds)))
    if store.dialect_name == "postgresql":
        assert _actual_rows(plan, 101) and "Sort" not in plan and "Seq Scan" not in plan, plan
    else:
        # The table's key is the first index SQLite made for it.
        assert "SQLITE_AUTOINDEX_VFS_SESSION_TURNS_1" in plan.upper() and "TEMP B-TREE" not in plan.upper(), plan


# ---------------------------------------------------------------------------
# The shell's state
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_state_is_read_from_the_nearest_turn_at_or_below(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    for n in range(1, 7):
        await start_turn(store, ref, f"msg_{n}")
    assert [await state_of(store, ref, n) for n in (NO_TURN, 1, 6)] == [None, None, None]

    assert await keep_state(store, ref, 2, "two") is None
    assert await keep_state(store, ref, 5, "five") is None
    sent = statements_of(store)

    assert [await state_of(store, ref, n) for n in range(7)] == [None, None, "two", "two", "two", "five", "five"]
    assert sent_by(sent) == ["SELECT"] * 7
    assert await keep_state(store, ref, NO_TURN, "ground") is None
    assert [await state_of(store, ref, n) for n in (NO_TURN, 1, 2, 6)] == ["ground", "ground", "two", "five"]
    other = await opened(store, "d")
    assert await state_of(store, other, 6) is None


@on_both_engines
async def test_a_state_is_one_owners_and_another_owner_of_the_same_id_reads_none(
    stores: Callable[..., KernelStore],
) -> None:
    """Mutant: find the session of a state by its id alone, and one owner's shell is shown to another."""
    store = stores(clock=SteppedClock())
    hers, his = await opened(store, "c", "ann"), await opened(store, "c", "bob")

    assert await keep_state(store, hers, NO_TURN, "hers") is None

    assert await state_of(store, his, NO_TURN) is None
    assert await state_of(store, hers, NO_TURN) == "hers"


@on_both_engines
async def test_a_state_of_number_zero_makes_the_ground_row_once_and_replaces_it_after(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref, other = await opened(store), await opened(store, "d")
    sent = statements_of(store)

    assert await keep_state(store, ref, NO_TURN, "first") is None

    assert sent_by(sent)[:2] == ["SELECT", "INSERT"]
    assert await turn_rows(store, ref) == [(0, None, "first")]
    assert await keep_state(store, ref, NO_TURN, "second") is None
    assert await keep_state(store, other, NO_TURN, "theirs") is None
    assert await turn_rows(store) == [(0, None, "second"), (0, None, "theirs")]
    assert await counter_of(store, ref) == 0
    assert (await start_turn(store, ref, "msg_4")).number == 1
    assert (await turns_page(store, ref, after=None, limit=None)).rows == (Turn("msg_4", 1, START),)


@on_both_engines
async def test_a_state_for_a_turn_with_no_row_stores_nothing(stores: Callable[..., KernelStore]) -> None:
    """Guards a state store that makes a row for a turn a rewind removed, which would bring the turn back."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    await start_turn(store, ref, "msg_4")
    sent = statements_of(store)

    assert await keep_state(store, ref, 1, "one") is None
    assert sent_by(sent)[:2] == ["SELECT", "UPDATE"]
    assert await keep_state(store, ref, 9, "nine") == STATE_TURN_REMOVED

    assert await turn_rows(store, ref) == [(1, "msg_4", "one")]
    assert await state_of(store, ref, 9) == "one"


@on_both_engines
async def test_a_number_is_live_when_it_is_zero_or_has_a_row(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref, other = await opened(store), await opened(store, "d")
    await start_turn(store, ref, "msg_1")
    await start_turn(store, ref, "msg_2")
    await remove_turn_rows(store, ref, 1)
    key, other_key = await key_of(store, ref), await key_of(store, other)

    async def live(session_key: int, number: int) -> bool:
        test = select(literal(1)).where(turn_is_live(store.tables, literal(session_key), literal(number)))
        return (await store.query(lambda transaction: transaction.execute(test))).first() is not None

    assert [await live(key, n) for n in (0, 1, 2, 3)] == [True, False, True, False]
    assert [await live(other_key, n) for n in (0, 1, 2)] == [True, False, False]


# ---------------------------------------------------------------------------
# The removal
# ---------------------------------------------------------------------------


@on_both_engines
async def test_remove_turns_deletes_a_chunk_of_one_sessions_rows_and_no_others(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref, other = await opened(store), await opened(store, "d")
    for n in range(1, 6):
        await start_turn(store, ref, f"msg_{n}")
    assert await keep_state(store, ref, NO_TURN, "ground") is None
    await start_turn(store, other, "msg_1")
    key = await key_of(store, ref)

    removed = await store.commit(lambda transaction: remove_turns(store, transaction, key, 4))

    assert removed == 4
    assert [row[0] for row in await turn_rows(store, ref)] == [4, 5]
    assert await store.commit(lambda transaction: remove_turns(store, transaction, key, 4)) == 2
    assert await store.commit(lambda transaction: remove_turns(store, transaction, key, 4)) == 0
    assert await turn_rows(store) == [(1, "msg_1", None)]
    assert SESSION_CHILDREN[-1] is remove_turns


@on_both_engines
async def test_a_removed_sessions_turns_go_with_it_and_the_name_made_again_starts_at_one(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    for n in range(1, 4):
        await start_turn(store, ref, f"msg_{n}")
    assert await keep_state(store, ref, 2, "two") is None

    assert await remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS) is True

    assert await count_rows(store, store.tables.session_turns) == 0
    again = await opened(store)
    assert (await start_turn(store, again, "msg_3")).number == 1
    assert await state_of(store, again, 1) is None


# ---------------------------------------------------------------------------
# What waits, on Postgres
# ---------------------------------------------------------------------------


async def until_a_lock_waits(store: KernelStore, what: str) -> None:
    schema = {"schema": f"{store.tables.sessions.schema}."}
    for _ in range(LOCK_WAIT_POLLS):
        if (await store.query(lambda transaction: transaction.execute(LOCK_WAITERS, schema))).scalar_one():
            return
        await asyncio.sleep(0.05)
    pytest.fail(what)


@on_postgres
async def test_a_second_start_in_one_session_waits_for_the_first_and_takes_the_next_number(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards two starts that take one number, and a start of another session or a read that waits behind one."""
    store = stores(clock=SteppedClock())
    ref, other = await opened(store), await opened(store, "d")
    await start_turn(store, ref, "msg_1")
    assert await keep_state(store, ref, 1, "one") is None
    sessions = store.tables.sessions
    key = await key_of(store, ref)
    taken, release = asyncio.Event(), asyncio.Event()

    async def take(transaction: Transaction) -> int:
        number = await store.next_number(transaction, sessions.c.turn_counter, sessions.c.session_key == key)
        taken.set()
        await release.wait()
        return number

    first = asyncio.create_task(store.commit(take))
    await taken.wait()
    second = asyncio.create_task(start_turn(store, ref, "msg_3"))
    await until_a_lock_waits(store, "the second start never waited for the first one's number")

    assert not second.done()
    assert (await start_turn(store, other, "msg_1")).number == 1
    assert await state_of(store, ref, 1) == "one"
    assert [turn.id for turn in (await turns_page(store, ref, after=None, limit=None)).rows] == ["msg_1"]
    held = await store.commit(lambda transaction: resolve(store, transaction, [ref]))
    assert held == {ref.scope: key}
    release.set()
    assert await first == 2
    assert (await second).number == 3


@on_postgres
async def test_the_free_waits_for_a_start_that_resolved_the_session_and_then_reclaims_its_turn(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a turn written under a key the free already let go, which no reclaim would then remove."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    turns = store.tables.session_turns
    resolved, release = asyncio.Event(), asyncio.Event()

    async def start(transaction: Transaction) -> None:
        keys = await resolve(store, transaction, [ref])
        row = {"session_key": keys[ref.scope], "number": 1, "turn_id": "msg_1", "started_at": START}
        await store.insert_rows(transaction, turns, [row])
        resolved.set()
        await release.wait()

    starting = asyncio.create_task(store.commit(start))
    await resolved.wait()
    removal = asyncio.create_task(remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS))
    await until_a_lock_waits(store, "the free never waited for the start that resolved the session")

    assert not removal.done()
    release.set()
    await starting
    assert await removal is True
    assert await count_rows(store, turns) == 0


@on_postgres
@pytest.mark.parametrize("writer", ["start", "state"])
async def test_the_free_waits_for_a_start_turn_and_for_a_state_store_held_before_its_commit(
    stores: Callable[..., KernelStore], writer: str
) -> None:
    """Mutant: read the session with no lock in a start or a state store, and the free passes it."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    if writer == "state":
        await start_turn(store, ref, "msg_1")
    gate = Gate()

    with seams.installed("kernel-store:before-commit", gate):
        held = asyncio.create_task(
            start_turn(store, ref, "msg_1") if writer == "start" else keep_state(store, ref, 1, "one")
        )
        await gate.reached.wait()
        removal = asyncio.create_task(remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS))
        await until_a_lock_waits(store, "the free never waited for the writer that resolved the session")

        assert not removal.done()
        gate.open()
        await held
        assert await removal is True
    assert await count_rows(store, store.tables.session_turns) == 0


@on_postgres
async def test_a_start_in_another_session_and_every_read_of_this_one_do_not_wait(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a read, or another session's start, that queues behind one session's uncommitted number."""
    store = stores(clock=SteppedClock())
    ref, other = await opened(store), await opened(store, "d")
    await start_turn(store, ref, "msg_1")
    assert await keep_state(store, ref, 1, "one") is None
    sessions = store.tables.sessions
    key = await key_of(store, ref)
    taken, release = asyncio.Event(), asyncio.Event()

    async def take(transaction: Transaction) -> None:
        await store.next_number(transaction, sessions.c.turn_counter, sessions.c.session_key == key)
        taken.set()
        await release.wait()

    first = asyncio.create_task(store.commit(take))
    await taken.wait()

    async with asyncio.timeout(NO_WAIT_SECONDS):
        assert (await start_turn(store, other, "msg_1")).number == 1
        assert (await start_turn(store, ref, "msg_1")).number == 1
        assert await state_of(store, ref, 1) == "one"
        assert [turn.id for turn in (await turns_page(store, ref, after=None, limit=None)).rows] == ["msg_1"]
        assert await store.query(lambda transaction: find(store, transaction, ref)) == key
        assert await store.query(lambda transaction: find_turn(store, transaction, ref, "msg_1")) is not None
    assert not first.done()
    release.set()
    await first


@on_postgres
async def test_a_start_does_not_wait_for_a_key_share_read_of_its_sessions_row(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a start that queues behind every writer that resolved its session, a flush of stamps among them."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    resolved, release = asyncio.Event(), asyncio.Event()

    async def hold(transaction: Transaction) -> None:
        await resolve(store, transaction, [ref])
        resolved.set()
        await release.wait()

    holding = asyncio.create_task(store.commit(hold))
    await resolved.wait()

    async with asyncio.timeout(NO_WAIT_SECONDS):
        assert (await start_turn(store, ref, "msg_1")).number == 1
    assert not holding.done()
    release.set()
    await holding


@on_postgres
async def test_the_close_does_not_wait_for_a_start(stores: Callable[..., KernelStore]) -> None:
    """Guards a removal whose session stays live for as long as a start that resolved it stays open."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    resolved, release = asyncio.Event(), asyncio.Event()

    async def hold(transaction: Transaction) -> None:
        await resolve(store, transaction, [ref])
        resolved.set()
        await release.wait()

    starting = asyncio.create_task(store.commit(hold))
    await resolved.wait()
    removal = asyncio.create_task(remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS))
    await until_a_lock_waits(store, "the free never waited for the start that resolved the session")

    # The free waits and the close has committed: the session is no longer found.
    assert not removal.done()
    assert await store.query(lambda transaction: find(store, transaction, ref)) is None
    release.set()
    await starting
    assert await removal is True


@on_postgres
async def test_a_read_of_a_state_does_not_wait_for_a_store_of_it(stores: Callable[..., KernelStore]) -> None:
    """Guards a line that cannot start while another line of its turn is storing where it ended."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    await start_turn(store, ref, "msg_1")
    assert await keep_state(store, ref, 1, "one") is None
    written, release = asyncio.Event(), asyncio.Event()

    async def keep(transaction: Transaction) -> None:
        assert await write_shell_state(store, transaction, ref, 1, "two") is None
        written.set()
        await release.wait()

    keeping = asyncio.create_task(store.commit(keep))
    await written.wait()

    async with asyncio.timeout(NO_WAIT_SECONDS):
        assert await state_of(store, ref, 1) == "one"
    assert not keeping.done()
    release.set()
    await keeping
    assert await state_of(store, ref, 1) == "two"


@on_postgres
async def test_the_read_of_a_lines_state_visits_one_row_in_a_session_of_many_states(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a read written as a join, which reads every state at or below the number and sorts them."""
    store = stores(clock=SteppedClock())
    ref = await opened(store)
    key = await key_of(store, ref)
    turns = store.tables.session_turns
    rows = [
        {
            "session_key": key,
            "number": n,
            "turn_id": f"msg_{n}",
            "started_at": START,
            "shell_state": f"state {n}" if n % 2 else None,
        }
        for n in range(1, 4_001)
    ]
    await store.commit(lambda transaction: store.insert_rows(transaction, turns, rows))
    await store.commit(lambda transaction: transaction.execute(text(f"ANALYZE {turns.schema}.vfs_session_turns")))
    sent = statements_of(store)

    assert await state_of(store, ref, 3_000) == "state 2999"

    read, binds = sent[-1].sql, {"owner": ref.owner_id, "id": ref.id, "number": 3_000}
    assert "JOIN" not in read.upper()
    schema = f"{turns.schema}."
    explained = text(
        "EXPLAIN (ANALYZE, FORMAT TEXT) "
        f"SELECT shell_state FROM {schema}vfs_session_turns WHERE session_key = "
        f"(SELECT session_key FROM {schema}vfs_sessions WHERE owner_id = :owner AND id = :id AND removed_at IS NULL) "
        "AND number <= :number AND shell_state IS NOT NULL ORDER BY number DESC LIMIT 1"
    )
    plan = "\n".join(str(row[0]) for row in await store.query(lambda t: t.execute(explained, binds)))
    assert "ix_vfs_session_turns_state" in plan and "Sort" not in plan, plan
    assert _actual_rows(plan, 1), plan
