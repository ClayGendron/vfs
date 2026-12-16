"""``fs.sessions`` and ``fs.remove_session``: the system authority's two calls, and the pass that ends a session.

Time moves only when a test steps the store's clock. Every count is of
statements the store's engine sent, rows a listing shows, or calls of an
ending, and none reads a clock.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import update

from tests.support.kernel_store import SteppedClock, statements_of
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import ValidationError, VFSError, WriteConflictError
from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.results import ErrorKind, Severity, classified
from vfs.session_records import SESSION_CLOSE_GRACE, SESSION_LIFETIME, SessionInfo
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncIterator, Sequence

    from vfs.session_records import SessionScope

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
DAY = 24 * 3600.0
TRASH = "/.vfs/trash"


async def _kernel(**options: Any) -> tuple[AsyncVirtualFileSystem, SteppedClock]:
    """A kernel on a store in memory whose clock the test steps."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), **options)
    clock = SteppedClock()
    fs._kernel_store.clock = clock
    return fs, clock


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel, _ = await _kernel()
    yield kernel
    await kernel.close()


async def _names(fs: AsyncVirtualFileSystem) -> list[tuple[str, str]]:
    return [(row.owner_id, row.id) for row in (await fs.sessions(authority=SYSTEM)).rows]


async def _destroy(fs: AsyncVirtualFileSystem) -> Any:
    return await fs.destroy(TRASH, authority=SYSTEM)


class Ending:
    """An ending that keeps what it was handed and raises when told to."""

    def __init__(self, raises: BaseException | None = None) -> None:
        self.calls: list[list[Any]] = []
        self.raises = raises

    async def __call__(self, handed: Sequence[Any]) -> frozenset[Any]:
        self.calls.append(list(handed))
        if self.raises is not None:
            raise self.raises
        return frozenset()


# ---------------------------------------------------------------------------
# Who may list and remove
# ---------------------------------------------------------------------------


async def test_no_caller_but_the_system_lists_or_removes_and_none_sends_a_statement() -> None:
    """The leak test: a caller's own sessions included, and before any statement is sent."""
    named_default = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=ANN)
    plain = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for fs in (named_default, plain):
        await fs.session("c", authority=ANN)
        await fs.session("c", authority=BOB)
    cases: list[tuple[AsyncVirtualFileSystem, Authority | None, str]] = [
        (plain, ANN, "ann"),
        (plain, ANN, "bob"),
        (plain, Authority.anonymous(), "ann"),
        (plain, None, "ann"),
        (named_default, None, "ann"),
    ]
    for fs, authority, owner in cases:
        sent = statements_of(fs._kernel_store)
        with pytest.raises(WriteConflictError, match="only the system authority lists sessions") as listed:
            await fs.sessions(owner=owner, authority=authority)
        with pytest.raises(WriteConflictError, match="only the system authority removes a session") as removed:
            await fs.remove_session(owner, "c", authority=authority)
        for refused in (listed, removed):
            assert refused.value.result is not None
            assert [error.kind for error in refused.value.result.errors] == [ErrorKind.permission_denied]
        with pytest.raises(WriteConflictError):
            await fs.sessions(owner="not lawful/", limit=0, authority=authority)
        assert sent == []
    assert await _names(plain) == [("ann", "c"), ("bob", "c")]
    await named_default.close()
    await plain.close()


async def test_a_listing_shows_each_session_once_and_pages_by_what_it_returned(fs: AsyncVirtualFileSystem) -> None:
    room = await fs.session("room", audience=["ann", "bob"], actor="bot")
    for id in ("a", "b"):
        await fs.session(id, principal="ann")
    first = await fs.sessions(limit=2, authority=SYSTEM)
    assert [row.id for row in first.rows] == ["room", "a"] and first.next_after is not None
    rest = await fs.sessions(limit=2, after=first.next_after, authority=SYSTEM)
    assert [row.id for row in rest.rows] == ["b"] and rest.next_after is None
    [shown] = (await fs.sessions(owner=room.owner_id, authority=SYSTEM)).rows
    assert isinstance(shown, SessionInfo)
    assert (shown.members, shown.actor, shown.expires_at) == (
        ("ann", "bob"),
        "bot",
        shown.last_used_at + SESSION_LIFETIME,
    )
    assert [row.id for row in (await fs.sessions(subject="bob", authority=SYSTEM)).rows] == ["room"]
    calls: list[dict[str, Any]] = [
        {"owner": "ann", "subject": "ann"},
        {"after": "x"},
        {"after": str(2**63)},
        {"limit": 0},
        {"owner": "group:eng"},
    ]
    for call in calls:
        with pytest.raises(ValidationError):
            await fs.sessions(authority=SYSTEM, **call)


# ---------------------------------------------------------------------------
# A removal
# ---------------------------------------------------------------------------


