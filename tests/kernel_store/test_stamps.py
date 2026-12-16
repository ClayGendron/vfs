"""A session's stamps: which is current, what a flush sends, what a forgetting and a trim remove.

Each test runs on a SQLite file and on a store in memory unless it names
a place, and a test marked for both engines runs on a SQLite file and on
the Postgres leg behind ``VFS_TEST_POSTGRES_URL``. Every count is of
statements the store's engine sent or of rows read back, and none reads
a clock.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, select

from tests.support.kernel_store import (
    BOTH_ENGINES,
    IN_A_FILE,
    ON_POSTGRES,
    ON_POSTGRES_PSYCOPG,
    SQLITE_PLACES,
    START,
    Gate,
)
from vfs.authority import Authority, Principal
from vfs.kernel_store import KernelStore
from vfs.kernel_store import stamps as stamps_module
from vfs.kernel_store.rewinds import rewind_turns
from vfs.kernel_store.session_children import remove_stamps
from vfs.kernel_store.sessions import SESSION_CHILDREN, open_session
from vfs.kernel_store.stamps import (
    SESSION_STAMP_BYTES,
    STAMP_COUNTED_SESSIONS,
    STAMP_FORGET_RANGES,
    STAMP_ROW_BYTES,
    STAMP_TRIM_BYTES,
    STAMP_TRIM_ROWS,
    STAMP_TRIMS,
    STAMP_TRIMS_A_FLUSH,
    STAMPS,
    Stamp,
    StampMeter,
    current_stamps,
    forget_beneath,
    put_stamps,
    stamp_bytes,
    stamp_row,
    stamps_in_turn,
)
from vfs.session_records import SessionRef
from vfs.storage.backends.database import seams
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from vfs.kernel_store import Transaction

WINDOW = timedelta(hours=1)
# The turns a session of these tests holds, above every number a test files a stamp under.
TURNS = 64
REQUEST = "a" * 64

on_sqlite = pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
on_both_engines = pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
on_a_file_and_postgres = pytest.mark.parametrize("place", [IN_A_FILE, ON_POSTGRES], indirect=True)
on_postgres = pytest.mark.parametrize("place", [ON_POSTGRES, ON_POSTGRES_PSYCOPG], indirect=True)


def vid(number: int) -> str:
    """A vid of the stored width that reads as its number."""
    return f"{number:020x}"


def ann() -> Authority:
    return Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))


async def opened(store: KernelStore, name: str = "c", *, turns: int = TURNS) -> SessionRef:
    """A stored session of ann's that holds the turns numbered 1 to *turns*, so a stamp under one is stored."""
    ref = (await open_session(store, ann(), name, window=WINDOW)).ref
    key = await key_of(store, ref)
    rows = [{"session_key": key, "number": n, "turn_id": f"msg_{n}", "started_at": START} for n in range(1, turns + 1)]
    if rows:
        await store.commit(lambda transaction: store.insert_rows(transaction, store.tables.session_turns, rows))
    return ref


def with_kinds(store: KernelStore) -> KernelStore:
    store.register_behind(STAMPS)
    store.register_behind(STAMP_TRIMS)
    return store


async def key_of(store: KernelStore, ref: SessionRef) -> int:
    sessions = store.tables.sessions
    named = select(sessions.c.session_key).where(sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id)

    async def read(transaction: Transaction) -> int:
        return (await transaction.execute(named)).scalar_one()

    return await store.query(read)


async def stored(store: KernelStore, ref: SessionRef | None = None) -> list[tuple[Any, ...]]:
    """Every stamp row, or those of *ref*'s session: its path, turn, vid, request id and held vid, in key order."""
    stamps = store.tables.stamps
    read = select(stamps.c.path, stamps.c.turn_number, stamps.c.vid, stamps.c.request_key, stamps.c.held)
    if ref is not None:
        read = read.where(stamps.c.session_key == await key_of(store, ref))
    read = read.order_by(stamps.c.session_key, stamps.c.path, stamps.c.turn_number)

    async def rows(transaction: Transaction) -> list[tuple[Any, ...]]:
        return [tuple(row) for row in await transaction.execute(read)]

    return await store.query(rows)


async def current(store: KernelStore, ref: SessionRef, paths: Sequence[str]) -> dict[str, Stamp]:
    key = await key_of(store, ref)
    return await store.query(lambda transaction: current_stamps(store, transaction, key, paths))


async def session_stamps(store: KernelStore, ref: SessionRef, paths: Sequence[str]) -> dict[str, Stamp]:
    """What *ref*'s session holds of each of *paths*, as a call outside every turn finds it."""
    return (await stamps_in_turn(store, ref, paths, NO_TURN)).stamps


async def leave(store: KernelStore, ref: SessionRef, *rows: tuple[Any, ...]) -> None:
    """Put one stamp behind for each ``(path, turn, vid)`` or ``(path, turn, vid, request id, held)`` and drain."""
    built = [
        stamp_row(ref, path, turn, value, request_key=(rest or (None, None))[0], held=(rest or (None, None))[1])
        for path, turn, value, *rest in rows
    ]
    store.put_behind(STAMPS, built, scope=ref.scope)
    await store.drain()


