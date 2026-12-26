"""Call-log loss accounting: writer watermarks, loss episodes, and the completeness query."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import bindparam, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from tests.support.cancelled_callers import turns_of_the_loop
from tests.support.kernel_store import (
    BOTH_ENGINES,
    IN_A_FILE,
    START,
    Gate,
    HeldWriter,
    SteppedClock,
    sqlite_file_of,
    statements_of,
    without_waiting,
)
from tests.support.pages import fences
from tests.support.server_schemas import server_storage
from vfs import AsyncVirtualFileSystem, PostgresStorage, RecordPlace, SQLiteStorage, call_ids, call_log, policy
from vfs import base as base_module
from vfs import deadline as deadline_module
from vfs.authority import Authority, Principal
from vfs.call_ids import ulid_at
from vfs.decisions import Decision
from vfs.kernel_store import BEHIND_CAPACITY, FLUSH_ROWS, KernelStore, KernelStoreUnavailable
from vfs.kernel_store.calls import SUBJECTS_FIELD, write_calls
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION
from vfs.models.rows import ULIDKey
from vfs.steps import Step
from vfs.storage.backends.database import seams

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from vfs.kernel_store import Transaction

ALICE = Authority.of(Principal("alice@example.com"))
SYSTEM = Authority.system()

_SERVER_URLS = {"postgres": "VFS_TEST_POSTGRES_URL", "postgres_psycopg": "VFS_TEST_POSTGRES_PSYCOPG_URL"}
_CALL_LOG_PAGE = FsPath(__file__).resolve().parents[1] / "documentation" / "reference" / "call-log.md"


def _doc_sql(heading: str) -> str:
    """Return the single SQL fence published under *heading* on ``documentation/reference/call-log.md``."""
    blocks = [
        block.body
        for block in fences(_CALL_LOG_PAGE.read_text(encoding="utf-8"))
        if block.language == "sql" and block.heading == heading
    ]
    assert len(blocks) == 1, f"expected one sql fence under {heading!r}, got {len(blocks)}"
    return blocks[0].rstrip().rstrip(";")


class _SteppedMonotonic:
    """Deterministic fake monotonic clock for deadline and stopwatch tests."""

    def __init__(self, start: float = 100.0, step: float = 0.0) -> None:
        self.now = start
        self._step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self._step
        return value


@pytest.fixture
async def place(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[RecordPlace]:
    """Provide a SQLite file or live Postgres schema place for loss-accounting tests."""
    kind = request.param
    if kind == "file":
        found = SQLiteStorage(path=str(tmp_path / "losses.db")).record_place
        assert found is not None
        yield found
    else:
        async with server_storage(_SERVER_URLS[kind]) as storage:
            found = storage.record_place
            assert found is not None
            yield found


def _storage_for(place: RecordPlace) -> SQLiteStorage | PostgresStorage:
    if place.schema is None:
        return SQLiteStorage(path=str(place.label))
    return PostgresStorage(url=place.url, schema=place.schema)


def _make_fs(
    place: RecordPlace,
    monkeypatch: pytest.MonkeyPatch,
    *,
    policies: tuple[Any, ...] = (),
    close_timeout: float | None = None,
) -> tuple[AsyncVirtualFileSystem, SteppedClock]:
    """Build an AsyncVirtualFileSystem on *place* with deterministic clocks."""
    clock = SteppedClock(START)
    monkeypatch.setattr(deadline_module, "monotonic", _SteppedMonotonic(step=0.001))
    storage = _storage_for(place)
    kwargs: dict[str, Any] = {"storage": storage, "policies": policies}
    if close_timeout is not None:
        kwargs["close_timeout"] = close_timeout
    fs = AsyncVirtualFileSystem(**kwargs)
    fs._kernel_store.clock = clock
    return fs, clock


def _normalize_id(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return str(ULID.from_bytes(value))
    return str(ULID.from_uuid(value))


def _normalize_dt(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    assert isinstance(value, str)
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


async def _reader_query(place: RecordPlace, since: datetime, until: datetime) -> list[dict[str, Any]]:
    """Run the published completeness query from ``call-log.md`` on *place* over [since, until)."""
    inspector = KernelStore(place)
    try:
        ts_type = inspector.tables.call_writers.c.complete_through.type
        is_pg = inspector.engine.dialect.name == "postgresql"
        schema = inspector.tables.call_writers.schema
        stmt = text(_doc_sql("Whether a window is complete")).bindparams(
            bindparam("since", type_=ts_type),
            bindparam("until", type_=ts_type),
        )

        async def read(transaction: Transaction) -> list[dict[str, Any]]:
            if is_pg and schema is not None:
                await transaction.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            rows = (await transaction.execute(stmt, {"since": since, "until": until})).mappings().all()
            return [
                {
                    "state": r["state"],
                    "writer": _normalize_id(r["writer"]),
                    "host": r["host"],
                    "pid": r["pid"],
                    "written_at": _normalize_dt(r["written_at"]),
                    "since": _normalize_dt(r["since"]),
                    "until": _normalize_dt(r["until"]),
                    "rows": r["rows"],
                    "reason": r["reason"],
                }
                for r in rows
            ]

        return await inspector.query(read)
    finally:
        await inspector.close()


async def _end_writer(place: RecordPlace, writer: str, gone: datetime) -> int:
    """Execute the published manual UPDATE from ``call-log.md`` ending a crashed writer."""
    inspector = KernelStore(place)
    try:
        ts_type = inspector.tables.call_writers.c.complete_through.type
        is_pg = inspector.engine.dialect.name == "postgresql"
        schema = inspector.tables.call_writers.schema
        stmt = text(_doc_sql("Ending a writer known to be gone")).bindparams(
            bindparam("gone", type_=ts_type),
            bindparam("crashed_writer", type_=ULIDKey()),
        )
        updated = 0

        async def write(transaction: Transaction) -> None:
            nonlocal updated
            if is_pg and schema is not None:
                await transaction.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            res = await transaction.execute(stmt, {"gone": gone, "crashed_writer": writer})
            updated = int(res.rowcount)  # ty: ignore[missing-attribute]

        await inspector.commit(write)
        return updated
    finally:
        await inspector.close()


async def _fetch_writers(place: RecordPlace) -> list[dict[str, Any]]:
    inspector = KernelStore(place)
    try:
        writers = inspector.tables.call_writers

        async def read(transaction: Transaction) -> list[dict[str, Any]]:
            rows = (await transaction.execute(select(writers).order_by(writers.c.writer))).mappings().all()
            return [dict(r) for r in rows]

        return await inspector.query(read)
    finally:
        await inspector.close()


async def _fetch_losses(place: RecordPlace) -> list[dict[str, Any]]:
    inspector = KernelStore(place)
    try:
        losses = inspector.tables.call_losses

        async def read(transaction: Transaction) -> list[dict[str, Any]]:
            rows = (
                (await transaction.execute(select(losses).order_by(losses.c.writer, losses.c.episode))).mappings().all()
            )
            return [dict(r) for r in rows]

        return await inspector.query(read)
    finally:
        await inspector.close()


async def _fetch_calls(place: RecordPlace) -> list[dict[str, Any]]:
    inspector = KernelStore(place)
    try:
        calls = inspector.tables.calls

        async def read(transaction: Transaction) -> list[dict[str, Any]]:
            rows = (await transaction.execute(select(calls).order_by(calls.c.call_id))).mappings().all()
            return [dict(r) for r in rows]

        return await inspector.query(read)
    finally:
        await inspector.close()


def _synthetic_call(started_at: datetime, *, verb: str = "read") -> dict[str, object]:
    return {
        "call_id": ulid_at(started_at),
        "parent_call_id": None,
        "started_at": started_at,
        "elapsed_ns": 1_000,
        "verb": verb,
        "status": "ok",
        "error_kind": None,
        "exit_code": None,
        "rows": 1,
        "rows_changed": None,
        "actor": "system",
        "actor_kind": "system",
        "provenance": "system",
        "owner_key": None,
        "source_identity": None,
        "mount": "/",
        "mounts": 1,
        "path": "/f.txt",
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
        SUBJECTS_FIELD: (),
    }


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
@pytest.mark.parametrize("empty_buffer", [True, False], ids=["empty-buffer", "rows-waiting"])
async def test_a_clean_close_reads_complete(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch, empty_buffer: bool
) -> None:
    """A clean close with either an empty buffer or rows waiting sets ended_at and reads complete."""
    fs, clock = _make_fs(place, monkeypatch)
    if empty_buffer:
        assert (await fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
        clock.step(5)
        assert (await fs.read("/a.txt", authority=SYSTEM)).success
        await fs._kernel_store.drain()
        clock.step(5)
        await fs.close()
    else:
        gate = Gate()
        with seams.installed("kernel-store:before-flush", gate):
            assert (await fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
            clock.step(5)
            assert (await fs.read("/a.txt", authority=SYSTEM)).success
            clock.step(5)
            closing = asyncio.ensure_future(fs.close())
            await turns_of_the_loop()
            gate.open()
            await closing

    writers = await _fetch_writers(place)
    assert len(writers) == 1
    w = writers[0]
    assert w["ended_at"] == w["complete_through"]
    assert w["ended_at"] is not None
    assert (w["rows_put"], w["rows_written"], w["rows_dropped"]) == (2, 2, 0)
    assert await _fetch_losses(place) == []
    assert await _reader_query(place, START, START + timedelta(hours=1)) == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_writer_killed_between_flushes_reads_unknown_from_its_last_promise(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unclosed writer reads unknown from its last complete_through until ended manually."""
    fs, clock = _make_fs(place, monkeypatch)
    assert (await fs.write(path="/a.txt", content="v1", authority=SYSTEM)).success
    clock.step(10)
    await fs._kernel_store.drain()
    last_promised = START + timedelta(seconds=10)

    # Simulate a crash after queueing a second call without letting close flush it.
    clock.step(5)
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        assert (await fs.read("/a.txt", authority=SYSTEM)).success
        # Abandon the store without running a clean close write (cut_short drops buffer without flushing).
        fs._kernel_store._cut_short = True
        fs._kernel_store._writer.cut_short()
        gate.open()
        await fs.close()

    found = await _reader_query(place, START, START + timedelta(hours=1))
    assert len(found) == 1
    assert found[0]["state"] == "unknown"
    assert found[0]["since"] == last_promised
    assert found[0]["until"] is None
    assert await _reader_query(place, START, last_promised) == []

    # Ending the gone writer manually leaves the gap up to :gone named and clears windows after :gone.
    gone = START + timedelta(seconds=60)
    assert await _end_writer(place, found[0]["writer"], gone) == 1
    still_gap = await _reader_query(place, START, gone)
    assert len(still_gap) == 1 and still_gap[0]["state"] == "unknown" and still_gap[0]["until"] == gone
    assert await _reader_query(place, gone, gone + timedelta(hours=1)) == []


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_rows_dropped_by_the_bound_read_lost_with_their_count_and_times(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """20,000 records against BEHIND_CAPACITY drop 3,616 in one bound episode with exact start range."""
    fs, clock = _make_fs(place, monkeypatch)
    total = 20_000
    expected_dropped = total - BEHIND_CAPACITY
    expected_written = BEHIND_CAPACITY
    first_lost_at = START
    last_lost_at = START + timedelta(milliseconds=expected_dropped - 1)

    account, kind = fs._call_log._account, fs._call_log._kind
    assert account is not None and kind is not None
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        records: list[dict[str, object]] = []
        for idx in range(total):
            ts = START + timedelta(milliseconds=idx)
            rec = _synthetic_call(ts)
            account.put_record(str(rec["call_id"]), ts)
            records.append(rec)
        fs._kernel_store.put_behind(kind, records)
        clock.step(60)
        gate.open()
        await fs._kernel_store.drain()
    await fs.close()

    writers = await _fetch_writers(place)
    losses = await _fetch_losses(place)
    assert len(writers) == 1
    assert (writers[0]["rows_put"], writers[0]["rows_written"], writers[0]["rows_dropped"]) == (
        total,
        expected_written,
        expected_dropped,
    )
    assert len(losses) == 1
    ep = losses[0]
    assert (ep["episode"], ep["reason"], ep["rows"]) == (1, "bound", expected_dropped)
    assert _normalize_dt(ep["first_started_at"]) == first_lost_at
    assert _normalize_dt(ep["last_started_at"]) == last_lost_at

    found = await _reader_query(place, START, START + timedelta(hours=1))
    assert len(found) == 1
    assert (found[0]["state"], found[0]["reason"], found[0]["rows"]) == ("lost", "bound", expected_dropped)
    assert (found[0]["since"], found[0]["until"]) == (first_lost_at, last_lost_at)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_flush_that_can_never_land_reads_lost(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """A flush rejected permanently by the database records a never_lands episode visible to the reader."""
    fs, clock = _make_fs(place, monkeypatch)
    account, kind = fs._call_log._account, fs._call_log._kind
    assert account is not None and kind is not None
    assert (await fs.write(path="/ok.txt", content="ok", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    clock.step(5)
    bad_ts = clock()
    bad_rec = _synthetic_call(bad_ts)
    # Nulling a NOT NULL column makes the flush fail permanently under a savepoint (never_lands).
    bad_rec["verb"] = None
    account.put_record(str(bad_rec["call_id"]), bad_ts)
    fs._kernel_store.put_behind(kind, (bad_rec,))
    with pytest.raises(KernelStoreUnavailable):
        await fs._kernel_store.drain()

    # The empty-row flush (or next healthy call) writes the never_lands episode cleanly.
    clock.step(5)
    assert (await fs.read("/ok.txt", authority=SYSTEM)).success
    await fs.close()

    found = await _reader_query(place, START, START + timedelta(hours=1))
    assert len(found) == 1
    assert (found[0]["state"], found[0]["reason"], found[0]["rows"], found[0]["since"], found[0]["until"]) == (
        "lost",
        "never_lands",
        1,
        bad_ts,
        bad_ts,
    )


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_row_the_log_could_not_build_reads_lost_as_failed(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Build failure records a failed episode, handles in-flight episode growth, and rolls to episode 2."""
    fs, clock = _make_fs(place, monkeypatch)
    assert (await fs.write(path="/a.txt", content="ok", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    # First build failure opens episode 1 and grows while its flush is paused before commit.
    clock.step(5)
    t_fail_1 = clock()
    t_fail_2 = START + timedelta(seconds=10)
    t_fail_3 = START + timedelta(seconds=20)
    real_summarize = call_log._summarize_paths
    should_fail = True

    def flaky_summarize(verb: str, arguments: Any) -> Any:
        if should_fail:
            raise RuntimeError("build boom")
        return real_summarize(verb, arguments)

    monkeypatch.setattr(call_log, "_summarize_paths", flaky_summarize)
    commit_gate = Gate()
    with seams.installed("kernel-store:before-commit", commit_gate):
        ans1 = await fs.read("/a.txt", authority=SYSTEM)
        assert ans1.success
        await commit_gate.reached.wait()
        # A second build failure while flush 1 is in flight grows episode 1 from 1 -> 2.
        clock.step(5)
        ans2 = await fs.read("/a.txt", authority=SYSTEM)
        assert ans2.success
        commit_gate.open()
    await fs._kernel_store.drain()

    # After episode 1 is confirmed at rows=2, a third build failure opens episode 2.
    clock.step(10)
    ans3 = await fs.read("/a.txt", authority=SYSTEM)
    assert ans3.success
    should_fail = False
    await fs.close()

    losses = await _fetch_losses(place)
    assert [(r["episode"], r["reason"], r["rows"]) for r in losses] == [(1, "failed", 2), (2, "failed", 1)]
    assert (_normalize_dt(losses[0]["first_started_at"]), _normalize_dt(losses[0]["last_started_at"])) == (
        t_fail_1,
        t_fail_2,
    )
    assert (_normalize_dt(losses[1]["first_started_at"]), _normalize_dt(losses[1]["last_started_at"])) == (
        t_fail_3,
        t_fail_3,
    )
    found = await _reader_query(place, START, START + timedelta(hours=1))
    assert [(r["state"], r["reason"], r["rows"]) for r in found] == [("lost", "failed", 2), ("lost", "failed", 1)]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_write_run_twice_counts_nothing_twice(place: RecordPlace, monkeypatch: pytest.MonkeyPatch) -> None:
    """Retries, savepoint second tries, and resending after an unsaid commit never double totals or episodes."""
    fs, clock = _make_fs(place, monkeypatch)
    store = fs._kernel_store
    account = fs._call_log._account
    assert account is not None
    await store.ensure_ready()

    rec1 = _synthetic_call(START)
    account.put_record(str(rec1["call_id"]), START)
    clock.step(2)
    rec_drop = _synthetic_call(clock())
    account.put_record(str(rec_drop["call_id"]), clock())
    account.dropped((rec_drop,), "bound")

    # (a) Rolled-back transaction retry: write_calls runs twice before commit.
    class _RetryError(Exception):
        pass

    async def abort_first(transaction: Transaction) -> None:
        await write_calls(store, transaction, (rec1,), account=account)
        raise _RetryError

    with pytest.raises(_RetryError):
        await store.commit(abort_first)

    # (b) Savepoint second try + (c) Resend after an unsaid commit (calling write_calls twice before landed).
    async def commit_twice(transaction: Transaction) -> None:
        async with transaction.begin_nested() as sp:
            await write_calls(store, transaction, (rec1,), account=account)
            await sp.rollback()
        await write_calls(store, transaction, (rec1,), account=account)

    await store.commit(commit_twice)
    # Resend the same batch as though the commit landed without notifying landed().
    await store.commit(lambda tx: write_calls(store, tx, (rec1,), account=account))
    account.landed((rec1,))

    await fs.close()
    writers = await _fetch_writers(place)
    losses = await _fetch_losses(place)
    assert len(writers) == 1
    assert (writers[0]["rows_put"], writers[0]["rows_written"], writers[0]["rows_dropped"]) == (2, 1, 1)
    assert [(r["episode"], r["reason"], r["rows"]) for r in losses] == [(1, "bound", 1)]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_close_out_of_budget_reads_lost_or_unknown_and_never_complete(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When a close spends its finite budget before finishing, the reader query never reports complete."""
    mono = _SteppedMonotonic(start=100.0)
    monkeypatch.setattr(deadline_module, "monotonic", mono)
    clock = SteppedClock(START)
    fs = AsyncVirtualFileSystem(storage=_storage_for(place), close_timeout=4.0)
    fs._kernel_store.clock = clock
    account, kind = fs._call_log._account, fs._call_log._kind
    assert account is not None and kind is not None

    # First call lands so the writer row exists in SQL.
    assert (await fs.write(path="/a.txt", content="ok", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    # Step past the finite close budget as soon as the first close flush commits while more rows remain.
    clock.step(5)
    first_unflushed_ts = START + timedelta(seconds=5, milliseconds=FLUSH_ROWS)
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        batch: list[dict[str, object]] = []
        for idx in range(FLUSH_ROWS + 3):
            ts = START + timedelta(seconds=5, milliseconds=idx)
            rec = _synthetic_call(ts)
            account.put_record(str(rec["call_id"]), ts)
            batch.append(rec)
        fs._kernel_store.put_behind(kind, batch)
        # Advance the clock well past the buffered timestamps before Flush 1 runs.
        clock.step(60)

        async def expire_budget() -> None:
            mono.now += 60.0

        with seams.installed("kernel-store:before-commit", expire_budget):
            closing = asyncio.ensure_future(fs.close())
            await turns_of_the_loop()
            gate.open()
            await closing

    writers = await _fetch_writers(place)
    assert len(writers) == 1
    assert writers[0]["ended_at"] is None
    assert _normalize_dt(writers[0]["complete_through"]) == first_unflushed_ts
    assert await _reader_query(place, START, first_unflushed_ts) == []
    found = await _reader_query(place, START, first_unflushed_ts + timedelta(seconds=1))
    assert len(found) == 1
    assert found[0]["state"] == "unknown"
    assert found[0]["since"] == first_unflushed_ts


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_close_with_a_call_running_reads_unknown_from_its_start(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Closing while a verb is still running leaves ended_at null and reads unknown from that call's start."""
    entered = asyncio.Event()
    release = asyncio.Event()

    @policy(name="hold-read")
    async def hold_read(step: Step) -> Decision:
        if step.verb == "read":
            entered.set()
            await release.wait()
        return Decision.allow()

    fs, clock = _make_fs(place, monkeypatch, policies=(hold_read,))
    assert (await fs.write(path="/a.txt", content="ok", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    clock.step(10)
    running_start = clock()
    in_flight = asyncio.create_task(fs.read("/a.txt", authority=ALICE))
    await entered.wait()

    clock.step(5)
    await fs.close()
    release.set()
    await in_flight

    writers = await _fetch_writers(place)
    assert len(writers) == 1
    assert writers[0]["ended_at"] is None
    assert _normalize_dt(writers[0]["complete_through"]) == running_start

    found = await _reader_query(place, START, START + timedelta(hours=1))
    assert len(found) == 1
    assert found[0]["state"] == "unknown"
    assert found[0]["since"] == running_start


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_call_after_the_close_began_leaves_no_row_and_no_loss(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A verb called after close has begun is refused as closed and leaves neither a call row nor a loss."""
    fs, clock = _make_fs(place, monkeypatch)
    assert (await fs.write(path="/a.txt", content="ok", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    clock.step(5)
    close_gate = Gate()
    with seams.installed("kernel-store:before-flush", close_gate):
        closing = asyncio.ensure_future(fs.close())
        await close_gate.reached.wait()
        during = await fs.read("/a.txt", authority=SYSTEM)
        assert not during.success
        close_gate.open()
        await closing

    after = await fs.ls("/", authority=SYSTEM)
    assert not after.success

    calls = await _fetch_calls(place)
    writers = await _fetch_writers(place)
    assert [c["verb"] for c in calls] == ["write"]
    assert len(writers) == 1
    assert (writers[0]["rows_put"], writers[0]["rows_written"], writers[0]["rows_dropped"]) == (1, 1, 0)
    assert await _fetch_losses(place) == []
    assert await _reader_query(place, START, START + timedelta(hours=1)) == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_clock_stepped_back_stamps_no_start_below_the_promise(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a clock steps backwards, new calls are clamped to the last sent complete_through."""
    fs, clock = _make_fs(place, monkeypatch)
    clock.step(30)
    t_high = clock()
    assert (await fs.write(path="/a.txt", content="v1", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    # Step clock backwards by 20 seconds; the next call must still be stamped at t_high.
    clock.step(-20)
    assert clock() < t_high
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        assert (await fs.read("/a.txt", authority=SYSTEM)).success
        # Simulate crash before the clamped call lands.
        fs._kernel_store._cut_short = True
        fs._kernel_store._writer.cut_short()
        gate.open()
        await fs.close()

    # Window strictly before t_high stays complete; window covering t_high onward reads unknown.
    assert await _reader_query(place, START, t_high) == []
    found = await _reader_query(place, t_high, t_high + timedelta(seconds=60))
    assert len(found) == 1 and found[0]["state"] == "unknown" and found[0]["since"] == t_high

    # Also verify a live flush after a backwards step writes started_at == t2 and never lowers complete_through.
    fs2, clock2 = _make_fs(place, monkeypatch)
    clock2.step(40)
    t2 = clock2()
    assert (await fs2.write(path="/b.txt", content="v2", authority=SYSTEM)).success
    await fs2._kernel_store.drain()
    writer2 = fs2._call_log.writer
    clock2.step(-15)
    assert (await fs2.read("/b.txt", authority=SYSTEM)).success
    await fs2.close()

    calls = await _fetch_calls(place)
    read_rows = [c for c in calls if c["verb"] == "read" and c["path"] == "/b.txt"]
    assert len(read_rows) == 1
    assert _normalize_dt(read_rows[0]["started_at"]) == t2
    writers = await _fetch_writers(place)
    w2 = next(w for w in writers if w["writer"] == writer2)
    assert _normalize_dt(w2["complete_through"]) == t2
    assert _normalize_dt(w2["ended_at"]) == t2
    assert all(row["writer"] != writer2 for row in await _reader_query(place, START, t2 + timedelta(seconds=60)))


_FORK_CHILD_SCRIPT = """
import asyncio, os, sys
from vfs import AsyncVirtualFileSystem, PostgresStorage, SQLiteStorage
from vfs.authority import Authority
from vfs.call_ids import ulid_at
from vfs.kernel_store.calls import SUBJECTS_FIELD
from tests.support.kernel_store import START, SteppedClock

kind, target, schema = sys.argv[1], sys.argv[2], sys.argv[3]
storage = SQLiteStorage(path=target) if kind == "sqlite" else PostgresStorage(url=target, schema=schema)
fs = AsyncVirtualFileSystem(storage=storage)
clock = SteppedClock(START)
fs._kernel_store.clock = clock

# Enqueue a parent call in memory before opening any DB connection or event loop.
parent_writer = fs._call_log.writer
parent_pid = os.getpid()
parent_call_id = ulid_at(START)
parent_rec = {
    "call_id": parent_call_id, "parent_call_id": None, "started_at": START, "elapsed_ns": 1000,
    "verb": "ls", "status": "ok", "error_kind": None, "exit_code": None, "rows": 0, "rows_changed": None,
    "actor": "system", "actor_kind": "system", "provenance": "system", "owner_key": None,
    "source_identity": None, "mount": "/", "mounts": 1, "path": "/", "target": None, "path_count": 1,
    "paths": None, "session_owner_id": None, "session_id": None, "turn_id": None, "turn_number": None,
    "job_id": None, "request_key": None, "client": None,
    "arguments": None, "line": None, "stdout": None, "stderr": None, "error_message": None,
    "stdout_chars": None, "stderr_chars": None, "clipped": False, "version": None, "vid": None,
    SUBJECTS_FIELD: (),
}
fs._call_log._account.put_record(parent_call_id, START)
fs._kernel_store._writer._add(fs._call_log._kind, parent_rec, None)

pid = os.fork()
if pid == 0:
    code = 2
    try:
        async def child_work():
            child_writer = fs._call_log.writer
            assert child_writer != parent_writer
            assert os.getpid() != parent_pid
            # Inherited parent record lands via ON CONFLICT DO NOTHING; child ignores it in its own counts.
            assert (await fs.ls("/", authority=Authority.system())).success
            await fs.close()
        asyncio.run(child_work())
        code = 0
    finally:
        os._exit(code)
else:
    _, status = os.waitpid(pid, 0)
    assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0, f"child exited {status}"
    async def parent_work():
        # Mint two calls at the same START millisecond after fork so any unreset child ULID state collides.
        assert (await fs.ls("/", authority=Authority.system())).success
        assert (await fs.ls("/", authority=Authority.system())).success
        await fs._kernel_store.drain()
        await fs.close()
    asyncio.run(parent_work())
"""


@pytest.mark.slow
@pytest.mark.skipif(not hasattr(os, "fork"), reason="os.fork is required")
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_forked_child_is_a_new_writer_and_ignores_the_parents_records(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A forked child mints a new writer id, uses its own pid, and ignores inherited parent call records."""
    # Direct in-process check of both fork hooks for coverage and deterministic state verification.
    fs, _ = _make_fs(place, monkeypatch)
    account = fs._call_log._account
    assert account is not None
    before_writer = fs._call_log.writer
    parent_rec = _synthetic_call(START)
    account.put_record(str(parent_rec["call_id"]), START)
    call_ids._reset_generators_after_fork()
    call_log._reset_after_fork()
    assert fs._call_log.writer != before_writer
    # Inherited parent records are ignored on both landed and dropped.
    account.dropped((parent_rec,), "bound")
    account.landed((parent_rec,))
    assert (
        account._rows_put,
        account._rows_written,
        account._rows_dropped,
    ) == (
        0,
        0,
        0,
    )
    await fs.close()

    # Real os.fork() in a clean single-threaded subprocess (no inherited threads or open pools).
    kind = "sqlite" if place.schema is None else "postgres"
    target = (
        str(place.label)
        if place.schema is None
        else (place.url if isinstance(place.url, str) else place.url.render_as_string(hide_password=False))
    )
    schema = place.schema or ""
    proc = subprocess.run(
        [sys.executable, "-c", _FORK_CHILD_SCRIPT, kind, target, schema],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

    writers = await _fetch_writers(place)
    calls = await _fetch_calls(place)
    assert len(writers) == 2
    assert len({w["writer"] for w in writers}) == 2
    assert len({w["pid"] for w in writers}) == 2
    assert sorted((w["rows_put"], w["rows_written"], w["rows_dropped"]) for w in writers) == [(1, 1, 0), (3, 3, 0)]
    assert len(calls) == 4
    assert {w["writer"] for w in writers}.isdisjoint({c["call_id"] for c in calls})
    assert await _reader_query(place, START, START + timedelta(hours=1)) == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_the_writers_row_is_on_its_way_before_the_first_call_ends(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first call wakes the behind task so the writer row lands before the first call returns."""
    entered = asyncio.Event()
    release = asyncio.Event()

    @policy(name="pause-first")
    async def pause_first(step: Step) -> Decision:
        entered.set()
        await release.wait()
        return Decision.allow()

    fs, _ = _make_fs(place, monkeypatch, policies=(pause_first,))
    first = asyncio.create_task(fs.ls("/", authority=ALICE))
    await entered.wait()

    # Wait for the woken empty-row flush while the first call is still paused inside the policy.
    await fs._kernel_store.drain()
    writers = await _fetch_writers(place)
    assert len(writers) == 1
    assert (writers[0]["rows_put"], writers[0]["rows_written"], writers[0]["ended_at"]) == (0, 0, None)
    assert _normalize_dt(writers[0]["complete_through"]) == START

    release.set()
    assert (await first).success
    await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_no_verb_call_sends_a_kernel_store_statement_before_returning(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verb calls send zero kernel-store statements before returning; writer and call rows flush behind."""
    fs, clock = _make_fs(place, monkeypatch)
    sent = statements_of(fs._kernel_store)
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        assert (await fs.write(path="/a.txt", content="hi", authority=SYSTEM)).success
        clock.step(1)
        assert (await fs.read("/a.txt", authority=SYSTEM)).success
        before_flush = len(sent)
        gate.open()
        await fs._kernel_store.drain()
    await fs.close()
    assert before_flush == 0
    assert len(sent) > 0


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_defect_in_the_account_is_counted_and_stops_no_flush(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """An internal defect in CallAccount increments CallLog.failed, logs one ERROR, and stops no flush."""
    fs, clock = _make_fs(place, monkeypatch)
    account = fs._call_log._account
    assert account is not None
    caplog.set_level(logging.ERROR, logger="vfs.call_log")

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("account defect")

    # Fault every guarded internal method and verify safe fallbacks and failure counting.
    with monkeypatch.context() as m:
        m.setattr(account, "_on_stamp_start", boom)
        assert account.stamp_start(START) == START
        m.setattr(account, "_on_enter_call", boom)
        assert account.enter_call(ulid_at(START), START) is False
        m.setattr(account, "_on_put_record", boom)
        account.put_record(ulid_at(START), START)
        m.setattr(account, "_on_record_failed", boom)
        account.record_failed(ulid_at(START), START)
        m.setattr(account, "_on_dropped", boom)
        account.dropped((), "bound")
        m.setattr(account, "_on_landed", boom)
        account.landed(())
        m.setattr(account, "_on_owes", boom)
        assert account.owes() is False
        m.setattr(account, "_on_closing", boom)
        account.closing()

    # Fault prepare_flush during a real verb flush: vfs_calls still commits cleanly and writer stays unconfirmed.
    with monkeypatch.context() as m:
        m.setattr(account, "_on_prepare_flush", boom)
        assert (await fs.write(path="/a.txt", content="kept", authority=SYSTEM)).success
        await fs._kernel_store.drain()
        assert account._writer_confirmed is False

    # Recover and confirm the next flush writes both the writer row and the next call.
    clock.step(5)
    assert (await fs.read("/a.txt", authority=SYSTEM)).success
    await fs.close()

    errors = [rec for rec in caplog.records if rec.levelno == logging.ERROR and rec.name == "vfs.call_log"]
    assert len(errors) == 1
    assert fs._call_log.failed >= 9
    assert fs._call_log.waiting_count == 0
    assert [c["verb"] for c in await _fetch_calls(place)] == ["write", "read"]
    assert len(await _fetch_writers(place)) == 1

    # Cover inactive prepare_flush returning None, episode start widening, account edge cases, and _host_name guards.
    fresh_acct = call_log.CallAccount(safe_now=lambda: START)
    assert fresh_acct.prepare_flush(()) is None
    rec_late = _synthetic_call(START + timedelta(seconds=10))
    rec_early = _synthetic_call(START + timedelta(seconds=2))
    fresh_acct.put_record(str(rec_late["call_id"]), START + timedelta(seconds=10))
    fresh_acct.put_record(str(rec_early["call_id"]), START + timedelta(seconds=2))
    assert fresh_acct.waiting_count == 2
    fresh_acct.dropped((rec_late, rec_early), "bound")
    ep = fresh_acct._open_episodes["bound"]
    assert (ep.first_started_at, ep.last_started_at) == (
        START + timedelta(seconds=2),
        START + timedelta(seconds=10),
    )

    # A failure after put_record pops from _waiting without double-counting rows_put.
    put_fail_acct = call_log.CallAccount(safe_now=lambda: START)
    fail_cid = ulid_at(START)
    put_fail_acct.put_record(fail_cid, START)
    put_fail_acct.record_failed(fail_cid, START)
    assert (
        put_fail_acct._rows_put,
        put_fail_acct._rows_written,
        put_fail_acct._rows_dropped,
        put_fail_acct.waiting_count,
    ) == (1, 0, 1, 0)

    # A prior _last_sent is cleared at the start of prepare_flush even if _on_prepare_flush raises.
    stale_acct = call_log.CallAccount(safe_now=lambda: START)
    stale_acct.enter_call(ulid_at(START), START)
    assert stale_acct.prepare_flush(()) is not None
    assert stale_acct._last_sent is not None
    with monkeypatch.context() as m:
        m.setattr(stale_acct, "_on_prepare_flush", boom)
        assert stale_acct.prepare_flush(()) is None
    assert stale_acct._last_sent is None
    stale_acct.landed(())
    assert stale_acct._writer_confirmed is False

    with monkeypatch.context() as m:
        m.setattr(call_log.socket, "gethostname", lambda: "bad\x00host")
        assert call_log._host_name() == "badhost"
        m.setattr(call_log.socket, "gethostname", lambda: "\x00")
        assert call_log._host_name() is None

        def fail_host() -> str:
            raise OSError("no hostname")

        m.setattr(call_log.socket, "gethostname", fail_host)
        assert call_log._host_name() is None


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_a_writer_that_never_landed_a_flush_is_not_seen(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A writer whose every flush fails or is held from its start leaves no row and reads complete."""
    # The first call starts the tools' entries, whose write waits for the held writer: the shipped bound ends that wait.
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    # Case 1: every flush held from the start until abandoned.
    seed = KernelStore(place)
    await seed.ensure_ready()
    await seed.close()

    fs, _ = _make_fs(place, monkeypatch)
    root_storage = fs.mounts()[0].storage
    assert isinstance(root_storage, SQLiteStorage)
    assert (await root_storage.first_touch()).success
    without_waiting(fs._kernel_store)
    holder = HeldWriter(sqlite_file_of(place))
    holder.hold()
    try:
        assert (await fs.ls("/", authority=SYSTEM)).success
        with pytest.raises(KernelStoreUnavailable):
            await fs._kernel_store.drain()
        await fs.close()
    finally:
        holder.release()

    assert await _fetch_writers(place) == []
    assert await _fetch_losses(place) == []
    assert await _reader_query(place, START, START + timedelta(hours=1)) == []

    # Case 2: store of another format refuses every flush from the start.
    bumper = KernelStore(place)
    await bumper.commit(
        lambda tx: tx.execute(update(bumper.tables.meta).values(format_version=KERNEL_FORMAT_VERSION + 1))
    )
    await bumper.close()

    fs2, _ = _make_fs(place, monkeypatch)
    try:
        assert (await fs2.ls("/", authority=SYSTEM)).success
        with pytest.raises(KernelStoreUnavailable):
            await fs2._kernel_store.drain()
        await fs2.close()
    finally:
        repair_engine = create_async_engine(f"sqlite+aiosqlite:///{sqlite_file_of(place)}")
        try:
            async with repair_engine.begin() as conn:
                await conn.execute(text(f"UPDATE vfs_kernel_meta SET format_version = {KERNEL_FORMAT_VERSION}"))
        finally:
            await repair_engine.dispose()

    assert await _fetch_writers(place) == []
    assert await _fetch_losses(place) == []
    assert await _reader_query(place, START, START + timedelta(hours=1)) == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_completeness_lost_branch_bounds_are_half_open(
    place: RecordPlace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pin the published completeness query's lost-branch half-open bounds [since, until)."""
    fs, clock = _make_fs(place, monkeypatch)
    # Land a clean baseline call first so the writer row exists and closes cleanly after the episode.
    assert (await fs.ls("/", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    clock.step(10)
    t_first = clock()
    clock.step(10)
    t_last = clock()
    clock.step(10)
    t_after = clock()

    # Record a two-call loss episode spanning [t_first, t_last] under this writer, then close cleanly.
    account = fs._call_log._account
    assert account is not None
    account.record_failed(ulid_at(t_first), t_first)
    account.record_failed(ulid_at(t_last), t_last)
    fs._kernel_store.wake_behind()
    await fs._kernel_store.drain()
    writer_id = fs._call_log.writer
    await fs.close()

    # Exact upper edge: first_started_at == until -> NOT reported (kills < -> <= on first_started_at < :until).
    assert await _reader_query(place, START, t_first) == []
    # Wholly before the episode -> NOT reported.
    assert await _reader_query(place, START, t_first - timedelta(seconds=1)) == []

    # Overlapping upper edge: until just past first_started_at -> REPORTED.
    hit_start = await _reader_query(place, START, t_first + timedelta(seconds=1))
    assert len(hit_start) == 1
    assert (hit_start[0]["state"], hit_start[0]["writer"], hit_start[0]["rows"], hit_start[0]["reason"]) == (
        "lost",
        writer_id,
        2,
        "failed",
    )

    # Exact lower edge: last_started_at == since -> REPORTED (kills >= -> > on last_started_at >= :since).
    hit_end = await _reader_query(place, t_last, t_after)
    assert len(hit_end) == 1
    assert (hit_end[0]["state"], hit_end[0]["writer"], hit_end[0]["since"], hit_end[0]["until"]) == (
        "lost",
        writer_id,
        t_first,
        t_last,
    )

    # Wholly after the episode: since strictly past last_started_at -> NOT reported.
    assert await _reader_query(place, t_last + timedelta(seconds=1), t_after) == []

    # Pin the unknown-branch half-open bounds too: a crashed writer ended at t_gone.
    fs2, clock2 = _make_fs(place, monkeypatch)
    clock2.step(100)
    t_crashed = clock2()
    assert (await fs2.ls("/", authority=SYSTEM)).success
    await fs2._kernel_store.drain()
    crashed_writer = fs2._call_log.writer
    fs2._kernel_store._cut_short = True
    fs2._kernel_store._writer.cut_short()
    await fs2.close()

    t_gone = t_crashed + timedelta(seconds=30)
    assert await _end_writer(place, crashed_writer, t_gone) == 1
    # complete_through == until -> NOT reported (kills < -> <= on complete_through < :until).
    assert await _reader_query(place, t_after, t_crashed) == []
    # ended_at == since -> NOT reported (kills > -> >= on ended_at > :since).
    assert await _reader_query(place, t_gone, t_gone + timedelta(seconds=10)) == []
    # Inside [t_crashed, t_gone) -> REPORTED as unknown.
    unknown_hit = await _reader_query(place, t_crashed, t_gone)
    assert len(unknown_hit) == 1 and unknown_hit[0]["state"] == "unknown" and unknown_hit[0]["writer"] == crashed_writer
