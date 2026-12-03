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
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.commit_worlds import attempts
from tests.support.database_helpers import _url, backend_pid, end_backend
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage.backends.database import DatabaseStorage, seams

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Awaitable, Callable, Iterator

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
async def storage(tmp_path: pathlib.Path) -> DatabaseStorage:
    return DatabaseStorage(url=_url(tmp_path))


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


# ---------------------------------------------------------------------------
# Real losses, on each engine
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _until_blocked(holder: AsyncConnection, pid: int, holder_pid: int) -> None:
    """Return once the server reports backend *pid* waiting on *holder_pid*; the test's timeout bounds the wait."""
    blocked = text("SELECT :holder = ANY(pg_blocking_pids(:pid))")
    while not (await holder.execute(blocked, {"holder": holder_pid, "pid": pid})).scalar_one():
        await asyncio.sleep(0.01)
