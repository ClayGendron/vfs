"""Call-log lifetime, bounded destroy removal, in-memory storage, and log=False off switch."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, func, inspect, select, text, update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import Pool
from ulid import ULID

from tests.support.kernel_store import (
    BOTH_ENGINES,
    ON_POSTGRES,
    ON_POSTGRES_PSYCOPG,
    START,
    Gate,
    Sent,
    SteppedClock,
    records,
    statements_of,
)
from tests.support.server_schemas import server_storage
from vfs import (
    AsyncVirtualFileSystem,
    Entry,
    PostgresStorage,
    RecordPlace,
    SQLiteStorage,
    VirtualFileSystem,
    policy,
)
from vfs.authority import Authority, Principal
from vfs.call_ids import _epoch_ms, current_call, current_call_id, floor_ulid, ulid_at
from vfs.call_log import LOG_LIFETIME
from vfs.decisions import Decision
from vfs.kernel_store import DESTROY_CHUNK, KernelStore, PassCursor
from vfs.kernel_store import destroy as destroy_mod
from vfs.kernel_store.calls import call_writers_destroyer
from vfs.kernel_store.destroy import cutoff_and_ulid_floor as _cutoff_and_floor
from vfs.results import ResultError, Severity
from vfs.steps import Step
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.failures import StaleSnapshot

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence
    from pathlib import Path

    from vfs.kernel_store import Transaction

ALICE = Authority.of(Principal("alice@example.com"))
BOB = Authority.of(Principal("bob@example.com"))
SYSTEM = Authority.system()
SERVER_ENGINES = [ON_POSTGRES, ON_POSTGRES_PSYCOPG]
_SERVER_URLS = {"postgres": "VFS_TEST_POSTGRES_URL", "postgres_psycopg": "VFS_TEST_POSTGRES_PSYCOPG_URL"}


@pytest.fixture
async def place(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[RecordPlace]:
    """Provide a SQLite file or live Postgres schema place for call-log lifetime tests."""
    kind = request.param
    if kind == "file":
        found = SQLiteStorage(path=str(tmp_path / "call_log_lifetime.db")).record_place
        assert found is not None
        yield found
        return
    async with server_storage(_SERVER_URLS[kind]) as storage:
        found = storage.record_place
        assert found is not None
        yield found


def _storage_for(
    place: RecordPlace,
    *,
    trash_days: int = 90,
    history_days: int = 365,
) -> SQLiteStorage | PostgresStorage:
    if place.schema is None:
        return SQLiteStorage(path=str(place.label), trash_days=trash_days, history_days=history_days)
    return PostgresStorage(url=place.url, schema=place.schema, trash_days=trash_days, history_days=history_days)


def _make_fs(
    place: RecordPlace,
    *,
    start: datetime = START,
    log: bool = True,
    log_text: bool = True,
    log_lifetime: timedelta | None = LOG_LIFETIME,
    deny_ops: Any = (),
    policies: tuple[Any, ...] = (),
    trash_days: int = 90,
    history_days: int = 365,
) -> tuple[AsyncVirtualFileSystem, SQLiteStorage | PostgresStorage, SteppedClock]:
    storage = _storage_for(place, trash_days=trash_days, history_days=history_days)
    fs = AsyncVirtualFileSystem(
        storage=storage,
        log=log,
        log_text=log_text,
        log_lifetime=log_lifetime,
        deny_ops=deny_ops,
        policies=policies,
    )
    clock = SteppedClock(start)
    fs._kernel_store.clock = clock
    return fs, storage, clock


def _call_row(call_id: str, started_at: datetime, *, verb: str = "read", path: str = "/a.txt") -> dict[str, object]:
    return {
        "call_id": call_id,
        "parent_call_id": None,
        "started_at": started_at,
        "elapsed_ns": 1_000,
        "verb": verb,
        "status": "ok",
        "error_kind": None,
        "exit_code": None,
        "rows": 1,
        "rows_changed": None,
        "actor": "alice@example.com",
        "actor_kind": "user",
        "provenance": "constructed",
        "owner_key": None,
        "source_identity": None,
        "mount": "/",
        "mounts": 1,
        "path": path,
        "target": None,
        "path_count": 1,
        "paths": None,
        "session_owner_id": None,
        "session_id": None,
        "turn_id": None,
        "turn_number": None,
        "job_id": None,
        "request_key": None,
        "client": None,
        "arguments": None,
        "line": None,
        "stdout": None,
        "stderr": None,
        "error_message": None,
        "stdout_chars": None,
        "stderr_chars": None,
        "clipped": False,
        "version": None,
        "vid": None,
    }


def _writer_row(
    writer_id: str,
    *,
    started_at: datetime,
    written_at: datetime,
    complete_through: datetime,
    ended_at: datetime | None,
) -> dict[str, object]:
    return {
        "writer": writer_id,
        "host": "test-host",
        "pid": 1234,
        "started_at": started_at,
        "written_at": written_at,
        "complete_through": complete_through,
        "ended_at": ended_at,
        "rows_put": 10,
        "rows_written": 10,
        "rows_dropped": 0,
    }


def _loss_row(
    writer_id: str,
    episode: int,
    *,
    first_started_at: datetime,
    last_started_at: datetime,
    recorded_at: datetime,
    reason: str = "bound",
    rows: int = 5,
) -> dict[str, object]:
    return {
        "writer": writer_id,
        "episode": episode,
        "reason": reason,
        "rows": rows,
        "first_started_at": first_started_at,
        "last_started_at": last_started_at,
        "recorded_at": recorded_at,
    }


async def _fetch_table(place: RecordPlace, name: str) -> list[dict[str, Any]]:
    store = KernelStore(place)
    try:
        table = getattr(store.tables, name)
        key_cols = list(table.primary_key.columns)

        async def load(transaction: Transaction) -> list[dict[str, Any]]:
            result = await transaction.execute(select(table).order_by(*key_cols))
            return [dict(row._mapping) for row in result.all()]

        return await store.query(load)
    finally:
        await store.close()


async def _count_table(store: KernelStore, name: str) -> int:
    table = getattr(store.tables, name)

    async def load(transaction: Transaction) -> int:
        return int((await transaction.execute(select(func.count()).select_from(table))).scalar_one())

    return await store.query(load)


async def _seed_calls(
    store: KernelStore,
    call_rows: list[dict[str, object]],
    subject_rows: Sequence[dict[str, object]] = (),
) -> None:
    async def insert_all(transaction: Transaction) -> None:
        if call_rows:
            await store.insert_rows(transaction, store.tables.calls, call_rows)
        if subject_rows:
            await store.insert_rows(transaction, store.tables.call_subjects, subject_rows)

    await store.commit(insert_all)


async def _query_mount_rows(storage: SQLiteStorage | PostgresStorage, table_attr: str) -> list[dict[str, Any]]:
    host = storage._host
    table = getattr(host.tables, table_attr)
    async with host.session_factory() as session:
        result = await session.execute(select(table))
        return [dict(row._mapping) for row in result.all()]


# ---------------------------------------------------------------------------
# Spec-named tests (all 22)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_log_false_writes_no_row_and_opens_no_store(place: RecordPlace, tmp_path: Path) -> None:
    """log=False opens no kernel store engine, writes no call rows, and leaves prior rows untouched."""
    # Part A: fresh place with log=False opens no kernel store engine and creates no kernel tables.
    fs, _, _ = _make_fs(place, log=False)
    try:
        assert fs._call_log.enabled is False
        assert fs._call_log.failed == 0
        assert fs._call_log.waiting_count == 0
        with pytest.raises(RuntimeError, match="disabled"):
            _ = fs._call_log.writer
        assert list(fs._kernel_store._destroyers) == ["call_claims"]

        assert (await fs.write(path="/a.txt", content="hello\n", authority=SYSTEM)).success
        assert (await fs.read("/a.txt", authority=ALICE)).success
        assert (await fs.cli("cat /a.txt", authority=ALICE)).success
        assert fs._kernel_store._core is None
        # The pass looks whether the place keeps sessions another process made, and makes no table to look.
        assert (await fs.destroy(authority=SYSTEM)).success
        assert fs._kernel_store._ready is False
    finally:
        await fs.close()

    # No kernel tables were created in the database.
    check_storage = _storage_for(place)
    try:
        async with check_storage._host.session_factory() as session:
            conn = await session.connection()
            existing = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names(schema=place.schema))
    finally:
        await check_storage.close()
    assert [name for name in existing if name.startswith(("vfs_kernel_", "vfs_call"))] == []

    # Part B: a log=False kernel over an existing database with expired rows writes nothing, removes nothing,
    # and opens zero kernel-store connections until destroy() looks for sessions to end.
    seed_fs, _, seed_clock = _make_fs(place, log=True, log_lifetime=timedelta(seconds=10))
    try:
        assert (await seed_fs.read("/a.txt", authority=ALICE)).success
        await seed_fs._kernel_store.drain()
    finally:
        await seed_fs.close()

    before_calls = await _fetch_table(place, "calls")
    before_subjects = await _fetch_table(place, "call_subjects")
    before_writers = await _fetch_table(place, "call_writers")
    before_losses = await _fetch_table(place, "call_losses")
    assert len(before_calls) == 1

    off_fs, _, _ = _make_fs(
        place, start=seed_clock() + timedelta(days=2), log=False, log_lifetime=timedelta(seconds=10)
    )
    # Pre-open mount storage so Pool "connect" counts only any unexpected kernel-store connection.
    assert (await off_fs.read("/a.txt", authority=ALICE)).success
    opened: list[object] = []

    def on_connect(*args: object) -> None:
        opened.append(args)

    event.listen(Pool, "connect", on_connect)
    try:
        assert (await off_fs.write(path="/b.txt", content="two\n", authority=SYSTEM)).success
        assert (await off_fs.read("/b.txt", authority=ALICE)).success
        assert (await off_fs.cli("cat /b.txt", authority=ALICE)).success
        assert off_fs._kernel_store._core is None
        assert opened == []
        # The pass reads the kernel's tables for sessions to end, which no log setting turns off.
        assert (await off_fs.destroy(authority=SYSTEM)).success
    finally:
        event.remove(Pool, "connect", on_connect)
        await off_fs.close()

    assert await _fetch_table(place, "calls") == before_calls
    assert await _fetch_table(place, "call_subjects") == before_subjects
    assert await _fetch_table(place, "call_writers") == before_writers
    assert await _fetch_table(place, "call_losses") == before_losses

    # Part C: sync VirtualFileSystem(log=False) opens no kernel store before its destroy, which makes no table.
    sync_db = tmp_path / "sync_off.db"

    def run_sync_off() -> None:
        with VirtualFileSystem(storage=SQLiteStorage(path=str(sync_db)), log=False) as sync_fs:
            assert sync_fs.write(path="/s.txt", content="sync", authority=SYSTEM).success
            assert sync_fs.read("/s.txt", authority=ALICE).success
            assert sync_fs._fs._kernel_store._core is None
            assert sync_fs.destroy(authority=SYSTEM).success
            assert sync_fs._fs._kernel_store._ready is False

    await asyncio.to_thread(run_sync_off)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_log_false_still_names_the_call_on_every_change(place: RecordPlace, tmp_path: Path) -> None:
    """log=False still mints call_id, binds current_call(), and stamps versions, trash history, and rights history."""
    seen_calls: list[tuple[str, str | None]] = []

    @policy(name="observe-call")
    async def observe_call(step: Step) -> Decision:
        active = current_call()
        assert active is not None and current_call_id() == active.call_id
        seen_calls.append((active.call_id, active.parent_call_id))
        return Decision.allow()

    fs, storage, clock = _make_fs(place, log=False, policies=(observe_call,))
    try:
        assert current_call() is None and current_call_id() is None
        assert (await fs.write(path="/one.txt", content="v1", authority=ALICE)).success
        clock.step(1)
        entries = [Entry(path=f"/batch/f{i:03d}.txt", content=f"c{i}") for i in range(100)]
        assert (await fs.write(entries=entries, parents=True, authority=ALICE)).success
        clock.step(1)
        assert (await fs.delete("/one.txt", authority=ALICE)).success
        clock.step(1)
        assert (await fs.grant("/batch", "bob@example.com", "read", authority=SYSTEM)).success
        clock.step(1)
        assert (await fs.cli("cat /batch/f000.txt", authority=ALICE)).success
        assert current_call() is None and current_call_id() is None
        assert fs._kernel_store._core is None

        versions = await _query_mount_rows(storage, "versions")
        trash_rows = await _query_mount_rows(storage, "trash_history")
        rights_rows = await _query_mount_rows(storage, "rights_history")
    finally:
        await fs.close()

    # Single write + 100-entry batch write = 101 version rows; all 100 batch rows share one call_id.
    assert len(versions) == 101
    assert all(row["call_id"] is not None for row in versions)
    version_ids = [row["call_id"] for row in versions]
    unique_ver_ids = set(version_ids)
    assert len(unique_ver_ids) == 2
    counts = sorted(version_ids.count(cid) for cid in unique_ver_ids)
    assert counts == [1, 100]

    # Delete stamped a distinct non-null call_id on trash history.
    delete_rows = [row for row in trash_rows if row["verb"] == "delete"]
    assert len(delete_rows) == 1 and delete_rows[0]["call_id"] is not None
    assert delete_rows[0]["call_id"] not in unique_ver_ids

    # Grant stamped a distinct non-null call_id on rights history (first_touch stays null).
    grant_rows = [row for row in rights_rows if row["verb"] == "grant"]
    assert len(grant_rows) == 1 and grant_rows[0]["call_id"] is not None
    assert grant_rows[0]["call_id"] not in unique_ver_ids

    # Inner read from cli carried the cli line's parent_call_id.
    assert any(parent is not None for _cid, parent in seen_calls)

    # Sync VirtualFileSystem(log=False) also stamps call_id on versions.
    sync_db = tmp_path / "sync_call_id.db"

    def run_sync_write() -> None:
        with VirtualFileSystem(storage=SQLiteStorage(path=str(sync_db)), log=False) as sync_fs:
            assert sync_fs.write(path="/sync.txt", content="ok", authority=ALICE).success

    await asyncio.to_thread(run_sync_write)
    inspect_storage = SQLiteStorage(path=str(sync_db))
    try:
        sync_versions = await _query_mount_rows(inspect_storage, "versions")
    finally:
        await inspect_storage.close()
    assert len(sync_versions) == 1 and sync_versions[0]["call_id"] is not None


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_log_false_ignores_log_text_and_still_checks_the_lifetime(place: RecordPlace) -> None:
    """log=False accepts both log_text booleans without logging and still validates log_lifetime and types."""
    for text_flag in (True, False):
        fs, _, _ = _make_fs(place, log=False, log_text=text_flag)
        try:
            assert (await fs.write(path=f"/t_{text_flag}.txt", content="x", authority=SYSTEM)).success
            assert fs._kernel_store._core is None
        finally:
            await fs.close()

    for bad_lifetime in (timedelta(0), timedelta(seconds=-1)):
        with pytest.raises(ValueError, match="log_lifetime"):
            AsyncVirtualFileSystem(log=False, log_lifetime=bad_lifetime)
        with pytest.raises(ValueError, match="log_lifetime"):
            VirtualFileSystem(log=False, log_lifetime=bad_lifetime)

    with pytest.raises(TypeError, match="log_lifetime"):
        AsyncVirtualFileSystem(log=False, log_lifetime=30)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="log_text"):
        AsyncVirtualFileSystem(log=False, log_text="no")  # ty: ignore[invalid-argument-type]


async def test_a_root_in_memory_keeps_its_log_in_memory() -> None:
    """An in-memory root writes its call log to its private in-memory SQLite store and removes expired rows there."""
    fs = AsyncVirtualFileSystem(log_lifetime=timedelta(seconds=60))
    clock = SteppedClock(START)
    fs._kernel_store.clock = clock
    try:
        assert fs._kernel_store.durable is False
        assert (await fs.write(path="/mem.txt", content="hello", authority=ALICE)).success
        clock.step(1)
        assert (await fs.read("/mem.txt", authority=ALICE)).success
        await fs._kernel_store.drain()

        calls_table = fs._kernel_store.tables.calls

        async def load(transaction: Transaction) -> list[str]:
            result = await transaction.execute(select(calls_table.c.verb).order_by(calls_table.c.call_id))
            return [str(row[0]) for row in result.all()]

        assert await fs._kernel_store.query(load) == ["write", "read"]

        # Advancing past log_lifetime and destroying the root's trash removes expired rows in memory too.
        clock.step(120)
        assert (await fs.destroy(authority=SYSTEM)).success
        await fs._kernel_store.drain()
        assert await fs._kernel_store.query(load) == ["destroy"]
    finally:
        await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_database_beneath_a_memory_root_is_warned_of_once_at_the_first_call(
    place: RecordPlace, caplog: pytest.LogCaptureFixture
) -> None:
    """Mounting a database beneath a memory root warns once at the first call and names the call log."""
    caplog.set_level(logging.WARNING, logger="vfs.kernel_store")
    fs = AsyncVirtualFileSystem()
    db_storage = _storage_for(place)
    try:
        await fs.add_mount(db_storage, "/data", authority=SYSTEM)
        await fs._kernel_store.drain()
        warnings = records(caplog, "WARNING")
        assert len(warnings) == 1
        assert "keeps its sessions, jobs and call log in memory" in warnings[0]

        caplog.clear()
        assert (await fs.write(path="/data/a.txt", content="v1", authority=SYSTEM)).success
        assert (await fs.read("/data/a.txt", authority=SYSTEM)).success
        await fs._kernel_store.drain()
        assert records(caplog, "WARNING") == []
    finally:
        await fs.close()

    # A file system wholly in memory emits no warning.
    caplog.clear()
    mem_fs = AsyncVirtualFileSystem()
    try:
        assert (await mem_fs.write(path="/only_mem.txt", content="x", authority=SYSTEM)).success
        await mem_fs._kernel_store.drain()
        assert records(caplog, "WARNING") == []
    finally:
        await mem_fs.close()


def test_a_lifetime_not_above_zero_is_refused() -> None:
    """Non-positive log_lifetime raises ValueError; wrong types for log or log_lifetime raise TypeError."""
    default_lifetime = LOG_LIFETIME
    assert default_lifetime == timedelta(days=365)
    for bad_value in (timedelta(0), timedelta(microseconds=-1), timedelta(days=-1)):
        with pytest.raises(ValueError, match="log_lifetime"):
            AsyncVirtualFileSystem(log_lifetime=bad_value)
        with pytest.raises(ValueError, match="log_lifetime"):
            VirtualFileSystem(log_lifetime=bad_value)

    for bad_type in (365, "1d", True):
        with pytest.raises(TypeError, match="log_lifetime"):
            AsyncVirtualFileSystem(log_lifetime=bad_type)  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="log_lifetime"):
            VirtualFileSystem(log_lifetime=bad_type)  # ty: ignore[invalid-argument-type]

    for bad_log in (1, "yes", None):
        with pytest.raises(TypeError, match="log"):
            AsyncVirtualFileSystem(log=bad_log)  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="log"):
            VirtualFileSystem(log=bad_log)  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_no_lifetime_registers_no_destroyer(place: RecordPlace) -> None:
    """log_lifetime=None registers zero destroyers and keeps every call row even years later."""
    fs, _, clock = _make_fs(place, log_lifetime=None)
    try:
        assert fs._kernel_store._destroyers == {}
        assert (await fs.write(path="/keep.txt", content="forever", authority=ALICE)).success
        await fs._kernel_store.drain()
        clock.step(10 * 365 * 86_400)
        assert (await fs.destroy(authority=SYSTEM)).success
        await fs._kernel_store.drain()
    finally:
        await fs.close()

    rows = await _fetch_table(place, "calls")
    assert [row["verb"] for row in rows] == ["write", "destroy"]
    assert len(await _fetch_table(place, "call_writers")) == 1


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_calls_id_holds_its_started_at_to_the_millisecond(place: RecordPlace) -> None:
    """Every call_id ULID millisecond timestamp matches started_at even after a backwards clock step."""
    fs, _, clock = _make_fs(place, start=START + timedelta(seconds=300, microseconds=456_789))
    try:
        assert (await fs.write(path="/a.txt", content="v1", authority=ALICE)).success
        # Drain so _last_complete_through is stamped before stepping the clock backwards.
        await fs._kernel_store.drain()
        clamped_floor = clock()
        clock.step(-60)
        assert clock() < clamped_floor
        assert (await fs.read("/a.txt", authority=ALICE)).success
        clock.step(0.0015)
        assert (await fs.stat("/a.txt", authority=ALICE)).success
        await fs._kernel_store.drain()
    finally:
        await fs.close()

    rows = await _fetch_table(place, "calls")
    assert len(rows) == 3
    for row in rows:
        id_ms = int.from_bytes(ULID.from_str(row["call_id"]).bytes[:6], "big")
        started_ms = _epoch_ms(row["started_at"])
        assert id_ms == started_ms
    # Backwards-stepped calls were clamped up to complete_through rather than using the backwards time.
    assert _epoch_ms(rows[1]["started_at"]) == _epoch_ms(clamped_floor)
    assert _epoch_ms(rows[2]["started_at"]) == _epoch_ms(clamped_floor)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_destroy_of_the_roots_trash_removes_calls_past_the_lifetime_with_their_subjects(
    place: RecordPlace, tmp_path: Path
) -> None:
    """destroy() on the root's trash removes expired calls together with their subjects while keeping fresh ones."""
    delegated = Authority.on_behalf_of(
        frozenset({Principal("alice@example.com"), Principal("bob@example.com")}),
        actor=Principal("agent-1", kind="service"),
    )
    fs, _, clock = _make_fs(place, log_lifetime=timedelta(hours=1))
    try:
        assert (await fs.write(path="/a.txt", content="v1", authority=delegated)).success
        assert (await fs.read("/a.txt", authority=ALICE)).success
        await fs._kernel_store.drain()
        old_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}
        assert len(old_ids) == 2

        clock.step(3_700)
        assert (await fs.read("/a.txt", authority=delegated)).success
        await fs._kernel_store.drain()
        fresh_ids = {row["call_id"] for row in await _fetch_table(place, "calls")} - old_ids
        assert len(fresh_ids) == 1

        clock.step(10)
        assert (await fs.destroy(authority=SYSTEM)).success
        await fs._kernel_store.drain()
    finally:
        await fs.close()

    remaining_calls = await _fetch_table(place, "calls")
    remaining_subjects = await _fetch_table(place, "call_subjects")
    remaining_ids = {row["call_id"] for row in remaining_calls}
    assert old_ids.isdisjoint(remaining_ids)
    assert fresh_ids <= remaining_ids
    assert {row["call_id"] for row in remaining_subjects} == fresh_ids
    assert len(remaining_subjects) == 2

    # Sync VirtualFileSystem also wires log_lifetime and removes expired calls on destroy().
    sync_db = tmp_path / "sync_destroy.db"

    def run_sync_destroy() -> None:
        sync_clock = SteppedClock(START)
        with VirtualFileSystem(storage=SQLiteStorage(path=str(sync_db)), log_lifetime=timedelta(seconds=30)) as sync_fs:
            sync_fs._fs._kernel_store.clock = sync_clock
            assert sync_fs.write(path="/s.txt", content="x", authority=ALICE).success
            sync_fs._submit(sync_fs._fs._kernel_store.drain)
            sync_clock.step(60)
            assert sync_fs.destroy(authority=SYSTEM).success

    await asyncio.to_thread(run_sync_destroy)
    sync_place = SQLiteStorage(path=str(sync_db)).record_place
    assert sync_place is not None
    assert [row["verb"] for row in await _fetch_table(sync_place, "calls")] == ["destroy"]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_call_inside_the_lifetime_is_kept(place: RecordPlace) -> None:
    """Exact cutoff boundary is kept (floor guarantee), 1 ms earlier is removed, and timedelta.max underflow is safe."""
    lifetime = timedelta(seconds=100)
    cutoff = START + timedelta(seconds=500)
    now = cutoff + lifetime
    before_ms = cutoff - timedelta(milliseconds=1)
    after_ms = cutoff + timedelta(milliseconds=1)

    fs, _, _ = _make_fs(place, start=now, log_lifetime=lifetime)
    try:
        id_expired = ulid_at(before_ms)
        id_floor = floor_ulid(cutoff)
        id_exact = ulid_at(cutoff)
        id_fresh = ulid_at(after_ms)
        await _seed_calls(
            fs._kernel_store,
            [
                _call_row(id_expired, before_ms, path="/expired.txt"),
                _call_row(id_floor, cutoff, path="/floor.txt"),
                _call_row(id_exact, cutoff, path="/exact.txt"),
                _call_row(id_fresh, after_ms, path="/fresh.txt"),
            ],
            [
                {"call_id": id_expired, "principal_id": "alice@example.com", "started_at": before_ms},
                {"call_id": id_floor, "principal_id": "alice@example.com", "started_at": cutoff},
                {"call_id": id_exact, "principal_id": "alice@example.com", "started_at": cutoff},
                {"call_id": id_fresh, "principal_id": "alice@example.com", "started_at": after_ms},
            ],
        )
        assert (await fs.destroy(authority=SYSTEM)).success
        await fs._kernel_store.drain()
    finally:
        await fs.close()

    remaining_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}
    assert id_expired not in remaining_ids
    assert {id_floor, id_exact, id_fresh} <= remaining_ids

    # Non-UTC aware instant normalizes to the same UTC instant as UTC aware and naive instants.
    plus_five = datetime(2026, 6, 1, 5, 0, tzinfo=timezone(timedelta(hours=5)))
    utc_same = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    assert _cutoff_and_floor(plus_five, timedelta(hours=1)) == _cutoff_and_floor(utc_same, timedelta(hours=1))
    assert _cutoff_and_floor(utc_same.replace(tzinfo=None), timedelta(hours=1)) == _cutoff_and_floor(
        utc_same, timedelta(hours=1)
    )
    assert _cutoff_and_floor(utc_same, timedelta.max) is None

    # Huge lifetime (now - lifetime underflowing datetime.min) expires nothing cleanly.
    huge_fs, _, _ = _make_fs(place, start=now, log_lifetime=timedelta.max)
    try:
        assert (await huge_fs.destroy(authority=SYSTEM)).success
    finally:
        await huge_fs.close()
    assert {id_floor, id_exact, id_fresh} <= {row["call_id"] for row in await _fetch_table(place, "calls")}


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_chunk_is_four_statements_and_removes_at_most_its_limit(place: RecordPlace) -> None:
    """12,000 expired calls (with 3 subjects on some) go in 5000/5000/2000/0 chunks of 4 statements and <= 4 binds."""
    lifetime = timedelta(hours=1)
    fs, _, clock = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        # Confirm writer row once so destroy() does not wake an overlapping writer flush during measurement.
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        expired_rows: list[dict[str, object]] = []
        expired_subjects: list[dict[str, object]] = []
        expired_ids: set[str] = set()
        for idx in range(12_000):
            ts = START + timedelta(milliseconds=idx)
            cid = ulid_at(ts)
            expired_ids.add(cid)
            expired_rows.append(_call_row(cid, ts, path=f"/old/{idx:05d}.txt"))
            if idx % 4 == 0:
                expired_subjects.extend(
                    {"call_id": cid, "principal_id": who, "started_at": ts}
                    for who in ("alice@example.com", "bob@example.com", "carol@example.com")
                )
            else:
                expired_subjects.append({"call_id": cid, "principal_id": "alice@example.com", "started_at": ts})

        fresh_rows: list[dict[str, object]] = []
        fresh_subjects: list[dict[str, object]] = []
        fresh_ids: set[str] = set()
        for idx in range(10):
            ts = clock() - timedelta(minutes=5) + timedelta(milliseconds=idx)
            cid = ulid_at(ts)
            fresh_ids.add(cid)
            fresh_rows.append(_call_row(cid, ts, path=f"/fresh/{idx:02d}.txt"))
            fresh_subjects.append({"call_id": cid, "principal_id": "alice@example.com", "started_at": ts})

        await _seed_calls(fs._kernel_store, [*expired_rows, *fresh_rows], [*expired_subjects, *fresh_subjects])
        if str(place.url).startswith("postgresql"):

            async def analyze_tables(tx: Transaction) -> None:
                await tx.execute(text(f"ANALYZE {fs._kernel_store.tables.calls.fullname}"))
                await tx.execute(text(f"ANALYZE {fs._kernel_store.tables.call_subjects.fullname}"))

            await fs._kernel_store.commit(analyze_tables)

        sent = statements_of(fs._kernel_store)
        raw_sent: list[tuple[str, Any]] = []
        core = fs._kernel_store._core
        assert core is not None
        sync_engine = core.engine.sync_engine

        def capture_raw(
            _conn: Any,
            _cursor: Any,
            statement: str,
            parameters: Any,
            _context: Any,
            _executemany: bool,
        ) -> None:
            raw_sent.append((statement, parameters))

        event.listen(sync_engine, "before_cursor_execute", capture_raw)
        original_calls = fs._kernel_store._destroyers["calls"]
        original_writers = fs._kernel_store._destroyers["call_writers"]
        chunk_counts: list[int] = []
        chunk_stmts: list[list[Sent]] = []
        writers_stmts: list[list[Sent]] = []
        writers_raw: list[list[tuple[str, Any]]] = []

        async def wrapped_calls(
            store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
        ) -> int:
            before = len(sent)
            removed = await original_calls(store, transaction, now, limit, cursor)
            dml = [item for item in sent[before:] if item.sql.lstrip().upper().startswith(("SELECT", "DELETE"))]
            chunk_counts.append(removed)
            chunk_stmts.append(dml)
            return removed

        async def wrapped_writers(
            store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
        ) -> int:
            before = len(sent)
            before_raw = len(raw_sent)
            removed = await original_writers(store, transaction, now, limit, cursor)
            dml = [item for item in sent[before:] if item.sql.lstrip().upper().startswith(("SELECT", "DELETE"))]
            raw_dml = [
                pair for pair in raw_sent[before_raw:] if pair[0].lstrip().upper().startswith(("SELECT", "DELETE"))
            ]
            writers_stmts.append(dml)
            writers_raw.append(raw_dml)
            return removed

        fs._kernel_store._destroyers["calls"] = wrapped_calls
        fs._kernel_store._destroyers["call_writers"] = wrapped_writers
        try:
            assert (await fs.destroy(authority=SYSTEM)).success
            await fs._kernel_store.drain()
        finally:
            event.remove(sync_engine, "before_cursor_execute", capture_raw)

        if str(place.url).startswith("postgresql"):
            probe_sql, probe_params = writers_raw[0][0]

            async def explain_stale(tx: Transaction) -> str:
                conn = await tx.connection()
                probe_rows = (await conn.exec_driver_sql(f"EXPLAIN {probe_sql}", probe_params)).scalars().all()
                return "\n".join(str(r) for r in probe_rows)

            probe_plan = await fs._kernel_store.query(explain_stale)
            assert "Index Only Scan" in probe_plan, probe_plan
            assert "Seq Scan" not in probe_plan, probe_plan
    finally:
        await fs.close()

    assert chunk_counts == [DESTROY_CHUNK, DESTROY_CHUNK, 2_000, 0]
    for idx, dml in enumerate(chunk_stmts[:3]):
        assert len(dml) == 4
        verbs = [item.sql.lstrip().split()[0].upper() for item in dml]
        assert verbs == ["SELECT", "SELECT", "DELETE", "DELETE"]
        # The oldest id below the floor binds one more value, the cursor, after the pass's first chunk.
        assert dml[0].binds == chunk_stmts[0][0].binds + int(idx > 0) <= 4 and "ORDER BY" in dml[0].sql.upper()
        if idx > 0:
            assert ">" in dml[0].sql and "<" in dml[0].sql
        assert dml[1].binds == 4 and ">=" in dml[1].sql and "<" in dml[1].sql
        assert dml[2].binds == 2 and ">=" in dml[2].sql
        assert dml[3].binds == 2 and ">=" in dml[3].sql
    # The third chunk ended below the floor and staged no place, so the last chunk reads once from the start.
    assert len(chunk_stmts[3]) == 1
    assert chunk_stmts[3][0].sql.lstrip().split()[0].upper() == "SELECT"
    assert chunk_stmts[3][0].binds == chunk_stmts[0][0].binds
    assert "ORDER BY" in chunk_stmts[3][0].sql.upper()
    assert writers_stmts and "ORDER BY" in writers_stmts[0][0].sql.upper()

    remaining_calls = await _fetch_table(place, "calls")
    remaining_subjects = await _fetch_table(place, "call_subjects")
    remaining_ids = {row["call_id"] for row in remaining_calls}
    assert expired_ids.isdisjoint(remaining_ids)
    assert fresh_ids <= remaining_ids
    assert {row["call_id"] for row in remaining_subjects} == fresh_ids


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_no_subject_row_stands_without_its_call_between_two_chunks(place: RecordPlace) -> None:
    """Between committed chunks, no subject lacks its call and no multi-subject call lacks its subjects."""
    lifetime = timedelta(hours=1)
    fs, _, _ = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        rows: list[dict[str, object]] = []
        subjects: list[dict[str, object]] = []
        multi_ids: set[str] = set()
        for idx in range(DESTROY_CHUNK + 1_000):
            ts = START + timedelta(milliseconds=idx)
            cid = ulid_at(ts)
            multi_ids.add(cid)
            rows.append(_call_row(cid, ts, path=f"/c/{idx:05d}.txt"))
            subjects.append({"call_id": cid, "principal_id": "alice@example.com", "started_at": ts})
            subjects.append({"call_id": cid, "principal_id": "bob@example.com", "started_at": ts})
        await _seed_calls(fs._kernel_store, rows, subjects)

        snapshots: list[tuple[int, int, int]] = []
        original_between = fs._kernel_store._writer.let_one_flush

        async def inspect_between() -> None:
            calls_tbl = fs._kernel_store.tables.calls
            subj_tbl = fs._kernel_store.tables.call_subjects

            async def check(transaction: Transaction) -> tuple[int, int, int]:
                standing_calls = {row[0] for row in (await transaction.execute(select(calls_tbl.c.call_id))).all()}
                subject_pairs = [
                    (row[0], row[1])
                    for row in (await transaction.execute(select(subj_tbl.c.call_id, subj_tbl.c.principal_id))).all()
                ]
                orphan_subjects = sum(1 for cid, _ in subject_pairs if cid not in standing_calls)
                counts_by_call: dict[str, int] = {}
                for cid, _ in subject_pairs:
                    counts_by_call[cid] = counts_by_call.get(cid, 0) + 1
                incomplete_calls = sum(1 for cid in standing_calls & multi_ids if counts_by_call.get(cid, 0) != 2)
                return (len(standing_calls & multi_ids), orphan_subjects, incomplete_calls)

            snapshots.append(await fs._kernel_store.query(check))
            await original_between()

        fs._kernel_store._writer.let_one_flush = inspect_between
        assert (await fs.destroy(authority=SYSTEM)).success
    finally:
        await fs.close()

    assert len(snapshots) >= 2
    assert snapshots[0] == (1_000, 0, 0)
    assert all(orphans == 0 and incomplete == 0 for _, orphans, incomplete in snapshots)
    assert await _fetch_table(place, "call_subjects") == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_pass_removes_what_had_expired_when_it_began(place: RecordPlace) -> None:
    """A pass reads the store clock once at start so calls expiring while it runs wait for the next pass."""
    lifetime = timedelta(seconds=100)
    fs, _, clock = _make_fs(place, start=START + timedelta(seconds=200), log_lifetime=lifetime)
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        # Batch A (START + 50s) is expired at START + 200s (cutoff = START + 100s).
        # Batch B (START + 110s) is NOT expired at START + 200s, but expires once clock moves to START + 260s.
        id_a = ulid_at(START + timedelta(seconds=50))
        id_b = ulid_at(START + timedelta(seconds=110))
        await _seed_calls(
            fs._kernel_store,
            [
                _call_row(id_a, START + timedelta(seconds=50), path="/a.txt"),
                _call_row(id_b, START + timedelta(seconds=110), path="/b.txt"),
            ],
        )

        advanced = False
        original_between = fs._kernel_store._writer.let_one_flush

        async def advance_mid_pass() -> None:
            nonlocal advanced
            if not advanced:
                advanced = True
                clock.step(60)
            await original_between()

        fs._kernel_store._writer.let_one_flush = advance_mid_pass
        assert (await fs.destroy(authority=SYSTEM)).success
        assert advanced is True

        # Batch A is gone, Batch B is still present because it had not expired when the pass started.
        mid_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}
        assert id_a not in mid_ids
        assert id_b in mid_ids

        # A second destroy() now removes Batch B.
        assert (await fs.destroy(authority=SYSTEM)).success
        after_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}
        assert id_b not in after_ids
    finally:
        await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_losses_and_writers_go_after_their_calls(place: RecordPlace) -> None:
    """call_writers runs after calls, waits if expired calls stand, and removes expired losses then stale writers."""
    lifetime = timedelta(hours=1)
    now = START + timedelta(hours=5)
    cutoff = now - lifetime  # START + 4h
    old_t = START + timedelta(hours=1)
    recent_t = START + timedelta(hours=4, minutes=30)

    fs, _, _ = _make_fs(place, start=now, log_lifetime=lifetime)
    try:
        assert list(fs._kernel_store._destroyers) == ["calls", "call_writers", "call_claims"]

        w_ended_expired = ulid_at(old_t)
        w_ended_recent = ulid_at(old_t + timedelta(seconds=1))
        w_dead_expired = ulid_at(old_t + timedelta(seconds=2))
        w_held_by_loss = ulid_at(old_t + timedelta(seconds=3))
        w_limit_losses = ulid_at(old_t + timedelta(seconds=4))
        w_ended_exact = ulid_at(old_t + timedelta(seconds=5))
        w_dead_exact = ulid_at(old_t + timedelta(seconds=6))
        w_post_floor = floor_ulid(cutoff)
        w_post_floor_no_loss = ulid_at(cutoff + timedelta(seconds=1))
        standing_expired_call = ulid_at(old_t)

        async def seed(transaction: Transaction) -> None:
            await fs._kernel_store.insert_rows(
                transaction,
                fs._kernel_store.tables.calls,
                [_call_row(standing_expired_call, old_t)],
            )
            await fs._kernel_store.insert_rows(
                transaction,
                fs._kernel_store.tables.call_writers,
                [
                    _writer_row(
                        w_ended_expired,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=old_t + timedelta(minutes=5),
                    ),
                    _writer_row(
                        w_ended_recent,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=recent_t,
                    ),
                    _writer_row(
                        w_dead_expired,
                        started_at=old_t,
                        written_at=old_t + timedelta(minutes=10),
                        complete_through=old_t + timedelta(minutes=10),
                        ended_at=None,
                    ),
                    _writer_row(
                        w_held_by_loss,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=old_t + timedelta(minutes=5),
                    ),
                    _writer_row(
                        w_limit_losses,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=old_t + timedelta(minutes=5),
                    ),
                    _writer_row(
                        w_ended_exact,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=cutoff,
                    ),
                    _writer_row(
                        w_dead_exact,
                        started_at=old_t,
                        written_at=cutoff,
                        complete_through=cutoff,
                        ended_at=None,
                    ),
                    _writer_row(
                        w_post_floor,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=old_t + timedelta(minutes=5),
                    ),
                    _writer_row(
                        w_post_floor_no_loss,
                        started_at=old_t,
                        written_at=old_t,
                        complete_through=old_t,
                        ended_at=old_t + timedelta(minutes=5),
                    ),
                ],
            )
            await fs._kernel_store.insert_rows(
                transaction,
                fs._kernel_store.tables.call_losses,
                [
                    _loss_row(
                        w_ended_expired,
                        1,
                        first_started_at=old_t,
                        last_started_at=old_t + timedelta(minutes=1),
                        recorded_at=old_t + timedelta(minutes=1),
                    ),
                    _loss_row(
                        w_held_by_loss,
                        1,
                        first_started_at=old_t,
                        last_started_at=cutoff,
                        recorded_at=cutoff,
                    ),
                    _loss_row(
                        w_limit_losses,
                        1,
                        first_started_at=old_t,
                        last_started_at=old_t + timedelta(seconds=1),
                        recorded_at=old_t + timedelta(seconds=1),
                    ),
                    _loss_row(
                        w_limit_losses,
                        2,
                        first_started_at=old_t,
                        last_started_at=old_t + timedelta(seconds=2),
                        recorded_at=old_t + timedelta(seconds=2),
                    ),
                    _loss_row(
                        w_limit_losses,
                        3,
                        first_started_at=old_t,
                        last_started_at=old_t + timedelta(seconds=3),
                        recorded_at=old_t + timedelta(seconds=3),
                    ),
                    _loss_row(
                        w_post_floor,
                        1,
                        first_started_at=old_t,
                        last_started_at=old_t + timedelta(seconds=1),
                        recorded_at=old_t + timedelta(seconds=1),
                    ),
                ],
            )

        await fs._kernel_store.commit(seed)

        # Concurrent-pass safety guard: while an expired call stands, call_writers_destroyer removes nothing.
        sent = statements_of(fs._kernel_store)
        before_probe = len(sent)
        writers_destroyer = call_writers_destroyer(lifetime)
        blocked = await fs._kernel_store.commit(
            lambda tx: writers_destroyer(fs._kernel_store, tx, now, 100, PassCursor())
        )
        probe_dml = [item for item in sent[before_probe:] if item.sql.lstrip().upper().startswith("SELECT")]
        assert probe_dml and "ORDER BY" in probe_dml[0].sql.upper()
        assert blocked == 0
        assert await _count_table(fs._kernel_store, "call_losses") == 6
        assert await _count_table(fs._kernel_store, "call_writers") == 9

        # Overflow underflow guard on call_writers_destroyer returns 0 without error.
        overflow_destroyer = call_writers_destroyer(timedelta.max)
        assert (
            await fs._kernel_store.commit(lambda tx: overflow_destroyer(fs._kernel_store, tx, now, 100, PassCursor()))
            == 0
        )

        # Remove the expired call first, then verify small-limit early return when call_losses fills limit.
        calls_destroy = fs._kernel_store._destroyers["calls"]
        assert (
            await fs._kernel_store.commit(lambda tx: calls_destroy(fs._kernel_store, tx, now, 100, PassCursor())) == 1
        )
        partial = await fs._kernel_store.commit(
            lambda tx: writers_destroyer(fs._kernel_store, tx, now, 2, PassCursor())
        )
        assert partial == 2
        assert await _count_table(fs._kernel_store, "call_losses") == 4
        assert await _count_table(fs._kernel_store, "call_writers") == 9

        # Drain one more expired loss so 1 expired loss and 3 eligible writers stand in ascending key order.
        assert (
            await fs._kernel_store.commit(lambda tx: writers_destroyer(fs._kernel_store, tx, now, 1, PassCursor())) == 1
        )
        assert await _count_table(fs._kernel_store, "call_losses") == 3
        assert await _count_table(fs._kernel_store, "call_writers") == 9

        # With limit=2 across 1 remaining expired loss and 3 eligible writers, remove 1 loss + 1 oldest writer only.
        mixed = await fs._kernel_store.commit(lambda tx: writers_destroyer(fs._kernel_store, tx, now, 2, PassCursor()))
        assert mixed == 2
        mid_writers = {row["writer"] for row in await _fetch_table(place, "call_writers")}
        assert w_ended_expired not in mid_writers
        assert {w_dead_expired, w_limit_losses} <= mid_writers

        # Now full destroy() finishes removing the remaining eligible writers while keeping boundary/post-floor rows.
        assert (await fs.destroy(authority=SYSTEM)).success
    finally:
        await fs.close()

    remaining_writers = {row["writer"] for row in await _fetch_table(place, "call_writers")}
    remaining_losses = sorted((row["writer"], row["episode"]) for row in await _fetch_table(place, "call_losses"))
    assert w_ended_expired not in remaining_writers
    assert w_dead_expired not in remaining_writers
    assert w_limit_losses not in remaining_writers
    assert {
        w_ended_recent,
        w_held_by_loss,
        w_ended_exact,
        w_dead_exact,
        w_post_floor,
        w_post_floor_no_loss,
    } <= remaining_writers
    assert remaining_losses == sorted([(w_held_by_loss, 1), (w_post_floor, 1)])


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_writer_still_writing_is_kept_past_the_lifetime(place: RecordPlace) -> None:
    """A writer started before cutoff whose written_at is within the lifetime stays standing across destroy()."""
    lifetime = timedelta(hours=1)
    fs, _, clock = _make_fs(place, start=START, log_lifetime=lifetime)
    try:
        assert (await fs.write(path="/w.txt", content="v1", authority=ALICE)).success
        await fs._kernel_store.drain()
        writer_id = fs._call_log.writer

        # Advance 2 hours so writer_id < floor, then write again so written_at is fresh.
        clock.step(7_200)
        assert (await fs.read("/w.txt", authority=ALICE)).success
        await fs._kernel_store.drain()

        clock.step(60)
        assert (await fs.destroy(authority=SYSTEM)).success
        await fs._kernel_store.drain()

        writers = await _fetch_table(place, "call_writers")
        assert any(row["writer"] == writer_id for row in writers)
        verbs = [row["verb"] for row in await _fetch_table(place, "calls")]
        assert "write" not in verbs and "read" in verbs
    finally:
        await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_writer_removed_while_idle_writes_its_row_again(place: RecordPlace) -> None:
    """An idle writer whose row was removed by destroy() writes its full row again on its next flush."""
    lifetime = timedelta(hours=1)
    fs1, _, clock1 = _make_fs(place, start=START, log_lifetime=lifetime)
    try:
        assert (await fs1.write(path="/idle.txt", content="v1", authority=ALICE)).success
        await fs1._kernel_store.drain()
        writer1 = fs1._call_log.writer

        # A second kernel runs destroy() past the lifetime so fs1 stays idle while absence is verified.
        fs2, _, _ = _make_fs(place, start=START + timedelta(hours=3), log_lifetime=lifetime)
        try:
            assert (await fs2.destroy(authority=SYSTEM)).success
        finally:
            await fs2.close()

        writers_after_destroy = {row["writer"] for row in await _fetch_table(place, "call_writers")}
        assert writer1 not in writers_after_destroy

        # Now fs1 wakes up, handles a call, and flushes: its full writer row reappears with cumulative totals.
        clock1.step(3 * 3_600 + 10)
        assert (await fs1.read("/idle.txt", authority=ALICE)).success
        await fs1._kernel_store.drain()

        writers_after_resume = {row["writer"]: row for row in await _fetch_table(place, "call_writers")}
        assert writer1 in writers_after_resume
        resumed = writers_after_resume[writer1]
        assert resumed["rows_put"] == 2 and resumed["rows_written"] == 2
        assert resumed["ended_at"] is None
    finally:
        await fs1.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_rebuild_removes_no_call(place: RecordPlace) -> None:
    """storage.rebuild() runs mount trash and trash-history retention but leaves expired vfs_calls untouched."""
    lifetime = timedelta(hours=1)
    fs, storage, clock = _make_fs(place, start=START, log_lifetime=lifetime, trash_days=0, history_days=0)
    try:
        assert (await fs.write(path="/gone.txt", content="bye", authority=SYSTEM)).success
        assert (await fs.delete("/gone.txt", authority=SYSTEM)).success
        await fs._kernel_store.drain()
        call_ids_before = {row["call_id"] for row in await _fetch_table(place, "calls")}
        assert len(call_ids_before) == 2

        # Backdate deleted_at and trash_history.changed_at so rebuild()'s wall-clock retention actually purges them.
        past = datetime.now(UTC) - timedelta(days=2)
        host = storage._host
        async with host.session_factory() as session:
            await session.execute(
                update(host.tables.entry).where(host.tables.entry.c.deleted_at.is_not(None)).values(deleted_at=past)
            )
            await session.execute(update(host.tables.trash_history).values(changed_at=past))
            await session.commit()

        clock.step(7_200)
        rebuilt = await storage.rebuild()
        assert rebuilt.success

        # Mount trash and old delete history were purged, leaving only rebuild's fresh expire row; calls stay intact.
        entries_after = await _query_mount_rows(storage, "entry")
        assert [row for row in entries_after if row["deleted_at"] is not None] == []
        history_after = await _query_mount_rows(storage, "trash_history")
        assert [row["verb"] for row in history_after] == ["expire"]
        call_ids_after = {row["call_id"] for row in await _fetch_table(place, "calls")}
        assert call_ids_after == call_ids_before
    finally:
        await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_destroy_beneath_the_trash_head_removes_no_call(place: RecordPlace, tmp_path: Path) -> None:
    """destroy() at a trash path beneath the head or at a sub-mount's trash leaves expired calls untouched."""
    lifetime = timedelta(hours=1)
    fs, _, clock = _make_fs(place, start=START, log_lifetime=lifetime)
    try:
        assert (await fs.write(path="/f.txt", content="x", authority=SYSTEM)).success
        assert (await fs.delete("/f.txt", authority=SYSTEM)).success
        sub = SQLiteStorage(path=str(tmp_path / "sub.db"))
        await fs.add_mount(sub, "/sub", authority=SYSTEM)
        await fs._kernel_store.drain()
        old_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}

        clock.step(7_200)
        assert (await fs.destroy("/trash/f.txt", authority=SYSTEM)).success
        assert (await fs.destroy("/trash/sub", authority=SYSTEM)).success
        await fs._kernel_store.drain()
    finally:
        await fs.close()

    standing_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}
    assert old_ids <= standing_ids


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_root_that_masks_destroy_removes_no_call(place: RecordPlace) -> None:
    """A kernel masking destroy via deny_ops removes no expired call; an unmasked kernel removes them."""
    lifetime = timedelta(hours=1)
    masked, _, clock = _make_fs(place, start=START, log_lifetime=lifetime, deny_ops={"destroy"})
    try:
        assert (await masked.write(path="/m.txt", content="x", authority=SYSTEM)).success
        await masked._kernel_store.drain()
        old_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}

        clock.step(7_200)
        refused_destroy = await masked.destroy(authority=SYSTEM)
        assert not refused_destroy.success
        await masked._kernel_store.drain()
    finally:
        await masked.close()

    assert old_ids <= {row["call_id"] for row in await _fetch_table(place, "calls")}

    unmasked, _, _ = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        assert (await unmasked.destroy(authority=SYSTEM)).success
    finally:
        await unmasked.close()

    assert old_ids.isdisjoint({row["call_id"] for row in await _fetch_table(place, "calls")})


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_failed_pass_keeps_its_chunks_and_warns(place: RecordPlace, caplog: pytest.LogCaptureFixture) -> None:
    """A fault on the 3rd chunk leaves 2 chunks committed, warns once on result and log, and resumes next pass."""
    lifetime = timedelta(hours=1)
    fs, _, _ = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        expired_rows = [
            _call_row(ulid_at(START + timedelta(milliseconds=i)), START + timedelta(milliseconds=i))
            for i in range(12_000)
        ]
        expired_ids = {str(row["call_id"]) for row in expired_rows}
        await _seed_calls(fs._kernel_store, expired_rows)

        tries = 0
        sessions_ended = False
        end_sessions = fs._end_sessions

        async def end_sessions_then_count() -> ResultError | None:
            nonlocal sessions_ended
            left = await end_sessions()
            sessions_ended = True
            return left

        fs._end_sessions = end_sessions_then_count

        async def fail_third_chunk() -> None:
            nonlocal tries
            tries += sessions_ended
            if tries == 3:
                seams.clear("kernel-store:before-try")
                raise DatabaseError("DELETE", {}, RuntimeError("injected chunk 3 fault"))

        caplog.set_level(logging.WARNING, logger="vfs.kernel_store.destroy")
        with seams.installed("kernel-store:before-try", fail_third_chunk):
            destroyed = await fs.destroy(authority=SYSTEM)

        assert destroyed.success is True
        assert [err.severity for err in destroyed.errors] == [Severity.warning]
        destroy_warnings = [
            rec for rec in caplog.records if rec.levelno == logging.WARNING and rec.name == "vfs.kernel_store.destroy"
        ]
        assert len(destroy_warnings) == 1

        # Two chunks (10,000 rows) committed; 2,000 expired rows remain.
        remaining_after_fault = {row["call_id"] for row in await _fetch_table(place, "calls")} & expired_ids
        assert len(remaining_after_fault) == 2_000

        # A follow-up pass finishes removing the remaining 2,000 rows with zero warnings.
        resumed = await fs.destroy(authority=SYSTEM)
        assert resumed.success is True and resumed.errors == []
        remaining_after_resume = {row["call_id"] for row in await _fetch_table(place, "calls")} & expired_ids
        assert remaining_after_resume == set()
    finally:
        await fs.close()


