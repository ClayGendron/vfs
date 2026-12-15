"""A rewind in the kernel's store: what it removes, what it keeps, what it sends, and what waits for it.

Each test marked for both engines runs on a SQLite file and on the
Postgres leg behind ``VFS_TEST_POSTGRES_URL``, and the tests of what
waits run on Postgres alone, where two connections are held in order by
events. Every count is of statements the store's engine sent, of rows
read back, or of locks that wait, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select, text

from tests.kernel_store.test_stamps import Statements, current, leave, stored, vid, with_kinds
from tests.kernel_store.test_turns import (
    NO_ENDINGS,
    NO_WAIT_SECONDS,
    NOT_STORED,
    close_row,
    counter_of,
    keep_state,
    key_of,
    on_both_engines,
    on_postgres,
    opened,
    people,
    state_of,
    turn_rows,
    until_a_lock_waits,
)
from tests.support.kernel_store import START, Gate, SteppedClock, count_rows
from tests.support.lock_waits import LOCK_WAITERS
from vfs.exceptions import NotFoundError
from vfs.kernel_store import KernelStore
from vfs.kernel_store.forks import fork_session
from vfs.kernel_store.rewinds import NO_SUCH_TURN, rewind_turns
from vfs.kernel_store.sessions import find, remove_session, resolve
from vfs.kernel_store.stamps import STAMPS, Stamp, TurnStamps, stamp_row, stamps_in_turn, write_stamps
from vfs.kernel_store.turns import find_turn, start_turn, turns_page
from vfs.results import ErrorKind
from vfs.session_records import Rewind, SessionRef
from vfs.storage.backends.database import seams

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.kernel_store import Transaction

# What the session of four turns was shown: each path, then the turn and the vid of each of its stamps.
SHOWN: dict[str, list[tuple[int, str | None]]] = {
    "/notes/a.md": [(2, vid(0x2A)), (4, vid(0x4A))],
    "/notes/b.md": [(4, vid(0x4B))],
    "/notes/c.md": [(0, vid(0x0C))],
    "/notes/d.md": [(0, vid(0x0D)), (3, vid(0x3D))],
    "/notes/e.md": [(1, vid(0x1E)), (3, None)],
    "/notes/f.md": [(3, vid(0x3F))],
}


async def rewound(store: KernelStore, ref: SessionRef, before_turn: str) -> Rewind:
    return await store.commit(lambda transaction: rewind_turns(store, transaction, ref, before_turn))


async def of_four_turns(store: KernelStore, id: str = "c", *names: str) -> SessionRef:
    """A session of ``msg_1`` to ``msg_4`` holding :data:`SHOWN`, turn 2 at ``/two`` and turn 4 at ``/four``."""
    with contextlib.suppress(ValueError):
        with_kinds(store)
    ref = await opened(store, id, *names)
    for number in range(1, 5):
        assert (await start_turn(store, ref, f"msg_{number}")).number == number
    for number in range(5):
        rows = [(path, turn, shown) for path, stamps in SHOWN.items() for turn, shown in stamps if turn == number]
        if rows:
            await leave(store, ref, *rows)
    assert await keep_state(store, ref, 2, "/two") is None
    assert await keep_state(store, ref, 4, "/four") is None
    return ref


def refused_as_not_found(raised: pytest.ExceptionInfo[NotFoundError], detail: str) -> None:
    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert (error.kind, error.message, error.path) == (ErrorKind.not_found, f"Not found: {detail}", None)
    assert raised.value.result.ops == ("rewind",)


# ---------------------------------------------------------------------------
# What a rewind sends
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_rewind_is_one_commit_of_four_statements_of_two_binds_each(stores: Callable[..., KernelStore]) -> None:
    """Guards a rewind that sends a statement for each turn or each stamp, or that binds a list."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    statements = Statements(store)

    await rewound(store, ref, "msg_3")

    sent = [(sql, values) for sql, values in statements.sent if sql.split()[0] not in ("COMMIT", "ROLLBACK")]
    assert [sql.split()[0] for sql, _values in sent] == ["SELECT", "SELECT", "DELETE", "DELETE"]
    assert [len(values) for _sql, values in sent] == [2, 2, 2, 2]
    hold = sent[0][0]
    assert hold.rstrip().endswith("FOR UPDATE") is (store.dialect_name == "postgresql")
    assert "vfs_session_stamps" in sent[2][0] and "vfs_session_turns" in sent[3][0]


