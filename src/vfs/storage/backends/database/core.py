"""The engine core: what any database needs, and nothing about a mount.

:class:`EngineCore` builds an engine from a URL and the engine arguments
it is given, makes every session that runs on it, and disposes it at
``close()``. An application may put listeners on the engine, and must
open no connection or session on it: beside a call on an in-memory
database, one costs the database. Construction binds nothing to a loop
and opens no connection, so a SQLite file is not made until first use.

The dialect is known once the engine is built, so its declared policy is
resolved at construction, with no IO. Facts SQLAlchemy models are read
from the dialect, never redeclared: the parameter budget is
``dialect.insertmanyvalues_max_parameters`` and a lost connection is
``is_disconnect``, SQLAlchemy's verdict and then the dialect's. A commit
whose outcome is unknown is answered in doubt and never run again. A
failure classified from a driver's error carries the engine's own code
in ``data["vfs.engine_error"]``.

On SQLite the core takes over the start of a transaction: the session
settings are sent once, when a connection opens, and an explicit
``BEGIN`` is sent at transaction start instead of the driver's deferred
implicit one, same semantics, earlier lock acquisition for writers only.
A new connection loads the vector extension unless the core is built
with ``vector=False``. A checkout sends nothing unless the connection's
last use changed a setting: a lowered ``busy_timeout`` is restored, and
a driver isolation level SQLAlchemy reset is set back. An attempt runs out of its cancelled caller's reach
(``attempts.py``), and a database that lives in one connection takes
turns and tells a subclass when a second connection, a new and empty
database, is opened.

The engine host of a mount is a subclass that adds the mount's tables,
its first touch and its planner statistics.

    core = EngineCore(url="sqlite+aiosqlite:///records.db", vector=False)
"""

from __future__ import annotations

import asyncio
import hashlib
import random
import weakref
from typing import TYPE_CHECKING, Any, Final, TypeVar

from sqlalchemy import event, func, inspect, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from vfs.results import ErrorKind, ResultError, classified
from vfs.storage.backends.database.attempts import (
    AttemptSession,
    refuse_statements_of_marked_attempts,
    run_out_of_reach,
)
from vfs.storage.backends.database.closing import StorageClosed
from vfs.storage.backends.database.commits import CommitInDoubt
from vfs.storage.backends.database.dialects import (
    DialectProfile,
    StaleSnapshot,
    driver_origin,
    is_disconnect,
    is_permanent_defect,
    is_retryable,
    is_value_too_large,
    membership_budget,
    profile_for,
)
from vfs.storage.backends.database.drivers import (
    claim_pool,
    has_sqlite_vec,
    load_sqlite_vec,
    merge_engine_arguments,
    refuse_held_pool,
)
from vfs.storage.backends.database.failures import engine_error_data
from vfs.storage.backends.database.fresh import register_signature_test
from vfs.storage.backends.database.oneconnection import SerializedSessions, rearm_on_fresh_connection

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from sqlalchemy import Engine, Table
    from sqlalchemy.engine import URL, Connection, Dialect
    from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

T = TypeVar("T")

BEGIN_TAG: Final = "vfs_begin_tag"
"""The execution option whose text a SQLite transaction's ``BEGIN`` carries as a comment, told apart in a trace."""

BUSY_TIMEOUT_CAP: Final = "vfs_busy_timeout_ms"
"""The execution option that lowers, before a SQLite transaction's ``BEGIN``, the milliseconds it waits for the writer.

It never raises the connection's ``busy_timeout``, and the next checkout
restores the value it lowered.
"""

# The connection record's note of the busy_timeout a BEGIN lowered, which the next checkout restores.
_LOWERED_FROM: Final = "vfs_busy_timeout_lowered_from"

# The connection record's finalizer closing a newly created async DBAPI connection if connect listeners abort.
_CONNECT_CLEANUP: Final = "vfs_connect_cleanup"


# ---------------------------------------------------------------------------
# The statement that begins a SQLite transaction
# ---------------------------------------------------------------------------


def advisory_key(text: str) -> int:
    """Stable signed-64 advisory-lock key derived from *text*.

    Every rival instance hashing the same handle — the durable mount
    identity once adopted, the schema-qualified table name before it exists —
    lands on the same key, and the signed range is what Postgres's
    ``pg_advisory_xact_lock(bigint)`` accepts.
    """
    digest = hashlib.blake2b(text.encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=True)


def begin_statement(*, writer: bool, tag: str | None = None) -> str:
    """The ``BEGIN`` a SQLite transaction sends: ``IMMEDIATE`` for a writer, and *tag* as a comment."""
    mode = "BEGIN IMMEDIATE" if writer else "BEGIN"
    return f"{mode} /* {tag} */" if tag else mode


