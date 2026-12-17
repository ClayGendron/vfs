"""Engine lifecycle — a mount's tables, first touch, planner statistics, close.

:class:`EngineHost` is what a mount adds to the engine core
(``core.py``), which owns the engine, the dialect policy, the sessions,
the retry, the classifier and the dispose. The host adds the mount's
tables, its first touch, and its planner statistics. An application may
put listeners on the engine, and must open no connection or session on
it: beside a call on an in-memory database, one costs the database.
Construction binds nothing to a loop, so first touch may be on another.

A dialect other than SQLite and Postgres is served the generic floor,
and the host logs one ``WARNING`` on this module's logger saying so.
First touch is idempotent and lazy, on the caller's loop:
database-file settings, the profile's text encoding probe (a database
that does not store text as UTF-8 is refused as
``vfs.unavailable.schema``), the profile's oldest server version (a
Postgres older than the project supports is refused), the profile's vector
probe (the cosine distance function is a precondition vfs proves and
never installs — sqlite-vec, pgvector), then — under the topology serialization point (``BEGIN
IMMEDIATE`` on SQLite via the core's transaction control; a per-mount
advisory lock on Postgres; a plain transaction elsewhere, where the
unique-violation arbitration is the correctness backstop) —
``create_all`` and the schema-version row. On Postgres a mount whose
``schema`` is absent has it made first (``schemas.py``): a pass that
finds no meta table leaves its transaction, the schema is made and
committed in one of its own, and a second pass makes the tables, so a
rival making the same schema waits one commit. A role that lacks a
privilege first touch needs is refused ``unavailable``, never
retryable, naming the schema. An existing row is verified:
benign match serves and adopts the durable mount identity; a mismatch
refuses loudly as ``vfs.unavailable.schema``, never PRAGMA/catalog
sniffing. Once the mount serves, the profile's durability probe reads
the engine's commit setting, except on a database in memory. A database
in one connection that opens a second re-arms first touch, since the
second is a new and empty database.

The host also owns SQLite's planner statistics, because without them the
planner assumes a million rows and ten per index key, and seeks the
tombstone index for every arm of a scoped glob. Each mutation detects,
inside the write lock it already holds, whether SQLite's own growth
listing names one of the mount's indexed tables; a crossing commit then
returns at once, and one host-tracked task takes the lock once more and
lands the statistics, uncapped, whatever happens to the caller. Pooled
connections of a database in a file replace themselves when the
statistics move; a connection to an in-memory database reloads at its
next write instead, because replacing the only connection to one would
drop it. ``close()`` interrupts a running pass rather than waiting on
it. Below SQLite 3.46 the listing depends on the connection's own query
history, so the step issues nothing there.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import suppress
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import event, insert, select
from sqlalchemy.exc import DBAPIError, DisconnectionError, IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.util import greenlet_spawn
from ulid import ULID

from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.models import encoded_at_creation
from vfs.models.rows import SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.models.vector import NativeEmbeddingConfig
from vfs.results import ErrorKind, ResultError, Severity, classified
from vfs.storage.backends.database.attempts import run_out_of_reach
from vfs.storage.backends.database.core import BEGIN_TAG, EngineCore, advisory_key, begin_statement
from vfs.storage.backends.database.dialects import (
    PROFILES,
    StaleSnapshot,
    VectorFunction,
    driver_origin,
    is_insufficient_privilege,
    is_retryable,
    op_execution_options,
    topology_execution_options,
    write_execution_options,
)
from vfs.storage.backends.database.durability import probe_durability
from vfs.storage.backends.database.failures import engine_error_data
from vfs.storage.backends.database.retention import DEFAULT_TRASH_DAYS, checked_trash_days
from vfs.storage.backends.database.rights import posture_row, resolve_authority
from vfs.storage.backends.database.rights_history import first_touch_row
from vfs.storage.backends.database.rights_materialization import (
    RIGHTS_MATERIALIZATION_NAME,
    is_materialized,
    materialize_caller,
    should_materialize,
)
from vfs.storage.backends.database.schemas import (
    SchemaStep,
    ensure_schema,
    first_touch_refusal,
    is_unwrapped_privilege_refusal,
    named_schema,
    schema_step_due,
    table_refusal,
)
from vfs.storage.backends.database.trash_history import DEFAULT_HISTORY_DAYS, checked_history_days
from vfs.storage.grants import LEVEL_RANK
from vfs.vid import VidMint

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from sqlalchemy.engine import URL, Connection
    from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession
    from sqlalchemy.pool import Pool, PoolProxiedConnection

    from vfs.embedding import EmbeddingProvider
    from vfs.models.rows import VFSTables
    from vfs.results import A
    from vfs.storage.backends.database.durability import Durability
    from vfs.storage.grants import Posture

_log: Final = logging.getLogger(__name__)

RIGHTS_QUEUE: Final = 256
"""The callers the background writer holds queued; each entry is a name and a flag."""

# The one warning a storage logs when it is built on a dialect no tuned profile serves.
_UNSUPPORTED_DIALECT: Final = (
    "vfs does not support the %r SQL dialect: it is served the generic floor, without search,"
    " and is fit for testing only. vfs supports SQLite and Postgres."
)

# Logged once at first touch when an existing mount's stored trash_days differs from the constructor argument.
_TRASH_DAYS_MISMATCH: Final = (
    "mount already stores trash_days=%d; ignoring constructor trash_days=%d (call set_trash_days() to change it)"
)

# Logged once at first touch when an existing mount's stored history_days differs from the constructor argument.
_HISTORY_DAYS_MISMATCH: Final = (
    "mount already stores history_days=%d; ignoring constructor history_days=%d (call set_history_days() to change it)"
)

UTF8: Final = "UTF-8"
"""The one text encoding vfs stores and hashes, as SQLite's ``PRAGMA encoding`` spells it."""

