"""The kernel's store: its tables and first touch, its two transactions, the record after a change, its statements.

Each test runs on a SQLite file and on a store in memory, and a test
marked for both engines runs on a SQLite file and on the Postgres leg
behind ``VFS_TEST_POSTGRES_URL``. Rows are written in the test's own
``vfs_kernel_probe`` (``tests/support/kernel_store.py``). Every count is
of statements the store's engine sent, rows read back, files in a
directory, log records or an exit status, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
import random
import sqlite3
import subprocess
import sys
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import Column, Integer, MetaData, Table, event, insert, select, text, update
from sqlalchemy.dialects.postgresql.asyncpg import AsyncAdapt_asyncpg_dbapi
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool, NullPool

from tests.lint.shapes import REPO
from tests.support.cancelled_callers import turns_of_the_loop
from tests.support.database_helpers import (
    STEP,
    UnwrappedDriverError,
    asyncpg_error,
    ended_after,
    engine_code,
    spy_on_the_schema_step,
    starting,
    trace_of,
)
from tests.support.kernel_store import (
    BOTH_ENGINES,
    EVERY_PLACE,
    IN_A_FILE,
    IN_MEMORY,
    ON_POSTGRES,
    ON_POSTGRES_PSYCOPG,
    PROBE_KEY,
    PROBE_TABLE,
    SQLITE_PLACES,
    START,
    Gate,
    HeldWriter,
    SteppedClock,
    begins,
    chunk_sizes,
    count_rows,
    file_rows,
    files_in,
    inserting,
    probe_rows,
    probe_table,
    records,
    sqlite_file_of,
    statements_of,
    without_waiting,
)
from tests.support.server_schemas import (
    absent_schema,
    public_connect_revoked,
    run_as_owner,
    server_role,
    server_storage,
    tables_in,
)
from vfs import AsyncVirtualFileSystem, Entry, PostgresStorage, RecordPlace, SQLiteStorage, kernel_store
from vfs import base as base_module
from vfs.deadline import Deadline
from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.kernel_store import store as store_module
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION, KERNEL_TABLE_PREFIXES, build_kernel_tables
from vfs.models.rows import SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Severity, classified
from vfs.storage.backends.database import schemas, seams
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.engine import advisory_key

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable

    from vfs.kernel_store import Transaction

NARROW_BUDGET = 1_000
"""The parameter budget a test narrows the store's dialect to, so 10,000 rows take many statements."""

# The words a closed store answers with, the closed kernel's own.
CLOSED = "the filesystem is closed"


def narrowed(store: KernelStore, budget: int = NARROW_BUDGET) -> KernelStore:
    """*store* with its dialect's parameter budget narrowed to *budget*."""
    store.engine.sync_engine.dialect.insertmanyvalues_max_parameters = budget
    return store


async def rows_of(store: KernelStore, table: Table) -> list[tuple[Any, ...]]:
    """Every row of *table*, ordered by its key."""

    async def read(transaction: Transaction) -> list[tuple[Any, ...]]:
        statement = select(table).order_by(*(table.c[name] for name in PROBE_KEY))
        return [tuple(row) for row in (await transaction.execute(statement)).all()]

    return await store.query(read)


async def counter_of(store: KernelStore, table: Table, name: str = "n00000") -> int:
    async def read(transaction: Transaction) -> int:
        return (await transaction.execute(select(table.c.counter).where(table.c.name == name))).scalar_one()

    return await store.query(read)


async def until_sent(store: KernelStore, prefix: str) -> asyncio.Event:
    """An event set the first time the store's engine sends a statement that begins with *prefix*."""
    sent = asyncio.Event()

    @event.listens_for(store.engine.sync_engine, "before_cursor_execute")
    def watch(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        if statement.startswith(prefix):
            sent.set()

    return sent


# ---------------------------------------------------------------------------
# Where the records live, and first touch
# ---------------------------------------------------------------------------


def test_the_package_exports_the_constants_of_the_interface() -> None:
    """Guards a constant a spec that keeps a record reaches only through the module of the tables."""
    exported = {name: getattr(kernel_store, name) for name in ("KERNEL_FORMAT_VERSION", "KERNEL_TABLE_PREFIXES")}
    assert exported == {"KERNEL_FORMAT_VERSION": KERNEL_FORMAT_VERSION, "KERNEL_TABLE_PREFIXES": KERNEL_TABLE_PREFIXES}
    assert set(exported) <= set(kernel_store.__all__)


async def test_a_file_system_that_keeps_no_record_makes_no_file(tmp_path: pathlib.Path) -> None:
    """Guards a store that opens its engine, and so makes a file or a side file, when no record is kept."""
    storage = SQLiteStorage(path=str(tmp_path / "knowledge.db"))
    assert storage.record_place is not None
    store = KernelStore(storage.record_place)
    connected: list[object] = []
    event.listen(store.engine.sync_engine, "connect", lambda *made: connected.append(made))
    assert (await storage.write(entries=[Entry(path="/a.txt", content="kept")])).success
    assert (await storage.read(paths=[Path("/a.txt")])).success
    await store.close()
    await storage.close()
    assert (files_in(tmp_path), len(connected)) == (["knowledge.db"], 0)


async def test_first_use_makes_the_kernel_tables_in_the_mounts_file(tmp_path: pathlib.Path) -> None:
    """Guards a store that makes a file of its own, or touches the mount's meta row, at its first use."""
    path = tmp_path / "knowledge.db"
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(path)))
    assert (await fs.write(path="/a.txt", content="kept")).success
    await fs._kernel_store.ensure_ready()
    await fs.close()
    connection = sqlite3.connect(path)
    try:
        kernel = connection.execute("SELECT id, format_version FROM vfs_kernel_meta").fetchall()
        mount = connection.execute("SELECT schema_format_version FROM vfs_meta").fetchall()
    finally:
        connection.close()
    assert files_in(tmp_path) == ["knowledge.db"]
    assert (kernel, mount) == ([(1, KERNEL_FORMAT_VERSION)], [(SCHEMA_FORMAT_VERSION,)])


async def test_the_memory_warning_names_the_call_log(tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture) -> None:
    """The in-memory kernel-store warning names sessions, jobs, and the call log."""
    caplog.set_level(logging.WARNING, logger="vfs.kernel_store")
    fs = AsyncVirtualFileSystem()
    database = SQLiteStorage(path=str(tmp_path / "mounted.db"))
    try:
        await fs.add_mount(database, "/mounted")
        await fs._kernel_store.drain()
    finally:
        await fs.close()
    warnings = records(caplog, "WARNING")
    assert len(warnings) == 1
    assert "keeps its sessions, jobs and call log in memory" in warnings[0]


@pytest.mark.parametrize("order", ["together", "store first", "mount first"])
async def test_close_leaves_one_file_and_no_side_file(tmp_path: pathlib.Path, order: str) -> None:
    """Guards a second engine on the mount's file that leaves its log or its index file behind at close."""
    storage = SQLiteStorage(path=str(tmp_path / "knowledge.db"))
    fs = AsyncVirtualFileSystem(storage=storage)
    store = fs._kernel_store
    assert (await fs.write(path="/a.txt", content="kept")).success
    table = await probe_table(store)
    await store.commit(inserting(table, probe_rows(3), store))
    if order == "together":
        await fs.close()
    elif order == "store first":
        await store.close()
        await storage.close()
    else:
        await storage.close()
        await store.close()
    assert files_in(tmp_path) == ["knowledge.db"]
    assert file_rows(tmp_path / "knowledge.db", PROBE_TABLE) == 3


async def test_a_store_commit_waits_for_the_mount_writer_and_then_lands(tmp_path: pathlib.Path) -> None:
    """Guards a store write that fails, or lands, while a mount's write holds the file's writer."""
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")))
    store = fs._kernel_store
    table = await probe_table(store)
    assert (await fs.write(path="/a.txt", content="first")).success
    await store.drain()
    gate = Gate()
    with seams.installed("write:before-apply", gate):
        write = asyncio.ensure_future(fs.write(path="/b.txt", content="held"))
        await gate.reached.wait()
        began = await until_sent(store, "BEGIN IMMEDIATE")
        commit = asyncio.ensure_future(store.commit(inserting(table, probe_rows(1), store)))
        await began.wait()
        await turns_of_the_loop()
        assert (commit.done(), await count_rows(store, table)) == (False, 0)
        gate.open()
        assert (await write).success
        await commit
    assert await count_rows(store, table) == 1
    await fs.close()


