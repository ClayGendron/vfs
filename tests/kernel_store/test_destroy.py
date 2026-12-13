"""The destroy pass: expired records leave only when ``destroy`` is called, in bounded chunks, dependents first.

Each test runs on a SQLite file and on a store in memory unless it names
a place, and a test marked for both engines runs on a SQLite file and on
the Postgres leg behind ``VFS_TEST_POSTGRES_URL``. Time moves only when a
test steps the store's clock. Every count is of statements the store's
engine sent, rows read back, or calls of a destroyer, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import sqlite3
from contextvars import ContextVar
from datetime import timedelta
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, select

from tests.support.grants_contract import _hold_posture
from tests.support.kernel_store import (
    BOTH_ENGINES,
    IN_A_FILE,
    PROBE_TABLE,
    SQLITE_PLACES,
    START,
    Gate,
    HeldWriter,
    SteppedClock,
    count_rows,
    file_rows,
    inserting,
    probe_kind,
    probe_rows,
    probe_table,
    probe_table_shape,
    sqlite_file_of,
    statements_of,
    without_waiting,
)
from vfs import AsyncVirtualFileSystem, Entry, RecordPlace, SQLiteStorage
from vfs.authority import Authority, Principal
from vfs.kernel_store import DESTROY_CHUNK, KernelStore, KernelStoreUnavailable, PassCursor, expiry_destroyer
from vfs.kernel_store.destroy import destroy_pass
from vfs.paths import ROOT
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.failures import StaleSnapshot
from vfs.storage.grants import LEVEL_RANK, GrantLevel

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable
    from datetime import datetime

    from vfs.kernel_store import Destroyer, Transaction

# The day the expired rows of a test expire, and a clock a day past it.
EXPIRED = START
LATER = START + timedelta(days=1)

# The pass a destroyer is running in, set by the test that runs two at once.
_PASS_NAME: ContextVar[str] = ContextVar("test_destroy_pass_name")


class Spy:
    """A destroyer that wraps another, and keeps what each call removed."""

    def __init__(self, destroyer: Destroyer) -> None:
        self.removed: list[int] = []
        self._destroyer = destroyer

    async def __call__(
        self, store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
    ) -> int:
        removed = await self._destroyer(store, transaction, now, limit, cursor)
        self.removed.append(removed)
        return removed


async def _expiring(store: KernelStore, *, expired: int, live: int = 0, none: int = 0) -> Table:
    """The probe table, with *expired* rows past their expiry, *live* rows that are not, and *none* with none."""
    table = await probe_table(store)
    for owner, count, expires_at in (
        ("old", expired, EXPIRED),
        ("live", live, LATER + timedelta(days=9)),
        ("none", none, None),
    ):
        if count:
            await store.commit(inserting(table, _named(owner, count, expires_at), store))
    return table


def _named(owner: str, count: int, expires_at: datetime | None) -> list[dict[str, object]]:
    """*count* probe rows of *owner*, whose names carry the owner: the destroyers here key on the name alone."""
    rows = probe_rows(count, owner=owner, expires_at=expires_at)
    return [{**row, "name": f"{owner}-{row['name']}"} for row in rows]


def _probe_destroyer(table: Table) -> Destroyer:
    return expiry_destroyer(table, key=table.c.name, expires=table.c.expires_at)


def _later_store(stores: Callable[..., KernelStore]) -> KernelStore:
    return stores(clock=SteppedClock(LATER))


def _deletes(sent: list[Any]) -> list[Any]:
    return [item for item in sent if item.sql.startswith("DELETE")]


# ---------------------------------------------------------------------------
# A pass
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_record_past_its_expiry_is_still_there_until_a_destroy_pass(stores: Callable[..., KernelStore]) -> None:
    """Guards a store that removes an expired record by itself, before anyone asked for a destroy pass."""
    clock = SteppedClock(EXPIRED - timedelta(days=1))
    store = stores(clock=clock)
    table = await _expiring(store, expired=3)
    store.register_destroyer("probe", _probe_destroyer(table))
    clock.step(2 * 86_400)
    kept = await count_rows(store, table)
    assert (kept, await store.destroy_expired(), await count_rows(store, table)) == (3, 3, 0)


@pytest.mark.slow
@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_pass_removes_expired_rows_in_chunks_of_five_thousand(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass that removes everything in one statement, or more than its chunk in one transaction."""
    store = _later_store(stores)
    table = await _expiring(store, expired=12_000, live=100)
    spy = Spy(_probe_destroyer(table))
    store.register_destroyer("probe", spy)
    sent = statements_of(store)
    removed = await store.destroy_expired()
    assert (removed, len(_deletes(sent)), spy.removed) == (12_000, 4, [5_000, 5_000, 2_000, 0])
    assert (await count_rows(store, table), DESTROY_CHUNK) == (100, 5_000)