STATISTICS_NAME = "vfs_statistics"
"""The statistics step's one name: the detection savepoint, the pass's begin tag, the record key."""

STATISTICS_CLEAR = f"SELECT 1 /* {STATISTICS_NAME} */"
"""The statement a cancelled pass starts after its last interrupt, which is what clears a pending one."""

STATISTICS_FINGERPRINT = (
    "SELECT group_concat(tbl || ' ' || coalesce(idx, '') || ' ' || stat, ';') FROM {schema}.sqlite_stat1"
)
"""The identity of the statistics a connection plans from; a missing table reads as the empty fingerprint."""

STATISTICS_VERSION = (3, 46)
"""The first SQLite whose growth listing checks every table instead of the ones this connection planned."""

# A connection record that has recorded no fingerprint yet: fresh, so its first statement loaded the file's.
_FRESH = object()


class _AnalysisPass:
    """One analysis pass's handles for the task that owns it: the driver connection, its pool, and an interrupt."""

    __slots__ = ("driver", "interrupted", "pool")

    def __init__(self) -> None:
        self.driver: Any | None = None
        self.pool: Pool | None = None
        self.interrupted = False


class EngineHost(EngineCore):
    """One mount's tables and first-touch state, on the engine core."""

    def __init__(
        self,
        *,
        url: str | URL,
        engine_arguments: Mapping[str, Any] | None = None,
        schema: str | None = None,
        embedder: EmbeddingProvider | None = None,
        native_embedding: NativeEmbeddingConfig | None = None,
        posture: Posture = "read_write",
        trash_days: int = DEFAULT_TRASH_DAYS,
        history_days: int = DEFAULT_HISTORY_DAYS,
        retry_attempts: int = 4,
        retry_base_delay: float = 0.05,
    ) -> None:
        days = checked_trash_days(trash_days)
        history = checked_history_days(history_days)
        if embedder is not None and native_embedding is not None and embedder.dimension != native_embedding.dimension:
            raise ValueError(
                f"native_embedding declares a {native_embedding.dimension}-wide column but the embedder "
                f"{embedder.model_id!r} produces {embedder.dimension}-wide vectors"
            )
        # An embedder fixes the space's width, and a fixed width is what the
        # engines' own vector columns need: the native column follows.
        if embedder is not None and native_embedding is None:
            native_embedding = NativeEmbeddingConfig(dimension=embedder.dimension)
        self.tables: VFSTables = build_vfs_tables(schema=schema, native_embedding=native_embedding)
        self.keeps_folders = False
        self.embedder = embedder
        self.native_embedding = native_embedding
        # What everyone holds at the root of a freshly provisioned mount;
        # an existing mount keeps its stored posture.
        self.posture: Posture = posture
        # The trash retention window and history lifetime seeded at first touch;
        # an existing mount keeps its stored values.
        self.trash_days: int = days
        self._stored_trash_days: int = days
        self._warned_trash_days = False
        self.history_days: int = history
        self._stored_history_days: int = history
        self._warned_history_days = False
        # The space the stored vectors live in, adopted at first touch and
        # moved by the embed step; ``None`` until the first embedding lands.
        self.embedding_identity: tuple[str, int] | None = None
        # The distance function's version where the profile's probe reports
        # one (pgvector's, sqlite-vec's); the ANN tier's iterative-scan gate.
        self.vector_version: tuple[int, ...] | None = None
        super().__init__(
            url=url,
            engine_arguments=engine_arguments,
            retry_attempts=retry_attempts,
            retry_base_delay=retry_base_delay,
        )
        if not self.tuned:
            _log.warning(_UNSUPPORTED_DIALECT, self._profile.name)
        # Before first touch the schema-qualified table name is the handle,
        # so mounts in two schemas never share the provisioning lock.
        self._table_key = advisory_key(self.tables.entry.fullname)
        self.mount_identity: str | None = None
        self._mint: VidMint | None = None
        self._ready = False
        # Created lazily on the caller's loop — construction must stay
        # loop-free so construct-here, first-touch-elsewhere works.
        self._lock: asyncio.Lock | None = None
        # Whether the database lives in memory, read once at first touch; a
        # connection to one is never replaced, whatever pool holds it.
        self.in_memory: bool | None = None
        # What a returned commit survives, read at first touch; ``None`` declares nothing.
        self.durability: Durability | None = None
        # The one analysis task, kept after it ends so a test can see one ran;
        # ``_again`` asks a running task for one more pass once it finishes.
        self._analysis: asyncio.Task[None] | None = None
        self._again = False
        self._rights_mat_task: asyncio.Task[None] | None = None
        self._rights_mat_queue: dict[tuple[str, bool], None] = {}
        # Facts about the store's health found by work that outlived the call
        # that started it, each carried once by the next public mutating verb.
        self._advisories: list[ResultError] = []
        # Which own tables carry an index, read once per table per host; and
        # whether this host's checkout listener replaces stale connections.
        self._indexed: dict[str, bool] = {}
        self._replaces = self._profile.statistics_listing is not None
        if self._replaces:
            event.listen(self.engine.sync_engine, "checkout", self._replace_stale)
        event.listen(self.engine.sync_engine, "before_cursor_execute", _name_background_statement, retval=True)

    @property
    def tuned(self) -> bool:
        """Whether a tuned profile serves this engine: SQLite or Postgres, never the generic floor."""
        return self.profile.name in PROFILES

    @property
    def embedding_stale(self) -> bool:
        """Whether the stored vectors belong to a space other than the configured embedder's.

        ``False`` with no embedder or no stored identity: nothing to
        compare. A stale space is served lexical-only and migrated by
        the next ``rebuild``.
        """
        if self.embedder is None or self.embedding_identity is None:
            return False
        return self.embedding_identity != (self.embedder.model_id, self.embedder.dimension)

    @property
    def statistics_enabled(self) -> bool:
        """Whether this engine runs the planner-statistics step: a declared listing on SQLite 3.46 or later.

        The version is SQLAlchemy's own fact, set by its first-connect
        handler before any checkout, so it is read after a connection
        exists. Below 3.46 the listing names only the tables this
        connection's planner used, at 25x, so the step would depend on
        which pooled connection served it; there vfs issues nothing.
        """
        version = self._dialect.server_version_info
        listed = self._profile.statistics_listing is not None
        return listed and version is not None and tuple(version) >= STATISTICS_VERSION

    @property
    def mint(self) -> VidMint:
        """The mint of this mount's vids, built at first touch from the identity the database was provisioned with."""
        assert self._mint is not None, "first touch builds the mint before any verb runs"
        return self._mint

    async def ensure_ready(self) -> ResultError | None:
        """Idempotent first touch; ``None`` when the mount is serving."""
        if self._ready:
            return None
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            if self._ready:
                return None
            try:
                return await self.with_retry(self._first_touch)
            except StaleSnapshot as exc:
                return self.classify_failure(exc, context="first touch")
            except (SQLAlchemyError, OSError) as exc:
                # SQLAlchemyError, not just DBAPIError: pool exhaustion
                # (TimeoutError) is an operating condition, never a raise.
                refusal = first_touch_refusal(exc, self._named_schema(), self.profile)
                return refusal if refusal is not None else self.classify_failure(exc, context="First touch")
            except Exception as exc:
                # A refused CONNECT reaches here as the driver's own error; any other is raised unchanged.
                if not is_unwrapped_privilege_refusal(exc):
                    raise
                return first_touch_refusal(exc, self._named_schema(), self.profile)

    async def install_extensions(self) -> ResultError | None:
        """Install what the dialect requires and this role may, then prove it; ``None`` when the mount can serve.

        The explicit half of the precondition: first touch only proves
        the distance function, and this verb — never called by first
        touch — runs the profile's install statement for a developer who
        chooses to do that work from code. Nothing declared is a success
        with nothing to do. The statement's own ``IF NOT EXISTS`` race
        (a rival mount installing first) is benign and recovered via
        savepoint; a role that may not install is answered
        ``permission_denied`` naming the fix, and any other failure,
        from the install or the probe, classifies as first touch's would.
        A caller that is cancelled waits as ``with_retry`` says it does.
        """
        function = self._profile.vector_function
        if function is None:
            return None

        async def install() -> ResultError | None:
            if function.install is not None:
                await self._install_vector_function(function.install)
            return await self._probe_vector_function(function)

        try:
            return await (run_out_of_reach(install) if self.profile.attempts_out_of_reach else install())
        except DBAPIError as exc:
            origin = driver_origin(exc)
            if is_insufficient_privilege(origin):
                detail = f"this role may not install the extension ({origin}); {function.missing}"
                return classified(ErrorKind.permission_denied, detail=detail, data=engine_error_data(self.profile, exc))
            return self.classify_failure(exc, context="Install extensions")

    # -------------------------------------------------------------------
    # Planner statistics — detect inside the write, analyze in one tracked pass
    # -------------------------------------------------------------------

    async def detect_due(self, conn: AsyncConnection) -> frozenset[str] | ResultError:
        """The mount's indexed tables SQLite's growth listing names on *conn*, inside the caller's own transaction.

        Runs under a savepoint after the batch succeeded and before the
        commit, so it adds no lock acquisition: the attempt already
        holds the write lock, and the listing, which takes the lock,
        is free there. It sees the transaction's own rows, so the sizes
        it judges are the sizes the commit leaves. On a connection the
        replacement listener does not cover, an in-memory store's, it
        first reloads the statistics from the file when they moved,
        which is free under the lock too. Only the
        tables with an index are due: an index-less table gives the
        planner nothing to choose between, and the three such tables
        are named on every commit. Nothing is analyzed here. A driver
        failure rolls back to the savepoint, the mutation commits, and
        the failure is held as an advisory for the next public verb.
        """
        statement = f"SAVEPOINT {STATISTICS_NAME}"
        await conn.exec_driver_sql(statement)
        try:
            if not self._replaces:
                await self._reload_if_moved(conn)
            statement = self._listing()
            listed = [str(row[0]) for row in (await conn.exec_driver_sql(statement)).all()]
            own = self._own_statements()
            due: list[str] = []
            for listed_statement in listed:
                table = own.get(listed_statement)
                if table is not None and await self._has_index(conn, table):
                    due.append(table)
            statement = f"RELEASE {STATISTICS_NAME}"
            await conn.exec_driver_sql(statement)
        except (SQLAlchemyError, OSError) as exc:
            await conn.exec_driver_sql(f"ROLLBACK TO {STATISTICS_NAME}")
            await conn.exec_driver_sql(f"RELEASE {STATISTICS_NAME}")
            detail = (
                f"the planner-statistics detection inside a write failed at {_failed_statement(exc, statement)!r}: "
                f"{driver_origin(exc)}; the write is committed and the next write detects again"
            )
            data = engine_error_data(self.profile, exc)
            advisory = classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail, data=data)
            self._advisories.append(advisory)
            return advisory
        return frozenset(due)

    def request_analysis(self) -> None:
        """Start the host's one analysis task, or ask the running one for one more pass once it finishes.

        The task is the host's, not the caller's: a caller's cancellation
        or deadline never reaches it, so a crossing's statistics land
        once whatever happens to the write that found it. Crossings
        requested while a pass runs coalesce into one more pass, which
        re-lists under its own lock and analyzes only what is still due.
        """
        if self._analysis is not None and not self._analysis.done():
            self._again = True
            return
        self._again = False
        self._analysis = asyncio.create_task(self._analyze(), name=STATISTICS_NAME)

    async def settle_statistics(self) -> None:
        """Wait for every analysis pass in flight to end; what a test awaits before it counts a pass's work."""
        while (task := self._analysis) is not None and not task.done():
            await asyncio.wait({task})

    async def stop_analysis(self) -> None:
        """Cancel the analysis task and await only its end, which its interrupt makes a rollback's length.

        The wait is shielded and the task cancelled once: a caller whose own timeout fires, the router's
        bounded close, is cancelled alone, and a retried close cancels nothing more, so the pass task keeps
        interrupting its statement until the inner task ends. A second cancel would end that loop early and
        leave the inner task alive to commit on a disposed engine.
        """
        task = self._analysis
        if task is None or task.done():
            return
        if not task.cancelling():
            task.cancel()
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise

    def request_rights_materialization(self, principal_id: str, *, keeps_folders: bool) -> None:
        """Queue *principal_id* for its stored spans, resolved when the background writer reaches it.

        The queue holds names alone, at most :data:`RIGHTS_QUEUE` of them,
        the oldest dropped past it: a caller dropped is queued again by its
        next read, which finds its spans still unstored.
        """
        key = (principal_id, keeps_folders)
        if key in self._rights_mat_queue:
            return
        if len(self._rights_mat_queue) >= RIGHTS_QUEUE:
            self._rights_mat_queue.pop(next(iter(self._rights_mat_queue)))
        self._rights_mat_queue[key] = None
        if self._rights_mat_task is None or self._rights_mat_task.done():
            self._rights_mat_task = asyncio.create_task(
                self._materialize_rights_loop(), name=RIGHTS_MATERIALIZATION_NAME
            )

    async def settle_rights_materialization(self) -> None:
        """Wait for any queued background rights materialization pass to finish."""
        while (task := self._rights_mat_task) is not None and not task.done():
            await asyncio.wait({task})

    async def stop_rights_materialization(self) -> None:
        """Clear pending materializations and cancel any active background task before engine dispose."""
        self._rights_mat_queue.clear()
        task = self._rights_mat_task
        if task is None or task.done():
            return
        if not task.cancelling():
            task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def _materialize_rights_loop(self) -> None:
        """Drain the queue: each caller resolved at its current stamp, then written slice by slice.

        A failure drops that caller alone, logged once at ``WARNING``; its
        reads go on through bound values until a later read queues it again.
        """
        while self._rights_mat_queue:
            principal_id, keeps_folders = next(iter(self._rights_mat_queue))
            del self._rights_mat_queue[(principal_id, keeps_folders)]
            try:
                await self._materialize_rights(principal_id, keeps_folders)
            except (SQLAlchemyError, OSError) as exc:
                _log.warning("stored spans for principal %r were not written: %s", principal_id, driver_origin(exc))

    async def _materialize_rights(self, principal_id: str, keeps_folders: bool) -> None:
        """Resolve *principal_id* in a read transaction; write its spans unless its stamp is stored or moved."""
        async with self.session_factory() as session:
            options = op_execution_options(self.profile, writer=False)
            await session.connection(execution_options={**options, BEGIN_TAG: RIGHTS_MATERIALIZATION_NAME})
            who = Authority.of(Principal(principal_id))
            budget = self.membership_budget
            found = await resolve_authority(
                session, self.tables, self.profile, budget, who, None, keeps_folders=keeps_folders
            )
            if isinstance(found, ResultError) or found.stamp is None or not should_materialize(found):
                return
            if await is_materialized(session, self.tables, principal_id, found.stamp, keeps_folders):
                return
        await materialize_caller(
            self._commit_rights_slice,
            self.tables,
            self.profile,
            self.parameter_budget,
            principal_id=principal_id,
            stamp=found.stamp,
            keeps_folders=keeps_folders,
            resolution=found,
        )

    async def _commit_rights_slice(self, work: Callable[[AsyncSession], Awaitable[None]]) -> None:
        """Run one slice of the background writer in a writer transaction of its own, and commit it."""
        async with self.session_factory() as session:
            options = write_execution_options(self.profile)
            await session.connection(execution_options={**options, BEGIN_TAG: RIGHTS_MATERIALIZATION_NAME})
            await work(session)
            await session.commit()

    def take_advisories(self, result: A) -> A:
        """*result* with every held advisory appended, once, for a public mutating verb at its return.

        An advisory is a fact about the store's health found by work
        that outlived the call that started it: today a failed
        planner-statistics pass or detection. The caller whose write
        asked for that work has already returned, so the warning rides
        on a later public write to the same host, whoever's it is; it
        names no path, principal or body and is not retryable, because
        nothing in that call is to be retried. Only the public runners
        call this: an internal commit's answer discards its errors, and
        a held fact must never vanish that way.
        """
        if not self._advisories:
            return result
        held, self._advisories = self._advisories, []
        return result.model_copy(update={"errors": [*result.errors, *held]})

    async def close(self) -> None:
        """Dispose the engine; every close releases.

        No close is one-shot: verbs revive after close and re-mint
        pools and connections, so each close releases whatever the
        host holds *now*. Idempotence is by cheapness — a second close
        finds empty pools and does nothing — never by flag, matching
        the pools underneath; and nothing records teardown ahead of
        the awaited dispose returning, so a close cancelled mid-dispose
        leaves a retry that finishes the job.

        Background work never holds close hostage. A running analysis
        pass is interrupted, not awaited: its cancellation handler stops
        the statement through the driver's thread-safe interrupt, SQLite
        rolls the pass back, and close awaits only that end, about a
        millisecond. Two exceptions. A pass still waiting in SQLite's
        busy handler for its ``BEGIN IMMEDIATE`` cannot be interrupted,
        so a close that lands then can wait up to one ``busy_timeout``
        (5 s) before the pass ends; a caller whose own timeout fires
        first leaves the pass to end on its own, still interrupted, and
        it never commits. And the handler's last statement runs on the
        pass's connection once the pool has it back, so a verb that drew
        that connection in the instant before the handler woke is ahead
        of it on the driver's one thread: close then waits for that
        verb's one statement, a ``busy_timeout`` at most when it is a
        ``BEGIN IMMEDIATE``, and a router's ``close_timeout`` bounds the
        wait above that. An interrupted pass loses only its statistics;
        the table stays due and the next write asks again. The dispose
        below runs either way, in a ``finally``, and the pass leaves no
        interrupt pending on a connection it closes: one would stop
        SQLite's last close from folding the log in and deleting it. A
        pass a close cut short leaves running closes its own connection.
        """
        try:
            try:
                await self.stop_analysis()
            finally:
                await self.stop_rights_materialization()
        finally:
            # The ready latch falls with its connectivity: the next op re-runs
            # the idempotent first touch instead of serving off a stale latch.
            self._ready = False
            await super().close()

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _rearm(self) -> None:
        """Make the next call provision the schema again."""
        self._ready = False

    async def _first_touch(self) -> ResultError | None:
        profile = self._profile
        # Read again below once the mount serves; a refused touch declares nothing.
        self.durability = None
        await self.apply_file_settings()
        if profile.text_encoding_probe is not None:
            refusal = await self._probe_text_encoding(profile.text_encoding_probe)
            if refusal is not None:
                return refusal
        if profile.statistics_listing is not None:
            self.in_memory = await self._read_in_memory()
            if self._replaces and (self.in_memory or not self.statistics_enabled):
                event.remove(self.engine.sync_engine, "checkout", self._replace_stale)
                self._replaces = False
        if profile.oldest_server is not None:
            refusal = await self._refuse_old_server(profile.oldest_server)
            if refusal is not None:
                return refusal
        if profile.vector_function is not None:
            refusal = await self._probe_vector_function(profile.vector_function)
            if refusal is not None:
                return refusal
        refusal = await self._verify_or_provision()
        if refusal is None:
            if not self.in_memory:
                self.durability = await probe_durability(self.session_factory, profile, self._statistics_schema())
            if self._stored_trash_days != self.trash_days and not self._warned_trash_days:
                self._warned_trash_days = True
                _log.warning(_TRASH_DAYS_MISMATCH, self._stored_trash_days, self.trash_days)
            if self._stored_history_days != self.history_days and not self._warned_history_days:
                self._warned_history_days = True
                _log.warning(_HISTORY_DAYS_MISMATCH, self._stored_history_days, self.history_days)
            self._ready = True
        return refusal

    async def _refuse_old_server(self, oldest: tuple[int, ...]) -> ResultError | None:
        """Refuse the mount ``unavailable`` when the server is older than *oldest*, naming both versions.

        The version is SQLAlchemy's own fact, set when the engine first
        connects, so one connection is checked out before it is read.
        """
        async with self.session_factory() as session:
            await session.connection(execution_options={"vfs_no_begin": True})
        running = tuple(self._dialect.server_version_info or ())
        if running >= oldest:
            return None
        detail = (
            f"this {self._profile.name} server is version {_dotted(running)}, older than {_dotted(oldest)}, "
            "the oldest vfs supports; the oldest supported version follows the PostgreSQL project's support window"
        )
        return classified(ErrorKind.unavailable, detail=detail)

    async def _install_vector_function(self, install: str) -> None:
        """Run the profile's install statement once, under a savepoint so a rival's earlier install is benign."""
        async with self.session_factory() as session:
            conn = await session.connection()
            try:
                async with conn.begin_nested():
                    await conn.exec_driver_sql(install)
            except IntegrityError:
                pass
            await session.commit()

    async def _probe_vector_function(self, function: VectorFunction) -> ResultError | None:
        """Prove the engine's cosine distance function is present; refuse the mount naming the fix when it is not.

        The function is a precondition first touch never installs:
        sqlite-vec rides every connection but an interpreter built
        without extension loading drops it silently at the hook, and
        pgvector is installed once by a superuser or through the explicit
        install verb. The probe fails when the engine answers no row or
        raises a permanent error — SQLite's "no such function" carries
        only the generic result code, so no engine-neutral code names
        the missing function itself; a scalar answer is the function's
        version, kept for the tiers that gate on it. A raise the retry
        policy would restart, or one that cost the connection, is not a
        verdict on the function and propagates to the caller's retry
        and classifier, so a busy or dropped engine is never reported
        as a missing extension.
        """
        async with self.session_factory() as session:
            conn = await session.connection(execution_options={"vfs_no_begin": True})
            try:
                raw = (await conn.exec_driver_sql(function.probe)).scalar_one_or_none()
            except DBAPIError as exc:
                if exc.connection_invalidated or is_retryable(self.profile, exc):
                    raise
                raw = None
        if raw is None:
            return classified(ErrorKind.unavailable, detail=function.missing)
        self.vector_version = _version_tuple(str(raw))
        return None

    async def _probe_text_encoding(self, probe: str) -> ResultError | None:
        """Prove the database stores text as UTF-8; refuse it, naming the encoding found, when it does not.

        A read fetches a text body as its stored bytes and hashes them,
        and a write records the hash of the body's UTF-8 bytes. SQLite
        fixes a file's encoding when the file is made, so in a file made
        as UTF-16 no healthy body would meet its hash. One statement a
        storage, at first touch.
        """
        async with self.session_factory() as session:
            conn = await session.connection(execution_options={"vfs_no_begin": True})
            found = str((await conn.exec_driver_sql(probe)).scalar_one())
        if found == UTF8:
            return None
        detail = (
            f"the database stores text as {found}; vfs stores text as UTF-8 and checks each body it reads "
            "against the hash of those bytes, so it cannot serve this database; provision the mount in a new one"
        )
        return classified(ErrorKind.schema_mismatch, detail=detail, data={"found": found, "expected": UTF8})

    async def _verify_or_provision(self) -> ResultError | None:
        """Verify the mount or provision it, with the schema step between two passes where it is due.

        A first pass that finds the meta table absent and the step due
        leaves its transaction, releasing the serialization point and its
        connection, so the step holds one connection and commits the schema
        before the pass that makes the tables begins. The mark that the step
        ran is this call's alone: a refused call leaves nothing behind.
        """
        outcome = await self._provisioning_pass(schema_step_ran=False)
        if outcome is not SchemaStep.DUE:
            return outcome
        refusal = await ensure_schema(self.session_factory, self.profile, self._dialect, self.tables.entry.schema)
        if refusal is not None:
            return refusal
        outcome = await self._provisioning_pass(schema_step_ran=True)
        assert outcome is not SchemaStep.DUE, "a pass after the step never leaves"
        return outcome

    async def _provisioning_pass(self, *, schema_step_ran: bool) -> ResultError | SchemaStep | None:
        meta = self.tables.meta
        version_and_identity = select(
            meta.c.mount_identity,
            meta.c.embedding_model,
            meta.c.embedding_dimension,
            meta.c.trash_days,
            meta.c.history_days,
        )
        async with self.session_factory() as session:
            # First touch is a topology mutation: writer marker (SQLite's
            # BEGIN IMMEDIATE) plus the declared topology-isolation pin.
            conn = await session.connection(execution_options=topology_execution_options(self.profile))
            await self._serialization_point(conn)
            # An existing mount is verified, never repaired: its meta row is
            # the contract. A fresh one's tables join the serialized transaction.
            if not await conn.run_sync(self._has_meta_table):
                if not schema_step_ran and schema_step_due(self.profile, conn.dialect, self.tables.entry.schema):
                    # Leaving rolls the pass back: the schema commits on its own before the tables.
                    return SchemaStep.DUE
                try:
                    await conn.run_sync(self.tables.metadata.create_all, checkfirst=True)
                except DBAPIError as exc:
                    if not is_insufficient_privilege(exc):
                        raise
                    return table_refusal(exc, self._named_schema(), self.profile)
            found_version = (await conn.execute(select(meta.c.schema_format_version))).scalar_one_or_none()
            if found_version is not None and found_version != SCHEMA_FORMAT_VERSION:
                return classified(
                    ErrorKind.schema_mismatch,
                    detail=(
                        f"the database schema format is {found_version}; this build expects "
                        f"{SCHEMA_FORMAT_VERSION}; re-provision the mount"
                    ),
                    data={"found": found_version, "expected": SCHEMA_FORMAT_VERSION},
                )
            row = (await conn.execute(version_and_identity)).one_or_none()
            if row is None:
                try:
                    # Designed race: a rival's first touch winning here is a
                    # benign already-provisioned outcome, recovered via savepoint.
                    async with conn.begin_nested():
                        await self._provision(conn)
                except IntegrityError:
                    pass
                row = (await conn.execute(version_and_identity)).one_or_none()
            if row is None:
                # The unique violation was NOT the designed meta race: rows
                # conflict with provisioning yet no schema-version row exists.
                outcome: ResultError | None = classified(
                    ErrorKind.unavailable,
                    detail=(
                        "the database is inconsistently provisioned: existing rows conflict with "
                        "first touch but no schema-version row is present; repair or re-provision the mount"
                    ),
                )
            else:
                outcome = self._adopt(row)
            await session.commit()
            return outcome

    async def _provision(self, conn: AsyncConnection) -> None:
        now = datetime.now(UTC)
        await conn.execute(
            insert(self.tables.meta).values(
                id=1,
                schema_format_version=SCHEMA_FORMAT_VERSION,
                mount_identity=str(ULID()),
                grant_revision=0,
                trash_days=self.trash_days,
                history_days=self.history_days,
                created_at=now,
            )
        )
        await conn.execute(insert(self.tables.index_state).values(id=1))
        await conn.execute(insert(self.tables.lock).values(id=1))
        await conn.execute(insert(self.tables.grants).values(**posture_row(self.posture, now)))
        await conn.execute(insert(self.tables.rights_history).values(**first_touch_row(self.posture, now)))
        await conn.execute(insert(self.tables.principal_revisions).values(principal_id=EVERYONE_NAME, revision=0))
        await conn.execute(
            insert(self.tables.entry).values(
                entry_id=str(ULID()),
                parent_id=None,
                path="/",
                # "/" is un-typable as a segment name; an engine that folds '' to
                # NULL would see the NOT NULL name column rightly refuse it.
                name="/",
                kind="directory",
                version=1,
                body_version=None,
                # The root is created as every other directory is.
                encoded=encoded_at_creation("directory"),
                everyone_level=LEVEL_RANK[self.posture],
                created_at=now,
                updated_at=now,
            )
        )

    async def _serialization_point(self, conn: AsyncConnection) -> None:
        await self.serialization_point(conn, self._table_key)

    def _named_schema(self) -> str | None:
        """The schema a first-touch refusal names: the mount's, else the live dialect's default."""
        return named_schema(self.tables.entry.schema, self._dialect)

    def _has_meta_table(self, connection: Connection) -> bool:
        return self.has_table(connection, self.tables.meta)

    async def _read_in_memory(self) -> bool:
        """Whether the mount's schema is held in memory: ``database_list`` gives it an empty file name.

        Keyed on the database, never the pool class: an application's
        ``attach`` listener can put a schema in memory beside a file, and
        replacing the last connection to any in-memory database drops it.
        """
        schema = self.tables.entry.schema or "main"
        async with self.session_factory() as session:
            conn = await session.connection(execution_options={"vfs_no_begin": True})
            rows = (await conn.exec_driver_sql(f"PRAGMA {self._statistics_schema()}.database_list")).all()
        return any(str(row[1]) == schema and not row[2] for row in rows)

    def _statistics_schema(self) -> str:
        """The quoted schema the mount's tables live in, as SQLite's own listing spells it."""
        quote = self._dialect.identifier_preparer.quote_identifier
        return quote(self.tables.entry.schema or "main")

    def _listing(self) -> str:
        listing = self.profile.statistics_listing
        assert listing is not None
        return listing.format(schema=self._statistics_schema())

    def _own_statements(self) -> dict[str, str]:
        """Each own table's ``ANALYZE`` statement as SQLite prints it, so a listed statement compares whole.

        The database can hold tables that are not the mount's, and
        the listing names every due table in the schema;
        comparing whole statements built with the dialect's own quoting
        acts on the mount's tables and nothing else, with no parsing.
        """
        quote = self._dialect.identifier_preparer.quote_identifier
        schema = self._statistics_schema()
        return {f"ANALYZE {schema}.{quote(table.name)}": table.name for table in self.tables.metadata.tables.values()}

    async def _has_index(self, conn: AsyncConnection, table: str) -> bool:
        cached = self._indexed.get(table)
        if cached is None:
            quote = self._dialect.identifier_preparer.quote_identifier
            rows = (await conn.exec_driver_sql(f"PRAGMA {self._statistics_schema()}.index_list({quote(table)})")).all()
            cached = self._indexed[table] = bool(rows)
        return cached

    def _fingerprint_statement(self) -> str:
        """The one statement that reads the statistics fingerprint, for the read and for naming it in an advisory."""
        return STATISTICS_FINGERPRINT.format(schema=self._statistics_schema())

    async def _fingerprint(self, conn: AsyncConnection) -> str:
        try:
            value = (await conn.exec_driver_sql(self._fingerprint_statement())).scalar()
        except OperationalError as exc:
            if "sqlite_stat1" not in str(exc):
                raise
            return ""
        return str(value or "")

    async def _reload_if_moved(self, conn: AsyncConnection) -> None:
        """Bring *conn*'s in-memory statistics back to the file's when the fingerprint moved, inside its lock.

        A later ``ANALYZE`` changes no schema, so an open connection
        never reloads the statistics on its own; ``ANALYZE`` of the
        schema table does, and is free under a write lock already held.
        A record with no fingerprint yet reloads too when the file holds
        statistics, since the connection may have been opened before them.
        """
        info = _record_of(conn).info
        fingerprint = await self._fingerprint(conn)
        recorded = info.get(STATISTICS_NAME, _FRESH)
        moved = fingerprint != "" if recorded is _FRESH else recorded != fingerprint
        if moved:
            await conn.exec_driver_sql(f"ANALYZE {self._statistics_schema()}.sqlite_schema")
        info[STATISTICS_NAME] = fingerprint

    def _replace_stale(self, dbapi_connection: Any, record: Any, _proxy: Any) -> None:
        """The checkout listener of a database in a file: replace a connection whose statistics moved.

        A lock-free read of the fingerprint, compared with the one the
        record recorded when the connection last loaded statistics;
        a stale or unknown connection is discarded through SQLAlchemy's
        own checkout pattern, ``DisconnectionError``, and the pool hands
        out a fresh one that loads the file's statistics with its first
        statement. A fresh record only records. A fingerprint read that
        fails leaves the connection in service and marks it unknown, so
        the next checkout replaces it; the checkout itself never fails
        here. Nothing is replaced before first touch has read whether
        the database is in memory, or when the step is off.
        """
        if self.in_memory is not False or not self.statistics_enabled:
            return
        recorded = record.info.get(STATISTICS_NAME, _FRESH)
        if recorded is None:
            raise DisconnectionError("the connection's planner statistics are unknown")
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(self._fingerprint_statement())
            row = cursor.fetchone()
            fingerprint = str((row[0] if row else None) or "")
        except sqlite3.Error as exc:
            if "sqlite_stat1" not in str(exc):
                record.info[STATISTICS_NAME] = None
                return
            fingerprint = ""
        finally:
            cursor.close()
        if recorded is not _FRESH and recorded != fingerprint:
            raise DisconnectionError("the file's planner statistics moved since this connection loaded them")
        record.info[STATISTICS_NAME] = fingerprint

    async def _analyze(self) -> None:
        """The analysis task: one pass at a time while a crossing was requested during the last."""
        while True:
            self._again = False
            await self._analysis_pass()
            if not self._again:
                return

    async def _analysis_pass(self) -> None:
        """One pass, its SQL in a task of its own, so a cancellation reaches the driver before it reaches SQLAlchemy.

        A cancellation alone does not stop a running statement: the
        driver's thread runs it to its end and holds the write lock
        meanwhile. Worse, SQLAlchemy treats a cancellation inside a
        statement as an exit, invalidates the connection, and the
        driver's graceful close then waits for that statement to end.
        So the transaction runs in an inner task this task never
        cancels. When this task is cancelled it interrupts the driver,
        every millisecond until the inner task ends (the first interrupt
        can land before the statement has started), then starts one
        statement there, and only then re-raises: SQLite keeps an
        interrupt that finds nothing running until a statement starts,
        and the last close's checkpoint would honour it and leave the
        log behind. The interrupted statement fails inside the inner task
        with the driver's own error, which rolls the pass back as any
        failure would, without holding an advisory. No awaiter forwards
        a second cancellation into this loop (:meth:`stop_analysis`
        shields its wait), so the loop always outlives the inner task.

        A close cut short by its caller replaces the pool under a running
        pass, and nothing else closes the one the pass returns to, so the
        pass disposes it once its last statement has run.
        """
        state = _AnalysisPass()
        inner = asyncio.create_task(self._analysis_transaction(state), name=f"{STATISTICS_NAME}-pass")
        try:
            await asyncio.shield(inner)
        except asyncio.CancelledError:
            state.interrupted = True
            while not inner.done():
                if state.driver is not None:
                    with suppress(sqlite3.Error, ValueError):
                        await state.driver.interrupt()
                await asyncio.sleep(0.001)
            if state.driver is not None:
                with suppress(sqlite3.Error, ValueError):
                    cursor = await state.driver.execute(STATISTICS_CLEAR)
                    await cursor.close()
            raise
        finally:
            if state.pool is not None and state.pool is not self.engine.sync_engine.pool:
                await greenlet_spawn(state.pool.dispose)

    async def _analysis_transaction(self, state: _AnalysisPass) -> None:
        """One analysis transaction: the lock once, a reload if the fingerprint moved, the listing, the due analyses.

        Passes serialize on the write lock across hosts and processes;
        the one that runs second finds the fingerprint moved, reloads,
        and its re-listing names nothing, so a crossing is analyzed once
        however many writers detected it. A driver failure rolls the
        pass back, leaves the table due and the connection's fingerprint
        unknown, and is held as an advisory for the next public verb,
        unless the owning task interrupted the pass on purpose.
        """
        statement = begin_statement(writer=True, tag=STATISTICS_NAME)
        pooled: PoolProxiedConnection | None = None
        try:
            async with self.session_factory() as session:
                state.pool = self.engine.sync_engine.pool
                conn = await session.connection(execution_options={"vfs_writer": True, BEGIN_TAG: STATISTICS_NAME})
                pooled = _record_of(conn)
                state.driver = pooled.dbapi_connection._connection  # ty: ignore[missing-union-attribute]
                await self._reload_if_moved(conn)
                statement = self._listing()
                listed = [str(row[0]) for row in (await conn.exec_driver_sql(statement)).all()]
                own = self._own_statements()
                for statement in listed:
                    table = own.get(statement)
                    if table is not None and await self._has_index(conn, table):
                        await conn.exec_driver_sql(statement)
                pooled.info[STATISTICS_NAME] = await self._fingerprint(conn)
                statement = "COMMIT"
                await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            if pooled is not None:
                pooled.info[STATISTICS_NAME] = None
            if state.interrupted:
                return
            failed = _failed_statement(exc, statement)
            detail = (
                f"a background planner-statistics pass after an earlier write failed at {failed!r}: "
                f"{driver_origin(exc)}; that write is committed, this call is unaffected, and the next crossing "
                "write retries the pass"
            )
            data = engine_error_data(self.profile, exc)
            self._advisories.append(
                classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail, data=data)
            )

    def _adopt(self, row: Any) -> ResultError | None:
        """Verify the meta row and adopt its identities; a refusal names the mismatch.

        A stored embedding space of another width than a **native**
        column refuses outright: the column physically cannot hold the
        configured vectors, and the fix is DDL, out of every verb's
        reach. A stored *model* mismatch is not refused here — the
        vector leg declines it per call and ``rebuild`` migrates.
        """
        stored = (
            (row.embedding_model, row.embedding_dimension)
            if row.embedding_model is not None and row.embedding_dimension is not None
            else None
        )
        native = self.native_embedding
        if stored is not None and native is not None and stored[1] != native.dimension:
            return classified(
                ErrorKind.invalid,
                detail=(
                    f"the mount's native vector column is {native.dimension} wide but its stored embeddings "
                    f"are {stored[0]!r} at {stored[1]}; re-provision the mount or restore the matching embedder"
                ),
            )
        self._stored_trash_days = int(row.trash_days)
        self._stored_history_days = int(row.history_days)
        self.mount_identity = row.mount_identity
        self._mint = VidMint(row.mount_identity)
        self.embedding_identity = stored
        return None


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------


