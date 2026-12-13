"""The commit of a mutation: a connection lost there answers in doubt, and is never run a second time.

A mutation commits through one guard, between the seams
``mutate:before-commit`` and ``mutate:after-commit``. A fault staged at
the first is a connection lost before the commit was sent, and one at the
second a commit that landed and whose reply was lost: either way the call
answers ``vfs.unavailable.in_doubt``, not retryable, after one attempt. A
refusal the engine asks to have retried is redriven as before, and a
connection lost inside a statement, before the commit, answers
``vfs.unavailable.backend``.

``CommitSeams`` counts the entries to the guard, a counting handler on
``mutate:before-commit``, and stages each fault. The real losses close
SQLite's driver connection or end the Postgres backend; every count is of
calls, attempts and rows, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError, InvalidRequestError
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from tests.support.commit_worlds import attempts, row_at, version_count
from tests.support.database_helpers import (
    _fresh_url,
    _SqliteError,
    _url,
    _waits_out_every_lock,
    backend_pid,
    begin_as_writer,
    end_backend,
    end_connection,
)
from tests.support.replay_contract import answer_rows, counted
from tests.support.server_schemas import DRIVER_LEGS, ENGINE_LEGS, server_storage, sibling
from tests.support.statements import recorded
from tests.support.statistics_store import CROSSING_ROOTS, fail_analyze, plan_shaped_entries
from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.models import Entry
from vfs.models.rows import build_vfs_tables
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, RetryClass, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Iterator

    from sqlalchemy.ext.asyncio import AsyncConnection

BEFORE = "mutate:before-commit"
AFTER = "mutate:after-commit"


def lost() -> DBAPIError:
    """A connection SQLAlchemy reported lost, as it marks one it judged gone."""
    return DBAPIError("COMMIT", None, Exception("lost"), connection_invalidated=True)


def raising(exc: BaseException) -> Callable[[], Awaitable[None]]:
    """A staged step that raises *exc*."""

    async def raise_it() -> None:
        raise exc

    return raise_it


class CommitSeams:
    """A counting handler on each seam of the commit guard, and the steps a test stages at either.

    ``entered`` counts the calls of ``mutate:before-commit``, so it is the
    number of times the guard was entered; ``replied`` counts the calls of
    ``mutate:after-commit``. A step staged at a seam runs at one later call
    of it, in order, ``None`` letting a call pass; once the steps are spent
    the seam only counts.
    """

    def __init__(self) -> None:
        self.entered = 0
        self.replied = 0
        self._staged: dict[str, list[Callable[[], Awaitable[None]] | None]] = {BEFORE: [], AFTER: []}
        seams.install(BEFORE, self._before)
        seams.install(AFTER, self._after)

    def stage(self, where: str, *steps: Callable[[], Awaitable[None]] | None) -> None:
        """Run *steps* at the next calls of the seam *where*, one a call."""
        self._staged[where].extend(steps)

    def clear(self) -> None:
        seams.clear(BEFORE)
        seams.clear(AFTER)

    async def _before(self) -> None:
        self.entered += 1
        await self._run(BEFORE)

    async def _after(self) -> None:
        self.replied += 1
        await self._run(AFTER)

    async def _run(self, where: str) -> None:
        if self._staged[where] and (step := self._staged[where].pop(0)) is not None:
            await step()


@pytest.fixture
def guard() -> Iterator[CommitSeams]:
    watched = CommitSeams()
    yield watched
    watched.clear()


@pytest.fixture
async def storage(tmp_path: pathlib.Path) -> AsyncIterator[DatabaseStorage]:
    mount = DatabaseStorage(url=_url(tmp_path))
    yield mount
    await mount.close()


class TestAGuardedCommit:
    """The guard on a SQLite file, with each fault staged at a seam."""

    async def test_a_connection_lost_inside_the_statement_is_backend_unavailable(
        self, storage: DatabaseStorage, guard: CommitSeams, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a guard over the whole attempt, and a classifier that never reads SQLAlchemy's own verdict."""
        sessions = attempts(monkeypatch, storage)
        with seams.installed("write:before-apply", raising(lost())):
            result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        [error] = result.errors
        assert (error.kind, error.retryable) == (ErrorKind.backend_unavailable, True)
        assert (len(sessions), guard.entered) == (1, 0)
        assert [e.kind for e in (await storage.stat(path=Path("/f.txt"))).errors] == [ErrorKind.not_found]

    async def test_a_reply_lost_after_the_commit_is_in_doubt_and_the_change_is_there(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a lost reply answered "retry shortly", which tells the caller to apply a landed change twice."""
        guard.stage(AFTER, raising(lost()))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        [error] = result.errors
        assert (error.kind, error.retry_class, error.retryable) == (ErrorKind.in_doubt, RetryClass.refresh, False)
        assert (error.path, error.data, result.rows) == (None, None, ())
        assert error.message.endswith("write failed at its commit: lost")
        assert guard.entered == 1
        assert (await storage.stat(path=Path("/f.txt"))).success is True

    async def test_a_connection_lost_before_the_commit_is_in_doubt_and_the_change_is_absent(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a guard that sends the commit again: the change was never sent, and the call runs once."""
        guard.stage(BEFORE, raising(lost()))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        [error] = result.errors
        assert (error.kind, error.retry_class, error.retryable) == (ErrorKind.in_doubt, RetryClass.refresh, False)
        assert (error.path, error.data, result.rows) == (None, None, ())
        assert guard.entered == 1
        assert [e.kind for e in (await storage.stat(path=Path("/f.txt"))).errors] == [ErrorKind.not_found]

    async def test_a_bare_transport_error_at_the_commit_is_in_doubt(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a line drawn at the disconnect test, which no socket reset raised raw ever meets."""
        guard.stage(AFTER, raising(ConnectionResetError("reset")))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert [(e.kind, e.retryable) for e in result.errors] == [(ErrorKind.in_doubt, False)]
        assert guard.entered == 1

    async def test_a_commit_failure_no_policy_names_is_in_doubt(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a line drawn at the disconnect test: a commit refused for a reason vfs cannot read is in doubt."""
        guard.stage(BEFORE, raising(DBAPIError("COMMIT", None, Exception("refused"))))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert [(e.kind, e.retryable) for e in result.errors] == [(ErrorKind.in_doubt, False)]
        assert guard.entered == 1

    async def test_a_transient_refusal_at_the_commit_is_redriven_and_lands_once(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a guard that answers every commit failure in doubt: the engine said it rolled this one back.

        The redriven call appends ``x`` to a file holding ``a``, so an append
        applied once reads ``ax`` at version 2 with one version row, and one
        applied twice would read ``axx``.
        """
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="a")])).success is True
        guard.entered = 0
        guard.stage(BEFORE, raising(DBAPIError("COMMIT", None, _SqliteError(5))))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")], append=True)
        assert result.success is True
        assert guard.entered == 2
        assert (await storage.read(path=Path("/f.txt"))).one().content == "ax"
        row = await row_at(storage, "/f.txt")
        assert row is not None
        assert row["version"] == 2
        assert await version_count(storage, row["entry_id"]) == 2

    async def test_a_transient_code_on_a_lost_connection_is_in_doubt(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a redrive of a transient code whose connection was reported gone: the commit may have landed."""
        transient = DBAPIError("COMMIT", None, _SqliteError(5), connection_invalidated=True)
        guard.stage(BEFORE, raising(transient))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert [(e.kind, e.retryable) for e in result.errors] == [(ErrorKind.in_doubt, False)]
        assert guard.entered == 1

    async def test_an_error_sqlalchemy_raises_itself_keeps_its_classification(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a guard that catches every SQLAlchemy error, which would answer a refused commit in doubt."""
        guard.stage(BEFORE, raising(InvalidRequestError("inactive")))
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert [e.kind for e in result.errors] == [ErrorKind.unavailable]
        assert [e.kind for e in (await storage.stat(path=Path("/f.txt"))).errors] == [ErrorKind.not_found]

    async def test_a_move_in_doubt_after_its_commit_has_moved(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a move answered "retry", whose second send refuses ``vfs.not_found`` for a move that landed."""
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])).success is True
        guard.stage(AFTER, raising(lost()))
        result = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))])
        assert [e.kind for e in result.errors] == [ErrorKind.in_doubt]
        assert [e.kind for e in (await storage.stat(path=Path("/a.txt"))).errors] == [ErrorKind.not_found]
        assert (await storage.stat(path=Path("/b.txt"))).success is True

    async def test_a_relabel_chunk_in_doubt_fails_the_call_and_the_next_call_settles(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards a maintenance commit left outside the guard: every runner commits through it."""
        entries = [Entry(path=Path(f"/p/f{n}.txt"), content="x") for n in range(3)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        guard.stage(AFTER, None, raising(lost()))
        result = await storage.set_posture(path=Path("/p"), posture="read")
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.in_doubt]
        assert result.grants is not None
        assert (await storage.set_posture(path=Path("/p"), posture="read")).success is True

    async def test_a_held_advisory_rides_an_in_doubt_answer_once(
        self, storage: DatabaseStorage, guard: CommitSeams
    ) -> None:
        """Guards an advisory held back from an in-doubt answer, or delivered on it and again on the next write."""
        failing = fail_analyze(storage._host.engine, ordinal=2)
        assert (await storage.write(entries=plan_shaped_entries(CROSSING_ROOTS), parents=True)).success is True
        await storage._host.settle_statistics()
        assert failing["seen"] == 2
        failing["armed"] = False
        guard.stage(AFTER, raising(lost()))
        result = await storage.write(entries=[Entry(path=Path("/one.txt"), content="x")])
        assert [(e.kind, e.severity) for e in result.errors] == [
            (ErrorKind.in_doubt, Severity.error),
            (ErrorKind.unavailable, Severity.warning),
        ]
        after = await storage.write(entries=[Entry(path=Path("/two.txt"), content="x")])
        assert after.errors == []

    async def test_an_in_doubt_answer_requests_no_statistics_pass(
        self, storage: DatabaseStorage, guard: CommitSeams, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a runner that requests the pass after an in-doubt answer: a pass follows a commit known to land.

        The first write is the control: it shows the stub makes a pass
        due, so a runner that requested one after the doubt would count two.
        """
        passes: list[str] = []

        async def due(_connection: object) -> frozenset[str]:
            return frozenset({"vfs_entries"})

        monkeypatch.setattr(storage._host, "detect_due", due)
        monkeypatch.setattr(storage._host, "request_analysis", lambda: passes.append("pass"))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])).success is True
        assert len(passes) == 1
        guard.stage(AFTER, raising(lost()))
        result = await storage.write(entries=[Entry(path=Path("/b.txt"), content="x")])
        assert [e.kind for e in result.errors] == [ErrorKind.in_doubt]
        assert len(passes) == 1