async def test_a_store_commit_behind_a_held_mount_writer_fails_as_unavailable(tmp_path: pathlib.Path) -> None:
    """Guards a store write that waits past its tries, or that breaks the mount's write it waited behind."""
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")))
    store = fs._kernel_store
    table = await probe_table(store)
    assert (await fs.write(path="/a.txt", content="first")).success
    await store.drain()
    without_waiting(store)
    gate = Gate()
    with seams.installed("write:before-apply", gate):
        write = asyncio.ensure_future(fs.write(path="/b.txt", content="held"))
        await gate.reached.wait()
        sent = statements_of(store)
        with pytest.raises(KernelStoreUnavailable) as refused:
            await store.commit(inserting(table, probe_rows(1), store))
        attempts = begins(sent)
        gate.open()
        assert (await write).success
    assert attempts == ["BEGIN IMMEDIATE"] * 4
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.unavailable, True)
    assert (await fs.read("/b.txt")).one().content == "held"
    await fs.close()


async def test_a_mount_read_returns_while_the_store_writer_is_held(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a read of the mount that waits on the store's writer; a write waits for it and then lands."""
    # The first grep starts the tools' entries, whose write waits for the same writer: the shipped bound ends that wait.
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")))
    store = fs._kernel_store
    table = await probe_table(store)
    assert (await fs.write(path="/a.txt", content="a needle here")).success
    await store.drain()
    gate = Gate()
    with seams.installed("kernel-store:before-commit", gate):
        rival = asyncio.ensure_future(store.commit(inserting(table, probe_rows(1), store)))
        await gate.reached.wait()
        answered = [
            await fs.read("/a.txt"),
            await fs.grep("needle"),
            await fs.glob("**"),
            await fs.search("needle"),
        ]
        edit = asyncio.ensure_future(fs.edit("/a.txt", "needle", "pin"))
        await turns_of_the_loop()
        assert (len([result for result in answered if result.success]), edit.done()) == (4, False)
        gate.open()
        await rival
        assert (await edit).success
    assert (await fs.read("/a.txt")).one().content == "a pin here"
    await fs.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_two_stores_touch_one_place_first_together(stores: Callable[..., KernelStore]) -> None:
    """Guards a first touch that two processes run at once and that makes two meta rows, or fails one."""
    first, second = stores(), stores()
    await asyncio.gather(first.ensure_ready(), second.ensure_ready())
    meta = first.tables.meta

    async def read(transaction: Transaction) -> list[tuple[Any, ...]]:
        return [tuple(row) for row in (await transaction.execute(select(meta.c.id, meta.c.format_version))).all()]

    assert await second.query(read) == [(1, KERNEL_FORMAT_VERSION)]


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_two_calls_on_one_store_touch_it_first_once(stores: Callable[..., KernelStore]) -> None:
    """Guards a first touch that each waiting call runs again once the first has made the tables."""
    store = stores()
    sent = statements_of(store)
    await asyncio.gather(store.ensure_ready(), store.ensure_ready())
    assert begins(sent) == ["BEGIN IMMEDIATE"]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_store_of_another_format_is_refused_and_named(
    place: RecordPlace, stores: Callable[..., KernelStore], caplog: pytest.LogCaptureFixture
) -> None:
    """Guards a store of another format that is served, repaired, or named by a prefix a person would drop by."""
    other = stores()
    await other.ensure_ready()
    meta = other.tables.meta

    async def age(transaction: Transaction) -> None:
        await transaction.execute(update(meta).values(format_version=KERNEL_FORMAT_VERSION + 6))

    await other.commit(age)
    await other.close()
    storage = (
        SQLiteStorage(path=str(sqlite_file_of(place)))
        if place.schema is None
        else PostgresStorage(url=place.url, schema=place.schema)
    )
    caplog.set_level(logging.WARNING, logger="vfs.kernel_store")
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/a.txt", content="kept")).success
    for _ in range(2):
        with pytest.raises(KernelStoreUnavailable) as refused:
            await fs._kernel_store.query(lambda transaction: transaction.execute(select(meta.c.id)))
    error = refused.value.error
    assert (error.kind, error.data) == (
        ErrorKind.schema_mismatch,
        {"found": KERNEL_FORMAT_VERSION + 6, "expected": KERNEL_FORMAT_VERSION},
    )
    assert all(name in error.message for name in build_kernel_tables().names_to_drop())
    assert [word for word in ("vfs_job", "prefix") if word in error.message] == []
    assert len(records(caplog, "WARNING")) == 1
    assert (await fs.read("/a.txt")).one().content == "kept"
    await fs.close()


@pytest.mark.parametrize("place", [ON_POSTGRES, ON_POSTGRES_PSYCOPG], indirect=True)
async def test_the_store_pins_read_committed(place: RecordPlace) -> None:
    """Guards a store transaction that runs at the role's or the server's level: a counter is then refused 40001."""
    first, second = KernelStore(place), KernelStore(place)
    refused: list[object] = []
    for store in (first, second):
        event.listen(store.engine.sync_engine, "connect", _default_to_repeatable_read)
        event.listen(store.engine.sync_engine, "handle_error", lambda context: refused.append(context))
    table = await probe_table(first)
    await first.commit(inserting(table, probe_rows(1), first))
    try:
        taken = await asyncio.gather(*(_take_numbers(store, table, 50) for store in (first, second)))
    finally:
        await first.close()
        await second.close()
    assert (sorted(taken[0] + taken[1]), len(refused)) == (list(range(1, 101)), 0)


@pytest.mark.postgres
@pytest.mark.parametrize("tables", ["missing", "present"])
async def test_a_role_that_may_not_create_is_told_the_grant(tables: str) -> None:
    """Guards a privilege refusal classified as a defect in vfs, or told with no grant to give."""
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        place = storage.record_place
        assert place is not None and place.schema is not None
        if tables == "present":
            owner = KernelStore(place)
            await owner.ensure_ready()
            await owner.close()
        role = f"vfs_role_{uuid4().hex[:12]}"
        grant = f"GRANT USAGE ON SCHEMA {place.schema} TO {role}"
        database = make_url(os.environ["VFS_TEST_POSTGRES_URL"]).database
        await _run_as_owner(
            f"CREATE ROLE {role} LOGIN PASSWORD 'pw'", f"GRANT CONNECT ON DATABASE {database} TO {role}", grant
        )
        url = make_url(os.environ["VFS_TEST_POSTGRES_URL"]).set(username=role, password="pw")
        store = KernelStore(RecordPlace(url=url, label=place.label, schema=place.schema))
        raised: list[KernelStoreUnavailable] = []
        try:
            try:
                await store.commit(lambda transaction: transaction.execute(select(text("1"))))
            except KernelStoreUnavailable as refusal:
                raised.append(refusal)
        finally:
            await store.close()
            await _run_as_owner(f"DROP OWNED BY {role}", f"DROP ROLE {role}")
    errors = [refusal.error for refusal in raised]
    assert (len(errors), [error for error in errors if error.kind is ErrorKind.internal]) == (1, [])
    assert (errors[0].kind, errors[0].retryable) == (ErrorKind.unavailable, False)
    assert "grant this role SELECT, INSERT, UPDATE and DELETE" in errors[0].message
    assert "vfs_kernel_meta" in errors[0].message


@pytest.mark.postgres
async def test_the_stores_first_use_makes_the_mounts_absent_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: a store touched before its mount refused the absent schema, or making it inside its provisioning
    transaction while that transaction holds a connection."""
    async with absent_schema("VFS_TEST_POSTGRES_URL") as (url, name):
        place = RecordPlace(url=url, label=name, schema=name)
        store = KernelStore(place)
        trace = trace_of(store.engine)
        calls = spy_on_the_schema_step(monkeypatch, store_module, store.engine, trace)
        try:
            await store.commit(lambda transaction: transaction.execute(select(text("1"))))
            found = await store.query(
                lambda transaction: _scalar(transaction, select(store.tables.meta.c.format_version))
            )
        finally:
            await store.close()
        assert await tables_in(url, name) is not None
    assert found == KERNEL_FORMAT_VERSION
    ((checked_out, before),) = calls
    assert (checked_out, ended_after(before, "SELECT PG_ADVISORY_XACT_LOCK")) == (0, True)


@pytest.mark.postgres
async def test_a_store_and_its_mount_touched_together_on_an_absent_schema_both_serve() -> None:
    """Guards: the loser of the race to make the shared schema refused, the mount's first touch or the store's."""
    async with absent_schema("VFS_TEST_POSTGRES_URL") as (url, name):
        storage = PostgresStorage(url=url, schema=name)
        place = storage.record_place
        assert place is not None
        store = KernelStore(place)
        try:
            touched, _ = await asyncio.gather(
                storage.first_touch(), store.commit(lambda transaction: transaction.execute(select(text("1"))))
            )
        finally:
            await store.close()
            await storage.close()
        assert (touched.errors, await tables_in(url, name) is not None) == ([], True)


@pytest.mark.postgres
async def test_a_store_whose_role_may_not_make_the_schema_names_it_and_create() -> None:
    """Guards: the store's refusal of an absent schema told as retryable, as the table grants, or leaving a schema."""
    async with absent_schema("VFS_TEST_POSTGRES_URL") as (url, name), server_role("VFS_TEST_POSTGRES_URL") as role:
        store = KernelStore(RecordPlace(url=role, label=name, schema=name))
        raised: list[KernelStoreUnavailable] = []
        try:
            await store.commit(lambda transaction: transaction.execute(select(text("1"))))
        except KernelStoreUnavailable as refusal:
            raised.append(refusal)
        finally:
            await store.close()
        left = await tables_in(url, name)
    errors = [(refusal.error.kind, refusal.error.retryable, refusal.error.data) for refusal in raised]
    assert errors == [
        (ErrorKind.unavailable, False, {"schema": name, "privilege": "CREATE", **engine_code("postgresql", "42501")})
    ]
    assert left is None


@pytest.mark.postgres
async def test_a_store_whose_role_is_refused_connect_raises_its_one_exception() -> None:
    """Guards: the driver's own exception, which SQLAlchemy does not wrap at connect, raised out of the store."""
    refused = server_role("VFS_TEST_POSTGRES_URL", connect=False)
    revoked = public_connect_revoked("VFS_TEST_POSTGRES_URL")
    async with absent_schema("VFS_TEST_POSTGRES_URL") as (_url, name), refused as role, revoked:
        store = KernelStore(RecordPlace(url=role, label=name, schema=name))
        raised: list[KernelStoreUnavailable] = []
        try:
            await store.commit(lambda transaction: transaction.execute(select(text("1"))))
        except KernelStoreUnavailable as refusal:
            raised.append(refusal)
        finally:
            await store.close()
    errors = [(refusal.error.kind, refusal.error.retryable, refusal.error.data) for refusal in raised]
    assert errors == [(ErrorKind.unavailable, False, {"schema": name, **engine_code("postgresql", "42501")})]


async def test_an_unwrapped_driver_error_at_the_stores_first_touch_is_raised_as_its_one_exception_only_if_refused(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a refused privilege the driver raised unwrapped escaping the store, or every other error caught."""
    place = SQLiteStorage(path=str(tmp_path / "knowledge.db")).record_place
    assert place is not None
    store = KernelStore(place)
    raised: list[Exception] = [UnwrappedDriverError("42501")]

    async def connect_fails() -> None:
        raise raised[0]

    monkeypatch.setattr(store._engine_core(), "apply_file_settings", connect_fails)
    with pytest.raises(KernelStoreUnavailable) as refused:
        await store.ensure_ready()
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.unavailable, False)
    raised[0] = RuntimeError("not a driver's refusal")
    with pytest.raises(RuntimeError):
        await store.ensure_ready()
    await store.close()


@pytest.mark.postgres
async def test_a_schema_dropped_after_the_stores_step_is_refused_as_the_mount_refuses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards: the store answering a missing schema retryable and unnamed, where the mount names it and no retry
    helps."""
    async with absent_schema("VFS_TEST_POSTGRES_URL") as (url, name):

        async def step_then_drop(*args: Any) -> ResultError | None:
            refusal = await schemas.ensure_schema(*args)
            await run_as_owner(url, f"DROP SCHEMA {name} CASCADE")
            return refusal

        monkeypatch.setattr(store_module, "ensure_schema", step_then_drop)
        store = KernelStore(RecordPlace(url=url, label=name, schema=name))
        try:
            with pytest.raises(KernelStoreUnavailable) as refused:
                await store.commit(lambda transaction: transaction.execute(select(text("1"))))
        finally:
            await store.close()
    error = refused.value.error
    assert (error.kind, error.retryable, error.data) == (
        ErrorKind.unavailable,
        False,
        {"schema": name, **engine_code("postgresql", "3F000")},
    )


async def test_a_missing_schema_at_the_stores_first_touch_is_refused_as_no_retry_helps(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a missing schema at the store's first touch answered retryable; no schema is known before a connect,
    so none is named and the engine's code rides alone."""
    place = SQLiteStorage(path=str(tmp_path / "knowledge.db")).record_place
    assert place is not None
    store = KernelStore(place)

    async def schema_missing() -> None:
        raise asyncpg_error("3F000", "CREATE TABLE")

    monkeypatch.setattr(store._engine_core(), "apply_file_settings", schema_missing)
    try:
        with pytest.raises(KernelStoreUnavailable) as refused:
            await store.ensure_ready()
    finally:
        await store.close()
    error = refused.value.error
    assert (error.kind, error.retryable) == (ErrorKind.unavailable, False)
    assert error.data == engine_code("sqlite", "3F000")


async def test_the_stores_schema_step_runs_between_two_passes_and_never_on_a_reopen(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: the store's step run inside its provisioning transaction or while that holds a connection, the step
    on a store whose tables exist, or a refusal of the step swallowed or rewritten."""
    monkeypatch.setattr(store_module, "schema_step_due", lambda *_args: True)
    place = SQLiteStorage(path=str(tmp_path / "knowledge.db")).record_place
    assert place is not None
    store = KernelStore(place)
    trace = trace_of(store.engine)
    calls = spy_on_the_schema_step(monkeypatch, store_module, store._engine_core().engine, trace)
    await store.commit(lambda transaction: transaction.execute(select(text("1"))))
    ((checked_out, before),) = calls
    assert (checked_out, len(starting(before, "BEGIN IMMEDIATE")), starting(before, "CREATE TABLE")) == (0, 1, [])
    assert ended_after(before, "BEGIN IMMEDIATE") is True
    assert starting(trace[trace.index(STEP) :], "CREATE TABLE") != []
    reopened = KernelStore(place)
    reopened_trace = trace_of(reopened.engine)
    await reopened.commit(lambda transaction: transaction.execute(select(text("1"))))
    assert (len(calls), starting(reopened_trace, "CREATE SCHEMA")) == (1, [])
    refused_place = SQLiteStorage(path=str(tmp_path / "refused.db")).record_place
    assert refused_place is not None
    refused = KernelStore(refused_place)
    refusal = classified(ErrorKind.unavailable, detail="a stand-in for the step's refusal")

    async def refuse(*_args: Any) -> ResultError:
        return refusal

    monkeypatch.setattr(store_module, "ensure_schema", refuse)
    with pytest.raises(KernelStoreUnavailable) as raised:
        await refused.commit(lambda transaction: transaction.execute(select(text("1"))))
    assert raised.value.error is refusal
    connection = sqlite3.connect(tmp_path / "refused.db")
    try:
        made = connection.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'vfs_kernel%'").fetchone()
    finally:
        connection.close()
    assert made == (0,)
    for each in (store, reopened, refused):
        await each.close()


async def test_a_place_that_is_not_a_database_is_refused(tmp_path: pathlib.Path) -> None:
    """Guards a first touch whose failure escapes raw, where every caller of the store expects one exception."""
    path = tmp_path / "knowledge.db"
    path.write_bytes(b"this file is no database at all, and SQLite says so" * 100)
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)))
    with pytest.raises(KernelStoreUnavailable) as refused:
        await store.ensure_ready()
    await store.close()
    assert refused.value.error.kind is ErrorKind.unavailable


async def test_a_database_in_memory_opened_again_has_its_tables_made_again() -> None:
    """Guards a store in memory that trusts its first touch after its one connection, and its tables, were lost.

    As a mount's host does, the store learns of the new connection when the call that opened it is already
    past first touch, so that call meets the empty database and the next one makes the tables again.
    """
    store = KernelStore(RecordPlace.in_memory())
    await store.ensure_ready()
    await store.engine.dispose()
    read = select(store.tables.meta.c.format_version)
    with pytest.raises(KernelStoreUnavailable):
        await store.query(lambda transaction: _scalar(transaction, read))
    found = await store.query(lambda transaction: _scalar(transaction, read))
    await store.close()
    assert found == KERNEL_FORMAT_VERSION


# ---------------------------------------------------------------------------
# What Postgres decides, read with no server
# ---------------------------------------------------------------------------


POSTGRES_PLACE = RecordPlace(url="postgresql+asyncpg://app@db/vfs", label="tenant_a", schema="tenant_a")
"""A place on Postgres that no test connects to: the store's choices for it are read with no I/O."""


async def test_a_postgres_transaction_is_pinned_to_read_committed_and_a_sqlite_one_is_not(
    tmp_path: pathlib.Path,
) -> None:
    """Guards the pin each store transaction carries on Postgres, and an isolation level SQLite would refuse."""
    on_postgres = KernelStore(POSTGRES_PLACE)
    on_sqlite = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{tmp_path}/k.db", label="k.db"))
    options = [store._options(writer=writer) for store in (on_postgres, on_sqlite) for writer in (True, False)]
    for store in (on_postgres, on_sqlite):
        await store.close()
    assert options == [
        {"vfs_writer": True, "isolation_level": "READ COMMITTED"},
        {"isolation_level": "READ COMMITTED"},
        {"vfs_writer": True},
        {},
    ]


async def test_first_touch_on_postgres_takes_a_lock_of_its_own() -> None:
    """Guards a first touch that two processes run unserialized, or that takes the mount's own lock."""

    class Recording:
        def __init__(self) -> None:
            self.statements: list[object] = []

        async def execute(self, statement: object) -> None:
            self.statements.append(statement)

    store = KernelStore(POSTGRES_PLACE)
    connection = Recording()
    await store._serialization_point(connection)  # ty: ignore[invalid-argument-type]
    await store.close()
    mount_key = advisory_key(build_vfs_tables(schema="tenant_a").entry.fullname)
    assert ["pg_advisory_xact_lock" in str(statement) for statement in connection.statements] == [True]
    assert store._key != mount_key


@pytest.mark.parametrize(
    ("place", "remedy"),
    [
        (
            RecordPlace(url="sqlite+aiosqlite:////srv/k.db", label="/srv/k.db"),
            "close every process that uses /srv/k.db",
        ),
        (
            POSTGRES_PLACE,
            "drop these tables in schema tenant_a: vfs_session_stamps, vfs_session_turns, vfs_sessions, "
            "vfs_audience_members, vfs_audiences, vfs_call_losses, vfs_call_writers, vfs_call_subjects, "
            "vfs_call_claims, vfs_calls, vfs_kernel_meta",
        ),
        (RecordPlace(url="postgresql+asyncpg://app@db/vfs", label="the default schema"), "in the default schema"),
    ],
    ids=["sqlite", "postgres", "postgres-default-schema"],
)
async def test_the_refusal_of_another_format_names_each_engines_remedy(place: RecordPlace, remedy: str) -> None:
    """Guards a remedy that names the file for deletion, which holds the mount, or no table at all."""
    store = KernelStore(place)
    refusal = store._format_refusal(KERNEL_FORMAT_VERSION + 1)
    await store.close()
    assert remedy in refusal.message
    assert ("delete" in refusal.message, refusal.message.endswith("vfs_kernel_meta")) == (False, True)


async def test_a_refused_privilege_is_never_a_defect() -> None:
    """Guards a privilege refusal read as a statement defect, ``vfs.internal``, which only VFS could fix."""
    origin = AsyncAdapt_asyncpg_dbapi.ProgrammingError("permission denied for table vfs_kernel_meta")
    origin.pgcode = origin.sqlstate = "42501"  # ty: ignore[missing-attribute]
    store = KernelStore(POSTGRES_PLACE)
    error = store._classify(ProgrammingError("SELECT 1", None, origin))
    defect = store._classify(ProgrammingError("SELEC 1", None, _defect()))
    await store.close()
    assert (error.kind, error.retryable, defect.kind) == (ErrorKind.unavailable, False, ErrorKind.internal)
    assert "make them once with a role that may" in error.message


# ---------------------------------------------------------------------------
# query and commit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_query_is_not_a_writer(stores: Callable[..., KernelStore]) -> None:
    """Guards a query that takes the file's writer, which would queue it behind every write of the mount."""
    store = stores()
    await store.ensure_ready()
    sent = statements_of(store)
    await store.query(lambda transaction: transaction.execute(select(store.tables.meta.c.id)))
    assert begins(sent) == ["BEGIN"]


async def test_a_commit_behind_a_held_writer_gives_up_after_four_tries(tmp_path: pathlib.Path) -> None:
    """Guards a commit that tries more or fewer times than a mount's write, or gives up as no retryable refusal."""
    path = tmp_path / "knowledge.db"
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)))
    table = await probe_table(store)
    without_waiting(store)
    holder = HeldWriter(path)
    holder.hold()
    sent = statements_of(store)
    try:
        with pytest.raises(KernelStoreUnavailable) as refused:
            await store.commit(inserting(table, probe_rows(1), store))
    finally:
        holder.release()
        await store.close()
    assert begins(sent) == ["BEGIN IMMEDIATE"] * 4
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.unavailable, True)
    assert "kernel store kept losing to concurrent changes" in refused.value.error.message