# ---------------------------------------------------------------------------
# The engine core
# ---------------------------------------------------------------------------


class EngineCore:
    """One database's connectivity and policy: the engine, its sessions, the retry, the classifier, the dispose.

    A subclass that keeps tables in a database held in one connection
    overrides ``_rearm``, which is called when that connection is replaced.
    """

    def __init__(
        self,
        *,
        url: str | URL,
        engine_arguments: Mapping[str, Any] | None = None,
        retry_attempts: int = 4,
        retry_base_delay: float = 0.05,
        vector: bool = True,
    ) -> None:
        arguments = merge_engine_arguments(url, engine_arguments)
        # Refused before the build, which would change a held pool; claimed after it, so a failed build holds nothing.
        if "pool" in arguments:
            refuse_held_pool(arguments["pool"])
        self._engine: AsyncEngine = create_async_engine(url, **arguments)
        if "pool" in arguments:
            claim_pool(arguments["pool"])
        self.engine_arguments = engine_arguments
        bind = self.engine.sync_engine
        # The declared policy and the live dialect it is read beside, both known with no IO.
        self._profile: DialectProfile = profile_for(bind.dialect.name)
        self._dialect: Dialect = bind.dialect
        sessions: Callable[[], AsyncSession]
        if self._profile.attempts_out_of_reach:
            # An attempt whose caller was cancelled is refused its next statement, its sessions and its commit.
            refuse_statements_of_marked_attempts(bind)
            sessions = async_sessionmaker(self.engine, expire_on_commit=False, sync_session_class=AttemptSession)
        else:
            sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        # One shared DBAPI connection cannot overlap transactions: calls
        # take turns, and a re-minted connection is told to the subclass.
        if isinstance(bind.pool, StaticPool):
            sessions = SerializedSessions(sessions)
            rearm_on_fresh_connection(bind, self._rearm)
        self.session_factory = sessions
        if self._profile.name == "sqlite":
            _install_sqlite_transaction_control(bind, self._profile, vector=vector)
        if bind.dialect.is_async and bind.dialect.has_terminate:
            _install_abandoned_connect_cleanup(bind)
        self._retry_attempts = retry_attempts
        self._retry_base_delay = retry_base_delay

    @property
    def engine(self) -> AsyncEngine:
        """The engine the core built and owns: an application puts listeners on it, and opens nothing on it."""
        return self._engine

    @property
    def profile(self) -> DialectProfile:
        """Declared dialect policy, resolved from the engine's dialect at construction."""
        return self._profile

    @property
    def parameter_budget(self) -> int:
        """Bind params per statement — SQLAlchemy's own declared datum."""
        return self._dialect.insertmanyvalues_max_parameters

    @property
    def membership_budget(self) -> int:
        """Elements per ``IN``-list chunk under this dialect's budgets."""
        return membership_budget(self.profile, self.parameter_budget)

    async def with_retry(self, fn: Callable[[], Awaitable[T]]) -> T:
        """Run *fn*, restarting whole on a retryable outcome, with jittered backoff.

        A :class:`StaleSnapshot` is always retryable: a guard proved the
        snapshot stale, and a fresh attempt re-derives everything from
        current state. Exhaustion has one channel: it always leaves as
        :class:`StaleSnapshot` — the in-band signal as itself, a native
        serialization error wrapped as the cause — so every caller
        classifies both identically. Only non-retryable failures escape
        raw to the caller's classifier. A commit whose outcome is unknown
        leaves as :class:`CommitInDoubt`, which is neither, so it passes
        through after one attempt and is never run again.

        Each wait is drawn uniformly between half the step and the whole
        step, the step doubling per attempt, so two rivals that collided
        do not retry in lockstep and collide again; the base delay bounds
        the longest wait the same as an unjittered schedule would.

        On SQLite each attempt runs in a task of its own. A caller that is
        cancelled waits for the attempt in hand, which ends the statement
        in flight or its wait for a connection, sends no other and is
        rolled back, and its own cancellation is raised then; ``attempts.py``
        has the reasons. Elsewhere an attempt runs in its caller's task.
        """
        step = self._retry_base_delay
        for attempt in range(1, self._retry_attempts + 1):
            try:
                return await (run_out_of_reach(fn) if self.profile.attempts_out_of_reach else fn())
            except (DBAPIError, StaleSnapshot) as exc:
                if not isinstance(exc, StaleSnapshot) and not is_retryable(self.profile, exc):
                    raise
                if attempt >= self._retry_attempts:
                    if isinstance(exc, StaleSnapshot):
                        raise
                    raise StaleSnapshot(f"a retryable engine conflict outlived {attempt} attempts") from exc
                await asyncio.sleep(random.uniform(step / 2, step))
                step *= 2
        raise AssertionError("unreachable")  # pragma: no cover

    def classify_failure(self, exc: BaseException, *, context: str) -> ResultError:
        """Classify a driver failure that escaped retry — always an answer, never a raise.

        A statement defect (syntax class) is a vfs bug, classified
        ``internal`` and never retryable — retrying a broken statement
        forever would disguise the bug as an operating condition. A
        commit in doubt is ``unavailable.in_doubt`` and never retryable,
        and a stale snapshot that outlived the retry a retryable
        ``conflict``. A session refused because the storage was closed is
        ``unavailable.backend``, as a closed file system is. Every other
        branch carries the engine's own code in ``vfs.engine_error``
        where the driver reports one (``failures.py``).
        """
        if isinstance(exc, StorageClosed):
            return classified(ErrorKind.backend_unavailable, detail=str(exc))
        if isinstance(exc, CommitInDoubt):
            detail = f"{context} failed at its commit: {exc.context}"
            return classified(ErrorKind.in_doubt, retryable=False, detail=detail)
        data = engine_error_data(self.profile, exc)
        if isinstance(exc, StaleSnapshot):
            detail = f"{context} kept losing to concurrent changes: {exc.context}"
            return classified(ErrorKind.conflict, retryable=True, detail=detail, data=data)
        origin = driver_origin(exc)
        if is_disconnect(self._dialect, exc):
            detail = f"{context} failed: {origin}"
            return classified(ErrorKind.backend_unavailable, retryable=True, detail=detail, data=data)
        if is_value_too_large(exc):
            # The engine's own single-value cap, named by the engine: not a vfs ceiling.
            detail = f"{context} exceeded this engine's single-value limit: {origin}"
            return classified(ErrorKind.unsupported, detail=detail, data=data)
        if is_permanent_defect(exc):
            detail = f"{context} hit a permanent statement defect: {origin}"
            return classified(ErrorKind.internal, detail=detail, data=data)
        return classified(ErrorKind.unavailable, retryable=True, detail=f"{context} failed: {origin}", data=data)

    async def apply_file_settings(self) -> None:
        """Send the profile's database-file settings, outside any transaction; nothing when it declares none.

        A file's journal mode and page size cannot be set inside a
        transaction, so ``vfs_no_begin`` keeps the begin listener silent,
        and the driver is already in autocommit.
        """
        if not self._profile.file_settings:
            return
        async with self.session_factory() as session:
            conn = await session.connection(execution_options={"vfs_no_begin": True})
            for statement in self._profile.file_settings:
                await conn.exec_driver_sql(statement)

    async def serialization_point(self, connection: AsyncConnection, key: int) -> None:
        """Take a writer transaction's serialization point, keyed by *key* and held until the transaction ends.

        On Postgres it is an advisory lock on *key*. SQLite serializes by
        the writer ``BEGIN IMMEDIATE`` the listener already sent, and an
        engine with no declared point relies on unique-violation
        arbitration.
        """
        if self.profile.name == "postgresql":
            await connection.execute(select(func.pg_advisory_xact_lock(key)))

    async def try_shared_point(self, connection: AsyncConnection, key: int) -> bool:
        """Ask the point *key* shared and without a wait, held until the transaction ends; whether it was granted.

        Many transactions hold one point shared at once, and each makes a
        holder of the whole point, :meth:`serialization_point`, wait for
        its commit. On Postgres it is ``pg_try_advisory_xact_lock_shared``,
        which answers false when the whole point is held or waited for.
        Elsewhere nothing is sent and the answer is true: SQLite's writer
        is the point, and an engine with no declared point has none.
        """
        if self.profile.name != "postgresql":
            return True
        asked = await connection.execute(select(func.pg_try_advisory_xact_lock_shared(key)))
        return bool(asked.scalar_one())

    async def shared_point(self, connection: AsyncConnection, key: int) -> None:
        """Take the point *key* shared, waiting for a holder of the whole point; nothing is sent off Postgres.

        It is ``pg_advisory_xact_lock_shared``, held until the transaction ends.
        """
        if self.profile.name == "postgresql":
            await connection.execute(select(func.pg_advisory_xact_lock_shared(key)))

    @staticmethod
    def has_table(connection: Connection, table: Table) -> bool:
        """Whether *table* exists, in its schema, on the database *connection* reaches; for ``run_sync``."""
        return inspect(connection).has_table(table.name, schema=table.schema)

    async def close(self) -> None:
        """Dispose the engine; every close releases what it holds now, so a second finds empty pools and does nothing.

        Nothing records teardown ahead of the awaited dispose returning,
        so a close cancelled mid-dispose leaves a retry that finishes
        the job.
        """
        await self.engine.dispose()

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _rearm(self) -> None:
        """Told that a database in one connection opened a second, a new and empty one; a subclass makes its tables."""


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------