class Statements:
    """Every statement a store's engine sends from now on that is no ``BEGIN``, with its bound values."""

    def __init__(self, store: KernelStore) -> None:
        self.sent: list[tuple[str, list[Any]]] = []

        @event.listens_for(store.engine.sync_engine, "before_cursor_execute")
        def record(_conn: Any, _cursor: Any, statement: str, parameters: Any, _context: Any, _many: bool) -> None:
            if not statement.startswith("BEGIN"):
                values = list(parameters.values()) if isinstance(parameters, dict) else list(parameters or ())
                self.sent.append((statement, values))

    def words(self, start: int = 0) -> list[str]:
        return [statement.split()[0] for statement, _values in self.sent[start:]]

    def measures(self, start: int = 0) -> list[Any]:
        """The session key each measure of a trim sent after *start* was bound to: its last value."""
        return [values[-1] for statement, values in self.sent[start:] if "GROUP BY" in statement]


# ---------------------------------------------------------------------------
# What a flush sends and stores
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_flush_of_stamps_of_one_turn_is_one_read_of_keys_one_delete_and_one_upsert(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a flush that sends a statement for each row, or that skips the delete of the stamps above."""
    store = with_kinds(stores())
    ref = await opened(store)
    sent = Statements(store)
    store.put_behind(STAMPS, [stamp_row(ref, f"/a/{n}.md", NO_TURN, vid(n)) for n in range(3)], scope=ref.scope)
    await store.drain()
    assert sent.words() == ["SELECT", "DELETE", "INSERT"]
    assert await stored(store) == [(f"/a/{n}.md", 0, vid(n), None, None) for n in range(3)]


@on_both_engines
async def test_a_flush_sends_one_delete_for_each_turn_number_among_its_rows(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards deletes sent out of the order of their turns, or after the upsert, which would remove its rows."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 4, vid(1)), ("/b.md", 7, vid(2)), ("/c.md", 9, vid(3)), ("/d.md", 1, vid(4)))
    sent = Statements(store)
    rows = [("/a.md", 2, vid(5)), ("/b.md", 3, vid(6)), ("/c.md", 9, vid(7)), ("/d.md", 2, vid(8))]
    store.put_behind(STAMPS, [stamp_row(ref, *row) for row in rows], scope=ref.scope)
    await store.drain()
    # The keys, the live turns among the rows' numbers, a delete for each number, and the upsert.
    assert sent.words() == ["SELECT", "SELECT", "DELETE", "DELETE", "DELETE", "INSERT"]
    assert [values[0] for statement, values in sent.sent if statement.startswith("DELETE")] == [2, 3, 9]
    assert await stored(store) == [
        ("/a.md", 2, vid(5), None, None),
        ("/b.md", 3, vid(6), None, None),
        ("/c.md", 9, vid(7), None, None),
        ("/d.md", 1, vid(4), None, None),
        ("/d.md", 2, vid(8), None, None),
    ]
    assert {
        path: stamp.vid for path, stamp in (await current(store, ref, ["/a.md", "/b.md", "/c.md", "/d.md"])).items()
    } == {
        "/a.md": vid(5),
        "/b.md": vid(6),
        "/c.md": vid(7),
        "/d.md": vid(8),
    }


@on_both_engines
async def test_a_flush_names_each_sessions_paths_in_a_list_of_its_own_and_sends_no_list_of_pairs(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a delete by a list of (session, path) pairs, which Postgres refuses past a few thousand pairs."""
    store = with_kinds(stores())
    first, second = await opened(store, "c"), await opened(store, "d")
    sent = Statements(store)
    for ref, count in ((first, 3), (second, 2)):
        store.put_behind(STAMPS, [stamp_row(ref, f"/a/{n}.md", NO_TURN, vid(n)) for n in range(count)], scope=ref.scope)
    await store.drain()
    deletes = [values for statement, values in sent.sent if statement.startswith("DELETE")]
    # Each delete binds the turn, one session's key, and that session's paths.
    assert sorted(len(values) for values in deletes) == [2 + 2, 2 + 3]
    assert {values[1] for values in deletes} == {await key_of(store, first), await key_of(store, second)}
    assert len(await stored(store)) == 5


@on_sqlite
async def test_a_stamp_of_a_session_that_is_not_stored_is_dropped_and_writes_no_row(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a stamp written under no key, or a flush that fails for a session that was removed."""
    store = with_kinds(stores())
    ref = await opened(store)
    ghost = SessionRef("ann", "never-made", None, ("ann",), "bot")
    store.put_behind(STAMPS, [stamp_row(ghost, "/a.md", NO_TURN, vid(1))], scope=ghost.scope)
    store.put_behind(STAMPS, [stamp_row(ref, "/b.md", NO_TURN, vid(2))], scope=ref.scope)
    await store.drain()
    assert await stored(store) == [("/b.md", 0, vid(2), None, None)]
    assert store.dropped == 0


@on_both_engines
async def test_the_stamp_that_arrives_last_is_the_one_stored(stores: Callable[..., KernelStore]) -> None:
    """Guards an upsert that keeps the first stamp of a path, so a session's own change would refuse its next."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 0, vid(1)))
    await leave(store, ref, ("/a.md", 0, vid(2), REQUEST, vid(1)))
    assert await stored(store) == [("/a.md", 0, vid(2), REQUEST, vid(1))]
    await leave(store, ref, ("/a.md", 0, None))
    assert await stored(store) == [("/a.md", 0, None, None, None)]


@on_sqlite
async def test_two_stamps_of_one_path_put_before_a_flush_store_the_later(stores: Callable[..., KernelStore]) -> None:
    """Guards a kind keyed by the turn too, which would hand one flush two rows the guard could not order."""
    store = with_kinds(stores())
    ref = await opened(store)
    store.put_behind(STAMPS, [stamp_row(ref, "/a.md", 5, vid(1))], scope=ref.scope)
    store.put_behind(STAMPS, [stamp_row(ref, "/a.md", 0, vid(2))], scope=ref.scope)
    assert [row["vid"] for row in store.waiting_behind(STAMPS, keys=[(*ref.scope, "/a.md")])] == [vid(2)]
    await store.drain()
    assert await stored(store) == [("/a.md", 0, vid(2), None, None)]


# ---------------------------------------------------------------------------
# Which stamp is current
# ---------------------------------------------------------------------------


@on_both_engines
async def test_a_stamp_of_a_lower_turn_written_after_a_higher_one_is_current(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a rule that reads the highest turn whatever was stored after it."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 5, vid(1)))
    await leave(store, ref, ("/a.md", 4, vid(2)))
    assert await stored(store) == [("/a.md", 4, vid(2), None, None)]
    assert await current(store, ref, ["/a.md"]) == {"/a.md": Stamp(vid(2), None, None)}
    await leave(store, ref, ("/a.md", 6, vid(4)))
    assert await current(store, ref, ["/a.md"]) == {"/a.md": Stamp(vid(4), None, None)}
    assert [row[1] for row in await stored(store)] == [4, 6]


@on_both_engines
async def test_a_stamp_under_zero_written_after_a_turns_is_current(stores: Callable[..., KernelStore]) -> None:
    """Guards a handle in no turn whose read could never clear a refusal a turn's stamp caused."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 5, vid(1)), ("/b.md", 5, vid(9)))
    await leave(store, ref, ("/a.md", 0, vid(3)))
    assert await stored(store) == [("/a.md", 0, vid(3), None, None), ("/b.md", 5, vid(9), None, None)]
    assert await current(store, ref, ["/a.md", "/b.md"]) == {
        "/a.md": Stamp(vid(3), None, None),
        "/b.md": Stamp(vid(9), None, None),
    }


@on_both_engines
async def test_a_keyed_stamp_is_returned_with_its_key_and_held_vid(stores: Callable[..., KernelStore]) -> None:
    """Guards a lookup that drops the two columns a second send of a keyed change is filled from."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 0, vid(2), REQUEST, vid(1)), ("/gone.md", 0, None, REQUEST, vid(7)))
    assert await current(store, ref, ["/a.md", "/gone.md"]) == {
        "/a.md": Stamp(vid(2), REQUEST, vid(1)),
        "/gone.md": Stamp(None, REQUEST, vid(7)),
    }


@on_both_engines
async def test_a_null_stamp_is_current_and_reads_as_none(stores: Callable[..., KernelStore]) -> None:
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 0, vid(1)))
    await leave(store, ref, ("/a.md", 0, None))
    assert await current(store, ref, ["/a.md"]) == {"/a.md": Stamp(None, None, None)}


@on_both_engines
async def test_a_path_never_stamped_is_left_out(stores: Callable[..., KernelStore]) -> None:
    """Guards a lookup that answers another session's stamp, or a path it was not asked for."""
    store = with_kinds(stores())
    ref, other = await opened(store), await opened(store, "other")
    await leave(store, ref, ("/a.md", 0, vid(1)), ("/b.md", 0, vid(2)))
    await leave(store, other, ("/never.md", 0, vid(3)))
    assert await current(store, ref, ["/a.md", "/never.md"]) == {"/a.md": Stamp(vid(1), None, None)}
    assert await current(store, ref, []) == {}


@on_sqlite
async def test_a_lookup_reads_what_waits_and_sends_a_statement_only_for_the_rest(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a lookup that reads the store for a path whose stamp still waits in this process."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/stored.md", 0, vid(1)), ("/both.md", 0, vid(2)))
    # The flush is held, so every statement counted below is the lookup's own.
    flush = Gate()
    with seams.installed("kernel-store:before-flush", flush):
        store.put_behind(STAMPS, [stamp_row(ref, "/both.md", 0, vid(3))], scope=ref.scope)
        waits = stamp_row(ref, "/waits.md", 0, None, request_key=REQUEST, held=vid(4))
        store.put_behind(STAMPS, [waits], scope=ref.scope)
        sent = Statements(store)
        assert await session_stamps(store, ref, ["/both.md", "/waits.md"]) == {
            "/both.md": Stamp(vid(3), None, None),
            "/waits.md": Stamp(None, REQUEST, vid(4)),
        }
        assert sent.words() == []
        found = await session_stamps(store, ref, ["/both.md", "/stored.md", "/never.md"])
        assert found == {"/both.md": Stamp(vid(3), None, None), "/stored.md": Stamp(vid(1), None, None)}
        assert sent.words() == ["SELECT", "SELECT"]
        ghost = SessionRef("ann", "never-made", None, ("ann",), "bot")
        assert await session_stamps(store, ghost, ["/stored.md"]) == {}
        flush.open()
        await store.drain()