async def test_a_lost_connection_in_a_store_try_is_backend_unavailable(tmp_path: pathlib.Path) -> None:
    """Guards a classifier that reads only the dialect's verdict, which misses a loss SQLAlchemy reported."""
    path = tmp_path / "knowledge.db"
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)))
    handled: list[str] = []
    called: list[str] = []

    async def counted(_transaction: Transaction) -> None:
        called.append("fn")

    async def lost() -> None:
        handled.append("lost")
        raise DBAPIError("SELECT 1", None, Exception("lost"), connection_invalidated=True)

    try:
        await store.ensure_ready()
        with seams.installed("kernel-store:before-try", lost), pytest.raises(KernelStoreUnavailable) as refused:
            await store.commit(counted)
    finally:
        await store.close()
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.backend_unavailable, True)
    assert (len(handled), len(called)) == (1, 0)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_closed_store_answers_as_the_closed_kernel_does(stores: Callable[..., KernelStore]) -> None:
    """Guards a closed store that opens its engine again, or answers in words of its own."""
    store = stores()
    await store.ensure_ready()
    await store.close()
    raised: list[KernelStoreUnavailable] = []
    for call in (store.query, store.commit):
        with pytest.raises(KernelStoreUnavailable) as refused:
            await call(lambda transaction: transaction.execute(select(text("1"))))
        raised.append(refused.value)
    with pytest.raises(KernelStoreUnavailable) as touched:
        await store.ensure_ready()
    raised.append(touched.value)
    warning = await store.record_after(lambda transaction: transaction.execute(select(text("1"))))
    assert [(refusal.error.kind, refusal.error.message.endswith(CLOSED)) for refusal in raised] == [
        (ErrorKind.backend_unavailable, True)
    ] * 3
    assert warning is not None and warning.message.endswith(CLOSED)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_next_number_has_no_repeat_and_no_gap_under_two_stores(stores: Callable[..., KernelStore]) -> None:
    """Guards a counter that two processes read before either writes: they would take one number twice."""
    first, second = stores(), stores()
    table = await probe_table(first)
    await first.commit(inserting(table, probe_rows(1), first))
    taken = await asyncio.gather(*(_take_numbers(store, table, 50) for store in (first, second)))
    assert sorted(taken[0] + taken[1]) == list(range(1, 101))


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_block_of_numbers_ends_at_what_is_returned(stores: Callable[..., KernelStore]) -> None:
    """Guards a block whose first number is returned, or that adds one in place of its count."""
    store = stores()
    table = await probe_table(store)
    await store.commit(inserting(table, probe_rows(1, counter=7), store))

    async def take(transaction: Transaction) -> int:
        return await store.next_number(transaction, table.c.counter, table.c.name == "n00000", count=5)

    assert (await store.commit(take), await counter_of(store, table)) == (12, 12)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_next_number_on_no_row_raises(stores: Callable[..., KernelStore]) -> None:
    """Guards a counter with no owning row that answers a number, or a store failure in place of the caller's."""
    store = stores()
    table = await probe_table(store)

    async def take(transaction: Transaction) -> int:
        return await store.next_number(transaction, table.c.counter, table.c.name == "nobody")

    with pytest.raises(LookupError):
        await store.commit(take)