def _install_sqlite_transaction_control(sync_engine: Engine, profile: DialectProfile, *, vector: bool) -> None:
    """Take over BEGIN emission and send the session settings once per connection.

    The documented SQLAlchemy recipe: the driver's deferred implicit
    BEGIN is disabled when the connection opens, so the begin event
    controls transaction start — writers (``vfs_writer`` execution
    option) get ``BEGIN IMMEDIATE``, and ``BUSY_TIMEOUT_CAP`` lowers the
    wait for the writer before it. Session settings are connection state,
    sent when the connection opens, and with *vector* the extension is
    loaded there. The signature test is registered there too. A checkout
    puts back only what a use changed.
    """

    @event.listens_for(sync_engine, "connect")
    def _on_connect(dbapi_connection, _record) -> None:  # noqa: ANN001
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        # A connection already carrying the function skips the load.
        if vector and not has_sqlite_vec(cursor):
            load_sqlite_vec(dbapi_connection)
        register_signature_test(dbapi_connection)
        for statement in profile.session_settings:
            cursor.execute(statement)
        cursor.close()

    @event.listens_for(sync_engine, "checkout")
    def _on_checkout(dbapi_connection, record, _proxy) -> None:  # noqa: ANN001
        # SQLAlchemy's isolation reset gives the driver back its deferred BEGIN; reading the level costs no trip.
        if dbapi_connection.isolation_level is not None:
            dbapi_connection.isolation_level = None
        lowered_from = record.info.pop(_LOWERED_FROM, None)
        if lowered_from is not None:
            cursor = dbapi_connection.cursor()
            cursor.execute(f"PRAGMA busy_timeout = {lowered_from}")
            cursor.close()

    @event.listens_for(sync_engine, "begin")
    def _on_begin(conn) -> None:  # noqa: ANN001
        options = conn.get_execution_options()
        if options.get("vfs_no_begin"):
            return
        if (cap := options.get(BUSY_TIMEOUT_CAP)) is not None:
            pooled = conn.connection
            _lower_busy_timeout(pooled.dbapi_connection, pooled.info, int(cap))
        conn.exec_driver_sql(begin_statement(writer=bool(options.get("vfs_writer")), tag=options.get(BEGIN_TAG)))