# ---------------------------------------------------------------------------
# What a rewind removes, and what it keeps
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_rewind_removes_the_named_turn_and_every_later_one_and_keeps_the_earlier(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    await rewound(store, ref, "msg_3")

    assert await turn_rows(store, ref) == [(1, "msg_1", None), (2, "msg_2", "/two")]
    assert [turn.id for turn in (await turns_page(store, ref, after=None, limit=None)).rows] == ["msg_1", "msg_2"]


@on_both_engines
async def test_a_rewind_removes_the_stamps_of_the_removed_turns_and_keeps_the_rest(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    await rewound(store, ref, "msg_3")

    assert [(path, turn, shown) for path, turn, shown, *_ in await stored(store, ref)] == [
        ("/notes/a.md", 2, vid(0x2A)),
        ("/notes/c.md", 0, vid(0x0C)),
        ("/notes/d.md", 0, vid(0x0D)),
        ("/notes/e.md", 1, vid(0x1E)),
    ]


@on_both_engines
async def test_a_rewind_keeps_the_ground_row_and_every_stamp_under_zero(stores: Callable[..., KernelStore]) -> None:
    """Guards a cut written as ``number > 0`` or as every row of the session: what is outside every turn stays."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    assert await keep_state(store, ref, 0, "/ground") is None

    await rewound(store, ref, "msg_1")

    assert await turn_rows(store, ref) == [(0, None, "/ground")]
    assert [(path, turn) for path, turn, *_ in await stored(store, ref)] == [("/notes/c.md", 0), ("/notes/d.md", 0)]


@on_both_engines
async def test_a_rewind_before_the_first_turn_removes_every_turn_and_keeps_number_zero(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    assert await rewound(store, ref, "msg_1") == Rewind(before_turn="msg_1", turns=4, stamps=7)

    assert await turn_rows(store, ref) == []
    assert (await turns_page(store, ref, after=None, limit=None)).rows == ()
    assert await state_of(store, ref, 9) is None


@on_both_engines
async def test_a_rewind_leaves_the_counter_and_the_next_turn_takes_a_number_above_every_removed_one(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a counter lowered to the cut, which would give a removed turn's number to a new turn."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    await rewound(store, ref, "msg_2")

    assert await counter_of(store, ref) == 4
    again = await start_turn(store, ref, "msg_3")
    assert (again.id, again.number) == ("msg_3", 5)
    assert await counter_of(store, ref) == 5


@on_both_engines
async def test_a_rewind_leaves_every_other_sessions_rows(stores: Callable[..., KernelStore]) -> None:
    """Guards a delete that names the number and not the session."""
    store = stores(clock=SteppedClock())
    ref, other = await of_four_turns(store), await of_four_turns(store, "d")
    before = (await turn_rows(store, other), await stored(store, other))

    await rewound(store, ref, "msg_1")

    assert (await turn_rows(store, other), await stored(store, other)) == before
    assert await state_of(store, other, 4) == "/four"


@on_both_engines
async def test_a_rewind_reports_the_rows_it_removed(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    turns, stamps = store.tables.session_turns, store.tables.stamps
    before = (await count_rows(store, turns), await count_rows(store, stamps))

    answer = await rewound(store, ref, "msg_3")

    after = (await count_rows(store, turns), await count_rows(store, stamps))
    assert answer == Rewind(before_turn="msg_3", turns=2, stamps=5)
    assert (before[0] - after[0], before[1] - after[1]) == (answer.turns, answer.stamps)


# ---------------------------------------------------------------------------
# What is refused
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_rewind_to_a_turn_the_session_does_not_have_removes_nothing_and_is_not_found(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a mistyped id that passes as a rewind that did nothing, and one that names another owner's turn."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    other = await opened(store, "c", "bob")
    await start_turn(store, other, "msg_9")
    turns, stamps = store.tables.session_turns, store.tables.stamps
    before = (await count_rows(store, turns), await count_rows(store, stamps), await counter_of(store, ref))

    with pytest.raises(NotFoundError) as raised:
        await rewound(store, ref, "msg_9")

    refused_as_not_found(raised, NO_SUCH_TURN)
    assert "msg_9" not in str(raised.value) and ref.id not in NO_SUCH_TURN
    assert (await count_rows(store, turns), await count_rows(store, stamps), await counter_of(store, ref)) == before


@on_both_engines
async def test_a_rewind_to_a_turn_an_earlier_rewind_removed_is_not_found(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    await rewound(store, ref, "msg_3")

    with pytest.raises(NotFoundError) as raised:
        await rewound(store, ref, "msg_4")

    refused_as_not_found(raised, NO_SUCH_TURN)
    assert await turn_rows(store, ref) == [(1, "msg_1", None), (2, "msg_2", "/two")]


@on_both_engines
async def test_a_rewind_of_a_session_that_is_not_stored_is_not_found_with_part_twos_words(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    assert await remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS) is True

    with pytest.raises(NotFoundError) as raised:
        await rewound(store, ref, "msg_3")

    refused_as_not_found(raised, NOT_STORED)


@on_both_engines
async def test_a_rewind_of_a_closing_session_is_not_found_and_removes_nothing(
    stores: Callable[..., KernelStore],
) -> None:
    """Mutant: hold the row with no test of its removal, and a rewind cuts a session that is being ended."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    await close_row(store, ref)

    with pytest.raises(NotFoundError) as raised:
        await rewound(store, ref, "msg_3")

    refused_as_not_found(raised, NOT_STORED)
    assert await count_rows(store, store.tables.session_turns) == 4


# ---------------------------------------------------------------------------
# What the session remembers after
# ---------------------------------------------------------------------------


@on_both_engines
@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("/notes/a.md", vid(0x4A), vid(0x2A)),
        ("/notes/b.md", vid(0x4B), "no stamp"),
        ("/notes/c.md", vid(0x0C), vid(0x0C)),
        ("/notes/d.md", vid(0x3D), vid(0x0D)),
        ("/notes/e.md", None, vid(0x1E)),
        ("/notes/f.md", vid(0x3F), "no stamp"),
    ],
    ids=["a", "b", "c", "d", "e", "f"],
)
async def test_the_current_stamp_of_each_path_after_a_rewind_is_the_kept_turns(
    stores: Callable[..., KernelStore], path: str, before: str | None, after: str | None
) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    def held(stamps: dict[str, Stamp]) -> str | None:
        return stamps[path].vid if path in stamps else "no stamp"

    assert held(await current(store, ref, [path])) == before
    await rewound(store, ref, "msg_3")
    assert held(await current(store, ref, [path])) == after