# ---------------------------------------------------------------------------
# Real losses, on each engine
# ---------------------------------------------------------------------------


@pytest.mark.timeout(60)
@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
async def test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves(
    env_var: str | None, guard: CommitSeams, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Guards a commit sent to a dead connection answered "retry", and a storage the loss leaves unable to serve.

    The change is absent, since the commit never reached the engine, and
    the answer is still in doubt, because the guard cannot know that.
    """
    async with _storage_on(env_var, tmp_path) as storage:
        sessions = attempts(monkeypatch, storage)

        async def end() -> None:
            await end_connection(sessions[-1], None if env_var is None else os.environ[env_var])

        guard.stage(BEFORE, end)
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert [(e.kind, e.retryable) for e in result.errors] == [(ErrorKind.in_doubt, False)]
        assert guard.entered == 1
        assert [e.kind for e in (await storage.stat(path=Path("/f.txt"))).errors] == [ErrorKind.not_found]
        assert (await storage.stat(path=Path("/"))).success is True
        assert (await storage.write(entries=[Entry(path=Path("/g.txt"), content="y")])).success is True


@pytest.mark.timeout(60)
@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *DRIVER_LEGS])
async def test_a_key_settles_a_commit_in_doubt(env_var: str | None, guard: CommitSeams, tmp_path: pathlib.Path) -> None:
    """Breaks if a keyed call in doubt is classified otherwise, or its claim, change and answer part company."""
    alice = Authority.of(Principal("alice"))
    async with _storage_on(env_var, tmp_path) as storage:
        call: dict[str, Any] = {
            "entries": [Entry(path=Path("/f.txt"), content="x")],
            "request_key": "k",
            "authority": alice,
        }
        guard.stage(BEFORE, raising(lost()))
        before = await storage.write(**call)
        assert [(e.kind, e.retryable) for e in before.errors] == [(ErrorKind.in_doubt, False)]
        assert await answer_rows(storage) == (0, 0)
        assert [e.kind for e in (await storage.stat(path=Path("/f.txt"))).errors] == [ErrorKind.not_found]
        ran = await storage.write(**call)
        assert ran.success is True and not ran.errors
        later: dict[str, Any] = {**call, "entries": [Entry(path=Path("/g.txt"), content="y")], "request_key": "k2"}
        guard.stage(AFTER, raising(lost()))
        after = await storage.write(**later)
        assert [(e.kind, e.retryable) for e in after.errors] == [(ErrorKind.in_doubt, False)]
        assert (await storage.stat(path=Path("/g.txt"))).success is True
        assert (await answer_rows(storage))[0] == 2
        statements = recorded(storage)
        hit = await storage.write(**later)
        assert [e.kind for e in hit.errors] == [ErrorKind.replayed]
        assert counted(statements) == ["SELECT"]


@pytest.mark.timeout(60)
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_cancellation_at_the_commit_passes_through_the_guard(env_var: str, guard: CommitSeams) -> None:
    """Guards a guard that catches ``BaseException``, which answers a cancelled caller in doubt.

    On Postgres the attempt runs in the caller's own task, so the
    cancellation meets the guard itself; the commit ran before the seam.
    """
    async with server_storage(env_var) as storage:
        guard.stage(AFTER, raising(asyncio.CancelledError()))
        with pytest.raises(asyncio.CancelledError):
            await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert guard.entered == 1
        assert (await storage.stat(path=Path("/f.txt"))).success is True


@pytest.mark.timeout(60)
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_backend_ended_inside_a_statement_is_backend_unavailable(
    env_var: str, guard: CommitSeams, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the flag half of the disconnect test: given no connection, asyncpg does not call an in-flight
    ``08003`` lost, and only SQLAlchemy's flag does.

    The writer waits on a row lock a second connection holds, so its
    statement is in flight when its backend is ended; the cut is placed by
    the server's own report that the writer is blocked, not by a clock.
    """
    url = os.environ[env_var]
    async with server_storage(env_var) as storage:
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="old")])).success is True
        guard.entered = 0
        sessions = attempts(monkeypatch, storage)
        entry = storage._host.tables.entry.fullname
        found: asyncio.Future[int] = asyncio.get_running_loop().create_future()

        async def read_pid() -> None:
            seams.clear("write:before-apply")
            found.set_result(await backend_pid(sessions[-1]))

        holder_engine = create_async_engine(url)
        try:
            async with holder_engine.connect() as holder:
                await holder.begin()
                await holder.execute(text(f"SELECT 1 FROM {entry} WHERE path = '/f.txt' FOR UPDATE"))
                holder_pid = (await holder.execute(text("SELECT pg_backend_pid()"))).scalar_one()
                seams.install("write:before-apply", read_pid)
                writing = asyncio.ensure_future(storage.write(entries=[Entry(path=Path("/f.txt"), content="new")]))
                pid = await found
                await _until_blocked(holder, pid, holder_pid)
                assert await end_backend(url, pid) is True
                result = await writing
                await holder.rollback()
        finally:
            seams.clear("write:before-apply")
            await holder_engine.dispose()
        [error] = result.errors
        assert (error.kind, error.retryable) == (ErrorKind.backend_unavailable, True)
        assert (len(sessions), guard.entered) == (1, 0)
        assert (await storage.read(path=Path("/f.txt"))).one().content == "old"
        assert (await storage.stat(path=Path("/"))).success is True
        assert (await storage.write(entries=[Entry(path=Path("/g.txt"), content="y")])).success is True