def _lower_busy_timeout(dbapi_connection: Any, info: dict[Any, Any], cap: int) -> None:
    """Lower the connection's ``busy_timeout`` to *cap* milliseconds, noting in *info* the value to restore."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout")
        (current,) = cursor.fetchone()
        if cap < int(current):
            cursor.execute(f"PRAGMA busy_timeout = {cap}")
            info.setdefault(_LOWERED_FROM, int(current))
    finally:
        cursor.close()


def _close_abandoned_connection(dbapi_connection: Any) -> None:
    """Force-close an async DBAPI connection whose ``connect`` listeners did not finish.

    SQLAlchemy's ``_ConnectionRecord.__connect`` creates the DBAPI connection and then
    dispatches ``connect`` listeners (codec setup, dialect initialization, session settings)
    without cleaning up the connection if a cancellation or error aborts that dispatch.
    Calling ``_terminate_force_close()`` closes the underlying driver connection synchronously
    so no socket or worker thread is leaked when the unpooled record is collected.
    """
    dbapi_connection._terminate_force_close()


def _install_abandoned_connect_cleanup(sync_engine: Engine) -> None:
    """Close any newly created async DBAPI connection if ``connect`` listeners abort before pooling."""

    @event.listens_for(sync_engine, "connect", insert=True)
    def _arm_connect_cleanup(dbapi_connection, record) -> None:  # noqa: ANN001
        record.info[_CONNECT_CLEANUP] = weakref.finalize(record, _close_abandoned_connection, dbapi_connection)

    @event.listens_for(sync_engine, "connect")
    def _disarm_connect_cleanup(_dbapi_connection, record) -> None:  # noqa: ANN001
        record.info.pop(_CONNECT_CLEANUP).detach()

    @event.listens_for(sync_engine, "invalidate")
    def _disarm_on_invalidate(_dbapi_connection, record, _exception) -> None:  # noqa: ANN001
        # SQLAlchemy closes the connection itself when invalidating a pooled record on a failed reconnect.
        if (cleanup := record.info.pop(_CONNECT_CLEANUP, None)) is not None:
            cleanup.detach()