@on_both_engines
async def test_a_path_whose_waiting_stamp_names_a_removed_turn_is_read_again_from_the_store(
    stores: Callable[..., KernelStore],
) -> None:
    """Mutant: read only the paths nothing waits for, and a kept turn is answered no stamp of what it read."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    gate = Gate()

    with seams.installed("kernel-store:before-flush", gate):
        store.put_behind(STAMPS, [stamp_row(ref, "/notes/a.md", 4, vid(0x99))], scope=ref.scope)
        await rewound(store, ref, "msg_3")

        found = await stamps_in_turn(store, ref, ["/notes/a.md"], 2)

        gate.open()
    await store.drain()

    assert found == TurnStamps({"/notes/a.md": Stamp(vid(0x2A), None, None)}, live=True)
    assert await current(store, ref, ["/notes/a.md"]) == {"/notes/a.md": Stamp(vid(0x2A), None, None)}


@on_both_engines
async def test_a_line_of_a_new_turn_after_a_rewind_starts_from_the_last_kept_state(
    stores: Callable[..., KernelStore],
) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    assert await state_of(store, ref, 4) == "/four"

    await rewound(store, ref, "msg_3")

    new = await start_turn(store, ref, "msg_5")
    assert new.number == 5 and await state_of(store, ref, new.number) == "/two"


@on_both_engines
async def test_a_rewind_that_keeps_no_state_leaves_the_ground_rows_state(stores: Callable[..., KernelStore]) -> None:
    """Guards a shell put back at ``/`` by a rewind before the first turn that kept a state."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    assert await keep_state(store, ref, 0, "/ground") is None

    await rewound(store, ref, "msg_2")

    new = await start_turn(store, ref, "msg_5")
    assert await state_of(store, ref, new.number) == "/ground"


# ---------------------------------------------------------------------------
# What a rewind costs
# ---------------------------------------------------------------------------


async def many_stamps(store: KernelStore, key: int, count: int, *, turn: int = 0, start: int = 0) -> None:
    """Insert *count* stamps of the session *key* under *turn*, at paths numbered from *start*."""
    rows = [
        {"session_key": key, "path": f"/bulk/{n:07d}.md", "turn_number": turn, "vid": vid(n)}
        for n in range(start, start + count)
    ]
    await store.commit(lambda transaction: store.insert_rows(transaction, store.tables.stamps, rows))


