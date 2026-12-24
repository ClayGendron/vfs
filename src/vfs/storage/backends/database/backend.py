"""``DatabaseStorage`` — the portable SQL backend (reads, glob, mutation core).

Runs on any SQLAlchemy URL: SQLite and Postgres carry tuned policy, any other dialect the generic floor.
Point reads with projection push-down and glob's batched pattern fan are
in ``reads.py``, and the ``parent_id`` and subtree listings, whole or a
page at a time, in ``listings.py``, both on the descent ladder of
``descent.py``; grep's indexed pipeline in ``grep.py``; write, edit and
mkdir batches, each planned and executed as one transaction, in
``writes.py``; move and copy in ``topology.py`` and delete, restore and
destroy in ``trash.py``, over the kit in ``serialized.py``; and
``mkedge``/``rmedge``, over the table of the fs mirror, in ``edges.py``.

    storage = DatabaseStorage(url="sqlite+aiosqlite:///vfs.sqlite")

A storage builds and owns its engine, and ``close()`` disposes it. First touch runs at the
first routed op or at ``first_touch``, on the caller's loop. A closed storage refuses every
verb until its host calls ``first_touch``. Each protocol method runs in one
session under retry: a retryable outcome restarts it from its first read, and a driver failure
that escapes retry returns a classified answer, never an exception. A commit whose outcome
is unknown is never run again: it answers ``vfs.unavailable.in_doubt``, and the caller reads first.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal, TypeVar, assert_never, cast

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from vfs.authority import Authority
from vfs.deadline import WALL_TIME_BUDGET
from vfs.models import Change, EdgeChange, Entry, EntryRow, GrepHit
from vfs.offload import offload_pool
from vfs.ops import TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT, VERB_RUNGS
from vfs.paths import HOME_ROOT, TMP_ROOT, TRASH_ROOT, Path, address_of
from vfs.pattern_matching import PatternError, ScopeChannel, folds
from vfs.rendering.registry import RendererRegistry
from vfs.rendering.seam import RenderLimits
from vfs.results import (
    ANSWERS,
    A,
    ErrorKind,
    Grants,
    Graph,
    Outcome,
    Ranking,
    ResultError,
    RetentionReport,
    Rows,
    Rungs,
    Versions,
    classified,
    refused,
)
from vfs.results.grants import RelabelReport
from vfs.storage.backends.database.acceptance import accept_body_row
from vfs.storage.backends.database.addressing import addressed_by
from vfs.storage.backends.database.authorized import fenced, opening, remember
from vfs.storage.backends.database.caller_rights import names_caller_fields, stamped, view_for
from vfs.storage.backends.database.commits import CommitInDoubt, commit
from vfs.storage.backends.database.descent import ROOT, outside_tmp
from vfs.storage.backends.database.dialects import (
    StaleSnapshot,
    op_execution_options,
    topology_execution_options,
    write_execution_options,
)
from vfs.storage.backends.database.drivers import declared_traits, record_place_of
from vfs.storage.backends.database.edges import mkedge_rows, rmedge_rows
from vfs.storage.backends.database.embed import (
    EMBED_CONCURRENCY,
    EMBED_TIMEOUT_SECONDS,
    embed_query_cached,
    vector_leg_for,
)
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.fresh import derive_entries
from vfs.storage.backends.database.grep import grep_rows
from vfs.storage.backends.database.history import version_rows
from vfs.storage.backends.database.homes import (
    HomeNotReadyError,
    WantedHome,
    home_wanted,
    make_home,
    require_home,
)
from vfs.storage.backends.database.integrity import BodyCheck
from vfs.storage.backends.database.judgements import (
    accept_body_prelude,
    admit_op,
    destroy_prelude,
    judge_chmod,
    judge_copy,
    judge_delete,
    judge_destroy,
    judge_edit,
    judge_mkdir,
    judge_mkedge,
    judge_move,
    judge_restore,
    judge_rmedge,
    judge_write,
    restore_prelude,
    transfer_prelude,
    write_prelude,
)
from vfs.storage.backends.database.keyset import page_refused
from vfs.storage.backends.database.labels import Relabel, Relabeller
from vfs.storage.backends.database.listings import ls_rows, tree_rows
from vfs.storage.backends.database.maintenance import (
    MaintenanceContext,
    heartbeat_index_lease,
    lease_lost_result,
    rebuild,
    refresh,
)
from vfs.storage.backends.database.modes import chmod_rows
from vfs.storage.backends.database.point_reads import read_rows, stat_rows
from vfs.storage.backends.database.reads import admit_scope, effective_columns, glob_rows
from vfs.storage.backends.database.replays import KeyedCall, ReplayStore, checked_replay_hours
from vfs.storage.backends.database.retention import checked_trash_days, meta_row_missing, run_retention
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.backends.database.rights import (
    RightsCache,
    Visibility,
    WriteGate,
    add_member_rows,
    grant_rows,
    remove_member_rows,
    resolve_authority,
    revoke_rows,
    set_posture,
    unauthenticated_refusals,
)
from vfs.storage.backends.database.rights_reads import held, listed_grants, open_posture_rows, rungs_at_paths
from vfs.storage.backends.database.scoped_gate import ScopedGate, scoped_gate, scoped_refusals
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.search import VectorLeg, search_rows
from vfs.storage.backends.database.session_changes import (
    beneath_page,
    end_chunk,
    find_rows,
    page_of,
    page_statement,
    recorded,
    set_members,
)
from vfs.storage.backends.database.session_folders import claim_folder, folder_life, folder_state
from vfs.storage.backends.database.tool_entries import mark_tools, read_stored_tools, tool_entries, tool_refusals
from vfs.storage.backends.database.topology import transfer_rows
from vfs.storage.backends.database.trash import (
    DestroyPlan,
    RestorePlan,
    delete_by_life,
    delete_rows,
    destroy_rows,
    purge_slice,
    restore_rows,
)
from vfs.storage.backends.database.trash_history import DEFAULT_HISTORY_DAYS, checked_history_days
from vfs.storage.backends.database.traverse import GraphRequest, Site, traverse_rows
from vfs.storage.backends.database.version_reads import read_version_rows
from vfs.storage.backends.database.writes import append_rows, edit_rows, measured_entries, mkdir_rows, write_rows
from vfs.storage.calls import (
    ChangingCall,
    CopyCall,
    DeleteCall,
    EditCall,
    GrantCall,
    KeyedStorageCall,
    MkdirCall,
    MkedgeCall,
    MoveCall,
    RestoreCall,
    RevokeCall,
    RmedgeCall,
    WriteCall,
)
from vfs.storage.protocol import HOLDS, RUNGS_AT, storage_ops, targets_of
from vfs.storage.ranking import Ranker
from vfs.storage.request_keys import plain
from vfs.storage.session_changes import CHANGES_PAGE, CHANGES_PAGE_MAX, VersionReadTarget

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence

    from sqlalchemy.engine import URL, CursorResult
    from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

    from vfs.embedding import EmbeddingProvider
    from vfs.models import Edge
    from vfs.models.vector import NativeEmbeddingConfig
    from vfs.ops import ByteRange, CaseMode, GrepOutputMode, Needs, Op, Rung
    from vfs.paths import ObjectKind
    from vfs.results import Maintenance
    from vfs.storage import FolderLeft, RecordPlace, ResolvedPair, StoredTool, ToolText
    from vfs.storage.backends.database.rights import Resolution
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.storage.session_changes import Beneath, ChangeCursor, ChangePage, EntryNow, Filing, PathNow
    from vfs.vid import Vid

    # One transaction's body: the session in, its verb's answer out.
    Body = Callable[[AsyncSession], Awaitable[A]]

T = TypeVar("T")

_SYSTEM = Authority.system()


class _Unsealed:
    """The answer of a folder's make that found no posture at ``/tmp`` and wrote nothing."""


_UNSEALED: Final = _Unsealed()

QUERY_VECTOR_CACHE = 256
"""Embedded queries remembered per mount — a re-asked question costs no provider call."""