@on_a_file_and_postgres
async def test_two_stores_on_one_database_hold_a_change_to_the_stamp_the_other_stored(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a stamp one process alone can read, and a late null stamp that refuses instead of costing the guard."""
    first, second = with_kinds(stores()), with_kinds(stores())
    ref = await opened(first)
    await leave(first, ref, ("/a.md", 0, vid(1)))
    assert await session_stamps(second, ref, ["/a.md"]) == {"/a.md": Stamp(vid(1), None, None)}
    await leave(second, ref, ("/a.md", 0, vid(2)))
    await leave(first, ref, ("/a.md", 0, None))
    assert await session_stamps(second, ref, ["/a.md"]) == {"/a.md": Stamp(None, None, None)}


@pytest.mark.slow
@on_both_engines
async def test_ten_thousand_paths_are_read_in_the_statements_the_budget_cuts(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a lookup whose one statement grows past the engine's list, or that reads a path at a time."""
    store = with_kinds(stores())
    ref = await opened(store)
    paths = [f"/batch/{n:05d}.md" for n in range(10_000)]
    key = await key_of(store, ref)
    stamps = store.tables.stamps
    rows = [{"session_key": key, "path": path, "turn_number": 0, "vid": vid(n)} for n, path in enumerate(paths)]
    await store.commit(lambda transaction: store.insert_rows(transaction, stamps, rows))
    sent = Statements(store)
    found = await current(store, ref, paths)
    assert len(found) == 10_000 and found[paths[-1]] == Stamp(vid(9_999), None, None)
    reads = [statement for statement, _values in sent.sent if "vfs_session_stamps" in statement]
    assert len(reads) == len(list(store.key_chunks(paths))) == 1


# ---------------------------------------------------------------------------
# Forgetting beneath a directory
# ---------------------------------------------------------------------------


@on_both_engines
async def test_forgetting_beneath_a_directory_nulls_what_is_beneath_and_nothing_beside_it(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a range that takes a sibling whose name begins as the directory's, or misses a path of wide characters."""
    store = with_kinds(stores())
    ref, other = await opened(store), await opened(store, "other")
    beside = ["/d", "/d.md", "/d0", "/d-other/c.md", "/da/e.md"]
    beneath = ["/d/a.md", "/d/sub/b.md", "/d/é.md"]
    await leave(store, ref, *((path, 0, vid(n)) for n, path in enumerate(beside + beneath)), ("/d/none.md", 0, None))
    await leave(store, other, ("/d/a.md", 0, vid(50)))
    sent = Statements(store)
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/d"], 0))
    assert sent.words() == ["SELECT", "DELETE", "INSERT"]
    found = await current(store, ref, beside + beneath)
    assert {path: found[path].vid for path in beneath} == dict.fromkeys(beneath)
    assert {path: found[path].vid for path in beside} == {path: vid(n) for n, path in enumerate(beside)}
    assert await current(store, other, ["/d/a.md"]) == {"/d/a.md": Stamp(vid(50), None, None)}


@on_both_engines
async def test_forgetting_under_a_lower_turn_deletes_the_rows_above_it_and_nulls_the_rest(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a forgetting that leaves a later turn's stamp current beneath a directory that is gone."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/d/a.md", 2, vid(1)))
    await leave(store, ref, ("/d/a.md", 5, vid(7)), ("/d/b.md", 0, vid(3)), ("/e.md", 5, vid(9)))
    await leave(store, ref, ("/d/c.md", 0, vid(4), REQUEST, vid(2)))
    before = await stored(store)
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/d"], 0))
    after = await stored(store)
    assert len(before) - len([row for row in after if row in before]) == 4
    assert after == [
        ("/d/b.md", 0, None, None, None),
        ("/d/c.md", 0, None, None, None),
        ("/e.md", 5, vid(9), None, None),
    ]
    assert await current(store, ref, ["/d/a.md", "/d/b.md", "/e.md"]) == {
        "/d/b.md": Stamp(None, None, None),
        "/e.md": Stamp(vid(9), None, None),
    }


@on_both_engines
async def test_forgetting_twice_writes_nothing_the_second_time(stores: Callable[..., KernelStore]) -> None:
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/d/a.md", 3, vid(1)), ("/d/b.md", 0, vid(2)), ("/", 0, vid(3)))
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/d"], 0))
    once = await stored(store)
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/d"], 0))
    assert await stored(store) == once == [("/", 0, vid(3), None, None), ("/d/b.md", 0, None, None, None)]


@on_sqlite
async def test_forgetting_is_cut_at_two_hundred_ranges_a_statement(stores: Callable[..., KernelStore]) -> None:
    """Guards a fan of ranges past the depth an engine takes in one expression."""
    store = with_kinds(stores())
    ref = await opened(store)
    directories = [f"/dir{n:03d}" for n in range(450)]
    await leave(store, ref, *((f"{directory}/f.md", 0, vid(n)) for n, directory in enumerate(directories)))
    sent = Statements(store)
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, directories, 0))
    assert STAMP_FORGET_RANGES == 200
    assert sent.words() == ["SELECT", "DELETE", "INSERT", "DELETE", "INSERT", "DELETE", "INSERT"]
    assert {row[2] for row in await stored(store)} == {None}
    ghost = SessionRef("ann", "never-made", None, ("ann",), "bot")
    start = len(sent.sent)
    await store.commit(lambda transaction: forget_beneath(store, transaction, ghost, directories, 0))
    assert sent.words(start) == ["SELECT"]


@on_both_engines
async def test_forgetting_beneath_the_root_nulls_every_path(stores: Callable[..., KernelStore]) -> None:
    """Guards the range of the root, whose own name already ends in the separator."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 0, vid(1)), ("/d/b.md", 0, vid(2)))
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/"], 0))
    assert [row[2] for row in await stored(store)] == [None, None]


# ---------------------------------------------------------------------------
# The trim
# ---------------------------------------------------------------------------


async def trim(store: KernelStore, *refs: SessionRef) -> None:
    for seq, ref in enumerate(refs):
        row = {"owner_id": ref.owner_id, "id": ref.id, "ref": ref, "seq": seq}
        store.put_behind(STAMP_TRIMS, [row], scope=ref.scope)
    await store.drain()


@on_both_engines
async def test_the_trim_removes_the_lowest_turns_first(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a trim that removes a session's latest stamps, or that stops at the bound and trims again at once."""
    monkeypatch.setattr(stamps_module, "SESSION_STAMP_BYTES", 4096)
    store = with_kinds(stores())
    ref, other = await opened(store), await opened(store, "other")
    turns = [1] * 6 + [2] * 6 + [3] * 8
    await leave(store, ref, *((f"/f/{n:02d}.md", turn, vid(n)) for n, turn in enumerate(turns)))
    await leave(store, other, *((f"/f/{n:02d}.md", 1, vid(n)) for n in range(4)))
    sent = Statements(store)
    await trim(store, ref)
    assert sent.words() == ["SELECT", "SELECT", "DELETE"]
    left = await stored(store, ref)
    assert {row[1] for row in left} == {3} and len(left) == 8
    assert len(left) * (STAMP_ROW_BYTES + len("/f/00.md")) <= 3072
    assert len(await stored(store, other)) == 4


@on_both_engines
async def test_the_trim_inside_one_turn_goes_in_path_order(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a session of one turn that no trim could bring under its bound."""
    monkeypatch.setattr(stamps_module, "SESSION_STAMP_BYTES", 4096)
    monkeypatch.setattr(stamps_module, "STAMP_TRIM_ROWS", 4)
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, *((f"/f/{n:02d}.md", 0, vid(n)) for n in range(20)))
    sent = Statements(store)
    await trim(store, ref)
    assert sent.words() == ["SELECT", "SELECT", "DELETE", "DELETE", "DELETE"]
    assert [row[0] for row in await stored(store)] == [f"/f/{n:02d}.md" for n in range(9, 20)]


@on_both_engines
async def test_the_trim_removes_whole_turns_and_then_from_the_last(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a trim that stops at the last turn while it alone is still over three quarters of the bound."""
    monkeypatch.setattr(stamps_module, "SESSION_STAMP_BYTES", 4096)
    store = with_kinds(stores())
    ref = await opened(store)
    turns = [1] * 4 + [2] * 16
    await leave(store, ref, *((f"/f/{n:02d}.md", turn, vid(n)) for n, turn in enumerate(turns)))
    await trim(store, ref)
    assert [(row[0], row[1]) for row in await stored(store)] == [(f"/f/{n:02d}.md", 2) for n in range(9, 20)]


@on_both_engines
async def test_a_session_under_the_bound_is_measured_and_nothing_is_deleted(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stamps_module, "SESSION_STAMP_BYTES", 4096)
    store = with_kinds(stores())
    ref = await opened(store)
    ghost = SessionRef("ann", "never-made", None, ("ann",), "bot")
    await leave(store, ref, *((f"/f/{n:02d}.md", n % 3, vid(n)) for n in range(15)))
    sent = Statements(store)
    await trim(store, ref, ghost)
    assert sent.words() == ["SELECT", "SELECT"]
    assert len(await stored(store)) == 15
    assert (SESSION_STAMP_BYTES, STAMP_TRIM_ROWS) == (16 * 1024 * 1024, 5_000)


@on_both_engines
async def test_a_path_is_charged_by_its_bytes_and_not_its_characters(stores: Callable[..., KernelStore]) -> None:
    """Guards a measure in characters, which a path of wide characters would pass the bound under."""
    store = with_kinds(stores())
    ref = await opened(store)
    wide = "/é/日本.md"
    assert (len(wide), len(wide.encode())) == (8, 13)
    await leave(store, ref, (wide, 0, vid(1)), ("/plain.md", 0, vid(2), REQUEST, None), ("/later.md", 4, None))
    key = await key_of(store, ref)
    measured = await store.query(lambda transaction: stamp_bytes(store, transaction, key))
    assert [tuple(turn) for turn in measured] == [
        (0, 2, 13 + STAMP_ROW_BYTES + len("/plain.md") + 64 + STAMP_ROW_BYTES),
        (4, 1, len("/later.md") + STAMP_ROW_BYTES),
    ]


# ---------------------------------------------------------------------------
# The meter, and the trims of one flush
# ---------------------------------------------------------------------------


def waiting_trims(store: KernelStore, refs: Sequence[SessionRef]) -> list[Any]:
    return [row["id"] for row in store.waiting_behind(STAMP_TRIMS, keys=[ref.scope for ref in refs])]


def trim_places(store: KernelStore, refs: Sequence[SessionRef]) -> dict[Any, Any]:
    """The place in line of each trim waiting among *refs*, by session id."""
    return {row["id"]: row["seq"] for row in store.waiting_behind(STAMP_TRIMS, keys=[ref.scope for ref in refs])}


@on_sqlite
async def test_a_session_is_trimmed_on_entry_and_each_mebibyte(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a session whose stamps are never measured, or measured on every put."""
    monkeypatch.setattr(stamps_module, "STAMP_COUNTED_SESSIONS", 2)
    store = with_kinds(stores())
    meter = StampMeter()
    ref = SessionRef("ann", "a", None, ("ann",), "bot")
    others = [SessionRef("ann", name, None, ("ann",), "bot") for name in ("b", "c")]
    row = stamp_row(ref, "/" + "p" * 767, 0, vid(1))
    charge = 768 + STAMP_ROW_BYTES
    assert (charge, STAMP_TRIM_BYTES, STAMP_COUNTED_SESSIONS) == (1024, 1024 * 1024, 4_096)
    due = [meter.charge(ref.scope, [row] * 64) for _ in range(40)]
    assert [index for index, trimmed in enumerate(due) if trimmed] == [0, 15, 31]
    assert meter.charge(ref.scope, []) is False
    for other in others:
        assert meter.charge(other.scope, [row]) is True
    assert meter.charge(ref.scope, [row]) is True
    assert meter.charge(ref.scope, [row]) is False
    meter.forget(ref.scope)
    meter.forget(ref.scope)
    assert meter.charge(ref.scope, [row]) is True

    fresh = StampMeter()
    put_stamps(store, fresh, ref, [row])
    put_stamps(store, fresh, ref, [row])
    assert len(store.waiting_behind(STAMPS, scope=ref.scope)) == 1
    assert waiting_trims(store, [ref]) == ["a"]
    put_stamps(store, fresh, ref, [])
    await store.drain()


@on_sqlite
async def test_a_request_id_is_charged_sixty_four_bytes(stores: Callable[..., KernelStore]) -> None:
    """Guards a keyed stamp charged as a plain one, though its row holds a request id."""
    meter = StampMeter()
    ref = SessionRef("ann", "a", None, ("ann",), "bot")
    keyed = stamp_row(ref, "/" + "p" * 703, 0, vid(1), request_key=REQUEST, held=vid(0))
    plain = stamp_row(ref, "/é" + "p" * 765, 0, vid(1))
    assert meter.charge(ref.scope, []) is True
    assert [meter.charge(ref.scope, [keyed] * 1023), meter.charge(ref.scope, [keyed])] == [False, True]
    assert [meter.charge(ref.scope, [plain] * 1023), meter.charge(ref.scope, [plain])] == [False, True]
    stores()


@on_sqlite
async def test_a_flush_trims_the_eight_put_first_and_puts_the_rest_behind_again(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards one flush that measures every session waiting, while the mount's writes wait for its commit."""
    store = with_kinds(stores())
    names = ["s11", "s03", "s07", "s01", "s12", "s05", "s09", "s02", "s10", "s04", "s08", "s06"]
    refs = [await opened(store, name) for name in names]
    keys = [await key_of(store, ref) for ref in refs]
    sent = Statements(store)
    for seq, ref in enumerate(refs):
        row = {"owner_id": ref.owner_id, "id": ref.id, "ref": ref, "seq": seq}
        store.put_behind(STAMP_TRIMS, [row], scope=ref.scope)
    await store.drain()
    assert STAMP_TRIMS_A_FLUSH == 8
    assert sorted(sent.measures()) == sorted(keys[:8])
    assert sorted(waiting_trims(store, refs)) == sorted(names[8:])
    await store.drain()
    assert sorted(sent.measures()) == sorted(keys)
    assert waiting_trims(store, refs) == []
    assert store.dropped == 0


@on_sqlite
async def test_a_later_trim_of_a_waiting_session_keeps_its_place(stores: Callable[..., KernelStore]) -> None:
    """Guards a session that keeps growing and so is always put at the back of the trims waiting."""
    store = with_kinds(stores())
    meter = StampMeter()
    refs = [SessionRef("ann", f"s{n:02d}", None, ("ann",), "bot") for n in range(3)]
    for ref in refs:
        put_stamps(store, meter, ref, [stamp_row(ref, "/a.md", 0, vid(1))])
    first = trim_places(store, refs)
    assert sorted(first.values()) == list(first.values()) and len(set(first.values())) == 3
    big = [stamp_row(refs[0], "/" + "p" * 767, 0, vid(1))] * 1024
    put_stamps(store, meter, refs[0], big)
    assert trim_places(store, refs) == first
    await store.drain()
    put_stamps(store, meter, refs[0], big)
    assert trim_places(store, refs[:1])[refs[0].id] > max(first.values())
    await store.drain()


@on_sqlite
async def test_trims_put_back_at_a_close_are_dropped_and_counted(stores: Callable[..., KernelStore]) -> None:
    """Guards a close that waits for every trim, or that loses the count of those it did not write."""
    store = with_kinds(stores())
    refs = [await opened(store, f"s{n:02d}") for n in range(12)]
    sent = Statements(store)
    for seq, ref in enumerate(refs):
        row = {"owner_id": ref.owner_id, "id": ref.id, "ref": ref, "seq": seq}
        store.put_behind(STAMP_TRIMS, [row], scope=ref.scope)
    await store.close()
    assert len(sent.measures()) == 8
    assert store.dropped == 4


# ---------------------------------------------------------------------------
# A session's stamps end with it
# ---------------------------------------------------------------------------


@on_both_engines
async def test_remove_stamps_takes_one_sessions_rows_a_chunk_at_a_time_and_no_others(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a reclaim that leaves a removed session's stamps, or that takes another session's."""
    store = with_kinds(stores())
    ref, other = await opened(store), await opened(store, "other")
    await leave(store, ref, *((f"/f/{n:02d}.md", n % 3, vid(n)) for n in range(12)))
    await leave(store, other, ("/f/00.md", 0, vid(1)))
    key = await key_of(store, ref)
    removed = [await store.commit(lambda transaction: remove_stamps(store, transaction, key, 5)) for _ in range(4)]
    assert removed == [5, 5, 2, 0]
    assert await stored(store) == [("/f/00.md", 0, vid(1), None, None)]
    assert remove_stamps in SESSION_CHILDREN


# ---------------------------------------------------------------------------
# The Postgres leg: what waits for what
# ---------------------------------------------------------------------------


@on_postgres
async def test_a_plain_read_of_a_stamp_does_not_wait_for_an_upsert_of_it(stores: Callable[..., KernelStore]) -> None:
    """Guards a change's lookup that queues behind a flush of the same session's stamps."""
    writer, reader = with_kinds(stores()), with_kinds(stores())
    ref = await opened(writer)
    await leave(writer, ref, ("/a.md", 0, vid(1)))
    key = await key_of(writer, ref)
    written, release = asyncio.Event(), asyncio.Event()

    async def upsert_and_hold(transaction: Transaction) -> None:
        row = {"session_key": key, "path": "/a.md", "turn_number": 0, "vid": vid(2), "request_key": None, "held": None}
        await writer.upsert_rows(
            transaction,
            writer.tables.stamps,
            [row],
            key=("session_key", "path", "turn_number"),
            update=("vid", "request_key", "held"),
        )
        written.set()
        await release.wait()

    holding = asyncio.ensure_future(writer.commit(upsert_and_hold))
    await written.wait()
    try:
        assert await session_stamps(reader, ref, ["/a.md"]) == {"/a.md": Stamp(vid(1), None, None)}
    finally:
        release.set()
        await holding
    assert await session_stamps(reader, ref, ["/a.md"]) == {"/a.md": Stamp(vid(2), None, None)}


@on_postgres
async def test_two_flushes_that_overlap_leave_the_higher_number_current_and_one_read_clears_it(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards the one case two processes leave two rows of a path: the next stamp stored must become current."""
    first, second = with_kinds(stores()), with_kinds(stores())
    ref = await opened(first)
    key = await key_of(first, ref)
    written, release = asyncio.Event(), asyncio.Event()

    async def write_and_hold(transaction: Transaction) -> None:
        await stamps_module.write_stamps(first, transaction, [stamp_row(ref, "/a.md", 5, vid(1))])
        written.set()
        await release.wait()

    holding = asyncio.ensure_future(first.commit(write_and_hold))
    await written.wait()
    try:
        await second.commit(
            lambda transaction: stamps_module.write_stamps(second, transaction, [stamp_row(ref, "/a.md", 0, vid(2))])
        )
    finally:
        release.set()
        await holding
    assert [row[1:3] for row in await stored(first)] == [(0, vid(2)), (5, vid(1))]
    assert await current(first, ref, ["/a.md"]) == {"/a.md": Stamp(vid(1), None, None)}
    await leave(second, ref, ("/a.md", 0, vid(3)))
    assert await stored(first) == [("/a.md", 0, vid(3), None, None)]
    assert key == await key_of(second, ref)


# ---------------------------------------------------------------------------
# No stamp is stored under a turn a rewind removed
# ---------------------------------------------------------------------------


async def remove_turns(store: KernelStore, ref: SessionRef, *numbers: int) -> None:
    """Delete the turn rows *numbers* of *ref*'s session, as a rewind leaves them, and nothing else."""
    turns = store.tables.session_turns
    key = await key_of(store, ref)
    gone = turns.delete().where(turns.c.session_key == key, turns.c.number.in_(numbers))
    await store.commit(lambda transaction: transaction.execute(gone))


@on_both_engines
async def test_a_flush_drops_a_stamp_of_a_removed_turn_and_stores_the_rest(stores: Callable[..., KernelStore]) -> None:
    """Guards a stamp stored under a dead number, which would be current wherever no later turn wrote its path."""
    store = with_kinds(stores())
    ref, other = await opened(store), await opened(store, "d")
    await remove_turns(store, ref, 4)

    rows = [stamp_row(ref, "/a.md", 4, vid(1)), stamp_row(ref, "/b.md", 3, vid(2)), stamp_row(ref, "/c.md", 0, vid(3))]
    store.put_behind(STAMPS, [*rows, stamp_row(other, "/a.md", 4, vid(4))], scope=ref.scope)
    await store.drain()

    assert await stored(store, ref) == [("/b.md", 3, vid(2), None, None), ("/c.md", 0, vid(3), None, None)]
    assert await stored(store, other) == [("/a.md", 4, vid(4), None, None)]


@on_both_engines
async def test_a_flush_of_stamps_under_zero_sends_no_read_of_live_numbers(stores: Callable[..., KernelStore]) -> None:
    store = with_kinds(stores())
    ref = await opened(store)
    sent = Statements(store)

    await leave(store, ref, ("/a.md", 0, vid(1)), ("/b.md", 0, vid(2)))

    assert sent.words() == ["SELECT", "DELETE", "INSERT"]
    assert not any("vfs_session_turns" in statement for statement, _values in sent.sent)


@on_both_engines
async def test_a_flush_reads_the_live_numbers_of_a_thousand_and_twenty_four_rows_in_one_statement(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a read of the live turns sent once a row, or once a turn, of the flush."""
    store = with_kinds(stores())
    ref = await opened(store, turns=1_024)
    await remove_turns(store, ref, *range(1, 1_025, 2))
    sent = Statements(store)

    store.put_behind(STAMPS, [stamp_row(ref, f"/f/{n}.md", n, vid(n)) for n in range(1, 1_025)], scope=ref.scope)
    await store.drain()

    reads = [statement for statement, _values in sent.sent if "vfs_session_turns" in statement]
    assert len(reads) == 1 and reads[0].startswith("SELECT")
    assert [turn for _path, turn, *_ in await stored(store, ref)] == sorted(range(2, 1_025, 2), key=str_of_path)


def str_of_path(number: int) -> str:
    """The order the stored rows come in: by path, which holds the number as text."""
    return f"/f/{number}.md"


@on_both_engines
async def test_a_late_stamp_of_a_removed_turn_leaves_a_later_live_turns_stamp_of_its_path(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards the live turns read after the delete: a dead row's delete would remove a later live turn's stamp."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/a.md", 6, vid(6)))
    await remove_turns(store, ref, 5)
    sent = Statements(store)

    await leave(store, ref, ("/a.md", 5, vid(5)))

    assert [word for word in sent.words() if word in ("DELETE", "INSERT")] == []
    assert await stored(store, ref) == [("/a.md", 6, vid(6), None, None)]
    assert (await current(store, ref, ["/a.md"]))["/a.md"].vid == vid(6)


@on_both_engines
async def test_a_forgetting_under_a_removed_turn_deletes_no_stamp_of_a_later_turn_and_writes_no_row(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards the test of a live number left out of the delete, or of the insert, of a forgetting."""
    store = with_kinds(stores())
    ref = await opened(store)
    await leave(store, ref, ("/d/a.md", 2, vid(2)))
    await leave(store, ref, ("/d/b.md", 6, vid(6)))
    await remove_turns(store, ref, 5)
    before = await stored(store, ref)

    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/d"], 5))

    assert await stored(store, ref) == before
    await store.commit(lambda transaction: forget_beneath(store, transaction, ref, ["/d"], 4))
    assert await stored(store, ref) == [("/d/a.md", 2, vid(2), None, None), ("/d/a.md", 4, None, None, None)]


@on_a_file_and_postgres
async def test_a_stamp_of_a_removed_turn_put_before_a_rewind_and_flushed_after_it_is_not_current(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a stamp that waits in one process while another process rewinds its turn."""
    first, second = with_kinds(stores()), stores()
    ref = await opened(first, turns=4)
    await leave(first, ref, ("/a.md", 2, vid(2)))
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        first.put_behind(STAMPS, [stamp_row(ref, "/a.md", 4, vid(4))], scope=ref.scope)
        await second.commit(lambda transaction: rewind_turns(second, transaction, ref, "msg_3"))
        gate.open()
        await first.drain()

    assert await stored(first, ref) == [("/a.md", 2, vid(2), None, None)]
    assert (await current(first, ref, ["/a.md"]))["/a.md"].vid == vid(2)