async def test_a_removal_runs_each_ending_by_name_while_the_row_is_closing_and_each_ending_by_life_after_the_free(
    fs: AsyncVirtualFileSystem,
) -> None:
    by_name, by_life = Ending(), Ending()
    fs._endings_by_name.append(by_name)
    fs._endings_by_life.append(by_life)
    room = await fs.session("c", audience=["ann", "bob"], actor="bot")
    assert await fs.remove_session(room.owner_id, "c", authority=SYSTEM) is True
    assert by_name.calls == [[(room.owner_id, "c")]]
    assert len(by_life.calls) == 1 and len(by_life.calls[0][0]) == 26
    assert await _names(fs) == []
    assert await fs.remove_session(room.owner_id, "c", authority=SYSTEM) is False
    for owner, id in (("audience:x", "c"), ("ann", "a/b")):
        with pytest.raises(ValidationError):
            await fs.remove_session(owner, id, authority=SYSTEM)


async def test_no_session_is_made_under_a_name_that_is_closing() -> None:
    """Mutant: free the name at the close, and a session made at once reads what the old one left."""
    fs, clock = await _kernel()
    fs._endings_by_name.append(Ending(raises=VFSError("the folder's mount is closed")))
    await fs.session("c", principal="ann")
    with pytest.raises(VFSError, match="what its name holds is not yet ended"):
        await fs.remove_session("ann", "c", authority=SYSTEM)
    with pytest.raises(VFSError, match=r"being made or removed; call fs.session again") as soon:
        await fs.session("c", principal="ann")
    assert soon.value.result is not None and soon.value.result.errors[0].retryable is True
    assert await _names(fs) == []
    clock.step(SESSION_CLOSE_GRACE.total_seconds())
    with pytest.raises(VFSError, match="could not finish") as stuck:
        await fs.session("c", principal="ann")
    assert stuck.value.result is not None and stuck.value.result.errors[0].retryable is False
    await fs.close()


async def test_a_removal_that_fails_after_the_close_raises_and_destroy_finishes_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fs, clock = await _kernel()
    failing = Ending(raises=VFSError("the folder's mount is closed"))
    fs._endings_by_name.append(failing)
    await fs.session("c", principal="ann")
    await fs.session("kept", principal="ann")
    with pytest.raises(VFSError, match="the folder's mount is closed"):
        await fs.remove_session("ann", "c", authority=SYSTEM)
    clock.step(SESSION_CLOSE_GRACE.total_seconds())
    with caplog.at_level(logging.WARNING, logger="vfs.kernel_store"):
        warned = await _destroy(fs)
    assert warned.success is True
    [warning] = warned.errors
    assert (warning.kind, warning.severity) == (ErrorKind.unavailable, Severity.warning)
    assert (
        "1 sessions past their lifetime or removed are not yet ended: the folder's mount is closed" in warning.message
    )
    assert [record.getMessage() for record in caplog.records if "left closing" in record.getMessage()] == [
        "sessions left closing because an ending could not finish: ('ann', 'c')"
    ]
    failing.raises = None
    assert (await _destroy(fs)).errors == []
    assert await _names(fs) == [("ann", "kept")]
    assert (await fs.session("c", principal="ann")).owner_id == "ann"
    await fs.close()


# ---------------------------------------------------------------------------
# The lifetime
# ---------------------------------------------------------------------------


async def test_a_session_past_its_lifetime_is_found_until_destroy_ends_it() -> None:
    """Mutant: refuse a session by its age at the find, and the lifetime is no floor but a deadline."""
    fs, clock = await _kernel(session_lifetime=timedelta(days=10))
    by_name: list[list[SessionScope]] = []

    async def ending(names: Sequence[SessionScope]) -> frozenset[SessionScope]:
        by_name.append(list(names))
        return frozenset()

    fs._endings_by_name.append(ending)
    await fs.session("old", principal="ann")
    clock.step(30 * DAY)
    await fs.session("young", principal="ann")
    assert await _names(fs) == [("ann", "old"), ("ann", "young")]
    [old, young] = (await fs.sessions(authority=SYSTEM)).rows
    assert old.expires_at is not None and old.expires_at < clock() < young.expires_at  # ty: ignore[unsupported-operator]
    sessions = fs._kernel_store.tables.sessions

    async def age(transaction: Any) -> None:
        await transaction.execute(update(sessions).where(sessions.c.id == "old").values(last_used_at=old.last_used_at))

    await fs._kernel_store.drain()
    await fs._kernel_store.commit(age)
    assert (await _destroy(fs)).errors == []
    assert by_name == [[("ann", "old")]]
    assert await _names(fs) == [("ann", "young")]
    await fs.close()


async def test_a_use_renews_a_session_past_its_lifetime() -> None:
    fs, clock = await _kernel(session_lifetime=timedelta(days=10))
    await fs.session("c", principal="ann")
    clock.step(30 * DAY)
    await fs.session("c", principal="ann")
    assert (await _destroy(fs)).errors == []
    [row] = (await fs.sessions(authority=SYSTEM)).rows
    assert (row.id, row.last_used_at, row.expires_at) == ("c", clock(), clock() + timedelta(days=10))
    await fs.close()