@pytest.mark.parametrize("place", SERVER_ENGINES, indirect=True)
async def test_a_read_and_a_flush_return_while_a_chunk_is_open(place: RecordPlace) -> None:
    """On Postgres, a reader of vfs_calls and a behind flush both return while a destroy chunk is held open."""
    lifetime = timedelta(hours=1)
    fs, _, clock = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        expired_rows = [
            _call_row(ulid_at(START + timedelta(milliseconds=i)), START + timedelta(milliseconds=i)) for i in range(50)
        ]
        expired_ids = {str(row["call_id"]) for row in expired_rows}
        await _seed_calls(fs._kernel_store, expired_rows)

        gate = Gate()

        async def hold_once() -> None:
            seams.clear("kernel-store:before-commit")
            await gate()

        reader_store = KernelStore(place)
        writer_fs, _, _ = _make_fs(place, start=clock(), log_lifetime=lifetime)
        try:
            with seams.installed("kernel-store:before-commit", hold_once):
                destroying = asyncio.create_task(fs.destroy(authority=SYSTEM))
                await gate.reached.wait()
                try:
                    assert not destroying.done()
                    # Concurrent reader sees all 50 uncommitted deleted rows and returns immediately.
                    seen_while_open = await _count_table(reader_store, "calls")
                    assert seen_while_open >= 50

                    # Concurrent behind flush commits on its own connection while the chunk is still open.
                    assert (await writer_fs.write(path="/concurrent.txt", content="ok", authority=ALICE)).success
                    await writer_fs._kernel_store.drain()
                    assert not destroying.done()
                finally:
                    gate.open()
                result = await destroying
                assert result.success
        finally:
            await reader_store.close()
            await writer_fs.close()

        after_rows = await _fetch_table(place, "calls")
        after_ids = {row["call_id"] for row in after_rows}
        assert expired_ids.isdisjoint(after_ids)
        assert any(row["verb"] == "write" and row["path"] == "/concurrent.txt" for row in after_rows)
    finally:
        await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_log_lifetime_writes_nothing_to_a_mount(place: RecordPlace) -> None:
    """Setting log_lifetime on a file system leaves every mount's stored history_days unchanged."""
    seed_storage = _storage_for(place)
    try:
        assert (await seed_storage.set_history_days(90)).success
    finally:
        await seed_storage.close()

    fs, storage, clock = _make_fs(place, start=START, log_lifetime=timedelta(days=7))
    try:
        assert (await fs.write(path="/h.txt", content="x", authority=SYSTEM)).success
        await fs._kernel_store.drain()
        clock.step(14 * 86_400)
        assert (await fs.destroy(authority=SYSTEM)).success

        meta_rows = await _query_mount_rows(storage, "meta")
        assert len(meta_rows) == 1
        assert meta_rows[0]["history_days"] == 90
    finally:
        await fs.close()