@on_both_engines
async def test_the_removal_of_a_sessions_stamps_reads_the_primary_key(stores: Callable[..., KernelStore]) -> None:
    """Guards a removal that scans every session's stamps to find one session's."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    others = [await opened(store, f"s{n}") for n in range(4)]
    for other in others:
        await many_stamps(store, await key_of(store, other), 2_500)
    is_pg = store.dialect_name == "postgresql"
    stamps = store.tables.stamps
    name = f"{stamps.schema}.vfs_session_stamps" if stamps.schema else "vfs_session_stamps"
    binds = {"key": await key_of(store, ref), "number": 3}

    async def plan(transaction: Transaction) -> str:
        await transaction.execute(text(f"ANALYZE {name}" if is_pg else "ANALYZE"))
        asked = ("EXPLAIN " if is_pg else "EXPLAIN QUERY PLAN ") + (
            f"DELETE FROM {name} WHERE session_key = :key AND turn_number >= :number"
        )
        return "\n".join(" ".join(str(cell) for cell in row) for row in await transaction.execute(text(asked), binds))

    read = await store.commit(plan)
    assert "Seq Scan" not in read and "SCAN vfs_session_stamps" not in read, read
    assert "vfs_session_stamps_pkey" in read or "vfs_session_stamps USING PRIMARY KEY (session_key=?)" in read, read


@pytest.mark.slow
@on_both_engines
async def test_a_rewind_of_ten_thousand_turns_and_a_hundred_thousand_stamps_is_one_commit(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a rewind that loops over what it removes: four statements, whatever the session holds."""
    store = stores(clock=SteppedClock())
    ref = await opened(with_kinds(store))
    key = await key_of(store, ref)
    turns = store.tables.session_turns
    rows = [{"session_key": key, "number": n, "turn_id": f"msg_{n}", "started_at": START} for n in range(1, 10_001)]
    await store.commit(lambda transaction: store.insert_rows(transaction, turns, rows))
    for batch in range(10):
        await many_stamps(store, key, 10_000, turn=1 + batch * 1_000, start=batch * 10_000)
    statements = Statements(store)

    answer = await rewound(store, ref, "msg_5001")

    assert answer == Rewind(before_turn="msg_5001", turns=5_000, stamps=50_000)
    assert [word for word in statements.words() if word not in ("COMMIT", "ROLLBACK")] == [
        "SELECT",
        "SELECT",
        "DELETE",
        "DELETE",
    ]
    assert await count_rows(store, turns) == 5_000
    assert await count_rows(store, store.tables.stamps) == 50_000