async def test_no_lifetime_keeps_every_session_and_shows_no_expiry() -> None:
    fs, clock = await _kernel(session_lifetime=None)
    await fs.session("c", principal="ann")
    clock.step(100_000 * DAY)
    assert (await _destroy(fs)).errors == []
    [row] = (await fs.sessions(authority=SYSTEM)).rows
    assert (row.id, row.expires_at) == ("c", None)
    await fs.close()


def test_session_lifetime_is_none_or_a_timedelta_above_zero() -> None:
    for unlawful in (timedelta(0), timedelta(days=-1), 3600):
        with pytest.raises(ValueError, match="session_lifetime must be None or a timedelta greater than zero"):
            AsyncVirtualFileSystem(storage=InMemoryStorage(), session_lifetime=unlawful)  # ty: ignore[invalid-argument-type]


async def test_a_drain_that_raises_skips_the_expiry_and_runs_the_reclaim_and_the_stores_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: expire after a failed drain, and a session used a moment ago is ended for its age."""
    fs, clock = await _kernel(session_lifetime=timedelta(days=10))
    await fs.session("expired", principal="ann")
    await fs.session("removed", principal="ann")
    clock.step(30 * DAY)
    sessions = fs._kernel_store.tables.sessions
    past_the_grace = clock() - SESSION_CLOSE_GRACE

    async def close(transaction: Any) -> None:
        await transaction.execute(update(sessions).where(sessions.c.id == "removed").values(removed_at=past_the_grace))

    await fs._kernel_store.commit(close)
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))
    drains = 0
    drain = KernelStore.drain

    async def failing_drain(store: KernelStore) -> None:
        nonlocal drains
        drains += 1
        if drains == 1:
            raise away
        await drain(store)

    monkeypatch.setattr(KernelStore, "drain", failing_drain)
    warned = await _destroy(fs)
    [warning] = [error for error in warned.errors if "sessions past their lifetime" in error.message]
    assert (
        warning.severity is Severity.warning
        and "0 sessions" in warning.message
        and "the store is away" in warning.message
    )
    assert await _names(fs) == [("ann", "expired")]
    assert [error.message for error in (await _destroy(fs)).errors] == []
    assert await _names(fs) == []
    await fs.close()


async def test_a_store_that_fails_in_the_pass_is_a_warning_on_the_destroy(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _ = await _kernel()
    await fs.session("c", principal="ann")
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    monkeypatch.setattr(KernelStore, "query", refuse)
    warned = await _destroy(fs)
    assert warned.success is True
    messages = [error.message for error in warned.errors if error.severity is Severity.warning]
    assert any("the kernel's sessions were not ended: " in message for message in messages)
    monkeypatch.undo()
    await fs.close()


async def test_a_destroy_on_a_place_that_holds_no_kernel_table_makes_none(tmp_path: pathlib.Path) -> None:
    """Guards a retention pass that writes the kernel's tables into a database that never held a session.

    The call log is off, because a logged call's own record makes the tables.
    """
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(tmp_path / "knowledge.db")), log=False)
    assert [error.message for error in (await _destroy(fs)).errors] == []
    store = fs._kernel_store
    assert await store.keeps_records() is False
    connection = sqlite3.connect(tmp_path / "knowledge.db")
    try:
        named = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    finally:
        connection.close()
    assert store.tables.sessions.name not in {name for (name,) in named}
    await fs.session("c", principal="ann")
    assert await store.keeps_records() is True
    await fs.close()


async def test_a_destroy_in_a_process_that_never_used_its_store_ends_the_sessions_of_another(
    tmp_path: pathlib.Path,
) -> None:
    """Mutant: skip the pass until the kernel has used its store, and a retention job of its own process ends none."""
    path = str(tmp_path / "knowledge.db")
    first = AsyncVirtualFileSystem(storage=SQLiteStorage(path=path), log=False, session_lifetime=timedelta(days=10))
    clock = SteppedClock()
    first._kernel_store.clock = clock
    await first.session("old", principal="ann")
    await first.close()
    second = AsyncVirtualFileSystem(storage=SQLiteStorage(path=path), log=False, session_lifetime=timedelta(days=10))
    clock.step(30 * DAY)
    second._kernel_store.clock = clock

    assert [error.message for error in (await _destroy(second)).errors] == []

    assert await _names(second) == []
    await second.close()


async def test_an_exception_that_is_not_a_vfs_error_is_raised_from_destroy() -> None:
    """Mutant: catch every exception of an ending, and a bug reads as a mount that is away, for ever."""
    fs, clock = await _kernel(session_lifetime=timedelta(days=10))
    fs._endings_by_name.append(Ending(raises=RuntimeError("a bug in an ending")))
    await fs.session("c", principal="ann")
    clock.step(30 * DAY)
    sessions = fs._kernel_store.tables.sessions
    await fs._kernel_store.drain()

    async def age(transaction: Any) -> None:
        await transaction.execute(update(sessions).values(last_used_at=clock() - timedelta(days=20)))

    await fs._kernel_store.commit(age)
    with pytest.raises(RuntimeError, match="a bug in an ending"):
        await _destroy(fs)
    await fs.close()