@pytest.mark.parametrize("place", SERVER_ENGINES, indirect=True)
async def test_a_concurrent_flush_during_destroy_chunk_leaves_no_orphaned_subjects(place: RecordPlace) -> None:
    """Under Postgres REPEATABLE READ, a mid-chunk call commit cannot lose its call while keeping its subjects."""
    lifetime = timedelta(hours=1)
    fs, _, _ = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        seeded_times = [START + timedelta(milliseconds=offset) for offset in (0, 1, 3, 4)]
        seeded_rows = [_call_row(ulid_at(ts), ts, path=f"/s/{idx}.txt") for idx, ts in enumerate(seeded_times)]
        seeded_subjects = [
            {"call_id": row["call_id"], "principal_id": "alice@example.com", "started_at": row["started_at"]}
            for row in seeded_rows
        ]
        await _seed_calls(fs._kernel_store, seeded_rows, seeded_subjects)

        mid_ts = START + timedelta(milliseconds=2)
        mid_id = ulid_at(mid_ts)
        mid_row = _call_row(mid_id, mid_ts, path="/s/mid.txt")
        mid_subjects: list[dict[str, object]] = [
            {"call_id": mid_id, "principal_id": "alice@example.com", "started_at": mid_ts},
            {"call_id": mid_id, "principal_id": "bob@example.com", "started_at": mid_ts},
        ]

        rival = KernelStore(place)
        original_calls = fs._kernel_store._destroyers["calls"]
        injected = False
        orphan_counts: list[int] = []
        mid_seen_between: list[tuple[bool, int]] = []

        class _InjectAfterSubjectsDelete:
            def __init__(self, inner: Transaction) -> None:
                self._inner = inner

            def __getattr__(self, name: str) -> Any:
                return getattr(self._inner, name)

            async def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
                nonlocal injected
                result = await self._inner.execute(statement, *args, **kwargs)
                sql_text = str(statement).upper()
                if not injected and sql_text.startswith("DELETE FROM") and "VFS_CALL_SUBJECTS" in sql_text:
                    injected = True
                    await _seed_calls(rival, [mid_row], mid_subjects)
                return result

        async def wrapped_calls(
            store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
        ) -> int:
            proxy = _InjectAfterSubjectsDelete(transaction) if not injected else transaction
            return await original_calls(store, proxy, now, limit, cursor)  # ty: ignore[invalid-argument-type]

        original_between = fs._kernel_store._writer.let_one_flush

        async def inspect_between() -> None:
            calls_after = {row["call_id"] for row in await _fetch_table(place, "calls")}
            subjects_after = await _fetch_table(place, "call_subjects")
            orphan_counts.append(sum(1 for row in subjects_after if row["call_id"] not in calls_after))
            mid_seen_between.append(
                (mid_id in calls_after, sum(1 for row in subjects_after if row["call_id"] == mid_id))
            )
            await original_between()

        fs._kernel_store._destroyers["calls"] = wrapped_calls
        fs._kernel_store._writer.let_one_flush = inspect_between
        try:
            assert (await fs.destroy(authority=SYSTEM)).success
            await fs._kernel_store.drain()
        finally:
            await rival.close()
    finally:
        await fs.close()

    assert injected is True
    assert orphan_counts and all(count == 0 for count in orphan_counts), orphan_counts
    # After chunk 1, mid_row and both its subjects stayed invisible to chunk 1's snapshot; chunk 2 swept them.
    assert mid_seen_between[0] == (True, 2), mid_seen_between
    remaining_calls = {row["call_id"] for row in await _fetch_table(place, "calls")}
    remaining_subjects = await _fetch_table(place, "call_subjects")
    assert mid_id not in remaining_calls
    assert all(row["call_id"] in remaining_calls for row in remaining_subjects)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_calls_destroyer_advances_cursor_across_chunks_and_resets_on_retry(
    place: RecordPlace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Multi-chunk destroy advances via > cursor, drops staged cursor on retry, and sweeps late-flushed older rows."""
    monkeypatch.setattr(destroy_mod, "DESTROY_CHUNK", 2)
    lifetime = timedelta(hours=1)
    fs, _, clock = _make_fs(place, start=START + timedelta(hours=2), log_lifetime=lifetime)
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        await fs._kernel_store.drain()

        seeded = [
            _call_row(ulid_at(START + timedelta(milliseconds=offset)), START + timedelta(milliseconds=offset))
            for offset in (2, 3, 4, 5)
        ]
        seeded_subjects = [
            {"call_id": row["call_id"], "principal_id": "alice@example.com", "started_at": row["started_at"]}
            for row in seeded
        ]
        late_ts = START + timedelta(milliseconds=1)
        late_row = _call_row(ulid_at(late_ts), late_ts, path="/late.txt")
        late_subject: dict[str, object] = {
            "call_id": late_row["call_id"],
            "principal_id": "alice@example.com",
            "started_at": late_ts,
        }
        all_expired = {str(row["call_id"]) for row in (*seeded, late_row)}
        await _seed_calls(fs._kernel_store, seeded, seeded_subjects)

        # A direct call outside destroy_pass, with a fresh cursor, starts from the oldest id.
        direct = fs._kernel_store._destroyers["calls"]
        direct_removed = await fs._kernel_store.commit(lambda tx: direct(fs._kernel_store, tx, START, 2, PassCursor()))
        assert direct_removed == 0

        sent = statements_of(fs._kernel_store)
        original_calls = fs._kernel_store._destroyers["calls"]
        original_between = fs._kernel_store._writer.let_one_flush
        rival = KernelStore(place)
        attempt_probes: list[tuple[int, list[str]]] = []
        chunk2_failed = False
        late_inserted = False

        async def wrapped_calls(
            store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
        ) -> int:
            nonlocal chunk2_failed
            before = len(sent)
            removed = await original_calls(store, transaction, now, limit, cursor)
            selects = [item.sql for item in sent[before:] if item.sql.lstrip().upper().startswith("SELECT")]
            attempt_probes.append((removed, selects))
            if len(attempt_probes) == 2 and not chunk2_failed:
                chunk2_failed = True
                raise StaleSnapshot("force chunk 2 retry before commit")
            return removed

        async def insert_late_after_chunk1() -> None:
            nonlocal late_inserted
            if not late_inserted:
                late_inserted = True
                await _seed_calls(rival, [late_row], [late_subject])
            await original_between()

        fs._kernel_store._destroyers["calls"] = wrapped_calls
        fs._kernel_store._writer.let_one_flush = insert_late_after_chunk1

        # On Postgres, hold an older REPEATABLE READ snapshot open so deleted keys stay live in the index during chunks.
        holder_conn: Any = None
        holder_store: KernelStore | None = None
        try:
            if str(place.url).startswith("postgresql"):
                holder_store = KernelStore(place)
                await holder_store.ensure_ready()
                holder_conn = await holder_store._engine_core().engine.connect()
                await holder_conn.execution_options(isolation_level="REPEATABLE READ")
                await holder_conn.execute(select(holder_store.tables.calls.c.call_id).limit(1))

            assert (await fs.destroy(authority=SYSTEM)).success
            await fs._kernel_store.drain()
        finally:
            if holder_conn is not None:
                await holder_conn.rollback()
                await holder_conn.close()
            if holder_store is not None:
                await holder_store.close()
            await rival.close()
    finally:
        await fs.close()

    assert chunk2_failed is True and late_inserted is True
    # Attempt 0: chunk 1 (2 rows, no >); Attempt 1: chunk 2 aborted try (2 rows, >);
    # Attempt 2: chunk 2 retry (2 rows, STILL > c3, not c5!); Attempt 3: chunk 3 (> empty -> fallback finds late_row);
    # Attempt 4: termination (0 rows).
    assert [count for count, _ in attempt_probes] == [2, 2, 2, 1, 0], attempt_probes
    assert ">" not in attempt_probes[0][1][0]
    assert ">" in attempt_probes[1][1][0] and ">=" in attempt_probes[1][1][1]
    assert ">" in attempt_probes[2][1][0] and ">=" in attempt_probes[2][1][1]
    assert ">" in attempt_probes[3][1][0] and ">" not in attempt_probes[3][1][1]
    remaining_ids = {row["call_id"] for row in await _fetch_table(place, "calls")}
    assert all_expired.isdisjoint(remaining_ids)
    assert all(row["call_id"] in remaining_ids for row in await _fetch_table(place, "call_subjects"))
    assert clock() == START + timedelta(hours=2)