@pytest.mark.slow
@on_both_engines
async def test_a_rewind_that_put_ten_thousand_files_back_moves_their_stamps_in_one_commit(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a move of stamps the engine refuses at this size, which would leave the rewind refused for good."""
    store = stores(clock=SteppedClock())
    ref = await opened(with_kinds(store))
    key = await key_of(store, ref)
    for number in (1, 2):
        assert (await start_turn(store, ref, f"msg_{number}")).number == number
    await many_stamps(store, key, 10_000, turn=1)
    put_back = [(f"/bulk/{n:07d}.md", vid(n + 100_000), vid(n)) for n in range(10_000)]
    statements = Statements(store)

    answer = await store.commit(lambda transaction: rewind_turns(store, transaction, ref, "msg_2", put_back))

    assert answer == Rewind(before_turn="msg_2", turns=1, stamps=0)
    # The hold, the cut, two removals, the kept turn, the stamps now, the key, the live turn, one delete, the upsert.
    assert len([word for word in statements.words() if word not in ("COMMIT", "ROLLBACK")]) <= 16
    moved = await stored(store, ref)
    assert len(moved) == 10_000
    assert all(row[1:3] == (1, vid(n + 100_000)) for n, row in enumerate(moved))


# ---------------------------------------------------------------------------
# What waits, on Postgres
# ---------------------------------------------------------------------------


class Open:
    """A rewind held open after its four statements, until it is let go."""

    def __init__(self, store: KernelStore, ref: SessionRef, before_turn: str) -> None:
        self._held, self._let_go = asyncio.Event(), asyncio.Event()

        async def run(transaction: Transaction) -> Rewind:
            answer = await rewind_turns(store, transaction, ref, before_turn)
            self._held.set()
            await self._let_go.wait()
            return answer

        self.task: asyncio.Task[Rewind] = asyncio.create_task(store.commit(run))

    async def __aenter__(self) -> Open:
        await self._held.wait()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        self._let_go.set()
        await asyncio.wait([self.task])

    def let_go(self) -> None:
        self._let_go.set()


def late_stamp(ref: SessionRef) -> list[dict[str, Any]]:
    """Three stamps of one flush: of turn 4, which the rewind before ``msg_3`` removes, of turn 2 and of 0."""
    return [
        stamp_row(ref, "/late/four.md", 4, vid(0xF4)),
        stamp_row(ref, "/late/two.md", 2, vid(0xF2)),
        stamp_row(ref, "/late/zero.md", 0, vid(0xF0)),
    ]


@on_postgres
async def test_a_rewind_waits_for_a_flush_that_resolved_the_session_and_then_removes_its_rows(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a rewind that passes a flush in flight, which would then store a stamp of a removed turn."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    written, release = asyncio.Event(), asyncio.Event()

    async def flush(transaction: Transaction) -> None:
        await write_stamps(store, transaction, late_stamp(ref))
        written.set()
        await release.wait()

    flushing = asyncio.create_task(store.commit(flush))
    await written.wait()
    rewinding = asyncio.create_task(rewound(store, ref, "msg_3"))
    await until_a_lock_waits(store, "the rewind never waited for the flush that resolved its session")

    assert not rewinding.done()
    release.set()
    await flushing
    assert await rewinding == Rewind(before_turn="msg_3", turns=2, stamps=6)
    late = [(path, turn) for path, turn, *_ in await stored(store, ref) if path.startswith("/late/")]
    assert late == [("/late/two.md", 2), ("/late/zero.md", 0)]


@on_postgres
async def test_a_flush_begun_while_a_rewind_is_open_waits_and_drops_the_removed_turns_rows(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a flush that reads which turns are live before the rewind it waited for committed."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    async with Open(store, ref, "msg_3") as rewind:
        flushing = asyncio.create_task(
            store.commit(lambda transaction: write_stamps(store, transaction, late_stamp(ref)))
        )
        await until_a_lock_waits(store, "the flush never waited for the open rewind")
        assert not flushing.done()
        rewind.let_go()
        await flushing

    late = [(path, turn) for path, turn, *_ in await stored(store, ref) if path.startswith("/late/")]
    assert late == [("/late/two.md", 2), ("/late/zero.md", 0)]


@on_postgres
async def test_a_start_turn_begun_during_a_rewind_waits_and_is_kept(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    async with Open(store, ref, "msg_3") as rewind:
        starting = asyncio.create_task(start_turn(store, ref, "msg_5"))
        await until_a_lock_waits(store, "the start never waited for the open rewind")
        assert not starting.done()
        rewind.let_go()
        new = await starting

    assert new.number == 5
    assert [row[:2] for row in await turn_rows(store, ref)] == [(1, "msg_1"), (2, "msg_2"), (5, "msg_5")]


@on_postgres
async def test_a_start_turn_committed_before_the_hold_is_removed(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    assert (await start_turn(store, ref, "msg_5")).number == 5

    assert (await rewound(store, ref, "msg_3")).turns == 3

    assert [row[:2] for row in await turn_rows(store, ref)] == [(1, "msg_1"), (2, "msg_2")]
    assert await store.query(lambda transaction: find_turn(store, transaction, ref, "msg_5")) is None


@on_postgres
async def test_a_second_rewind_waits_and_is_refused_or_removes_more(stores: Callable[..., KernelStore]) -> None:
    """Guards a second rewind that read its cut before the first committed and removes by a stale number."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    async with Open(store, ref, "msg_3") as rewind:
        gone = asyncio.create_task(rewound(store, ref, "msg_4"))
        await until_a_lock_waits(store, "the second rewind never waited for the first")
        assert not gone.done()
        rewind.let_go()
        with pytest.raises(NotFoundError) as raised:
            await gone
        refused_as_not_found(raised, NO_SUCH_TURN)

    async with Open(store, ref, "msg_2") as rewind:
        more = asyncio.create_task(rewound(store, ref, "msg_1"))
        await until_a_lock_waits(store, "the second rewind never waited for the first")
        rewind.let_go()
        assert (await more).turns == 1

    assert await turn_rows(store, ref) == []


@on_postgres
async def test_a_rewind_behind_a_close_is_not_found(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    key = await key_of(store, ref)
    sessions = store.tables.sessions
    closed, release = asyncio.Event(), asyncio.Event()

    async def close(transaction: Transaction) -> None:
        marked = sessions.update().where(sessions.c.session_key == key).values(removed_at=START)
        await transaction.execute(marked)
        closed.set()
        await release.wait()

    closing = asyncio.create_task(store.commit(close))
    await closed.wait()
    rewinding = asyncio.create_task(rewound(store, ref, "msg_3"))
    await until_a_lock_waits(store, "the rewind's hold never waited for the close")

    assert not rewinding.done()
    release.set()
    await closing
    with pytest.raises(NotFoundError) as raised:
        await rewinding
    refused_as_not_found(raised, NOT_STORED)
    assert await count_rows(store, store.tables.session_turns) == 4


@on_postgres
async def test_a_close_waits_for_a_rewind(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)

    async with Open(store, ref, "msg_3") as rewind:
        removal = asyncio.create_task(remove_session(store, ref.owner_id, "c", endings=NO_ENDINGS))
        await until_a_lock_waits(store, "the close never waited for the open rewind")
        assert not removal.done()
        assert await store.query(lambda transaction: find(store, transaction, ref)) is not None
        rewind.let_go()
        assert await removal is True

    assert await count_rows(store, store.tables.session_turns) == 0
    assert await count_rows(store, store.tables.stamps) == 0


@on_postgres
async def test_no_read_of_the_session_waits_for_a_rewind(stores: Callable[..., KernelStore]) -> None:
    """Guards a read of a session's records that queues behind its rewind: each returns what stood before."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    key = await key_of(store, ref)
    sessions = store.tables.sessions
    row = select(sessions.c.turn_counter).where(sessions.c.session_key == key)

    async with Open(store, ref, "msg_3"):
        async with asyncio.timeout(NO_WAIT_SECONDS):
            assert (await store.query(lambda transaction: transaction.execute(row))).scalar_one() == 4
            assert (await current(store, ref, ["/notes/a.md"]))["/notes/a.md"].vid == vid(0x4A)
            assert await state_of(store, ref, 4) == "/four"
            assert len((await turns_page(store, ref, after=None, limit=None)).rows) == 4
            assert await store.query(lambda transaction: find(store, transaction, ref)) == key
        waiting = {"schema": f"{sessions.schema}."}
        assert (await store.query(lambda transaction: transaction.execute(LOCK_WAITERS, waiting))).scalar_one() == 0


@on_postgres
async def test_a_call_of_another_session_does_not_wait_for_a_rewind(stores: Callable[..., KernelStore]) -> None:
    store = stores(clock=SteppedClock())
    ref, other = await of_four_turns(store), await of_four_turns(store, "d")

    async with Open(store, ref, "msg_3"):
        async with asyncio.timeout(NO_WAIT_SECONDS):
            held = await store.commit(lambda transaction: resolve(store, transaction, [other]))
            assert held == {other.scope: await key_of(store, other)}
            assert (await start_turn(store, other, "msg_5")).number == 5
            assert await keep_state(store, other, 5, "/five") is None
            assert await rewound(store, other, "msg_4") == Rewind(before_turn="msg_4", turns=2, stamps=2)


@on_postgres
async def test_a_fork_that_resolved_its_source_is_not_cut_by_a_rewind(stores: Callable[..., KernelStore]) -> None:
    """Guards a rewind that passes a fork's opening, which had compared its copy with turns the rewind then removes."""
    store = stores(clock=SteppedClock())
    ref = await of_four_turns(store)
    before = await turn_rows(store, ref), await stored(store, ref)
    # A fork's commits: the making, a chunk of turns, a chunk of stamps, and the opening, held here.
    gate = Gate(skip=3)

    with seams.installed("kernel-store:before-commit", gate):
        forking = asyncio.create_task(fork_session(store, ref, people("ann"), "d", None))
        async with asyncio.timeout(NO_WAIT_SECONDS):
            await gate.reached.wait()
        rewinding = asyncio.create_task(rewound(store, ref, "msg_3"))
        await until_a_lock_waits(store, "the rewind never waited for the fork that resolved its source")
        assert not rewinding.done()
        gate.open()
        fork = (await forking).ref
        assert (await rewinding).turns == 2

    assert (await turn_rows(store, fork), await stored(store, fork)) == before
    assert [number for number, *_ in await turn_rows(store, ref)] == [1, 2]