# ---------------------------------------------------------------------------
# Many rows
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_insert_rows_stays_under_the_parameter_budget(
    place: RecordPlace, stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards an insert that pages by the engine's own cap, or by none, in place of the live budget."""
    store = narrowed(stores())
    table = await probe_table(store)
    on_copy = store.engine.dialect.driver == "asyncpg"
    copied: list[int] = []
    copy = asyncpg.Connection.copy_records_to_table

    async def counted(self: asyncpg.Connection, *arguments: Any, records: list[Any], **options: Any) -> Any:
        copied.append(len(records))
        return await copy(self, *arguments, records=records, **options)

    monkeypatch.setattr(asyncpg.Connection, "copy_records_to_table", counted)
    sent = statements_of(store)
    await store.commit(inserting(table, probe_rows(10_000), store))
    inserts = [item for item in sent if item.sql.startswith("INSERT")]
    pages = [item.rows for item in inserts]
    if place.schema is None:
        assert (len(pages), max(pages), sum(pages)) == (50, 200, 10_000)
    elif on_copy:
        assert (len(copied), max(copied), sum(copied), len(inserts)) == (50, 200, 10_000, 0)
    else:
        assert (copied, [(item.many, item.rows) for item in inserts]) == ([], [(True, 10_000)])
    assert await count_rows(store, table) == 10_000


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_upsert_rows_chunks_sorts_and_keeps_the_newest(stores: Callable[..., KernelStore]) -> None:
    """Guards an upsert that grows with its rows, locks keys out of order, or lets an older row win."""
    store = narrowed(stores())
    table = await probe_table(store)
    shuffled = probe_rows(10_000, counter=1)
    random.Random(7).shuffle(shuffled)

    def upsert(counter: int) -> Callable[[Transaction], Any]:
        rows = [{**row, "counter": counter} for row in shuffled]

        async def write(transaction: Transaction) -> int:
            return await store.upsert_rows(
                transaction, table, rows, key=PROBE_KEY, update=("counter",), newest="counter"
            )

        return write

    sent = statements_of(store)
    written = await store.commit(upsert(1))
    inserts = [item for item in sent if item.sql.startswith("INSERT")]
    assert (written, len(inserts), max(item.binds for item in inserts)) == (10_000, 50, 1_000)
    assert await store.commit(upsert(0)) == 0
    assert await store.commit(upsert(2)) == 10_000
    assert {row[3] for row in await rows_of(store, table)} == {2}


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_upsert_rows_sends_keys_in_order(stores: Callable[..., KernelStore]) -> None:
    """Guards an upsert that sends its rows as given: two processes would then lock one pair of keys crosswise."""
    store = narrowed(stores(), budget=10)
    table = await probe_table(store)
    rows = probe_rows(6)
    random.Random(3).shuffle(rows)
    sent: list[tuple[Any, ...]] = []

    @event.listens_for(store.engine.sync_engine, "before_cursor_execute")
    def record(_conn: Any, _cursor: Any, statement: str, parameters: Any, *_rest: Any) -> None:
        if statement.startswith("INSERT"):  # psycopg's paramstyle is named, asyncpg's and sqlite3's positional
            sent.append(tuple(parameters.values() if isinstance(parameters, dict) else parameters))

    async def write(transaction: Transaction) -> int:
        return await store.upsert_rows(transaction, table, rows, key=PROBE_KEY, update=())

    assert await store.commit(write) == 6
    names = [value for parameters in sent for value in parameters if str(value).startswith("n0")]
    assert (len(sent), names) == (3, [f"n{index:05d}" for index in range(6)])


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_an_upsert_that_names_a_key_twice_is_refused(stores: Callable[..., KernelStore]) -> None:
    """Guards the one check that keeps SQLite, which stores the later row, from Postgres, which refuses 21000."""
    store = stores()
    table = await probe_table(store)
    rows = [*probe_rows(2), probe_rows(1)[0]]
    sent = statements_of(store)

    async def write(transaction: Transaction) -> int:
        return await store.upsert_rows(transaction, table, rows, key=PROBE_KEY, update=("counter",))

    with pytest.raises(ValueError, match="twice"):
        await store.commit(write)
    assert [item for item in sent if item.sql.startswith("INSERT")] == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_upsert_rows_says_how_many_rows_it_wrote(stores: Callable[..., KernelStore]) -> None:
    """Guards an insert that does nothing on a conflict and still counts the rows it was given."""
    store = stores()
    table = await probe_table(store)

    def insert_new(rows: list[dict[str, object]]) -> Callable[[Transaction], Any]:
        async def write(transaction: Transaction) -> int:
            return await store.upsert_rows(transaction, table, rows, key=PROBE_KEY, update=())

        return write

    first = await store.commit(insert_new(probe_rows(8)))
    second = await store.commit(insert_new(probe_rows(9)[5:]))
    assert (first, second, await count_rows(store, table)) == (8, 1, 9)


@pytest.mark.slow
@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_upsert_rows_counts_six_and_ten_thousand_rows_on_every_driver(stores: Callable[..., KernelStore]) -> None:
    """Guards a count the driver loses when the cursor closes: psycopg then answers -1 a statement."""
    store = stores()
    table = await probe_table(store)

    def insert_new(rows: list[dict[str, object]]) -> Callable[[Transaction], Any]:
        async def write(transaction: Transaction) -> int:
            return await store.upsert_rows(transaction, table, rows, key=PROBE_KEY, update=())

        return write

    six = await store.commit(insert_new(probe_rows(6, owner="six")))
    ten_thousand = await store.commit(insert_new(probe_rows(10_000)))
    assert (six, ten_thousand) == (6, 10_000)


@pytest.mark.parametrize("place", [IN_MEMORY], indirect=True)
async def test_row_chunks_and_key_chunks_cut_by_the_budget(stores: Callable[..., KernelStore]) -> None:
    """Guards a chunking that ignores a statement's extra binds, or the binds a key of two columns takes."""
    store = narrowed(stores())
    rows = probe_rows(10_000)
    pairs = [(row["owner"], row["name"]) for row in rows]
    pair_chunks = chunk_sizes(store.key_chunks(pairs, width=2))
    assert (len(chunk_sizes(store.row_chunks(rows))), len(chunk_sizes(store.row_chunks(rows, width=10)))) == (50, 100)
    assert max(pair_chunks) <= store.membership_budget // 2
    assert sum(pair_chunks) == 10_000
    assert chunk_sizes(store.key_chunks(list(range(5)))) == [5]
    assert chunk_sizes(store.row_chunks([])) == []


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_delete_expired_binds_the_same_values_whatever_it_removes(stores: Callable[..., KernelStore]) -> None:
    """Guards a reclaim that binds a key list, which grows with the rows it removes to an engine's cap."""
    clock = SteppedClock()
    store = stores(clock=clock)
    table = await probe_table(store)
    sent = statements_of(store)
    shapes: list[tuple[str, int]] = []
    removed: list[int] = []
    for count in (3, 12_000):
        await store.commit(inserting(table, probe_rows(count, owner=f"o{count}", expires_at=START), store))
        clock.step(60)

        async def reclaim(transaction: Transaction) -> int:
            return await store.delete_expired(
                transaction, table, key=table.c.name, expires=table.c.expires_at, now=store.now(), limit=5_000
            )

        sent.clear()
        removed.append(await store.commit(reclaim))
        deletes = [item for item in sent if item.sql.startswith("DELETE")]
        shapes += [(item.sql, item.binds) for item in deletes]
    assert (removed, len(shapes), len(set(shapes)), shapes[0][1]) == ([3, 5_000], 2, 1, 3)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_delete_where_removes_at_most_its_limit_by_a_three_column_key(
    place: RecordPlace, stores: Callable[..., KernelStore]
) -> None:
    """Guards a bounded delete that takes one column of a key of three, or grows with the rows it matches."""
    store = stores()
    table = await probe_table(store)
    key = [table.c[name] for name in PROBE_KEY]
    sent = statements_of(store)
    binds: list[int] = []
    for count, owner in ((8, "small"), (8_000, "large")):
        await store.commit(inserting(table, probe_rows(count, owner=owner), store))
        await store.commit(inserting(table, probe_rows(2, owner=owner, scope="other"), store))

        async def remove(transaction: Transaction, owner: str = owner) -> int:
            match = (table.c.owner == owner) & (table.c.scope == "s")
            return await store.delete_where(transaction, table, key=key, where=match, limit=5, order_by=table.c.name)

        sent.clear()
        assert await store.commit(remove) == 5
        binds += [item.binds for item in sent if item.sql.startswith("DELETE")]
    kept = await rows_of(store, table)
    small = [row for row in kept if row[0] == "small"]
    assert ([row[2] for row in small if row[1] == "s"], len(small), len(set(binds))) == (
        ["n00005", "n00006", "n00007"],
        5,
        1,
    )
    assert binds[0] == (4 if place.schema is None else 3)


# ---------------------------------------------------------------------------
# One transaction for several functions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
@pytest.mark.parametrize("second_raises", [False, True])
async def test_two_functions_share_one_commit(stores: Callable[..., KernelStore], second_raises: bool) -> None:
    """Guards a commit whose functions each commit alone: a failure in the second would keep the first's row."""
    store = stores()
    table = await probe_table(store)

    async def first(transaction: Transaction) -> None:
        await transaction.execute(insert(table).values(probe_rows(1, owner="first")))

    async def second(transaction: Transaction) -> None:
        await transaction.execute(insert(table).values(probe_rows(1, owner="second")))
        if second_raises:
            raise RuntimeError("the second function failed")

    async def both(transaction: Transaction) -> None:
        await first(transaction)
        await second(transaction)

    if second_raises:
        with pytest.raises(RuntimeError, match="second"):
            await store.commit(both)
    else:
        await store.commit(both)
    assert await count_rows(store, table) == (0 if second_raises else 2)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_a_transactions_info_ends_with_it(stores: Callable[..., KernelStore]) -> None:
    """Guards a store that reuses one transaction, or one ``info``, across commits or across a retry."""
    store = stores(retry_base_delay=0)
    seen: list[dict[str, Any]] = []

    async def first(transaction: Transaction) -> None:
        transaction.info["found"] = "once"
        await transaction.execute(select(text("1")))
        seen.append(dict(transaction.info))

    async def retried(transaction: Transaction) -> None:
        seen.append(dict(transaction.info))
        transaction.info["found"] = "again"
        if len(seen) == 2:
            raise StaleSnapshot("a rival moved")

    await store.commit(first)
    await store.commit(retried)
    assert seen == [{"found": "once"}, {}, {}]


@pytest.mark.parametrize("place", EVERY_PLACE, indirect=True)
async def test_two_commits_at_once_both_land(stores: Callable[..., KernelStore]) -> None:
    """Guards two commits of one store that share a connection, or of which one waits forever on the other."""
    store = stores()
    table = await probe_table(store)
    await asyncio.gather(*(store.commit(inserting(table, probe_rows(1, owner=owner), store)) for owner in "ab"))
    assert await count_rows(store, table) == 2


# ---------------------------------------------------------------------------
# A record after its change
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_record_after_survives_its_callers_cancellation(
    stores: Callable[..., KernelStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a record that a cancellation stops between a change and its record, or that answers a new error."""
    store = stores()
    table = await probe_table(store)
    thrown: list[BaseException] = []
    wait = asyncio.wait

    async def recording(tasks: Any) -> Any:
        try:
            return await wait(tasks)
        except asyncio.CancelledError as error:
            thrown.append(error)
            raise

    gate = Gate()
    monkeypatch.setattr(asyncio, "wait", recording)
    with seams.installed("kernel-store:before-commit", gate):
        caller = asyncio.ensure_future(store.record_after(inserting(table, probe_rows(1), store)))
        await gate.reached.wait()
        caller.cancel("the caller gave up")
        await turns_of_the_loop()
        gate.open()
        with pytest.raises(asyncio.CancelledError) as raised:
            await caller
    monkeypatch.undo()
    assert (await count_rows(store, table), raised.value is thrown[0]) == (1, True)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_record_after_returns_a_warning_when_the_store_cannot_be_written(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a record that raises after its change has landed, or answers with an error the change would fail on."""
    store = stores()
    missing = Table("vfs_kernel_never_made", MetaData(), Column("id", Integer, primary_key=True))
    warning = await store.record_after(lambda transaction: transaction.execute(insert(missing).values(id=1)))
    assert warning is not None
    assert (warning.kind, warning.severity, warning.retryable) == (ErrorKind.unavailable, Severity.warning, False)
    assert "the change is committed, and the kernel's record of it was not written" in warning.message
    assert await store.record_after(lambda transaction: transaction.execute(select(text("1")))) is None


async def test_record_after_behind_a_held_writer_returns_its_warning_after_four_tries(tmp_path: pathlib.Path) -> None:
    """Guards a record behind a held writer that raises, tries more or fewer times than a commit, or says retry."""
    path = tmp_path / "knowledge.db"
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)))
    table = await probe_table(store)
    without_waiting(store)
    holder = HeldWriter(path)
    holder.hold()
    sent = statements_of(store)
    try:
        warning = await store.record_after(inserting(table, probe_rows(1), store))
    finally:
        holder.release()
    assert warning is not None
    assert (warning.kind, warning.severity, warning.retryable) == (ErrorKind.unavailable, Severity.warning, False)
    assert "kernel store kept losing to concurrent changes" in warning.message
    assert (begins(sent), await count_rows(store, table)) == (["BEGIN IMMEDIATE"] * 4, 0)
    await store.close()