def _record_of(conn: AsyncConnection) -> PoolProxiedConnection:
    """The pooled connection behind *conn*, whose ``info`` records the statistics it plans from."""
    sync_connection = conn.sync_connection
    assert sync_connection is not None
    return sync_connection.connection


def _failed_statement(exc: BaseException, fallback: str) -> str:
    """The SQL that failed, from SQLAlchemy's own record of it when the error carries one, else *fallback*.

    A statement error names the statement it ran, rewritten or not, so an
    advisory never names a statement vfs did not issue; an ``OSError`` has
    no such record and the caller's last-known statement stands in.
    """
    statement = getattr(exc, "statement", None)
    return fallback if statement is None else str(statement)


def _dotted(version: tuple[int, ...]) -> str:
    """A version tuple as its dotted spelling, ``(14, 11)`` as ``14.11``."""
    return ".".join(str(part) for part in version)


def _version_tuple(raw: str) -> tuple[int, ...]:
    """A version string's numeric components: ``"0.8.1"`` and sqlite-vec's ``"v0.1.6"`` both parse."""
    return tuple(int(part) for part in raw.lstrip("v").split(".") if part.isdigit())


def _name_background_statement(
    conn: Connection, _cursor: object, statement: str, parameters: Any, _context: object, _many: bool
) -> tuple[str, Any]:
    """*statement*, closed by the background rights writer's name when its connection carries that tag."""
    if conn.get_execution_options().get(BEGIN_TAG) == RIGHTS_MATERIALIZATION_NAME:
        return f"{statement} /* {RIGHTS_MATERIALIZATION_NAME} */", parameters
    return statement, parameters