@pytest.mark.timeout(60)
@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *DRIVER_LEGS])
async def test_a_rights_change_and_its_history_row_commit_together(
    env_var: str | None, guard: CommitSeams, tmp_path: pathlib.Path
) -> None:
    """Before-commit failure leaves neither rights nor history/subjects; after-commit leaves all three."""
    system = Authority.system()
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))

    # 1. All five verbs: before-commit rolls back rights + history + subjects (including asyncpg raw COPY);
    # after-commit keeps all three; relabel chunk failure keeps posture + history + subjects.
    async with _storage_on(env_var, tmp_path / "verbs") as storage:
        files = [Entry(path=Path(f"/p/f{n}.txt"), content="x") for n in range(3)]
        assert (await storage.write(entries=files, parents=True, authority=system)).success is True
        assert (await storage.grant(path=Path("/seed"), principal="carol", level="read", authority=system)).success
        assert (await storage.grant(path=Path("/p"), principal="ann", level="read_write", authority=system)).success
        assert (await storage.grant(path=Path("/p"), principal="bob", level="read_write", authority=system)).success
        assert (await storage.add_member(group="group:seed", member="carol", authority=system)).success

        verbs: list[tuple[str, Callable[[], Awaitable[Any]], int]] = [
            ("grant", lambda: storage.grant(path=Path("/g"), principal="dave", level="read", authority=pair), 2),
            ("revoke", lambda: storage.revoke(path=Path("/seed"), principal="carol", authority=pair), 2),
            ("set_posture", lambda: storage.set_posture(path=Path("/p"), posture="read", authority=pair), 2),
            ("add_member", lambda: storage.add_member(group="group:new", member="dave", authority=system), 0),
            ("remove_member", lambda: storage.remove_member(group="group:seed", member="carol", authority=system), 0),
        ]
        for label, call, expected_subs in verbs:
            before_state = await _rights_state(storage)
            guard.stage(BEFORE, raising(lost()))
            failed = await call()
            assert [e.kind for e in failed.errors] == [ErrorKind.in_doubt], label
            assert await _rights_state(storage) == before_state, label

            guard.stage(AFTER, raising(lost()))
            landed = await call()
            assert [e.kind for e in landed.errors] == [ErrorKind.in_doubt], label
            after_state = await _rights_state(storage)
            assert after_state[0:2] != before_state[0:2], label
            assert len(after_state[2]) == len(before_state[2]) + 1, label
            assert len(after_state[3]) == len(before_state[3]) + expected_subs, label

        # Relabel chunk failure after posture commit leaves posture row, history row, and 2 subject rows intact.
        before_posture = await _rights_state(storage)
        guard.stage(BEFORE, None, raising(lost()))
        partial = await storage.set_posture(path=Path("/p"), posture="list", authority=pair)
        assert partial.success is False and [e.kind for e in partial.errors] == [ErrorKind.in_doubt]
        after_posture = await _rights_state(storage)
        assert len(after_posture[2]) == len(before_posture[2]) + 1
        assert len(after_posture[3]) == len(before_posture[3]) + 2
        assert any(r[0] == EVERYONE_NAME and r[1] == "/p" and r[2] == "list" for r in after_posture[0])

    # 2. First touch: half-provisioned conflict rolls back savepoint leaving 0 grants and 0 history rows.
    async with _storage_on(env_var, tmp_path / "half", fresh=True) as half:
        schema = half._host.tables.entry.schema
        tables = build_vfs_tables(schema=schema)
        now = datetime.now(UTC)
        async with half._host.engine.begin() as conn:
            await conn.run_sync(tables.metadata.create_all)
            await conn.execute(
                insert(tables.entry).values(
                    entry_id=str(ULID()),
                    parent_id=None,
                    path="/",
                    name="/",
                    kind="directory",
                    version=0,
                    everyone_level=LEVEL_RANK["read_write"],
                    created_at=now,
                    updated_at=now,
                )
            )
        refused = await half.first_touch()
        assert refused.success is False and refused.errors[0].kind == ErrorKind.unavailable
        async with half._host.engine.connect() as conn:
            grants_n = len((await conn.execute(select(tables.grants))).all())
            history_n = len((await conn.execute(select(tables.rights_history))).all())
        assert (grants_n, history_n) == (0, 0)

    # 3. Two concurrent first touches leave exactly one history row at revision 0.
    async with _storage_on(env_var, tmp_path / "race", fresh=True) as first:
        if env_var is None:
            rival = DatabaseStorage(url=_fresh_url(tmp_path / "race"))
            _waits_out_every_lock(first)
            _waits_out_every_lock(rival)
        else:
            rival = sibling(env_var, first)
        try:
            a, b = await asyncio.gather(first.first_touch(), rival.first_touch())
            assert a.success is True and b.success is True
            h = first._host.tables.rights_history
            async with first._host.engine.connect() as conn:
                rows = (await conn.execute(select(h.c.revision, h.c.ordinal, h.c.verb))).all()
            assert rows == [(0, 0, "first_touch")]
        finally:
            await rival.close()


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *DRIVER_LEGS])
async def test_a_trash_change_and_its_history_commit_together(
    env_var: str | None, guard: CommitSeams, tmp_path: pathlib.Path
) -> None:
    """Before-commit failure leaves neither trash change nor history/subjects/entries; after-commit leaves all four."""
    system = Authority.system()
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))

    async with _storage_on(env_var, tmp_path / "trash_verbs") as storage:
        seed = [
            Entry(path=Path(p), content=p)
            for p in ("/del.txt", "/src.txt", "/occ.txt", "/res.txt", "/pur.txt", "/exp.txt")
        ]
        assert (await storage.write(entries=seed, authority=system)).success is True
        for p in ("/res.txt", "/pur.txt", "/exp.txt"):
            assert (await storage.delete(path=Path(p), authority=system)).success is True
        # Age only /exp.txt beyond default trash_days (90) so expire acts on /exp.txt alone.
        tables = storage._host.tables
        aged = datetime.now(UTC) - timedelta(days=100)
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(update(tables.entry).where(tables.entry.c.path == "/exp.txt").values(deleted_at=aged))
            await session.commit()

        verbs: list[tuple[str, Callable[[], Awaitable[Any]]]] = [
            ("delete", lambda: storage.delete(path=Path("/del.txt"), authority=pair)),
            (
                "move",
                lambda: storage.move(
                    operations=[ResolvedPair(Path("/src.txt"), Path("/occ.txt"))], replace=True, authority=pair
                ),
            ),
            ("restore", lambda: storage.restore(path=Path("/res.txt"), authority=pair)),
            ("destroy", lambda: storage.destroy(path=Path("/.vfs/trash/pur.txt"), authority=pair)),
            ("expire", lambda: storage.destroy(path=Path(TRASH_ROOT), authority=pair)),
        ]
        for expected_verb, call in verbs:
            before = await _trash_state(storage)
            guard.stage(BEFORE, raising(lost()))
            failed = await call()
            assert [e.kind for e in failed.errors] == [ErrorKind.in_doubt], expected_verb
            assert await _trash_state(storage) == before, expected_verb

            guard.stage(AFTER, raising(lost()))
            landed = await call()
            assert [e.kind for e in landed.errors] == [ErrorKind.in_doubt], expected_verb
            after = await _trash_state(storage)
            assert after[0] != before[0], expected_verb
            assert len(after[1]) == len(before[1]) + 1, expected_verb
            assert after[1][-1][1:] == (expected_verb, "bot"), expected_verb
            assert len(after[2]) == len(before[2]) + 2, expected_verb
            assert len(after[3]) == len(before[3]) + 1, expected_verb


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _trash_state(
    storage: DatabaseStorage,
) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Snapshot of entries and all three trash-history tables in deterministic key order."""
    tables = storage._host.tables
    e, h, s, f = tables.entry, tables.trash_history, tables.trash_history_subjects, tables.trash_history_entries
    async with storage._host.engine.connect() as conn:
        entries = [
            (r.entry_id, r.path, r.deleted_at is not None)
            for r in (await conn.execute(select(e.c.entry_id, e.c.path, e.c.deleted_at).order_by(e.c.entry_id))).all()
        ]
        changes = [
            tuple(r) for r in (await conn.execute(select(h.c.change_id, h.c.verb, h.c.actor).order_by(h.c.change_id)))
        ]
        subjects = [
            tuple(r)
            for r in (
                await conn.execute(select(s.c.change_id, s.c.principal_id).order_by(s.c.change_id, s.c.principal_id))
            )
        ]
        files = [
            tuple(r)
            for r in (
                await conn.execute(
                    select(f.c.change_id, f.c.entry_id, f.c.path, f.c.to_path).order_by(f.c.change_id, f.c.entry_id)
                )
            )
        ]
    return entries, changes, subjects, files


async def _rights_state(
    storage: DatabaseStorage,
) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Snapshot grants, memberships, rights history, and history subjects."""
    t = storage._host.tables
    async with storage._host.session_factory() as session:
        grants = [
            tuple(r)
            for r in (
                await session.execute(
                    select(
                        t.grants.c.principal_id, t.grants.c.path_prefix, t.grants.c.level, t.grants.c.revision
                    ).order_by(t.grants.c.principal_id, t.grants.c.path_prefix)
                )
            ).all()
        ]
        members = [
            tuple(r)
            for r in (
                await session.execute(
                    select(t.memberships.c.principal_id, t.memberships.c.group_id).order_by(
                        t.memberships.c.principal_id, t.memberships.c.group_id
                    )
                )
            ).all()
        ]
        history = [
            tuple(r)
            for r in (
                await session.execute(
                    select(t.rights_history.c.revision, t.rights_history.c.ordinal, t.rights_history.c.verb).order_by(
                        t.rights_history.c.revision, t.rights_history.c.ordinal
                    )
                )
            ).all()
        ]
        subjects = [
            tuple(r)
            for r in (
                await session.execute(
                    select(
                        t.rights_history_subjects.c.revision,
                        t.rights_history_subjects.c.ordinal,
                        t.rights_history_subjects.c.principal_id,
                    ).order_by(
                        t.rights_history_subjects.c.revision,
                        t.rights_history_subjects.c.ordinal,
                        t.rights_history_subjects.c.principal_id,
                    )
                )
            ).all()
        ]
    return grants, members, history, subjects


async def _until_blocked(holder: AsyncConnection, pid: int, holder_pid: int) -> None:
    """Return once the server reports backend *pid* waiting on *holder_pid*; the test's timeout bounds the wait."""
    blocked = text("SELECT :holder = ANY(pg_blocking_pids(:pid))")
    while not (await holder.execute(blocked, {"holder": holder_pid, "pid": pid})).scalar_one():
        await asyncio.sleep(0.01)


@asynccontextmanager
async def _storage_on(
    env_var: str | None, tmp_path: pathlib.Path, *, fresh: bool = False
) -> AsyncGenerator[DatabaseStorage]:
    """A storage on a SQLite file when *env_var* is ``None``, else on the leg's server in a schema of its own."""
    if env_var is not None:
        async with server_storage(env_var) as served:
            yield served
        return
    tmp_path.mkdir(parents=True, exist_ok=True)
    storage = DatabaseStorage(url=_fresh_url(tmp_path) if fresh else _url(tmp_path))
    try:
        yield storage
    finally:
        await storage.close()