async def test_a_failed_first_touch_is_tried_again(tmp_path: pathlib.Path) -> None:
    """Guards a first touch whose failure is remembered: the store would refuse every call after a passing hold."""
    path = tmp_path / "knowledge.db"
    sqlite3.connect(path).close()
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path)), retry_base_delay=0)
    without_waiting(store)
    holder = HeldWriter(path)
    holder.hold()
    try:
        with pytest.raises(KernelStoreUnavailable):
            await store.ensure_ready()
    finally:
        holder.release()
    await store.ensure_ready()
    assert await store.query(lambda transaction: _scalar(transaction, select(store.tables.meta.c.id))) == 1
    await store.close()


@pytest.mark.slow
async def test_a_process_that_dies_between_a_change_and_its_record_leaves_the_change_alone(
    tmp_path: pathlib.Path,
) -> None:
    """Guards a record written before its change, or inside the mount's transaction: it would outlive the change."""
    path = tmp_path / "knowledge.db"
    status = _child(path, "record")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(path)))
    content = (await fs.read("/change.txt")).one().content
    await fs.close()
    assert (status, content, file_rows(path, PROBE_TABLE)) == (0, "landed", 0)


@pytest.mark.slow
@pytest.mark.parametrize(("stage", "landed"), [("claim", False), ("completion", True)])
async def test_a_process_that_dies_after_its_claim_leaves_the_claim_in_doubt(
    tmp_path: pathlib.Path, stage: str, landed: bool
) -> None:
    """Guards a claim committed after its change, or a completion committed with the claim."""
    path = tmp_path / "knowledge.db"
    status = _child(path, stage)
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(path)))
    found = (await fs.read("/change.txt")).success
    await fs.close()
    connection = sqlite3.connect(path)
    try:
        claims = connection.execute(f"SELECT counter FROM {PROBE_TABLE}").fetchall()
    finally:
        connection.close()
    assert (status, claims, found) == (0, [(0,)], landed)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _take_numbers(store: KernelStore, table: Table, count: int) -> list[int]:
    """Take *count* numbers from the probe row's counter, one commit each."""

    async def take(transaction: Transaction) -> int:
        return await store.next_number(transaction, table.c.counter, table.c.name == "n00000")

    return [await store.commit(take) for _ in range(count)]