@pytest.mark.slow
@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_pass_goes_on_until_nothing_expired_is_left(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass that stops at a cap of chunks and leaves expired rows for a later pass."""
    store = _later_store(stores)
    table = await _expiring(store, expired=60_000)
    spy = Spy(_probe_destroyer(table))
    store.register_destroyer("probe", spy)
    sent = statements_of(store)
    assert await store.destroy_expired() == 60_000
    assert (len(_deletes(sent)), spy.removed) == (13, [5_000] * 12 + [0])


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_nothing_is_removed_until_destroy_is_called(stores: Callable[..., KernelStore]) -> None:
    """Guards a store that removes records after a count of its writes, a count of flushes, or at close."""
    store = _later_store(stores)
    table = await _expiring(store, expired=3)
    spy = Spy(_probe_destroyer(table))
    store.register_destroyer("probe", spy)
    kind = probe_kind(table)
    store.register_behind(kind)
    for index in range(2_000):
        await store.commit(inserting(table, probe_rows(1, owner=f"c{index}"), store))
    for index in range(20):
        store.put_behind(kind, probe_rows(1, owner=f"f{index}"))
        await store.drain()
    left = await count_rows(store, table)
    await store.close()
    assert (spy.removed, left) == ([], 2_023)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_cancelled_pass_has_removed_whole_chunks(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass whose cancellation lands a part of a chunk, or undoes a chunk already committed."""
    store = _later_store(stores)
    table = await _expiring(store, expired=12_000)
    store.register_destroyer("probe", _probe_destroyer(table))
    gate = Gate(skip=1)
    with seams.installed("kernel-store:before-commit", gate):
        destroying = asyncio.ensure_future(store.destroy_expired())
        await gate.reached.wait()
        destroying.cancel()
        gate.open()
        with pytest.raises(asyncio.CancelledError):
            await destroying
    assert await count_rows(store, table) == 7_000


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_two_passes_at_once_remove_each_row_once(stores: Callable[..., KernelStore]) -> None:
    """Guards two processes' passes that remove one row twice, count it twice, or deadlock."""
    first, second = _later_store(stores), _later_store(stores)
    table = await _expiring(first, expired=2_000)
    for store in (first, second):
        store.register_destroyer("probe", _probe_destroyer(table))
    removed = await asyncio.gather(first.destroy_expired(), second.destroy_expired())
    assert (sum(removed), await count_rows(first, table)) == (2_000, 0)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_two_passes_at_once_keep_a_cursor_each(stores: Callable[..., KernelStore]) -> None:
    """Guards a per-pass cursor kept where two passes at once share it, so one resumes from the other's place.

    Each pass runs the same destroyer, which stages its own pass's name
    and step; a shared cursor would hand one pass the other's staged value.
    """
    store = _later_store(stores)
    seen: dict[str, list[str | None]] = {"a": [], "b": []}

    async def stepping(
        _owner: KernelStore, _transaction: Transaction, _now: datetime, _limit: int, cursor: PassCursor
    ) -> int:
        name = _PASS_NAME.get()
        seen[name].append(cursor.after)
        step = 0 if cursor.after is None else int(cursor.after.rsplit("-", 1)[1]) + 1
        if step == 3:
            return 0
        cursor.stage(f"{name}-{step}")
        return 1

    async def always() -> bool:
        return True

    async def let_the_other_go() -> None:
        await asyncio.sleep(0)

    async def named_pass(name: str) -> int:
        _PASS_NAME.set(name)
        return await destroy_pass(store, [stepping], label="probe", keeps_records=always, between=let_the_other_go)

    assert await asyncio.gather(named_pass("a"), named_pass("b")) == [3, 3]
    assert seen == {name: [None, f"{name}-0", f"{name}-1", f"{name}-2"] for name in ("a", "b")}


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_two_destroyers_of_one_pass_keep_a_cursor_each(stores: Callable[..., KernelStore]) -> None:
    """Guards one cursor shared by every destroyer of a pass, so the second starts from the first one's place."""
    store = _later_store(stores)
    seen: dict[str, list[str | None]] = {"a": [], "b": []}

    def stepping(name: str) -> Destroyer:
        async def destroy(
            _owner: KernelStore, _transaction: Transaction, _now: datetime, _limit: int, cursor: PassCursor
        ) -> int:
            seen[name].append(cursor.after)
            step = 0 if cursor.after is None else int(cursor.after.rsplit("-", 1)[1]) + 1
            if step == 3:
                return 0
            cursor.stage(f"{name}-{step}")
            return 1

        return destroy

    await probe_table(store)  # a place with a kernel table, which a pass sweeps
    store.register_destroyer("a", stepping("a"))
    store.register_destroyer("b", stepping("b"))
    assert await store.destroy_expired() == 6
    assert seen == {name: [None, f"{name}-0", f"{name}-1", f"{name}-2"] for name in ("a", "b")}


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_place_staged_by_a_failed_try_is_never_kept(stores: Callable[..., KernelStore]) -> None:
    """Guards a retried chunk that keeps the place its failed try staged, so a later chunk resumes from it.

    The second chunk stages a place and fails with a retryable conflict;
    its retry reads the first chunk's place and stages nothing, and the
    third chunk still reads the first chunk's place.
    """
    store = _later_store(stores)
    seen: list[str | None] = []

    async def failing_once(
        _owner: KernelStore, _transaction: Transaction, _now: datetime, _limit: int, cursor: PassCursor
    ) -> int:
        seen.append(cursor.after)
        try_number = len(seen)
        if try_number == 1:
            cursor.stage("first")
            return 1
        if try_number == 2:
            cursor.stage("failed")
            raise StaleSnapshot("fail the second chunk's first try")
        return 1 if try_number == 3 else 0

    await probe_table(store)  # a place with a kernel table, which a pass sweeps
    store.register_destroyer("probe", failing_once)
    assert await store.destroy_expired() == 2
    assert seen == [None, "first", "first", "first"]


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
@pytest.mark.parametrize("flush", ["lands", "fails"])
async def test_a_flush_runs_between_two_chunks(stores: Callable[..., KernelStore], flush: str) -> None:
    """Guards a pass that keeps the store's own flush waiting behind every chunk of a pass."""
    store = _later_store(stores)
    table = await _expiring(store, expired=12_000)
    store.register_destroyer("probe", _probe_destroyer(table))
    kind = probe_kind(table)
    store.register_behind(kind)
    sent = statements_of(store)
    gate = Gate()
    with seams.installed("kernel-store:before-commit", gate):
        destroying = asyncio.ensure_future(store.destroy_expired())
        await gate.reached.wait()
        counter = 1 if flush == "lands" else None
        store.put_behind(kind, [{**row, "counter": counter} for row in probe_rows(3, owner="behind")])
        gate.open()
        removed = await destroying
    order = [item.sql.split()[0] for item in sent if item.sql.startswith(("INSERT", "DELETE"))]
    assert (removed, [verb for verb, _ in itertools.groupby(order)][:3]) == (12_000, ["DELETE", "INSERT", "DELETE"])


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
@pytest.mark.parametrize(("counter", "stored"), [pytest.param(1, 3, id="lands"), pytest.param(None, 0, id="fails")])
async def test_rows_a_failed_flush_holds_are_flushed_between_two_chunks(
    place: RecordPlace, stores: Callable[..., KernelStore], counter: int | None, stored: int
) -> None:
    """Guards a pass that does not wake the task between two chunks, so rows it holds wait for the whole pass.

    The rows wait behind a flush that failed while the file's writer was
    held, and nothing but the pass wakes the task: the mutant it kills
    drops the wake between two chunks, and leaves no write between them.
    """
    store = _later_store(stores)
    table = await _expiring(store, expired=DESTROY_CHUNK + 1)
    store.register_destroyer("probe", _probe_destroyer(table))
    kind = probe_kind(table)
    store.register_behind(kind)
    without_waiting(store)
    holder = HeldWriter(sqlite_file_of(place))
    holder.hold()
    try:
        store.put_behind(kind, [{**row, "counter": counter} for row in probe_rows(3, owner="behind")])
        with pytest.raises(KernelStoreUnavailable):
            await store.drain()
    finally:
        holder.release()
    sent = statements_of(store)
    removed = await store.destroy_expired()
    order = [item.sql.split()[0] for item in sent if item.sql.startswith(("INSERT", "DELETE"))]
    verbs = [verb for verb, _ in itertools.groupby(order)]
    stored_now = await count_rows(store, table)
    assert (removed, verbs[:3], stored_now) == (DESTROY_CHUNK + 1, ["DELETE", "INSERT", "DELETE"], stored)


async def test_a_root_that_masks_destroy_runs_no_pass(tmp_path: pathlib.Path) -> None:
    """Guards a masked destroy that still reclaims records, and a file system of its own that cannot reclaim them."""
    path = str(tmp_path / "knowledge.db")
    masked = AsyncVirtualFileSystem(storage=SQLiteStorage(path=path), deny_ops={"destroy"})
    store = masked._kernel_store
    store.clock = SteppedClock(LATER)
    table = await _expiring(store, expired=3)
    spy = Spy(_probe_destroyer(table))
    store.register_destroyer("probe", spy)
    refused = await masked.destroy()
    await masked.close()
    unmasked = AsyncVirtualFileSystem(storage=SQLiteStorage(path=path))
    unmasked._kernel_store.clock = SteppedClock(LATER)
    unmasked._kernel_store.register_destroyer("probe", _probe_destroyer(table))
    destroyed = await unmasked.destroy()
    await unmasked.close()
    assert (refused.success, spy.removed, destroyed.success, file_rows(tmp_path / "knowledge.db", PROBE_TABLE)) == (
        False,
        [],
        True,
        0,
    )


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_destroyer_with_small_batches_is_called_until_it_finds_nothing(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a pass that ends a destroyer's turn when a call removes less than its limit."""
    store = _later_store(stores)
    table = await _expiring(store, expired=300)

    async def by_hundreds(
        owner: KernelStore, transaction: Transaction, now: datetime, _limit: int, _cursor: PassCursor
    ) -> int:
        return await owner.delete_expired(
            transaction, table, key=table.c.name, expires=table.c.expires_at, now=now, limit=100
        )

    spy = Spy(by_hundreds)
    store.register_destroyer("probe", spy)
    assert (await store.destroy_expired(), spy.removed) == (300, [100, 100, 100, 0])


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_destroyer_is_registered_once(stores: Callable[..., KernelStore]) -> None:
    """Guards two destroyers of one name, of which a pass would run one twice or one never."""
    store = stores()
    table = await probe_table(store)
    store.register_destroyer("probe", _probe_destroyer(table))
    with pytest.raises(ValueError, match="already"):
        store.register_destroyer("probe", _probe_destroyer(table))


# ---------------------------------------------------------------------------
# expiry_destroyer
# ---------------------------------------------------------------------------


async def _family(store: KernelStore) -> tuple[Table, Table]:
    """A parent table with an expiry and a dependent table that holds the parent's key, made in a commit."""
    metadata = MetaData()
    schema = store.tables.meta.schema
    parents = Table(
        "vfs_kernel_parents",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("expires_at", DateTime(timezone=True)),
        schema=schema,
    )
    dependents = Table(
        "vfs_kernel_dependents",
        metadata,
        Column("parent_id", Integer, primary_key=True),
        Column("number", Integer, primary_key=True),
        Column("note", String(16)),
        schema=schema,
    )

    async def make(transaction: Transaction) -> None:
        await (await transaction.connection()).run_sync(metadata.create_all, checkfirst=True)

    await store.commit(make)
    return parents, dependents


async def _families(store: KernelStore, parents: Table, dependents: Table, *, expired: int, each: int) -> None:
    """*expired* expired parents with *each* dependents, and one live parent, id 0, with 2."""
    parent_rows = [{"id": 0, "expires_at": LATER + timedelta(days=9)}]
    parent_rows += [{"id": index, "expires_at": EXPIRED} for index in range(1, expired + 1)]
    dependent_rows = [{"parent_id": 0, "number": number, "note": "live"} for number in range(2)]
    dependent_rows += [
        {"parent_id": index, "number": number, "note": "old"}
        for index in range(1, expired + 1)
        for number in range(each)
    ]

    async def fill(transaction: Transaction) -> None:
        await store.insert_rows(transaction, parents, parent_rows)
        await store.insert_rows(transaction, dependents, dependent_rows)

    await store.commit(fill)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_an_expiry_destroyer_removes_dependents_before_parents(stores: Callable[..., KernelStore]) -> None:
    """Guards a destroyer that removes a parent before its dependents, or more than its limit in one call."""
    store = _later_store(stores)
    parents, dependents = await _family(store)
    await _families(store, parents, dependents, expired=3, each=4)
    destroyer = expiry_destroyer(
        parents, key=parents.c.id, expires=parents.c.expires_at, dependents=(dependents.c.parent_id,)
    )
    calls: list[tuple[int, int, int]] = []
    for _ in range(4):
        removed = await store.commit(lambda transaction: destroyer(store, transaction, store.now(), 5, PassCursor()))
        calls.append((removed, await count_rows(store, parents), await count_rows(store, dependents)))
    assert calls == [(5, 4, 9), (5, 4, 4), (5, 1, 2), (0, 1, 2)]


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_an_expiry_destroyer_binds_the_same_values_at_any_size(stores: Callable[..., KernelStore]) -> None:
    """Guards a destroyer that binds a list of the keys it found, which grows to an engine's cap."""
    store = _later_store(stores)
    parents, dependents = await _family(store)
    destroyer = expiry_destroyer(
        parents, key=parents.c.id, expires=parents.c.expires_at, dependents=(dependents.c.parent_id,)
    )
    shapes: list[set[tuple[str, int]]] = []
    for expired in (3, 2_000):
        await _families(store, parents, dependents, expired=expired, each=2)
        sent = statements_of(store)
        await store.commit(lambda transaction: destroyer(store, transaction, store.now(), DESTROY_CHUNK, PassCursor()))
        shapes.append({(item.sql, item.binds) for item in _deletes(sent)})
        await store.commit(lambda transaction: transaction.execute(dependents.delete()))
        await store.commit(lambda transaction: transaction.execute(parents.delete()))
    assert (shapes[0], len(shapes[0])) == (shapes[1], 2)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_an_expiry_destroyer_that_spends_its_limit_on_dependents_stops(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a destroyer that goes on to a second dependent, or to the parents, with nothing of its limit left."""
    store = _later_store(stores)
    parents, dependents = await _family(store)
    await _families(store, parents, dependents, expired=2, each=3)
    destroyer = expiry_destroyer(
        parents,
        key=parents.c.id,
        expires=parents.c.expires_at,
        dependents=(dependents.c.parent_id, dependents.c.number),
    )
    sent = statements_of(store)
    removed = await store.commit(lambda transaction: destroyer(store, transaction, store.now(), 4, PassCursor()))
    assert (removed, len(_deletes(sent))) == (4, 1)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_row_with_no_expiry_is_never_removed(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass that reads a null expiry as long past: a session with no lifetime would be removed."""
    clock = SteppedClock(LATER)
    store = stores(clock=clock)
    table = await _expiring(store, expired=2, none=3)
    store.register_destroyer("probe", _probe_destroyer(table))
    clock.step(365 * 86_400)
    assert (await store.destroy_expired(), await count_rows(store, table)) == (2, 3)


# ---------------------------------------------------------------------------
# The public destroy
# ---------------------------------------------------------------------------


async def test_the_public_destroy_runs_one_pass(tmp_path: pathlib.Path) -> None:
    """Guards a public destroy that reclaims no record, or reclaims them for another mount's trash or a refused caller.

    Under the default posture every caller may write the root, so a caller
    is refused here by a posture of ``none`` and no grant.
    """
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")))
    store = fs._kernel_store
    store.clock = SteppedClock(LATER)
    table = await _expiring(store, expired=3)
    spy = Spy(_probe_destroyer(table))
    store.register_destroyer("probe", spy)
    destroyed = await fs.destroy()
    found = [removed for removed in spy.removed if removed]
    await fs.add_mount(SQLiteStorage(path=str(tmp_path / "other.db")), "/m")
    await store.commit(inserting(table, _named("again", 3, EXPIRED), store))
    spy.removed.clear()
    other = await fs.destroy("/m/.vfs/trash")
    beneath = await fs.destroy("/.vfs/trash/gone")
    assert (await fs.set_posture("/", "none")).success
    refused = await fs.destroy(authority=Authority.of(Principal("bob")))
    left = await count_rows(store, table)
    await fs.close()
    assert (destroyed.success, destroyed.errors, found) == (True, [], [3])
    assert ([result.success for result in (other, beneath, refused)], spy.removed, left) == (
        [True, False, False],
        [],
        3,
    )


async def test_a_destroy_beneath_the_head_runs_no_pass(tmp_path: pathlib.Path) -> None:
    """Guards the test for the root's trash read with no verb, whose assert fails on a path beneath the head."""
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")))
    passes = _counted_passes(fs._kernel_store)
    assert (await fs.write(path="/f.txt", content="x")).success
    assert (await fs.delete("/f.txt")).success
    destroyed = await fs.destroy("/.vfs/trash/f.txt")
    await fs.close()
    assert (destroyed.success, len(destroyed.rows), passes) == (True, 1, [])


async def test_only_the_system_actor_runs_the_retention_pass_below_read_write(tmp_path: pathlib.Path) -> None:
    """Guards a head judged by the caller's grants, or by the labels on the entries, where the posture rows rule."""
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db"), trash_days=0))
    passes = _counted_passes(fs._kernel_store)
    bob, carol, system = Authority.of(Principal("bob")), Authority.of(Principal("carol")), Authority.system()
    denied = (str(ErrorKind.permission_denied), 0)

    async def answers(*callers: Authority) -> list[tuple[str | None, int]]:
        found: list[tuple[str | None, int]] = []
        for who in callers:
            before = len(passes)
            result = await fs.destroy(authority=who)
            found.append((None if result.success else str(result.errors[0].kind), len(passes) - before))
        return found

    assert await answers(carol) == [(None, 1)]
    assert (await fs.set_posture("/empty", "none", authority=system)).success
    assert await answers(carol) == [denied]
    assert (await fs.set_posture("/empty", "read_write", authority=system)).success
    assert await answers(carol) == [(None, 1)]
    assert (await fs.write(path="/closed/f.txt", content="x", parents=True, authority=system)).success
    storage = fs._mounts[ROOT].storage
    await _hold_posture(cast("Any", storage)._host, "/closed", "none")
    assert await _labels_below(storage, "read_write") == 0
    assert await answers(carol) == [denied]
    assert (await fs.set_posture("/closed", "read_write", authority=system)).success
    assert (await fs.set_posture("/", "none", authority=system)).success
    assert (await fs.grant("/", "bob", "read_write", authority=system)).success
    assert await answers(bob, carol, system) == [denied, denied, (None, 1)]
    assert (await fs.write(path="/g.txt", content="x", authority=system)).success
    assert (await fs.delete("/g.txt", authority=system)).success
    assert await answers(bob, carol, system) == [denied, denied, (None, 1)]
    await fs.close()


async def test_a_public_destroy_makes_no_kernel_table(tmp_path: pathlib.Path) -> None:
    """Guards a destroy pass that makes the kernel's tables in a file that kept no record."""
    path = tmp_path / "knowledge.db"
    storage = SQLiteStorage(path=str(path))
    assert (await storage.write(entries=[Entry(path="/a.txt", content="kept")])).success
    before = _tables(path)
    assert storage.record_place is not None
    store = KernelStore(storage.record_place)
    store.register_destroyer("probe", _probe_destroyer(probe_table_shape(store)))
    removed = await store.destroy_expired()
    after = _tables(path)
    await store.close()
    await storage.close()
    kernel = [[name for name in tables if name.startswith("vfs_kernel")] for tables in (before, after)]
    assert (removed, kernel) == (0, [[], []])


async def test_a_failed_pass_is_a_warning_on_the_destroy(
    tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Guards a failed pass that fails the destroy of the trash, or raises from it, or says nothing."""
    path = tmp_path / "knowledge.db"
    storage = SQLiteStorage(path=str(path))
    fs = AsyncVirtualFileSystem(storage=storage)
    store = fs._kernel_store
    store.clock = SteppedClock(LATER)
    assert (await fs.ls("/")).success
    await store.drain()
    table = await _expiring(store, expired=3)
    store.register_destroyer("probe", _probe_destroyer(table))
    without_waiting(store)
    holder = HeldWriter(path)

    async def hold() -> None:
        # The storage's first commit starts a statistics pass, a writer of this file: the holder's grab
        # blocks the loop, so a pass still open could never end, and the grab would wait out its limit.
        await cast("Any", storage)._host.settle_statistics()
        holder.hold()
        seams.clear("kernel-store:before-try")

    caplog.set_level(logging.WARNING, logger="vfs.kernel_store.destroy")
    try:
        with seams.installed("kernel-store:before-try", hold):
            destroyed = await fs.destroy()
    finally:
        holder.release()
    await fs.close()
    assert (destroyed.success, [error.severity for error in destroyed.errors]) == (True, [Severity.warning])
    assert destroyed.errors[0].message.startswith(
        "Unavailable: the retention pass ran, and the kernel's expired records were not removed: "
    )
    destroy_warnings = [
        rec for rec in caplog.records if rec.levelno == logging.WARNING and rec.name == "vfs.kernel_store.destroy"
    ]
    assert (len(destroy_warnings), file_rows(path, PROBE_TABLE)) == (1, 3)


async def test_a_destroy_pass_of_a_place_that_is_not_a_database_fails(tmp_path: pathlib.Path) -> None:
    """Guards a pass whose look for the kernel's tables fails raw, where every caller expects the store's one error."""
    path = tmp_path / "knowledge.db"
    path.write_bytes(b"this file is no database at all, and SQLite says so" * 100)
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)))
    store.register_destroyer("probe", _probe_destroyer(probe_table_shape(store)))
    with pytest.raises(KernelStoreUnavailable):
        await store.destroy_expired()
    await store.close()


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_closed_store_destroys_nothing(stores: Callable[..., KernelStore]) -> None:
    """Guards a pass on a closed store that opens its engine again."""
    store = stores()
    table = await probe_table(store)
    store.register_destroyer("probe", _probe_destroyer(table))
    await store.close()
    with pytest.raises(KernelStoreUnavailable):
        await store.destroy_expired()


async def test_a_retention_pass_that_fails_a_slice_runs_no_store_pass(tmp_path: pathlib.Path, monkeypatch) -> None:
    """Guards a retention pass whose slice fails mid-way from still triggering the kernel store destroy pass."""
    path = tmp_path / "knowledge.db"
    storage = SQLiteStorage(path=str(path), trash_days=0)
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/a.txt", content="alpha")).success is True
    assert (await fs.write(path="/b.txt", content="beta")).success is True
    assert (await fs.delete("/a.txt")).success is True
    assert (await fs.delete("/b.txt")).success is True
    store = fs._kernel_store
    store.clock = SteppedClock(LATER)
    table = await _expiring(store, expired=3)
    store.register_destroyer("probe", _probe_destroyer(table))
    passes = _counted_passes(store)
    monkeypatch.setattr(type(storage._host), "membership_budget", property(lambda _self: 1))

    async def fail_second_slice() -> None:
        seams.clear("retention:after-slice")
        # Close the mount below open posture so the second slice refuses before purging.
        assert (await fs.set_posture("/", "read", authority=Authority.system())).success is True

    with seams.installed("retention:after-slice", fail_second_slice):
        destroyed = await fs.destroy(authority=Authority.of(Principal("alice")))
    assert destroyed.success is False
    assert [error.kind for error in destroyed.errors] == [ErrorKind.permission_denied]
    assert len(destroyed.rows) == 1
    assert passes == []
    assert await count_rows(store, table) == 3
    await fs.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _tables(path: pathlib.Path) -> list[str]:
    """The names of the tables in the SQLite file at *path*, sorted."""
    connection = sqlite3.connect(path)
    try:
        return sorted(row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))
    finally:
        connection.close()


def _counted_passes(store: KernelStore) -> list[int]:
    """The kernel passes *store* runs from here on, one entry a pass, holding the rows it removed."""
    passes: list[int] = []
    original = store.destroy_expired

    async def counted() -> int:
        removed = await original()
        passes.append(removed)
        return removed

    setattr(store, "destroy_expired", counted)  # noqa: B010
    return passes


async def _labels_below(storage: Any, level: GrantLevel) -> int:
    """The entry rows whose everyone label is below *level*."""
    host = storage._host
    entry = host.tables.entry
    stmt = select(entry.c.id).where(entry.c.everyone_level < LEVEL_RANK[level])
    async with host.session_factory() as session:
        return len((await session.execute(stmt)).all())