class DatabaseStorage:
    """One mount's portable database backend over SQLAlchemy Core.

    ``url`` is a string or a SQLAlchemy ``URL``. Any dialect but SQLite and Postgres is served the generic floor,
    is withheld ``search``, and logs one ``WARNING`` on the ``vfs.storage.backends.database.engine`` logger.

    *posture* is what everyone holds at the root of a freshly provisioned mount — ``open``, ``shared`` or
    ``private``. It is planted once, at first touch: a mount that already exists keeps its stored posture,
    and only the ``set_posture`` verb changes it.

    *trash_days* is the trash retention window in days (90 by default) seeded at first touch. *history_days* is the
    trash history lifetime in days (365 by default, and never shorter than *trash_days*) seeded at first touch. Every
    committed delete, replacing move, restore, destroy, and retention expiry writes its caller once and one row per
    acted-on file into ``vfs_trash_history`` and its two child tables, removed in bounded slices after that lifetime.
    An existing mount keeps its stored values across every process. A constructor passing a different value logs one
    ``WARNING`` on the ``vfs.storage.backends.database.engine`` logger and obeys the stored period. Call
    :meth:`set_trash_days` or :meth:`set_history_days` to change the stored periods afterward.

    *engine_arguments* go to SQLAlchemy's ``create_async_engine`` beside the URL: the pool's class and size,
    ``pool_pre_ping``, ``connect_args``. A ``ValueError`` refuses, before any connection, autocommit, ``creator``, a
    changed value VFS requires, another storage's ``pool``, and on SQLite ``async_creator`` and in memory another pool.

    On SQLite a cancelled caller waits while its call ends the statement in flight, or its wait for a connection, and
    is rolled back. A cancelled write changes nothing unless its commit had begun. One writer holds the file at a
    time: a write behind another writer's lock waits five seconds a try for four tries, so beside a long writer, such
    as a 10,000-file batch, it can give up after about twenty seconds, change nothing, and return a retryable
    ``conflict``, which succeeds once that writer has committed.

    Sending a call twice: on SQLite and Postgres the storage keeps the answer to a call sent with a ``request_key``
    in the transaction of its change, for ``replay_hours`` hours, 24 by default. The same call sent again with the
    same key, by the same caller, gets that answer back with one ``vfs.replayed`` record and changes nothing. A call
    that was refused keeps nothing, and sent again it is judged afresh. A key sent with other arguments is refused
    ``invalid``. The anonymous caller cannot send a key; the system actor and every named caller each have their
    own. A revoke does not withdraw a caller's kept answer. A second send of a key while the first still runs
    answers a retryable ``conflict``, and a later send gets the first answer once the first has committed: the
    answer is the same on both engines and the wait is not, at most one second, once, on Postgres, and the one
    writer lock's wait on SQLite, up to about twenty seconds. ``replay_hours=0`` keeps nothing and declares no
    ``replay`` trait. A commit answered in doubt is settled by sending the call again with its key. The retention
    pass, run by a ``destroy`` of the trash's head or automatically during ``rebuild``, gives back the space of
    expired answers. An answer is kept only when every value in its extras and its errors' ``data`` is a ``dict`` with
    ``str`` keys, a ``list``, a ``str``, an ``int``, a ``float``, a ``bool``, ``None`` or a ``datetime``; a ``str`` or
    ``int`` subclass is kept as its plain value, so a subclass that adds an extra knows what is kept.

    What a session changes is recorded. A changing call handed a ``filing`` writes one row for each entry it changed
    into ``vfs_session_changes``, in the transaction of the change, so a change and its record commit together or not
    at all. Before its body the call confirms that the session still stands: a change of a session that is no longer
    stored is refused ``vfs.not_found`` and changes nothing, and so is one whose session is removed while it runs. A
    call with no ``filing`` writes no row and sends no statement to that table. The storage declares the record as the
    trait ``session_changes``, and :meth:`end_session_changes` removes a session's rows when the session ends.
    """

    def __init__(
        self,
        *,
        url: str | URL,
        engine_arguments: Mapping[str, Any] | None = None,
        schema: str | None = None,
        name: str = "database",
        description: str | None = None,
        trash_days: int = 90,
        history_days: int = DEFAULT_HISTORY_DAYS,
        replay_hours: int = 24,
        grep_wall_seconds: float = WALL_TIME_BUDGET,
        search_wall_seconds: float = WALL_TIME_BUDGET,
        glob_wall_seconds: float = WALL_TIME_BUDGET,
        embedder: EmbeddingProvider | None = None,
        native_embedding: NativeEmbeddingConfig | None = None,
        embed_concurrency: int = EMBED_CONCURRENCY,
        embed_timeout_seconds: float = EMBED_TIMEOUT_SECONDS,
        ranker: Ranker | None = None,
        renderers: RendererRegistry | None = None,
        render_limits: RenderLimits | None = None,
        posture: Posture = "read_write",
    ) -> None:
        days = checked_trash_days(trash_days)
        history = checked_history_days(history_days)
        hours = checked_replay_hours(replay_hours)
        walls = {"grep": grep_wall_seconds, "search": search_wall_seconds, "glob": glob_wall_seconds}
        for verb, seconds in walls.items():
            if seconds <= 0:
                raise ValueError(f"{verb}_wall_seconds must be positive, got {seconds}")
        if embed_concurrency < 1:
            raise ValueError(f"embed_concurrency must be at least 1, got {embed_concurrency}")
        if embed_timeout_seconds <= 0:
            raise ValueError(f"embed_timeout_seconds must be positive, got {embed_timeout_seconds}")
        self._host = EngineHost(
            url=url,
            engine_arguments=engine_arguments,
            schema=schema,
            embedder=embedder,
            native_embedding=native_embedding,
            posture=posture,
            trash_days=days,
            history_days=history,
        )
        # Resolved authorities, one per subject set, revalidated by their stamps and the relabels in flight.
        self._rights = RightsCache()
        self._replays = ReplayStore(self._host, hours)
        self._embed_concurrency = embed_concurrency
        self._embed_timeout = embed_timeout_seconds
        self._ranker = ranker if ranker is not None else Ranker()
        # The per-format renderers a bytes entry's text comes from, probed once here.
        self._renderers = renderers if renderers is not None else RendererRegistry.bundled()
        self._render_limits = render_limits if render_limits is not None else RenderLimits()
        # The last queries' vectors, keyed by space: a re-asked question costs no provider call.
        self._query_vectors: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self._grep_wall_seconds = grep_wall_seconds
        self._search_wall_seconds = search_wall_seconds
        self._glob_wall_seconds = glob_wall_seconds
        self.name = name
        self.description = description or (f"Database storage ({schema})" if schema else "Database storage")

    @property
    def engine(self) -> AsyncEngine:
        """The engine this storage built and owns, for listeners alone.

        Put a ``do_connect`` hook or a tracing listener on ``engine.sync_engine``. Open no connection and no session
        on it. On an in-memory storage, one opened beside a call costs the database. ``close()`` disposes the engine.
        """
        return self._host.engine

    @property
    def record_place(self) -> RecordPlace | None:
        """Where a file system whose root is this storage keeps its records: this storage's own database.

        It is read once, when the file system is made, and does no I/O. On a
        SQLite file the place is the same file, labelled by its path, and the
        kernel's own tables, which this storage never reads or writes, sit
        beside the mount's. On Postgres it is the same database and schema,
        labelled by the schema's name. The kernel reaches either through an
        engine of its own, built from this storage's URL and its
        ``engine_arguments`` without ``pool``, so a listener on ``engine`` does
        not reach it. A database in memory names a second one in memory, whose
        records end with the process. The generic floor, and a ``file::memory:``
        or ``memdb`` URI that SQLAlchemy reads as a file, name none. The URL is SQLAlchemy's
        ``URL``, which masks its password when it is printed.
        """
        return record_place_of(self._host.engine.url, self._host.engine_arguments, self._host.tables.entry.schema)

    @property
    def mount_identity(self) -> str | None:
        """The durable mount identity, known after first touch."""
        return self._host.mount_identity

    @property
    def embedder(self) -> EmbeddingProvider | None:
        """The configured embedding provider; ``None`` serves search lexical-only."""
        return self._host.embedder

    @property
    def ranker(self) -> Ranker:
        """The mount's ranking declaration: its fusion and its chunk aggregate.

        Settable: fusion and aggregation are query-time choices over the
        same index, so a mount may be re-ranked without a rebuild.
        """
        return self._ranker

    @ranker.setter
    def ranker(self, ranker: Ranker) -> None:
        self._ranker = ranker

    @property
    def renderers(self) -> RendererRegistry:
        """The renderers a bytes entry's text comes from, by media type."""
        return self._renderers

    def capabilities(self) -> frozenset[Op]:
        """The method surface, minus what this mount cannot vouch for.

        An unknown dialect serves the core verbs on the generic floor
        and withholds ``search`` (which needs a cosine distance in the
        engine) and ``accept_body`` (which needs a declared byte-slice
        capability to read raw stored bytes without transcoding).
        """
        withheld: set[Op] = set()
        if self._host.profile.vector_distance == "none":
            withheld.add("search")
        if self._host.profile.body_slice is None:
            withheld.add("accept_body")
        return storage_ops(self) - withheld

    def traits(self) -> Mapping[str, str]:
        return declared_traits(self._host, keeps_replays=self._replays.keeps)

    # -------------------------------------------------------------------
    # Read family
    # -------------------------------------------------------------------

    async def read(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
        verify: bool = True,
        range: ByteRange | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        if version is not None:
            if paths is not None or range is not None or path is None:
                return refused("read", classified(ErrorKind.invalid, detail="read version takes one path and no range"))
            target = VersionReadTarget(path, version, columns, verify=verify)
            return await self.read_versions(targets=[target], authority=authority)
        targets, host, check = targets_of(path, paths), self._host, BodyCheck(offload_pool(), salvage=not verify)
        return await self._viewed(
            "read",
            authority,
            [str(t) for t in targets],
            lambda session, view: read_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                targets,
                columns,
                view,
                mint=host.mint,
                check=check,
                span=range,
            ),
            Rows[EntryRow],
        )

    async def read_versions(
        self,
        *,
        targets: Sequence[VersionReadTarget],
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        """Each target's entry as it was at the version named, read as *authority*; a rewind reads bodies by it.

        Every target is judged as ``read`` judges its path, and a
        version the mount no longer holds is that target's error.
        """
        host, check = self._host, BodyCheck(offload_pool())
        return await self._viewed(
            "read",
            authority,
            [str(t.path) for t in targets],
            lambda session, view: read_version_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                targets,
                view,
                mint=host.mint,
                check=check,
            ),
            Rows[EntryRow],
        )

    async def stat(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        targets, host = targets_of(path, paths), self._host
        return await self._viewed(
            "stat",
            authority,
            [str(t) for t in targets],
            lambda session, view: stat_rows(
                session, host.tables, host.profile, host.membership_budget, targets, columns, view, mint=host.mint
            ),
            Rows[EntryRow],
            stamps=names_caller_fields(columns),
        )

    async def versions(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> Versions:
        targets, host, is_batch = targets_of(path, paths), self._host, paths is not None
        return await self._viewed(
            "versions",
            authority,
            [str(t) for t in targets],
            lambda session, view: version_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                targets,
                is_batch=is_batch,
                after=after,
                limit=limit,
                view=view,
                mint=host.mint,
            ),
            Versions,
        )

    async def ls(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        targets = targets_of(path, paths, default=ROOT)
        if (unpaged := page_refused("ls", targets, after=after, limit=limit)) is not None:
            return unpaged
        host = self._host
        return await self._viewed(
            "ls",
            authority,
            [str(t) for t in targets],
            lambda session, view: ls_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                targets,
                columns,
                view,
                after=after,
                limit=limit,
                mint=host.mint,
            ),
            Rows[EntryRow],
            stamps=names_caller_fields(columns),
        )

    async def tree(
        self,
        *,
        path: Path,
        max_depth: int | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        if (unpaged := page_refused("tree", [path], after=after, limit=limit, max_depth=max_depth)) is not None:
            return unpaged
        host = self._host
        return await self._viewed(
            "tree",
            authority,
            [str(path)],
            lambda session, view: tree_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                path,
                max_depth,
                columns,
                view,
                after=after,
                limit=limit,
                mint=host.mint,
            ),
            Rows[EntryRow],
        )

    # -------------------------------------------------------------------
    # Traversal family
    # -------------------------------------------------------------------

    async def traverse(
        self,
        *,
        method: str,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Graph:
        """The frontier walk from the seeds under the caller's view; see ``traverse.py``.

        The type lists are bound beside the frontier in every hop statement,
        so together they may not exceed half the membership budget.
        """
        for name, value in (("depth", depth), ("limit", limit)):
            if value is not None and value < 1:
                return refused("traverse", classified(ErrorKind.invalid, detail=f"{name} must be >= 1, got {value}"))
        host = self._host
        if len(edge_types) + len(edge_types_not) > host.membership_budget // 2:
            detail = (
                f"traverse names {len(edge_types) + len(edge_types_not)} edge types; "
                f"at most {host.membership_budget // 2}"
            )
            return refused("traverse", classified(ErrorKind.invalid, detail=detail))
        seeds = targets_of(path, paths)
        request = GraphRequest(
            method,
            depth,
            tuple(edge_types),
            tuple(edge_types_not),
            minimal,
            limit,
            effective_columns(columns, content=False),
        )
        return await self._viewed(
            "traverse",
            authority,
            [str(seed) for seed in seeds],
            lambda session, view: traverse_rows(
                session, Site(host.tables, host.profile, host.membership_budget, host.mint), request, seeds, view
            ),
            Graph,
        )

    # -------------------------------------------------------------------
    # Pattern search
    # -------------------------------------------------------------------

    async def glob(
        self,
        *,
        patterns: tuple[str, ...],
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        if (unpaged := page_refused("glob", [], after=after, limit=limit, max_count=max_count)) is not None:
            return unpaged
        try:
            admitted = admit_scope(scope, "pattern")
        except PatternError as exc:
            return refused("glob", classified(ErrorKind.invalid, detail=str(exc)))
        host = self._host
        # Smart case reads the caller's own text: the patterns and the scope's arms, never its roots.
        fold = folds(case_mode, "".join((*patterns, *(() if scope is None else scope.arms))))
        anonymous = self._named(authority).is_anonymous
        gate = scoped_gate(anonymous, patterns, admitted, self._glob_wall_seconds, fold=fold)
        return await self._viewed(
            "glob",
            authority,
            addressed_by(patterns, fold=fold) if gate is None else (),
            lambda session, view: glob_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                offload_pool(),
                patterns=patterns,
                globs_not=globs_not,
                ext=ext,
                ext_not=ext_not,
                kind=kind,
                max_count=max_count,
                after=after,
                limit=limit,
                columns=columns,
                wall_seconds=self._glob_wall_seconds,
                view=view,
                scope=admitted,
                mint=host.mint,
                fold=fold,
            ),
            Rows[EntryRow],
            scoped=gate,
        )

    async def grep(
        self,
        *,
        pattern: str,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Rows[GrepHit]:
        try:
            admitted = admit_scope(scope, "globs")
        except PatternError as exc:
            return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))
        host = self._host
        gate = scoped_gate(self._named(authority).is_anonymous, globs, admitted, self._grep_wall_seconds)
        return await self._viewed(
            "grep",
            authority,
            addressed_by(globs) if gate is None else (),
            lambda session, view: grep_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                offload_pool(),
                view=view,
                kept_out=self._kept_out(authority),
                pattern=pattern,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                case_mode=case_mode,
                fixed_strings=fixed_strings,
                word_regexp=word_regexp,
                invert_match=invert_match,
                before_context=before_context,
                after_context=after_context,
                output_mode=output_mode,
                max_count=max_count,
                allow_scan=allow_scan,
                columns=columns,
                wall_seconds=self._grep_wall_seconds,
                scope=admitted,
                mint=host.mint,
            ),
            Rows[GrepHit],
            scoped=gate,
        )

    # -------------------------------------------------------------------
    # Ranked search
    # -------------------------------------------------------------------

    async def search(
        self,
        *,
        query: str,
        limit: int = 10,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Ranking:
        try:
            admitted = admit_scope(scope, "globs")
        except PatternError as exc:
            return refused("search", classified(ErrorKind.invalid, detail=str(exc)))
        if (refusal := await self._host.ensure_ready()) is not None:
            return refused("search", refusal)
        scoped = bool(ext or ext_not or globs or globs_not or scope)
        vector, records = await self._vector_leg_for(query, scoped=scoped)
        host = self._host
        gate = scoped_gate(self._named(authority).is_anonymous, globs, admitted, self._search_wall_seconds)
        return await self._viewed(
            "search",
            authority,
            addressed_by(globs) if gate is None else (),
            lambda session, view: search_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                offload_pool(),
                view=view,
                query=query,
                limit=limit,
                ext=ext,
                ext_not=ext_not,
                globs=globs,
                globs_not=globs_not,
                columns=columns,
                wall_seconds=self._search_wall_seconds,
                dialect_name=self._host.profile.name,
                vector=vector,
                ranker=self._ranker,
                records=records,
                scope=admitted,
                index_bounds=outside_tmp(host.tables.entry, host.profile, keeps_folders=host.keeps_folders),
                mint=self._host.mint,
            ),
            Ranking,
            scoped=gate,
        )

    async def _vector_leg_for(self, query: str, *, scoped: bool) -> tuple[VectorLeg | None, list[ResultError]]:
        return await vector_leg_for(self._host, self._embed_query, query, scoped=scoped)

    async def _embed_query(self, provider: EmbeddingProvider, query: str) -> list[float]:
        return await embed_query_cached(
            self._query_vectors, provider, query, wall_seconds=self._search_wall_seconds, limit=QUERY_VECTOR_CACHE
        )

    # -------------------------------------------------------------------
    # Mutation core — write / edit / mkdir and the topology verbs
    # -------------------------------------------------------------------

    async def write(
        self,
        *,
        entries: list[Entry],
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        host, check = self._host, BodyCheck(offload_pool())
        unkeyed = None if request_key is None else self._replays.refusal("write", request_key, authority, Rows[Change])
        if unkeyed is not None:
            return unkeyed
        entries, refusals = await measured_entries(entries, offload_pool())
        if refusals:
            return refused("write", *refusals)
        prelude_refusals, needs = write_prelude(
            entries=entries, if_vids=if_vids, if_absent=if_absent, append=append, parents=parents
        )
        if prelude_refusals:
            return refused("write", *prelude_refusals)
        required = if_vids or {}
        who = self._named(authority)
        keyed = await self._prepare_keyed(
            WriteCall(entries=entries, if_vids=if_vids, if_absent=if_absent, append=append, parents=parents),
            request_key,
            authority,
            Rows[Change],
        )
        assert not isinstance(keyed, Rows), "a write's key was refused before its entries were measured"
        wanted = home_wanted(host.keeps_homes, who, [entry.path for entry in entries])
        # An append's text is known only under its lock; any other's is derived here, with no transaction open.
        derived = {} if append else await derive_entries(host.profile, entries)

        async def run(session: AsyncSession) -> Rows[Change]:
            await require_home(session, host, wanted)
            judged = await judge_write(
                session,
                host,
                self._gate,
                who,
                entries=entries,
                if_vids=if_vids,
                if_absent=if_absent,
                append=append,
                parents=parents,
            )
            if judged.refusals:
                return refused("write", *judged.refusals)
            if append:
                (tail,) = entries
                return await append_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    entry=tail,
                    expected=required.get(tail.path),
                    parents=parents,
                    authority=who,
                    executor=offload_pool(),
                    primary=needs.primary,
                    mint=host.mint,
                    check=check,
                )
            return await write_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                entries=entries,
                overwrite=not if_absent,
                parents=parents,
                authority=who,
                if_vids=if_vids,
                mint=host.mint,
                derived=derived,
            )

        if append:
            return await self._homed("write", wanted, lambda: self._execute_locked_write("write", run, keyed, filing))
        return await self._homed(
            "write", wanted, lambda: self._execute_file_write("write", run, keyed, Rows[Change], filing)
        )

    async def chmod(
        self,
        *,
        executable: bool,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        targets = targets_of(path, paths)
        host = self._host
        who = self._named(authority)

        async def gate(session: AsyncSession) -> list[ResultError]:
            judged = await judge_chmod(session, host, self._gate, who, executable=executable, path=path, paths=paths)
            return list(judged.refusals)

        # The rows are locked and then read, so the reads must see what a rival committed while the lock waited.
        return await self._execute_locked_write(
            "chmod",
            lambda session: chmod_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                targets=targets,
                executable=executable,
                gate=gate,
                mint=host.mint,
            ),
            filing=filing,
        )

    async def edit(
        self,
        *,
        edits: list[EditOperation],
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        targets = targets_of(path, paths)
        host, check = self._host, BodyCheck(offload_pool())
        who = self._named(authority)
        keyed = await self._prepare_keyed(
            EditCall(edits=edits, path=path, paths=paths, if_vids=if_vids), request_key, authority, Rows[Change]
        )
        if isinstance(keyed, Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[Change]:
            judged = await judge_edit(
                session, host, self._gate, who, edits=edits, path=path, paths=paths, if_vids=if_vids
            )
            if judged.refusals:
                return refused("edit", *judged.refusals)
            return await edit_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                edits=edits,
                targets=targets,
                authority=who,
                executor=offload_pool(),
                if_vids=if_vids,
                mint=host.mint,
                check=check,
            )

        if len(targets) == 1:
            return await self._execute_locked_write("edit", run, keyed, filing)
        return await self._execute_file_write("edit", run, keyed, Rows[Change], filing)

    async def delete(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        cascade: bool = True,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        """Soft-delete targets and record caller and claimed roots in trash history (kept for ``history_days``)."""
        targets = targets_of(path, paths)
        who = self._named(authority)
        keyed = await self._prepare_keyed(
            DeleteCall(path=path, paths=paths, cascade=cascade, if_vids=if_vids),
            request_key,
            authority,
            Rows[Change],
        )
        if isinstance(keyed, Rows):
            return keyed

        async def gate(session: AsyncSession) -> list[ResultError]:
            judged = await judge_delete(
                session, self._host, self._gate, who, path=path, paths=paths, cascade=cascade, if_vids=if_vids
            )
            return list(judged.refusals)

        return await self._execute_topology(
            "delete",
            lambda session: delete_rows(
                session,
                self._host.tables,
                self._host.profile,
                self._host.parameter_budget,
                self._host.membership_budget,
                targets=targets,
                cascade=cascade,
                authority=who,
                gate=gate,
                if_vids=if_vids,
                mint=self._host.mint,
            ),
            keyed,
            filing,
        )

    async def restore(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        to: Path | None = None,
        parents: bool = False,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        """Restore deleted entries and record the caller and restored rows in trash history for ``history_days``."""
        if prelude_refusals := restore_prelude(path=path, paths=paths, to=to):
            return refused("restore", *prelude_refusals)
        who = self._named(authority)
        keyed = await self._prepare_keyed(
            RestoreCall(path=path, paths=paths, to=to, parents=parents, if_vids=if_vids),
            request_key,
            authority,
            Rows[Change],
        )
        if isinstance(keyed, Rows):
            return keyed
        wanted = home_wanted(self._host.keeps_homes, who, [str(to)] if to is not None else targets_of(path, paths))

        async def judge(session: AsyncSession) -> tuple[tuple[ResultError, ...], RestorePlan | None]:
            await require_home(session, self._host, wanted)
            judged = await judge_restore(
                session,
                self._host,
                self._gate,
                who,
                path=path,
                paths=paths,
                to=to,
                parents=parents,
                if_vids=if_vids,
            )
            return judged.refusals, judged.plan

        return await self._homed(
            "restore",
            wanted,
            lambda: self._execute_topology(
                "restore",
                lambda session: restore_rows(
                    session,
                    self._host.tables,
                    self._host.profile,
                    self._host.parameter_budget,
                    self._host.membership_budget,
                    judge=judge,
                    mint=self._host.mint,
                    keeps_folders=self._host.keeps_folders,
                ),
                keyed,
                filing,
            ),
        )

    async def destroy(
        self,
        *,
        path: Path,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        """Destroy a trashed root or run retention, recording changes in trash history (kept for ``history_days``)."""
        if prelude_refusals := destroy_prelude(path=path):
            return refused("destroy", *prelude_refusals)
        who = self._named(authority)
        if path != TRASH_ROOT:

            async def judge(session: AsyncSession) -> tuple[tuple[ResultError, ...], DestroyPlan | None]:
                judged = await judge_destroy(session, self._host, self._gate, who, path=path)
                return judged.refusals, judged.plan

            return (
                await self._execute_topology(
                    "destroy",
                    lambda session: destroy_rows(
                        session,
                        self._host.tables,
                        self._host.profile,
                        self._host.membership_budget,
                        path=path,
                        authority=who,
                        judge=judge,
                        mint=self._host.mint,
                    ),
                    filing=filing,
                )
            )._drop_overlong()
        if (refusal := await self._host.ensure_ready()) is not None:
            return refused("destroy", refusal)

        async def gate(session: AsyncSession) -> list[ResultError]:
            resolved = await self._gate(session, who, VERB_RUNGS["destroy"])
            return [resolved] if isinstance(resolved, ResultError) else []

        top_options = topology_execution_options(self._host.profile)
        outcome = await run_retention(
            lambda fn: self._mutate("destroy", fenced(fn, self._host), top_options, Rows[Change]),
            self._host.tables,
            self._host.profile,
            self._host.membership_budget,
            authority=who,
            gate=gate,
            mint=self._host.mint,
            instant=datetime.now(UTC),
            path=path,
            kept=self._host.kept_apart,
        )
        result = self._host.take_advisories(outcome.result)
        # The retention pass at the trash's head also gives back the space of expired kept answers,
        # each chunk an internal commit of its own, as :meth:`_execute_maintenance` makes one.
        options = op_execution_options(self._host.profile, writer=True)
        reclaimed = await self._replays.reclaim(result, lambda op, fn: self._mutate(op, fn, options, Rows[Change]))
        return reclaimed._drop_overlong()

    async def accept_body(
        self, *, path: Path, authority: Authority | None = None, filing: Filing | None = None
    ) -> Rows[Change]:
        if refusals := accept_body_prelude(authority, self._host):
            return refused("accept_body", *refusals)
        options = topology_execution_options(self._host.profile)
        return await accept_body_row(
            self._host,
            path,
            run_read=lambda fn: self._rows("accept_body", fn),
            run_commit=lambda fn: self._mutate(
                "accept_body",
                recorded(fn, filing, op="accept_body", answer=Rows[Change], host=self._host),
                options,
                Rows[Change],
            ),
        )

    async def mkdir(
        self,
        *,
        path: Path,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        host = self._host
        who = self._named(authority)
        keyed = await self._prepare_keyed(
            MkdirCall(path=path, parents=parents, exist_ok=exist_ok), request_key, authority, Rows[Change]
        )
        if isinstance(keyed, Rows):
            return keyed
        wanted = home_wanted(host.keeps_homes, who, [path], itself=True)

        async def run(session: AsyncSession) -> Rows[Change]:
            if wanted is None or not wanted.itself:
                await require_home(session, host, wanted)
            elif (made := await make_home(session, host, wanted)) is not None:
                return made
            judged = await judge_mkdir(session, host, self._gate, who, path=path, parents=parents, exist_ok=exist_ok)
            if judged.refusals:
                return refused("mkdir", *judged.refusals)
            return await mkdir_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                path=path,
                parents=parents,
                exist_ok=exist_ok,
                authority=authority,
                mint=host.mint,
            )

        return await self._homed(
            "mkdir", wanted, lambda: self._execute_file_write("mkdir", run, keyed, Rows[Change], filing)
        )

    async def move(
        self,
        *,
        operations: list[ResolvedPair],
        replace: bool = False,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        if_dest_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        return await self._execute_transfer(
            "move",
            operations,
            replace=replace,
            if_vids=if_vids,
            if_dest_vids=if_dest_vids,
            request_key=request_key,
            authority=authority,
            filing=filing,
        )

    async def copy(
        self,
        *,
        operations: list[ResolvedPair],
        replace: bool = False,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        if_dest_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        return await self._execute_transfer(
            "copy",
            operations,
            replace=replace,
            if_vids=if_vids,
            if_dest_vids=if_dest_vids,
            request_key=request_key,
            authority=authority,
            filing=filing,
        )

    async def mkedge(
        self,
        *,
        edges: list[Edge],
        provenance: str = "system",
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[EdgeChange]:
        host = self._host
        who = self._named(authority)
        keyed = await self._prepare_keyed(
            MkedgeCall(edges=edges, provenance=provenance), request_key, authority, Rows[EdgeChange]
        )
        if isinstance(keyed, Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[EdgeChange]:
            judged = await judge_mkedge(session, host, self._gate, who, edges=edges, provenance=provenance)
            if judged.refusals:
                return refused("mkedge", *judged.refusals)
            return await mkedge_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                edges=edges,
                provenance=provenance,
                authority=authority,
            )

        return await self._execute_file_write("mkedge", run, keyed, Rows[EdgeChange], filing)

    async def rmedge(
        self,
        *,
        edges: list[Edge],
        request_key: str | None = None,
        authority: Authority | None = None,
        filing: Filing | None = None,
    ) -> Rows[EdgeChange]:
        host = self._host
        who = self._named(authority)
        keyed = await self._prepare_keyed(RmedgeCall(edges=edges), request_key, authority, Rows[EdgeChange])
        if isinstance(keyed, Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[EdgeChange]:
            judged = await judge_rmedge(session, host, self._gate, who, edges=edges)
            if judged.refusals:
                return refused("rmedge", *judged.refusals)
            assert judged.gate is not None
            # A target the caller cannot name is folded into the per-row record an absent one gets.
            targets = [edge.target for edge in edges]
            unnamed = {str(target) for target in targets} - await judged.gate.named(session, targets)
            return await rmedge_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                edges=edges,
                authority=authority,
                unnamed=unnamed,
            )

        return await self._execute_file_write("rmedge", run, keyed, Rows[EdgeChange], filing)

    # -------------------------------------------------------------------
    # Grants — the rows that decide who sees and writes what
    # -------------------------------------------------------------------

    async def grant(
        self,
        *,
        path: Path,
        principal: str,
        level: GrantLevel,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Grants:
        """Give *principal* (a ``sub`` or a ``group:`` id) *level* on *path* and below."""
        principal, level = plain(principal), cast("GrantLevel", plain(level))
        keyed = await self._prepare_keyed(
            GrantCall(path=path, principal=principal, level=level), request_key, authority, Grants
        )
        if isinstance(keyed, Grants):
            return keyed
        return await self._grant_write(
            "grant",
            authority,
            lambda session, gate, who, revision: grant_rows(
                session,
                self._host.tables,
                self._host.profile,
                self._host.membership_budget,
                gate,
                path=path,
                principal=principal,
                level=level,
                authority=who,
                revision=revision,
            ),
            keyed,
        )

    async def revoke(
        self, *, path: Path, principal: str, request_key: str | None = None, authority: Authority | None = None
    ) -> Grants:
        """Remove *principal*'s row on *path*; a missing row is a warning."""
        principal = plain(principal)
        keyed = await self._prepare_keyed(RevokeCall(path=path, principal=principal), request_key, authority, Grants)
        if isinstance(keyed, Grants):
            return keyed
        return await self._grant_write(
            "revoke",
            authority,
            lambda session, gate, who, revision: revoke_rows(
                session,
                self._host.tables,
                self._host.profile,
                self._host.membership_budget,
                gate,
                path=path,
                principal=principal,
                authority=who,
                revision=revision,
            ),
            keyed,
        )

    async def set_posture(self, *, path: Path, posture: Posture, authority: Authority | None = None) -> Grants:
        """Set what everyone holds at *path* and below, named by the rung: ``none`` up to ``read_write``.

        The posture row commits first and is in force from then on; the
        verb then waits while the labels beneath it are rewritten, one
        bounded chunk per transaction, finishing any relabel an earlier
        call left pending on the way. The answer's ``relabel`` reports the
        rows rewritten, the statements and the transactions it took.
        """
        written = await self._grant_write(
            "set_posture",
            authority,
            lambda session, gate, who, revision: set_posture(
                session,
                self._host.tables,
                self._host.profile,
                self._host.membership_budget,
                gate,
                path=path,
                posture=posture,
                authority=who,
                revision=revision,
            ),
        )
        if not written.success:
            return written
        return await self._settled(written)

    async def grants(self, *, path: Path, authority: Authority | None = None) -> Grants:
        """The grants on *path* and its ancestors this authority may see."""
        who = self._named(authority)
        return await self._execute_as(
            "grants", lambda session: listed_grants(session, self._host, self._gate, who, path), Grants
        )

    async def holds(self, *, path: Path, level: Rung, authority: Authority | None = None) -> Outcome:
        """Say whether ``authority`` holds ``level`` at ``path``. Nothing is written. A failed answer says why not.

        Asked for ``none`` on a ready storage, every caller succeeds at every path.
        """
        if level == "none":
            if (refusal := await self._host.ensure_ready()) is not None:
                return refused(HOLDS, refusal, answer=Outcome)
            return Outcome(ops=(HOLDS,))
        who = self._named(authority)
        return await self._execute_as(
            HOLDS, lambda session: held(session, self._host, self._gate, who, path, level), Outcome
        )

    async def rungs_at(self, *, paths: Sequence[Path], authority: Authority | None = None) -> Rungs:
        """Answer the highest rung ``authority`` holds at each distinct path of ``paths``, in first-input order."""
        who = self._named(authority)
        return await rungs_at_paths(
            self._host,
            lambda fn: self._record_read(RUNGS_AT, fn),
            self._resolution,
            who,
            paths,
        )

    async def open_postures(self) -> Sequence[tuple[Path, Rung]]:
        """Return every stored everyone-posture row granting writes, in path order."""
        if (refusal := await self._host.ensure_ready()) is not None:
            raise RuntimeError(refusal.message)
        return await self._rows("open_postures", lambda session: open_posture_rows(session, self._host))

    # -------------------------------------------------------------------
    # Session changes — the record of what each session changed here
    # -------------------------------------------------------------------

    async def session_changes(
        self, *, life: str, from_turn: int, after: ChangeCursor | None = None, limit: int = CHANGES_PAGE
    ) -> ChangePage | ResultError:
        """One page of what the session of *life* changed here in turns *from_turn* and later, newest first.

        The page is one statement on the life's index, with no lock: by
        turn, newest first, and inside a turn by the order the rows were
        written, newest first. ``cursor`` is where the next page begins,
        passed back as *after*, and ``None`` at the end. ``ValueError``
        for a *limit* outside 1 to ``CHANGES_PAGE_MAX`` and for a
        negative *from_turn*. The kernel is the caller: it reads the
        life from the kernel store, and the record is never searched by
        a session's name. A mount that cannot be read answers its fact
        in place of a page.
        """
        if not 1 <= limit <= CHANGES_PAGE_MAX:
            msg = f"limit is 1 to {CHANGES_PAGE_MAX}, got {limit}"
            raise ValueError(msg)
        if from_turn < 0:
            msg = f"from_turn is 0 or more, got {from_turn}"
            raise ValueError(msg)
        host = self._host
        statement = page_statement(
            host.tables.session_changes, host.profile, life=life, from_turn=from_turn, after=after, limit=limit
        )
        rows = await self._record_read("session_changes", lambda session: session.execute(statement))
        return rows if isinstance(rows, ResultError) else page_of(rows.all(), limit)

    async def find_entries(
        self,
        *,
        entries: Sequence[tuple[str, int]],
        paths: Sequence[str],
        members: Sequence[tuple[str, str]] = (),
        authority: Authority | None = None,
    ) -> tuple[dict[str, EntryNow], dict[str, PathNow], dict[tuple[str, str], str]] | ResultError:
        """Where each of *entries* stands, the live entry at each of *paths*, and each of *members*.

        Each entry is named by its id and a version, and is answered,
        live or deleted, with the vid it has now and the vid it had at
        that version. A member is the root of a trash set and a path,
        answered with the id of the set's row at that path. Three
        statements for each membership chunk of entries and paths and
        one for each chunk of members, with no lock and no body read.
        An entry, a path or a member the caller may not list is
        answered as absent, as ``stat`` answers it. A mount that cannot
        be read answers its fact in place of the three maps.
        """
        host, who = self._host, self._named(authority)

        async def read(
            session: AsyncSession,
        ) -> tuple[dict[str, EntryNow], dict[str, PathNow], dict[tuple[str, str], str]] | ResultError:
            resolution = await self._resolution(session, who)
            if isinstance(resolution, ResultError):
                return resolution
            view = None
            if not resolution.at("list").whole:
                view = view_for(resolution, "list", host, who, stamps=False)
                await view.prepare(session)
            stands, at_paths = await find_rows(session, host, view, entries, paths)
            return stands, at_paths, await set_members(session, host, view, members)

        return await self._record_read("find_entries", read)

    async def entries_beneath(
        self, *, entry_id: str, after: str | None = None, limit: int = CHANGES_PAGE_MAX
    ) -> tuple[tuple[Beneath, ...], str | None] | ResultError:
        """One page of the entries that go with the directory *entry_id* when it is deleted, by path.

        A live directory answers every live entry beneath it at any
        depth; a deleted one the members of its trash set beneath its
        path. Every entry is answered, whoever may list it, since the
        delete that follows takes every one. The second value is where
        the next page begins, passed back as *after*, and ``None`` at
        the end. ``ValueError`` for a *limit* outside 1 to
        ``CHANGES_PAGE_MAX``.
        """
        if not 1 <= limit <= CHANGES_PAGE_MAX:
            msg = f"limit is 1 to {CHANGES_PAGE_MAX}, got {limit}"
            raise ValueError(msg)
        host = self._host
        return await self._record_read(
            "entries_beneath", lambda session: beneath_page(session, host, entry_id, after, limit)
        )

    async def end_session_changes(self, lives: Sequence[str]) -> dict[str, ResultError]:
        """Remove every row of each of *lives* from this mount; answers each life it could not end, with why.

        Each life is ended in transactions of its own, ``END_CHUNK`` rows
        at most in each, whether or not it holds a row here: a change
        that has confirmed and not committed holds rows no read can see,
        and only the life's point makes the ending wait for them. Every
        transaction takes the point whole as its first statement and runs
        under the topology pin, never the op pin: at READ COMMITTED the
        delete reads what a change committed while the point waited, and
        a repeatable snapshot taken at the point's own statement would
        miss it. A life whose transaction failed is answered with that
        failure's fact, and the lives after it are still tried. A mount
        that is not ready answers every life with that one fact, after
        one first touch.
        """
        host = self._host
        options = topology_execution_options(host.profile)
        failed: dict[str, ResultError] = {}
        if (refusal := await host.ensure_ready()) is not None:
            return dict.fromkeys(lives, refusal)
        for life in dict.fromkeys(lives):
            more = True
            while more:
                left: list[bool] = []

                async def chunk(session: AsyncSession, life: str = life, left: list[bool] = left) -> Outcome:
                    left.append(await end_chunk(session, host, life))
                    return Outcome(ops=("end_session_changes",))

                ended = await self._mutate("end_session_changes", chunk, options, Outcome)
                if not ended.success:
                    failed[life] = ended.errors[0]
                    break
                more = left[-1]
        return failed

    # -------------------------------------------------------------------
    # Session folders
    # -------------------------------------------------------------------

    def keep_session_folders(self) -> None:
        """Seal ``/tmp`` from every caller that reaches it through no session; no I/O.

        Rights resolved before the call are dropped, so none of them reaches ``/tmp`` after it.
        """
        self._host.keeps_folders = True
        self._rights = RightsCache()

    # -------------------------------------------------------------------
    # Homes
    # -------------------------------------------------------------------

    def keep_homes(self) -> None:
        """Give each named subject ``read_write`` at its home beneath ``/home`` from now on; no I/O.

        Rights resolved before the call are dropped, so every compile after it holds the homes.
        """
        self._host.keeps_homes = True
        self._rights = RightsCache()

    # -------------------------------------------------------------------
    # Tool entries
    # -------------------------------------------------------------------

    def keep_tools(self) -> None:
        """Hold every caller but the system at ``read`` or below at and beneath ``/bin`` and ``/mcp``; no I/O.

        Rights resolved before the call are dropped, so no compile made before it outlives it.
        """
        self._host.keeps_tools = True
        self._rights = RightsCache()

    async def stored_tools(self, paths: Sequence[str]) -> dict[str, StoredTool] | ResultError:
        """What the live row at each of *paths* holds: kind, ``content_hash``, executable bit and the tool mark.

        Read as the system, judging no rights and reading no body, in one statement for each slice of
        the membership budget. A path with no live row, a deleted one among them, is absent.
        """
        host = self._host

        async def read(session: AsyncSession) -> dict[str, StoredTool]:
            return await read_stored_tools(session, host.tables.entry, host.profile, host.membership_budget, paths)

        return await self._record_read("stored_tools", read)

    async def write_tools(self, texts: Sequence[ToolText]) -> Rows[Change]:
        """Write each manual as the system, executable, with its parents, and mark each row a tool's.

        The write builder writes the rows, so a text equal to the stored one writes no version, and
        many writers of the same texts are arbitrated as many writes are. In the same transaction one
        update for each slice of the paths sets the mark where a live row stands unmarked; the mark
        alone writes no version. Refused whole, ``vfs.invalid``, before any statement, until
        ``keep_tools`` is called, where a path is not strictly beneath ``/bin`` or ``/mcp``, or where
        a text is one no file may hold (a NUL, a lone surrogate). The directories it makes are left
        unmarked and no posture is written.
        """
        host = self._host
        if refusals := tool_refusals(texts, keeps_tools=host.keeps_tools):
            return refused("write", *refusals)
        built, refusals = tool_entries(texts)
        if refusals:
            return refused("write", *refusals)
        # Every entry carries its text, so none is refused as bodiless.
        entries, _ = await measured_entries(built, offload_pool())
        derived = await derive_entries(host.profile, entries)

        async def run(session: AsyncSession) -> Rows[Change]:
            written = await write_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                entries=entries,
                overwrite=True,
                parents=True,
                authority=_SYSTEM,
                mint=host.mint,
                derived=derived,
            )
            if written.success:
                paths = [text.path for text in texts]
                await mark_tools(session, host.tables.entry, host.profile, host.membership_budget, paths)
            return written

        return await self._execute_file_write("write", run, None, Rows[Change])

    async def session_folder_life(self, folder: str) -> str | ResultError | None:
        """The life of the live folder at *folder*, in one read; ``None`` when no live row stands there."""
        entry = self._host.tables.entry

        async def read(session: AsyncSession) -> str | None:
            return await folder_life(session, entry, folder)

        return await self._record_read("session_folder_life", read)

    async def make_session_folder(self, folder: str, *, life: str) -> str | ResultError | None:
        """Make the folder for *life* where no row stands at or beneath it, and answer the life that stands.

        One transaction, which takes no serialization point: a live
        folder answers its own life, any other row at or beneath the
        path answers ``None``, and otherwise the folder is made with
        its missing parents, as ``mkdir`` with ``parents`` makes them,
        and *life* is written on its row. A storage's first make finds
        no posture at ``/tmp``; it then makes ``/tmp`` and sets
        everyone's posture there to ``none`` in transactions of their
        own, and runs the make again. A make that lost that race to
        a rival's first make finds the posture the rival wrote, and
        goes on.
        """
        made = await self._make_folder(folder, life)
        if not isinstance(made, _Unsealed):
            return made
        refusal = await self._seal_tmp()
        made = await self._make_folder(folder, life)
        if not isinstance(made, _Unsealed):
            return made
        if refusal is not None:
            return refusal
        return classified(ErrorKind.unavailable, detail="the posture at /tmp was removed while a folder was made")

    async def delete_session_folder(self, folder: str, *, life: str) -> Rows[Change]:
        """Delete the live folder at *folder* and every row beneath it when it carries *life*; else change nothing."""
        host = self._host
        return await self._execute_topology(
            "delete",
            lambda session: delete_by_life(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                folder=folder,
                life=life,
                mint=host.mint,
            ),
        )

    async def purge_session_folder(self, path: str, *, limit: int) -> tuple[Rows[Change], FolderLeft]:
        """Remove for good at most *limit* deleted rows at or beneath *path*, deepest first; one transaction.

        A slice that failed answers its errors and ``deleted_rows``, since it proved nothing gone.
        """
        host = self._host
        left: FolderLeft = "deleted_rows"

        async def run(session: AsyncSession) -> Rows[Change]:
            nonlocal left
            removed, left = await purge_slice(
                session, host.tables, host.profile, host.membership_budget, path=path, limit=limit, mint=host.mint
            )
            return removed

        removed = await self._execute_topology("destroy", run)
        return removed, left if removed.success else "deleted_rows"

    async def admits(self, call: ChangingCall, *, authority: Authority | None = None) -> Outcome:
        """Judge whether *authority* would be admitted to run typed changing *call*.

        Returns an :class:`~vfs.results.Outcome` with ``ops=(call.op,)``:
        ``success`` is ``True`` with empty ``errors`` when the verb's own
        judgement passes, or ``False`` with the verb's exact refusals in order.
        Runs the verb's judgement function in an unfenced read session (or
        directly without opening a session for pure preludes and membership
        checks), writing nothing and taking no lock.

        Rights are resolved through the cached gate and revalidated against
        current grant stamps and in-flight relabel marks in the read snapshot.
        Between this proof and a later verb call, a concurrent rights change or
        rival write may commit; the verb always re-runs its judgement and proves
        its rights again before committing. On a single snapshot, the sole
        exception is a chained ``move`` or ``copy`` batch whose later pair's
        source subtree contains rows placed by an earlier pair of the same call,
        which ``transfer_rows`` still judges and rolls back in place.
        """
        return await admit_op(call, self._host, self._gate, authority, self._execute_as)

    async def lookup_replay(
        self, call: KeyedStorageCall, *, request_key: str, authority: Authority | None = None
    ) -> Outcome | None:
        """Read-only, lock-free lookup of a kept answer for typed keyed *call*, or ``None`` on a miss.

        Inspects stored answers for one of ``KEYED_OPS`` without opening a
        writer transaction, taking a lock, or claiming the key. Returns the
        kept answer (carrying ``vfs.replayed``) on a hit, a replay refusal
        (``vfs.invalid`` on changed arguments, ``vfs.internal`` on damaged
        pages, or ``vfs.unsupported`` / ``vfs.invalid`` when the storage keeps
        no answers or rejects the key), or ``None`` on a miss. Never writes or
        claims.
        """
        op = call.op
        answer = ANSWERS[op]
        if (unkeyed := self._replays.refusal(op, request_key, authority, answer)) is not None:
            return unkeyed
        payload = _keyed_payload(call)
        if isinstance(call, WriteCall):
            prelude_refusals, _ = write_prelude(
                entries=call.entries,
                if_vids=call.if_vids,
                if_absent=call.if_absent,
                append=call.append,
                parents=call.parents,
            )
            if prelude_refusals:
                return None
            measured, _ = await measured_entries(call.entries, offload_pool())
            payload = {**payload, "entries": measured}
        if (ready := await self._host.ensure_ready()) is not None:
            return refused(op, ready, answer=answer)
        prepared = await self._replays.prepare(op, request_key, authority, payload, answer)
        assert isinstance(prepared, KeyedCall), "lookup_replay checked refusal before prepare"
        try:
            found = await self._host.with_retry(lambda: self._replays.lookup(prepared))
        except (StaleSnapshot, SQLAlchemyError, OSError) as exc:
            return refused(op, self._host.classify_failure(exc, context=op), answer=answer)
        return found if isinstance(found, Outcome) else None

    async def add_member(self, *, group: str, member: str, authority: Authority | None = None) -> Grants:
        """Make *member* a direct member of *group* — the system actor only."""
        group, member = plain(group), plain(member)
        host = self._host
        who = self._named(authority)
        return await self._execute_write(
            "add_member",
            lambda session: add_member_rows(
                session, host.tables, host.profile, host.membership_budget, group=group, member=member, authority=who
            ),
        )

    async def remove_member(self, *, group: str, member: str, authority: Authority | None = None) -> Grants:
        """Remove *member*'s direct membership of *group* — the system actor only."""
        group, member = plain(group), plain(member)
        who, host = self._named(authority), self._host
        return await self._execute_write(
            "remove_member",
            lambda session: remove_member_rows(
                session, host.tables, host.profile, host.membership_budget, group=group, member=member, authority=who
            ),
        )

    # -------------------------------------------------------------------
    # Admin verbs — beside close(), outside the routed surface
    # -------------------------------------------------------------------

    async def first_touch(self) -> Outcome:
        """Provision-or-verify now instead of at the first routed op; on a closed storage, start it again.

        A storage that ``close()`` has closed answers every verb
        ``vfs.unavailable.backend`` until this is called.
        """
        if (refusal := await self._host.start()) is not None:
            return Outcome(ops=("first_touch",), errors=[refusal])
        return Outcome(ops=("first_touch",))

    async def install_extensions(self) -> Outcome:
        """Install what this dialect requires and the connected role may — pgvector on PostgreSQL, nothing elsewhere.

        A developer-plane verb, opt-in and idempotent: first touch only
        proves the distance function is present and refuses naming the
        fix when it is not; this is the fix, from code, for a developer
        whose role may create extensions. It runs before first touch
        (the mount need not be provisioned) and proves the function
        afterwards, so a success here means first touch will not refuse
        on it. A role that may not install is answered
        ``permission_denied``; a dialect with nothing to install (SQLite's
        sqlite-vec ships with vfs; the other engines build the function
        in) succeeds with nothing done.
        """
        if (refusal := await self._host.install_extensions()) is not None:
            return refused("install_extensions", refusal)
        return Outcome(ops=("install_extensions",))

    async def set_trash_days(self, days: int) -> Outcome:
        """Update this mount's stored trash retention period, in days.

        A developer-plane admin method: the value is stored on the mount's
        ``vfs_meta`` row and governs every process reading or sweeping trash
        on this database, taking effect on the next retention slice. Raises
        ``ValueError`` when *days* is not an integer between ``0`` and
        ``2_147_483_647``.
        """
        validated = checked_trash_days(days)
        meta = self._host.tables.meta

        async def run(session: AsyncSession) -> Outcome:
            updated = cast(
                "CursorResult[Any]",
                await session.execute(update(meta).where(meta.c.id == 1).values(trash_days=validated)),
            )
            if updated.rowcount == 0:
                return Outcome(ops=("set_trash_days",), errors=[meta_row_missing()])
            return Outcome(ops=("set_trash_days",))

        outcome = await self._mutate("set_trash_days", run, write_execution_options(self._host.profile), Outcome)
        if outcome.success:
            self._host.trash_days = validated
        return outcome

    async def set_history_days(self, days: int) -> Outcome:
        """Update this mount's stored trash history lifetime, in days.

        A developer-plane admin method: the value is stored on the mount's
        ``vfs_meta`` row and governs every process sweeping trash history on
        this database, taking effect on the next retention slice. History is
        never removed before the mount's ``trash_days`` window ends. Raises
        ``ValueError`` when *days* is not an integer between ``0`` and
        ``2_147_483_647``.
        """
        validated = checked_history_days(days)
        meta = self._host.tables.meta

        async def run(session: AsyncSession) -> Outcome:
            updated = cast(
                "CursorResult[Any]",
                await session.execute(update(meta).where(meta.c.id == 1).values(history_days=validated)),
            )
            if updated.rowcount == 0:
                return Outcome(ops=("set_history_days",), errors=[meta_row_missing()])
            return Outcome(ops=("set_history_days",))

        outcome = await self._mutate("set_history_days", run, write_execution_options(self._host.profile), Outcome)
        if outcome.success:
            self._host.history_days = validated
        return outcome

    async def rebuild(self) -> Maintenance:
        """The full index pass; its contract is :class:`~vfs.storage.protocol.SupportsRebuild`'s."""
        return await rebuild(self._maintenance())

    async def refresh(self) -> Maintenance:
        """The incremental index pass; its contract is :class:`~vfs.storage.protocol.SupportsRebuild`'s."""
        return await refresh(self._maintenance("refresh"))

    def _maintenance(self, verb: Literal["rebuild", "refresh"] = "rebuild") -> MaintenanceContext:
        """The pipeline's view of this backend, built per pass; the ranker is read when the signal phase starts."""
        return MaintenanceContext(
            host=self._host,
            renderers=self._renderers,
            render_limits=self._render_limits,
            ranker=lambda: self._ranker,
            embed_concurrency=self._embed_concurrency,
            embed_timeout=self._embed_timeout,
            execute=self._execute_as,
            execute_maintenance=self._execute_maintenance,
            execute_leased=self._execute_leased,
            rows=self._rows,
            verb=verb,
            run_retention=self._run_rebuild_retention if verb == "rebuild" else None,
        )

    async def _run_rebuild_retention(
        self, lost: asyncio.Event, token: str
    ) -> tuple[RetentionReport | None, list[ResultError]]:
        """Run sliced trash retention and expired replay reclaim at the end of ``rebuild``."""
        instant = datetime.now(UTC)

        async def lease_checked(fn: Callable[[AsyncSession], Awaitable[Rows[Change]]]) -> Rows[Change]:
            async def body(session: AsyncSession) -> Rows[Change]:
                result = await fn(session)
                held = await heartbeat_index_lease(session, self._host.tables, token)
                if not held.success:
                    lost.set()
                    return refused("rebuild", *held.errors, answer=Rows[Change])
                return result

            return await self._execute_leased("rebuild", body, Rows[Change])

        outcome = await run_retention(
            lease_checked,
            self._host.tables,
            self._host.profile,
            self._host.membership_budget,
            authority=_SYSTEM,
            mint=self._host.mint,
            instant=instant,
            stop=lost.is_set,
        )
        result = outcome.result
        if not result.success:
            return None, list(result.errors)
        if lost.is_set():
            return None, [*result.errors, *lease_lost_result().errors]
        reclaimed = await self._replays.reclaim(
            result,
            lambda op, fn: self._execute_maintenance(op, fn, Rows[Change]),
            op="rebuild",
        )
        report = RetentionReport(
            destroyed=len(reclaimed.rows),
            orphans_reclaimed=outcome.orphans_reclaimed,
            history_removed=outcome.history_removed,
            ran_at=instant,
        )
        return report, list(reclaimed.errors)

    async def close(self) -> None:
        """Refuse every later verb, wait for the transactions in hand, and dispose the engine.

        ``first_touch()`` starts the storage again; a verb never does.
        """
        await self._host.close()

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    @staticmethod
    def _named(authority: Authority | None) -> Authority:
        """The authority a call acts under: a direct storage call naming none is trusted code, the system actor."""
        return _SYSTEM if authority is None else authority

    async def _resolution(
        self, session: AsyncSession, authority: Authority | None, *, cached: bool = True
    ) -> Resolution | ResultError:
        """The call's rights, resolved in its own transaction."""
        host = self._host
        who = self._named(authority)
        return await resolve_authority(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            who,
            self._rights if cached else None,
            keeps_folders=self._host.keeps_folders,
            keeps_homes=self._host.keeps_homes,
            keeps_tools=self._host.keeps_tools,
        )

    async def _viewed(
        self,
        op: Op,
        authority: Authority | None,
        addressed: Iterable[str],
        build: Callable[[AsyncSession, Visibility | None], Awaitable[A]],
        answer: type[A],
        *,
        scoped: ScopedGate | None = None,
        stamps: bool = False,
    ) -> A:
        """A read verb's *answer*: its body run under the call's view — ``None`` when the view is the whole mount.

        *addressed* is every path the call names — its targets, or each
        pattern's literal prefix — where an anonymous caller is judged
        against the posture rows at the verb's rung before any row is
        read; a trash-view path is judged where its row sits. An
        anonymous call with a scope channel is judged by *scoped* instead,
        at the paths composition would have judged (:func:`scoped_refusals`).
        A verb that
        declares a ``passing`` rung (the graph walk) reads at that rung:
        the view narrows at it, the anonymous check judges at it, and the
        body projects a row whole only where the caller holds the primary.
        """
        host = self._host
        who = self._named(authority)
        needs = VERB_RUNGS[op]
        rung = needs.passing or needs.primary
        judged = [address_of(path).stored for path in addressed]

        async def run(session: AsyncSession) -> A:
            resolution = await self._resolution(session, who)
            if isinstance(resolution, ResultError):
                return refused(op, resolution, answer=answer)
            if scoped is not None:
                refusals = await scoped_refusals(session, host, who, scoped, rung)
            else:
                refusals = await unauthenticated_refusals(
                    session, host.tables, host.profile, host.membership_budget, who, judged, rung
                )
            if refusals:
                return refused(op, *refusals, answer=answer)
            if resolution.at("read").whole and not stamps:
                return await build(session, None)
            view = view_for(resolution, rung, host, who, stamps=stamps)
            await view.prepare(session)
            return stamped(await build(session, view), view)

        return (await self._execute_as(op, run, answer))._drop_overlong()

    async def _gate(
        self,
        session: AsyncSession,
        authority: Authority | None,
        needs: Needs,
        *,
        cached: bool = True,
    ) -> WriteGate | ResultError:
        """The write gate for *needs*, kept on the attempt's session; an uncached one, an admin write's, is unfenced."""
        host = self._host
        opened = await opening(session, host.tables, self._named(authority), self._rights if cached else None)
        resolution = await self._resolution(session, authority, cached=cached)
        if isinstance(resolution, ResultError):
            return resolution
        gate = WriteGate(
            resolution,
            needs,
            host.tables,
            host.profile,
            host.membership_budget,
            host.parameter_budget,
            authority=self._named(authority),
        )
        return remember(session, gate, opened, self._rights)

    async def _grant_write(
        self,
        op: Op,
        authority: Authority | None,
        body: Callable[[AsyncSession, WriteGate, Authority, int], Awaitable[Grants]],
        keyed: KeyedCall[Grants] | None = None,
    ) -> Grants:
        """A grant-table write in one writer transaction: the lock, then the gate, then the body.

        The revision bump is the transaction's first statement, so rival
        admin writes serialize behind it; the gate is resolved under it,
        uncached, and judges what those rivals committed.
        """
        who = self._named(authority)
        tables = self._host.tables

        async def run(session: AsyncSession) -> Grants:
            await seam("grants:before-lock")
            revision = await bump_revision(session, tables)
            gate = await self._gate(session, who, VERB_RUNGS[op], cached=False)
            if isinstance(gate, ResultError):
                return refused(op, gate, answer=Grants)
            await seam("grants:before-write")
            return await body(session, gate, who, revision)

        return await self._execute_write(op, run, keyed)

    async def _settled(self, written: Grants) -> Grants:
        """*written*, a posture verb's answer, once every pending relabel has run to its end.

        One chunk per writer transaction, each bounded by the dialect's
        piece and row caps, so no transaction holds a subtree's worth of
        locks; a chunk that fails leaves its mark for the next call. The
        grant and the warnings *written* carried are the final answer's.
        """
        host = self._host
        relabeller = Relabeller(host.tables, host.profile, host.membership_budget)
        done = Relabel(0, 0, 0)
        step: Relabel | None = None

        async def chunk(session: AsyncSession) -> Outcome:
            nonlocal step
            step = await relabeller.step(session)
            return Outcome(ops=("set_posture",))

        while True:
            outcome = await self._execute_maintenance("set_posture", chunk, Outcome)
            if not outcome.success:
                failed = [*written.errors, *outcome.errors]
                return Grants(ops=("set_posture",), grants=written.grants, errors=failed)
            if step is None:
                break
            done = done.plus(step)
            await seam("relabel:after-chunk")
        relabel = RelabelReport(rows=done.rows, statements=done.statements, transactions=done.transactions)
        return Grants(ops=("set_posture",), grants=written.grants, errors=list(written.errors), relabel=relabel)

    def _kept_out(self, authority: Authority | None) -> tuple[str, ...]:
        """The directories beneath ``/tmp`` that *authority* reaches and no index takes: all, its folder, or none."""
        if not self._host.keeps_folders:
            return ()
        caller = self._named(authority)
        if caller.is_system:
            return (TMP_ROOT,)
        return () if caller.session_folder is None else (caller.session_folder,)

    async def _make_folder(self, folder: str, life: str) -> str | ResultError | _Unsealed | None:
        """One try of a folder's make: the life that stands, ``None``, a failure, or that ``/tmp`` has no posture."""
        host = self._host
        entry = host.tables.entry
        path = Path._brand(folder)
        answered: str | _Unsealed | None = None

        async def run(session: AsyncSession) -> Rows[Change]:
            nonlocal answered
            unchanged = Rows[Change](ops=("mkdir",), rows=[])
            state = await folder_state(session, host.tables, host.profile, folder)
            if state.live or state.occupied:
                answered = state.life if state.live else None
                return unchanged
            if not state.sealed:
                answered = _UNSEALED
                return unchanged
            judged = await judge_mkdir(session, host, self._gate, _SYSTEM, path=path, parents=True)
            if judged.refusals:
                return refused("mkdir", *judged.refusals)
            made = await mkdir_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                path=path,
                parents=True,
                exist_ok=False,
                authority=_SYSTEM,
                mint=host.mint,
            )
            if made.success:
                await claim_folder(session, entry, folder, life)
            elif any(error.kind is not ErrorKind.exists for error in made.errors):
                return made
            state = await folder_state(session, host.tables, host.profile, folder)
            if not state.live:
                raise StaleSnapshot("a folder made beside this make was removed before it was read")
            answered = state.life
            return made if made.success else unchanged

        made = await self._mutate("mkdir", fenced(run, host), write_execution_options(host.profile), Rows[Change])
        return answered if made.success else made.errors[0]

    async def _seal_tmp(self) -> ResultError | None:
        """Make ``/tmp`` and set everyone's posture there to ``none``, each by the storage's own verb as the system."""
        tmp = Path._brand(TMP_ROOT)
        made = await self.mkdir(path=tmp, exist_ok=True, authority=_SYSTEM)
        if not made.success:
            return made.errors[0]
        sealed = await self.set_posture(path=tmp, posture="none", authority=_SYSTEM)
        return None if sealed.success else sealed.errors[0]

    async def _homed(
        self, op: str, wanted: WantedHome | None, call: Callable[[], Awaitable[Rows[Change]]]
    ) -> Rows[Change]:
        """*call*, run again once ``/home`` is sealed and the home made, where its try found either missing.

        That try rolled back whole, so no claim of its key, no filing and
        no kept answer outlives it. The home is committed before *call*
        is judged, so it stays, empty, where *call* is then refused.
        """
        if wanted is None:
            return await call()
        try:
            return await call()
        except HomeNotReadyError as lacking:
            refusal = None if lacking.sealed else await self._seal_home()
        try:
            if refusal is None and wanted.path is not None and not wanted.itself:
                refusal = await self._make_home(wanted)
            return await call()
        except HomeNotReadyError:
            removed = classified(
                ErrorKind.unavailable, detail="the home, or the posture at /home, was removed meanwhile"
            )
            return refused(op, refusal or removed, answer=Rows[Change])

    async def _make_home(self, wanted: WantedHome) -> ResultError | None:
        """Make *wanted*'s home in a transaction of its own, which ends before the call that wanted it begins.

        Its answer is not the caller's, so it takes no held advisory: that rides on the call that follows.
        """

        async def run(session: AsyncSession) -> Rows[Change]:
            made = await make_home(session, self._host, wanted)
            return made if made is not None else Rows[Change](ops=("mkdir",))

        options = write_execution_options(self._host.profile)
        made = await self._mutate("mkdir", fenced(run, self._host), options, Rows[Change])
        return None if made.success else made.errors[0]

    async def _seal_home(self) -> ResultError | None:
        """Make ``/home`` and set everyone's posture there to ``none``, each by the storage's own verb as the system."""
        home = Path._brand(HOME_ROOT)
        made = await self.mkdir(path=home, exist_ok=True, authority=_SYSTEM)
        if not made.success:
            return made.errors[0]
        sealed = await self.set_posture(path=home, posture="none", authority=_SYSTEM)
        return None if sealed.success else sealed.errors[0]

    async def _execute_as(self, op: str, fn: Body[A], answer: type[A]) -> A:
        """One op = one session under retry; failures come back classified, as the *answer* of its verb.

        A declared op-isolation pin is stamped on the connection up front
        so every chunked statement observes one committed snapshot.
        """
        if (refusal := await self._host.ensure_ready()) is not None:
            return refused(op, refusal, answer=answer)
        try:
            return await self._rows(op, fn)
        except (StaleSnapshot, SQLAlchemyError, OSError) as exc:
            # SQLAlchemyError and not just DBAPIError: pool exhaustion is an operating condition, never a raise.
            return refused(op, self._host.classify_failure(exc, context=op), answer=answer)

    async def _rows(self, op: str, fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
        """One read session under retry, answering whatever *fn* answers; driver failures escape raw.

        ``_execute_as`` wraps this with first touch and classification for the verbs; the embed step calls it
        bare, past first touch, for selects that answer rows rather than envelopes.
        """

        async def attempt() -> T:
            async with self._host.session_factory() as session:
                if options := op_execution_options(self._host.profile, writer=False):
                    await session.connection(execution_options=options)
                return await fn(session)

        return await self._host.with_retry(attempt)

    async def _record_read(self, op: str, fn: Callable[[AsyncSession], Awaitable[T]]) -> T | ResultError:
        """One read a rewind or the kernel makes of the record or the entries: *fn*'s answer, or the mount's fact."""
        host = self._host
        if (refusal := await host.ensure_ready()) is not None:
            return refusal
        try:
            return await self._rows(op, fn)
        except (StaleSnapshot, SQLAlchemyError, OSError) as exc:
            return host.classify_failure(exc, context=op)

    async def _prepare_keyed(
        self, call: KeyedStorageCall, request_key: str | None, authority: Authority | None, answer: type[A]
    ) -> KeyedCall[A] | A | None:
        """A keyed call's refusal as *answer*, or its digests from canonicalized *call*; ``None`` keyless."""
        if request_key is None:
            return None
        return await self._replays.prepare(call.op, request_key, authority, _keyed_payload(call), answer)

    async def _execute_write(self, op: str, fn: Body[Grants], keyed: KeyedCall[Grants] | None = None) -> Grants:
        """A rights verb's write = one writer transaction, committed iff the plan succeeded.

        The connection carries ``vfs_writer`` so SQLite opens the transaction ``BEGIN IMMEDIATE`` — the write lock is
        held from the plan's first read. This is a public verb's runner, so the answer takes the host's held
        advisories at its one return; a maintenance commit, whose answer discards its errors, goes through
        :meth:`_execute_maintenance` and never does. Grants, membership and posture run here at the op pin.
        """
        options = op_execution_options(self._host.profile, writer=True)
        body = fenced(self._replays.kept(fn, keyed), self._host)
        outcome = await self._mutate(op, body, options, Grants, keyed)
        return self._host.take_advisories(outcome)

    async def _execute_file_write(
        self, op: str, fn: Body[A], keyed: KeyedCall[A] | None, answer: type[A], filing: Filing | None = None
    ) -> A:
        """:meth:`_execute_write` at the declared write level, where a create waits for a sibling's parent bump.

        A change made through a session carries *filing*, and its body runs innermost in :func:`recorded`.
        """
        options = write_execution_options(self._host.profile)
        body = recorded(fn, filing, op=op, answer=answer, host=self._host)
        outcome = await self._mutate(op, fenced(self._replays.kept(body, keyed), self._host), options, answer, keyed)
        return self._host.take_advisories(outcome)

    async def _execute_maintenance(self, op: str, fn: Body[A], answer: type[A]) -> A:
        """An internal commit = one writer transaction whose *answer* is the caller's to fold or discard.

        The unfenced rebuild phases, in ``maintenance.py``, the lease's claim, beat and release, and the posture verb's
        relabel chunks commit here. Their answers never carry a held advisory: the phase folds or drops its errors, and
        a fact about the store's health must reach a caller, so it waits for the public verb that returns next.
        """
        return await self._mutate(op, fn, op_execution_options(self._host.profile, writer=True), answer)

    async def _execute_leased(self, op: str, fn: Body[A], answer: type[A]) -> A:
        """A lease-held commit under the topology pin, never the op snapshot: its fence and guards read the
        latest commit, so none fails against the run's own heartbeat."""
        return await self._mutate(op, fn, topology_execution_options(self._host.profile), answer)

    async def _execute_transfer(
        self,
        op: Literal["move", "copy"],
        operations: list[ResolvedPair],
        *,
        replace: bool = False,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        if_dest_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        """Move or copy under the gate: sources modified/read, destinations created or replaced."""
        if prelude_refusals := transfer_prelude(op, replace=replace, if_dest_vids=if_dest_vids):
            return refused(op, *prelude_refusals)
        call: MoveCall | CopyCall = (
            MoveCall(operations=operations, replace=replace, if_vids=if_vids, if_dest_vids=if_dest_vids)
            if op == "move"
            else CopyCall(operations=operations, replace=replace, if_vids=if_vids, if_dest_vids=if_dest_vids)
        )
        keyed = await self._prepare_keyed(call, request_key, authority, Rows[Change])
        if isinstance(keyed, Rows):
            return keyed
        host = self._host
        who = self._named(authority)
        wanted = home_wanted(host.keeps_homes, who, [pair.dest for pair in operations])

        async def gate(session: AsyncSession) -> list[ResultError]:
            await require_home(session, host, wanted)
            if op == "move":
                judged = await judge_move(
                    session,
                    host,
                    self._gate,
                    who,
                    operations=operations,
                    replace=replace,
                    if_vids=if_vids,
                    if_dest_vids=if_dest_vids,
                )
            else:
                judged = await judge_copy(
                    session,
                    host,
                    self._gate,
                    who,
                    operations=operations,
                    replace=replace,
                    if_vids=if_vids,
                    if_dest_vids=if_dest_vids,
                )
            return list(judged.refusals)

        return await self._homed(
            op,
            wanted,
            lambda: self._execute_topology(
                op,
                lambda session: transfer_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    op=op,
                    operations=operations,
                    replace=replace,
                    authority=who,
                    gate=gate,
                    if_vids=if_vids,
                    if_dest_vids=if_dest_vids,
                    mint=host.mint,
                    keeps_folders=host.keeps_folders,
                ),
                keyed,
                filing,
            ),
        )

    async def _execute_locked_write(
        self,
        op: str,
        fn: Body[Rows[Change]],
        keyed: KeyedCall[Rows[Change]] | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        """Row-locked write (``append``, single-target ``edit``, ``chmod``) under READ COMMITTED.

        These verbs lock the live entry row with ``FOR UPDATE`` before reading its body or mode, so each read
        must observe what a rival committed while the lock waited rather than a pre-lock ``REPEATABLE READ``
        snapshot. Delegates to :meth:`_execute_topology`, which opens the same ``topology_execution_options``
        isolation level without taking the mount-wide topology lock.
        """
        return await self._execute_topology(op, fn, keyed, filing)

    async def _execute_topology(
        self,
        op: str,
        fn: Body[Rows[Change]],
        keyed: KeyedCall[Rows[Change]] | None = None,
        filing: Filing | None = None,
    ) -> Rows[Change]:
        """One serialized topology batch under topology isolation, taking held advisories on return.

        A change made through a session carries *filing*, and its body runs innermost in :func:`recorded`.
        """
        options = topology_execution_options(self._host.profile)
        noted = recorded(fn, filing, op=op, answer=Rows[Change], host=self._host)
        body = fenced(self._replays.kept(noted, keyed), self._host)
        outcome = await self._mutate(op, body, options, Rows[Change], keyed)
        return self._host.take_advisories(outcome)

    async def _mutate(
        self,
        op: str,
        fn: Body[A],
        options: dict[str, str | bool],
        answer: type[A],
        keyed: KeyedCall[A] | None = None,
    ) -> A:
        """The shared mutation runner: commit iff the batch succeeded, and a refusal is the *answer* of its verb.

        A retryable outcome discards the session and restarts the whole
        method from its first read; a failed batch returns classified
        errors and the session rolls back on exit.

        Where the engine keeps planner statistics through vfs, a
        successful batch detects, inside this same transaction and
        before the commit, whether SQLite's growth listing names one of
        the mount's indexed tables; the analysis of a crossing runs
        after the write returns, in the host's own task, out of the
        caller's reach. The runner never reports a statistics failure;
        the public runner that returns next does, as an advisory. A
        commit whose outcome is unknown answers in doubt after one
        attempt and requests no analysis.

        A *keyed* attempt first looks for its kept answer, in a read of its
        own, and returns a hit or a refusal with no writer; a miss claims
        its key as the writer's first statement.
        """
        if (refusal := await self._host.ensure_ready()) is not None:
            return refused(op, refusal, answer=answer)
        due: frozenset[str] | ResultError = frozenset()

        async def attempt() -> A:
            nonlocal due
            due = frozenset()
            miss = None if keyed is None else await self._replays.lookup(keyed)
            if isinstance(miss, Outcome):
                return miss
            async with self._host.session_factory() as session:
                await session.connection(execution_options=options)
                if miss is not None and (claimed := await self._replays.claim(session, miss)) is not None:
                    return claimed
                result = await fn(session)
                if result.success:
                    if self._host.statistics_enabled:
                        due = await self._host.detect_due(await session.connection())
                    await commit(session, self._host.profile, self._host.engine.dialect)
                return result

        try:
            result = await self._host.with_retry(attempt)
        except (StaleSnapshot, CommitInDoubt, SQLAlchemyError, OSError) as exc:
            return refused(op, self._host.classify_failure(exc, context=op), answer=answer)
        if isinstance(due, frozenset) and due:
            self._host.request_analysis()
        return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _keyed_payload(call: KeyedStorageCall) -> dict[str, object]:
    """Canonical replay-digest mapping for typed keyed *call* with every default filled."""
    match call:
        case WriteCall():
            return {
                "entries": call.entries,
                "if_vids": call.if_vids,
                "if_absent": call.if_absent,
                "append": call.append,
                "parents": call.parents,
            }
        case EditCall():
            return {"targets": targets_of(call.path, call.paths), "edits": call.edits, "if_vids": call.if_vids}
        case DeleteCall():
            return {"targets": targets_of(call.path, call.paths), "cascade": call.cascade, "if_vids": call.if_vids}
        case RestoreCall():
            return {
                "targets": targets_of(call.path, call.paths),
                "to": call.to,
                "parents": call.parents,
                "if_vids": call.if_vids,
            }
        case MkdirCall():
            return {"path": call.path, "parents": call.parents, "exist_ok": call.exist_ok}
        case MoveCall():
            return {
                "operations": call.operations,
                "replace": call.replace,
                "if_vids": call.if_vids,
                "if_dest_vids": call.if_dest_vids,
            }
        case CopyCall():
            return {
                "operations": call.operations,
                "replace": call.replace,
                "if_vids": call.if_vids,
                "if_dest_vids": call.if_dest_vids,
            }
        case MkedgeCall():
            return {"edges": call.edges, "provenance": call.provenance}
        case RmedgeCall():
            return {"edges": call.edges}
        case GrantCall():
            return {
                "path": call.path,
                "principal": plain(call.principal),
                "level": cast("GrantLevel", plain(call.level)),
            }
        case RevokeCall():
            return {"path": call.path, "principal": plain(call.principal)}
        case _:  # pragma: no cover - exhaustive over KeyedStorageCall
            assert_never(call)