def _default_to_repeatable_read(dbapi_connection: Any, _record: Any) -> None:
    """Make a new connection's default level ``REPEATABLE READ``, on whichever driver it is."""
    cursor = dbapi_connection.cursor()
    cursor.execute("SET default_transaction_isolation TO 'repeatable read'")
    cursor.close()
    dbapi_connection.commit()


async def _scalar(transaction: Transaction, statement: Any) -> Any:
    return (await transaction.execute(statement)).scalar_one()


def _defect() -> BaseException:
    """A driver error of a statement defect, SQLSTATE 42601."""
    origin = AsyncAdapt_asyncpg_dbapi.ProgrammingError("syntax error at or near SELEC")
    origin.pgcode = origin.sqlstate = "42601"  # ty: ignore[missing-attribute]
    return origin


async def _run_as_owner(*statements: str) -> None:
    """Run *statements* on the Postgres leg as the role the suite connects with."""
    engine = create_async_engine(os.environ["VFS_TEST_POSTGRES_URL"], isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            for statement in statements:
                await connection.execute(text(statement))
    finally:
        await engine.dispose()


# What a child process runs: it changes the file system and leaves through os._exit at the stage it is given.
_CHILD = """
import asyncio, os, sys
from sqlalchemy import update
from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.storage.backends.database import seams
from tests.support.kernel_store import inserting, probe_rows, probe_table


async def leave():
    os._exit(0)


async def main(path, stage):
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=path))
    store = fs._kernel_store
    table = await probe_table(store)
    if stage != "record":
        await store.commit(inserting(table, probe_rows(1), store))
    if stage == "claim":
        seams.install("write:before-apply", leave)
    await fs.write(path="/change.txt", content="landed")
    await store.drain()
    seams.install("kernel-store:before-commit", leave)
    if stage == "record":
        await store.record_after(inserting(table, probe_rows(1), store))
    else:
        await store.record_after(lambda transaction: transaction.execute(update(table).values(counter=1)))
    sys.exit(3)


asyncio.run(main(sys.argv[1], sys.argv[2]))
"""


def _child(path: pathlib.Path, stage: str) -> int:
    """Run the child at *stage* on the file at *path*, and return its exit status."""
    done = subprocess.run([sys.executable, "-c", _CHILD, str(path), stage], cwd=REPO, timeout=120, check=False)
    return done.returncode


# ---------------------------------------------------------------------------
# A serialization point
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_point_is_taken_in_a_commit_and_refused_in_a_query(stores: Callable[..., KernelStore]) -> None:
    """Guards a point taken in a read, which holds it for no write and on Postgres for no transaction's length."""
    store = stores()
    assert store.dialect_name in {"sqlite", "postgresql"}

    async def take(transaction: Transaction) -> str:
        for name in ("vfs.probe:a", "vfs.probe:b", "vfs.probe:a"):
            await store.serialize_on(transaction, name)
        return "taken"

    assert await store.commit(take) == "taken"
    with pytest.raises(RuntimeError, match="a point is taken in a commit"):
        await store.query(take)
    assert await store.commit(take) == "taken"


@pytest.mark.parametrize("place", [ON_POSTGRES, ON_POSTGRES_PSYCOPG], indirect=True)
async def test_a_second_holder_of_one_point_waits_for_the_first_and_another_point_does_not(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a point that serializes nothing, or one that serializes every writer of the store."""
    store = stores()
    order: list[str] = []
    held, release = asyncio.Event(), asyncio.Event()

    async def first(transaction: Transaction) -> None:
        await store.serialize_on(transaction, "vfs.probe:one")
        held.set()
        await release.wait()
        order.append("first")

    async def take(transaction: Transaction, name: str) -> None:
        await store.serialize_on(transaction, name)
        order.append(name)

    holder = asyncio.create_task(store.commit(first))
    await held.wait()
    await store.commit(lambda transaction: take(transaction, "vfs.probe:other"))
    waiter = asyncio.create_task(store.commit(lambda transaction: take(transaction, "vfs.probe:one")))
    waiting = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")
    for _ in range(200):
        if (await store.query(lambda transaction: transaction.execute(waiting))).scalar_one():
            break
        await asyncio.sleep(0.05)
    else:
        pytest.fail("the second holder never waited for the point")
    assert order == ["vfs.probe:other"] and not waiter.done()
    release.set()
    await asyncio.gather(holder, waiter)
    assert order == ["vfs.probe:other", "first", "vfs.probe:one"]


# ---------------------------------------------------------------------------
# One try of a read, on a connection of its own
# ---------------------------------------------------------------------------


async def _one(transaction: Transaction) -> int:
    return (await transaction.execute(select(text("1")))).scalar_one()


@pytest.mark.parametrize("place", EVERY_PLACE, indirect=True)
async def test_query_once_makes_one_try_where_a_query_makes_four(stores: Callable[..., KernelStore]) -> None:
    """Guards a confirm that runs the store's ladder of retries inside a change's transaction."""
    store = stores(retry_base_delay=0.0)
    tries: list[str] = []

    async def losing(_transaction: Transaction) -> None:
        tries.append("try")
        raise StaleSnapshot("a rival won")

    with pytest.raises(KernelStoreUnavailable):
        await store.query(losing)
    assert len(tries) == 4
    del tries[:]
    with pytest.raises(KernelStoreUnavailable) as refused:
        await store.query_once(losing, deadline=Deadline.after(30))
    assert len(tries) == 1
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.unavailable, True)
    assert await store.query_once(_one, deadline=Deadline.after(30)) == 1


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_query_once_makes_one_try_and_raises_unavailable_when_its_deadline_passes(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a confirm that outwaits its deadline at the gate, or reports the wait as anything but retryable."""
    store = stores()
    entered: list[str] = []
    all_in, release = asyncio.Event(), asyncio.Event()

    async def held(_transaction: Transaction) -> str:
        entered.append("held")
        if len(entered) == store_module.CONFIRM_CONNECTIONS:
            all_in.set()
        await release.wait()
        return "read"

    async def late(_transaction: Transaction) -> None:
        entered.append("late")

    holders = [
        asyncio.create_task(store.query_once(held, deadline=Deadline.never()))
        for _ in range(store_module.CONFIRM_CONNECTIONS)
    ]
    try:
        await asyncio.wait_for(all_in.wait(), timeout=30)
        with pytest.raises(KernelStoreUnavailable) as refused:
            await store.query_once(late, deadline=Deadline.after(0.05))
    finally:
        release.set()
    assert await asyncio.gather(*holders) == ["read"] * store_module.CONFIRM_CONNECTIONS
    assert entered == ["held"] * store_module.CONFIRM_CONNECTIONS
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.unavailable, True)
    assert "did not answer" in refused.value.error.message


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_four_confirms_run_at_once_and_a_fifth_waits_for_the_gate(stores: Callable[..., KernelStore]) -> None:
    """Guards a gate wider than the confirms' pool, whose fifth try would wait for a checkout no deadline reaches."""
    store = stores()
    order: list[str] = []
    all_in, release = asyncio.Event(), asyncio.Event()

    async def held(_transaction: Transaction) -> None:
        order.append("held")
        if order.count("held") == store_module.CONFIRM_CONNECTIONS:
            all_in.set()
        await release.wait()

    async def fifth(_transaction: Transaction) -> None:
        order.append("fifth")

    assert store_module.CONFIRM_CONNECTIONS == 4
    holders = [asyncio.create_task(store.query_once(held, deadline=Deadline.never())) for _ in range(4)]
    waiter = None
    try:
        await asyncio.wait_for(all_in.wait(), timeout=30)
        waiter = asyncio.create_task(store.query_once(fifth, deadline=Deadline.never()))
        # A hang guard's worth of waiting: a fifth try let through the gate would run inside it.
        through, _ = await asyncio.wait([waiter], timeout=0.25)
        assert order == ["held"] * 4 and not through
    finally:
        release.set()
        await asyncio.wait_for(asyncio.gather(*holders, *([waiter] if waiter else [])), timeout=30)
    assert order == [*["held"] * 4, "fifth"]
    confirms = store._confirm_core
    assert confirms is not None
    pool = confirms.engine.sync_engine.pool
    assert isinstance(pool, AsyncAdaptedQueuePool) and (pool.size(), pool._max_overflow) == (4, 0)


@pytest.mark.parametrize("place", SQLITE_PLACES, indirect=True)
async def test_query_once_is_refused_after_a_close_as_query_is(stores: Callable[..., KernelStore]) -> None:
    """Guards a confirm that opens an engine on a closed store, or answers a close in words of its own."""
    store = stores()
    assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
    await store.close()
    with pytest.raises(KernelStoreUnavailable) as queried:
        await store.query(_one)
    with pytest.raises(KernelStoreUnavailable) as confirmed:
        await store.query_once(_one, deadline=Deadline.after(30))
    assert confirmed.value.error == queried.value.error
    assert confirmed.value.error.message.endswith(CLOSED)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_query_once_with_every_store_connection_held_answers_within_its_deadline(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards a confirm that reads through the store's pool, where it waits behind the writers a change holds."""
    store = stores()
    await store.ensure_ready()
    pool = store.engine.sync_engine.pool
    assert isinstance(pool, AsyncAdaptedQueuePool)
    sent = statements_of(store)
    held = [await store.engine.connect() for _ in range(pool.size() + pool._max_overflow)]
    try:
        assert pool.checkedout() == len(held)
        assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
    finally:
        for connection in held:
            await connection.close()
    assert [item.sql for item in sent if item.sql.startswith("SELECT 1")] == []


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_a_try_within_reach_is_cut_at_its_deadline_and_answers_unavailable(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards the one try of an engine whose tries are in reach: served under its deadline, cut past it."""
    store = stores()
    assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
    confirms = store._confirm_core
    assert confirms is not None
    confirms._profile = dataclasses.replace(confirms.profile, attempts_out_of_reach=False)
    assert await store.query_once(_one, deadline=Deadline.after(30)) == 1

    async def never(_transaction: Transaction) -> None:
        await asyncio.Event().wait()

    with pytest.raises(KernelStoreUnavailable) as refused:
        await store.query_once(never, deadline=Deadline.after(0.05))
    assert (refused.value.error.kind, refused.value.error.retryable) == (ErrorKind.unavailable, True)
    assert "did not answer" in refused.value.error.message
    assert await store.query_once(_one, deadline=Deadline.after(30)) == 1


@pytest.mark.parametrize("place", [IN_MEMORY], indirect=True)
async def test_query_once_on_a_store_in_memory_uses_its_one_connection(stores: Callable[..., KernelStore]) -> None:
    """Guards a second engine on a store in memory, which would open another, empty database."""
    store = stores()
    table = await probe_table(store)
    await store.commit(inserting(table, probe_rows(3), store))
    sent = statements_of(store)

    async def count(transaction: Transaction) -> int:
        return len((await transaction.execute(select(table.c.name))).all())

    assert await store.query_once(count, deadline=Deadline.after(0)) == 3
    assert store._confirm_core is None
    assert begins(sent) == ["BEGIN"]


async def test_query_once_on_a_place_that_names_nullpool_reads_through_a_queue_pool_of_its_own(
    tmp_path: pathlib.Path,
) -> None:
    """Guards pool keys put over a place's own, which a place that names another pool class refuses at the build."""
    path = tmp_path / "knowledge.db"
    arguments = {"poolclass": NullPool, "pool_pre_ping": True}
    store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=str(path), engine_arguments=arguments))
    try:
        assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
        confirms = store._confirm_core
        assert confirms is not None
        pool = confirms.engine.sync_engine.pool
        assert isinstance(store.engine.sync_engine.pool, NullPool)
        assert isinstance(pool, AsyncAdaptedQueuePool) and (pool.size(), pool._max_overflow) == (4, 0)
        assert pool._pre_ping is True
        assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
        assert pool.checkedin() == 1
    finally:
        await store.close()
    assert pool.checkedin() == 0


@pytest.mark.parametrize("place", [ON_POSTGRES], indirect=True)
async def test_query_once_opens_a_place_only_its_connect_args_can_open(place: RecordPlace) -> None:
    """Guards a confirms' engine built from the URL alone, which a place opened by its arguments refuses."""
    url = make_url(place.url)
    given = dict(place.engine_arguments or {})
    given["connect_args"] = {**given.get("connect_args", {}), "user": url.username, "password": url.password}
    nobody = url.set(username="vfs_nobody_at_all", password="wrong").render_as_string(hide_password=False)
    store = KernelStore(dataclasses.replace(place, url=nobody, engine_arguments=given))
    try:
        assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
    finally:
        await store.close()


@pytest.mark.parametrize("place", [ON_POSTGRES], indirect=True)
async def test_query_once_opens_a_place_through_its_async_creator(place: RecordPlace) -> None:
    """Guards a confirms' engine that drops the place's own way of opening a connection."""
    url = make_url(place.url)
    opened: list[str] = []

    async def creator() -> Any:
        opened.append("opened")
        return await asyncpg.connect(
            user=url.username, password=url.password, host=url.host, port=url.port, database=url.database
        )

    given = {**(place.engine_arguments or {}), "async_creator": creator}
    nobody = url.set(username="vfs_nobody_at_all", password="wrong").render_as_string(hide_password=False)
    store = KernelStore(dataclasses.replace(place, url=nobody, engine_arguments=given))
    try:
        await store.ensure_ready()
        before = len(opened)
        assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
        assert len(opened) == before + 1
    finally:
        await store.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_the_format_moves_by_one_and_a_store_at_the_last_refuses(
    place: RecordPlace, stores: Callable[..., KernelStore]
) -> None:
    """Format version is 8 and a store stamped at format 7 is refused with schema_mismatch naming vfs_call_claims."""
    assert KERNEL_FORMAT_VERSION == 8
    prior = stores()
    await prior.ensure_ready()
    meta = prior.tables.meta
    await prior.commit(lambda tx: tx.execute(update(meta).values(format_version=KERNEL_FORMAT_VERSION - 1)))
    await prior.close()

    reopened = stores()
    try:
        with pytest.raises(KernelStoreUnavailable) as refused:
            await reopened.ensure_ready()
        err = refused.value.error
        assert (err.kind, err.data) == (
            ErrorKind.schema_mismatch,
            {"found": 7, "expected": 8},
        )
        assert "vfs_call_claims" in err.message
    finally:
        await reopened.close()


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_warm_confirm_opens_one_pooled_connection_once_and_query_once_reuses_it(
    stores: Callable[..., KernelStore],
) -> None:
    """Warming the confirm engine pays the first connect and dialect init once, leaving one idle connection."""
    store = stores()
    await store.ensure_ready()
    assert store._confirm_core is None

    await store.warm_confirm()
    confirms = store._confirm_core
    assert confirms is not None
    pool = confirms.engine.sync_engine.pool
    assert isinstance(pool, AsyncAdaptedQueuePool)
    assert (pool.checkedin(), pool.checkedout()) == (1, 0)

    # A second warm_confirm is a no-op and opens no additional connection.
    await store.warm_confirm()
    assert (pool.checkedin(), pool.checkedout()) == (1, 0)

    # query_once reuses the warm connection without growing the pool.
    assert await store.query_once(_one, deadline=Deadline.after(30)) == 1
    assert (pool.checkedin(), pool.checkedout()) == (1, 0)


@pytest.mark.parametrize("place", [IN_MEMORY], indirect=True)
async def test_warm_confirm_in_memory_keeps_single_connection_with_no_second_engine(
    stores: Callable[..., KernelStore],
) -> None:
    """In-memory stores share one StaticPool connection, so warm_confirm creates no confirm engine."""
    store = stores()
    await store.ensure_ready()
    await store.warm_confirm()
    assert store._confirm_core is None
    await store.warm_confirm()
    assert store._confirm_core is None


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_warm_confirm_classifies_a_failed_connect_as_unavailable(
    stores: Callable[..., KernelStore],
) -> None:
    """A driver failure while warming the confirm engine surfaces as KernelStoreUnavailable."""
    store = stores()
    await store.ensure_ready()
    confirm, _gate = store._ensure_confirm_core()

    @event.listens_for(confirm.engine.sync_engine, "do_connect")
    def _broken(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("network unreachable")

    with pytest.raises(KernelStoreUnavailable) as refused:
        await store.warm_confirm()
    assert refused.value.error.kind is ErrorKind.unavailable
    assert store._confirm_warmed is False


@pytest.mark.parametrize("place", [IN_A_FILE], indirect=True)
async def test_concurrent_cold_warm_confirm_opens_only_one_connection(
    stores: Callable[..., KernelStore],
) -> None:
    """Concurrent cold warm_confirm calls share one warm-up and open only one pooled connection."""
    store = stores()
    await store.ensure_ready()
    confirm, _gate = store._ensure_confirm_core()
    connects: list[int] = []

    @event.listens_for(confirm.engine.sync_engine, "connect")
    def _count_connect(_dbapi_connection: Any, _record: Any) -> None:
        connects.append(1)

    await asyncio.gather(*(store.warm_confirm() for _ in range(4)))
    pool = confirm.engine.sync_engine.pool
    assert isinstance(pool, AsyncAdaptedQueuePool)
    assert len(connects) == 1
    assert (pool.checkedin(), pool.checkedout()) == (1, 0)
