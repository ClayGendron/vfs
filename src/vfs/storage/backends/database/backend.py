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
first routed op or at ``first_touch``, on the caller's loop. Each protocol method runs in one
session under retry: a retryable outcome restarts it from its first read, and a driver failure
that escapes retry returns a classified answer, never an exception. A commit whose outcome
is unknown is never run again: it answers ``vfs.unavailable.in_doubt``, and the caller reads first.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast

from sqlalchemy.exc import SQLAlchemyError

from vfs.authority import Authority
from vfs.deadline import WALL_TIME_BUDGET
from vfs.models import Observation
from vfs.models.entry import APPEND_STATES_NO_BIT
from vfs.models.rows import PGVECTOR_INDEX_MAX_DIMENSION
from vfs.offload import offload_pool
from vfs.ops import ADDITIVE_WRITE, TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT, VERB_RUNGS
from vfs.paths import TRASH_ROOT, Path, address_of
from vfs.pattern_matching import PatternError, ScopeChannel, folds
from vfs.rendering.registry import RendererRegistry
from vfs.rendering.seam import RenderLimits
from vfs.results import ErrorKind, Outcome, ResultError, Rows, Severity, classified, refused
from vfs.storage.backends.database.addressing import addressed_by
from vfs.storage.backends.database.authorized import admit_destinations, fenced, opening, remember
from vfs.storage.backends.database.commits import CommitInDoubt, commit
from vfs.storage.backends.database.descent import ROOT
from vfs.storage.backends.database.dialects import (
    PGVECTOR_ANN_VERSION,
    PGVECTOR_ITERATIVE_SCAN,
    StaleSnapshot,
    op_execution_options,
    topology_execution_options,
    write_execution_options,
)
from vfs.storage.backends.database.drivers import record_place_of
from vfs.storage.backends.database.edges import mkedge_rows, rmedge_rows
from vfs.storage.backends.database.embed import EMBED_CONCURRENCY, EMBED_TIMEOUT_SECONDS, unit_vector
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.failures import plain
from vfs.storage.backends.database.grep import grep_rows
from vfs.storage.backends.database.integrity import BodyCheck
from vfs.storage.backends.database.keyset import page_refused
from vfs.storage.backends.database.labels import Relabel, Relabeller
from vfs.storage.backends.database.listings import ls_rows, tree_rows
from vfs.storage.backends.database.maintenance import MaintenanceContext, rebuild, refresh
from vfs.storage.backends.database.modes import chmod_rows
from vfs.storage.backends.database.point_reads import read_rows, stat_rows
from vfs.storage.backends.database.reads import admit_scope, effective_columns, glob_rows
from vfs.storage.backends.database.replays import ReplayStore, checked_replay_hours
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.backends.database.rights import (
    RightsCache,
    Visibility,
    WriteGate,
    add_member_rows,
    denied,
    grant_rows,
    remove_member_rows,
    resolve_authority,
    revoke_rows,
    set_posture,
    unauthenticated_refusals,
)
from vfs.storage.backends.database.rights_reads import held, listed_grants
from vfs.storage.backends.database.scoped_gate import ScopedGate, scoped_gate, scoped_refusals
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.search import VectorLeg, search_rows
from vfs.storage.backends.database.topology import transfer_rows
from vfs.storage.backends.database.trash import delete_rows, destroy_rows, restore_rows
from vfs.storage.backends.database.traverse import GraphRequest, Site, traverse_rows
from vfs.storage.backends.database.writes import append_rows, edit_rows, measured_entries, mkdir_rows, write_rows
from vfs.storage.protocol import HOLDS, storage_ops, targets_of
from vfs.storage.ranking import Ranker
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping

    from sqlalchemy.engine import URL
    from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

    from vfs.embedding import EmbeddingProvider
    from vfs.models import Edge, Entry
    from vfs.models.vector import NativeEmbeddingConfig
    from vfs.ops import ByteRange, CaseMode, GrepOutputMode, Needs, Op, Rung
    from vfs.paths import ObjectKind
    from vfs.storage import RecordPlace, ResolvedPair
    from vfs.storage.backends.database.replays import KeyedCall
    from vfs.storage.backends.database.rights import Resolution
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.vid import Vid

T = TypeVar("T")

_SYSTEM = Authority.system()

QUERY_VECTOR_CACHE = 256
"""Embedded queries remembered per mount — a re-asked question costs no provider call."""


class DatabaseStorage:
    """One mount's portable database backend over SQLAlchemy Core.

    ``url`` is a string or a SQLAlchemy ``URL``. Any dialect but SQLite and Postgres is served the generic floor,
    is withheld ``search``, and logs one ``WARNING`` on the ``vfs.storage.backends.database.engine`` logger.

    *posture* is what everyone holds at the root of a freshly provisioned mount — ``open``, ``shared`` or
    ``private``. It is planted once, at first touch: a mount that already exists keeps its stored posture,
    and only the ``set_posture`` verb changes it.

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
    pass, a ``destroy`` of the trash's head, gives back the space of expired answers. An answer is kept only when
    every value in its extras and its errors' ``data`` is a ``dict`` with ``str`` keys, a ``list``, a ``str``, an
    ``int``, a ``float``, a ``bool``, ``None`` or a ``datetime``; a ``str`` or ``int`` subclass is kept as its plain
    value, so a subclass that adds an extra knows what is kept.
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
        if trash_days < 0:
            raise ValueError(f"trash_days must be non-negative, got {trash_days}")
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
        )
        # Resolved authorities, one per subject set, revalidated by their stamps and the relabels in flight.
        self._rights = RightsCache()
        self._replays = ReplayStore(self._host, hours)
        self._trash_days = trash_days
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
        and withholds ``search``: ranked search needs a cosine distance
        in the engine, which only a tuned profile declares.
        """
        withheld: set[Op] = set()
        if self._host.profile.vector_distance == "none":
            withheld.add("search")
        return storage_ops(self) - withheld

    def traits(self) -> Mapping[str, str]:
        declared = {
            "version_encoding": "per_entry64",
            "arbitration": self._host.profile.arbitration,
            "grep_tier": "indexed",
            "grep_staleness": "overlay",
            "search_signals": "hybrid" if self._host.embedder is not None else "lexical",
            "search_staleness": "overlay",
            "listing_cursor": "keyset",
            "vid": "entry_version",
            "read_check": "content_hash",
            "read_range": "engine" if self._host.profile.body_slice is not None else None,
            "durability": self._host.durability,  # read at first touch: absent before it, in memory and on the floor
            "atomic_unit": "call" if self._host.tuned else None,  # only a tuned engine's rollback is proven
            "replay": "keyed" if self._replays.keeps else None,
        }
        return {key: value for key, value in declared.items() if value is not None}

    # -------------------------------------------------------------------
    # Read family
    # -------------------------------------------------------------------

    async def read(
        self,
        *,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
        range: ByteRange | None = None,
    ) -> Rows[Observation]:
        targets, host, check = targets_of(path, observations), self._host, BodyCheck(offload_pool())
        return await self._execute(
            "read",
            self._viewed(
                "read",
                authority,
                [str(target) for target in targets],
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
            ),
        )

    async def stat(
        self,
        *,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        targets = targets_of(path, observations)
        host = self._host
        return await self._execute(
            "stat",
            self._viewed(
                "stat",
                authority,
                [str(target) for target in targets],
                lambda session, view: stat_rows(
                    session, host.tables, host.profile, host.membership_budget, targets, columns, view, mint=host.mint
                ),
            ),
        )

    async def ls(
        self,
        *,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        targets = targets_of(path, observations, default=ROOT)
        if (unpaged := page_refused("ls", targets, after=after, limit=limit)) is not None:
            return unpaged
        host = self._host
        return await self._execute(
            "ls",
            self._viewed(
                "ls",
                authority,
                [str(target) for target in targets],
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
            ),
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
    ) -> Rows[Observation]:
        if (unpaged := page_refused("tree", [path], after=after, limit=limit, max_depth=max_depth)) is not None:
            return unpaged
        host = self._host
        return await self._execute(
            "tree",
            self._viewed(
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
            ),
        )

    # -------------------------------------------------------------------
    # Traversal family
    # -------------------------------------------------------------------

    async def traverse(
        self,
        *,
        method: str,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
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
        seeds = [path] if path is not None else [row.path for row in observations or []]
        request = GraphRequest(
            method,
            depth,
            tuple(edge_types),
            tuple(edge_types_not),
            minimal,
            limit,
            effective_columns(columns, content=False),
        )
        return await self._execute(
            "traverse",
            self._viewed(
                "traverse",
                authority,
                [str(seed) for seed in seeds],
                lambda session, view: traverse_rows(
                    session, Site(host.tables, host.profile, host.membership_budget, host.mint), request, seeds, view
                ),
            ),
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
    ) -> Rows[Observation]:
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
        gate = scoped_gate(anonymous, patterns, admitted, (), self._glob_wall_seconds, fold=fold)
        return await self._execute(
            "glob",
            self._viewed(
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
                scoped=gate,
            ),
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
    ) -> Rows[Observation]:
        try:
            admitted = admit_scope(scope, "globs")
        except PatternError as exc:
            return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))
        host = self._host
        gate = scoped_gate(self._named(authority).is_anonymous, globs, admitted, (), self._grep_wall_seconds)
        return await self._execute(
            "grep",
            self._viewed(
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
                scoped=gate,
            ),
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
        observations: list[Observation] | None = None,
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        try:
            admitted = admit_scope(scope, "globs")
        except PatternError as exc:
            return refused("search", classified(ErrorKind.invalid, detail=str(exc)))
        if (refusal := await self._host.ensure_ready()) is not None:
            return refused("search", refusal)
        scoped = bool(ext or ext_not or globs or globs_not or observations or scope)
        vector, records = await self._vector_leg_for(query, scoped=scoped)
        host = self._host
        piped = tuple(str(row.path) for row in observations or ())
        gate = scoped_gate(self._named(authority).is_anonymous, globs, admitted, piped, self._search_wall_seconds)
        return await self._execute(
            "search",
            self._viewed(
                "search",
                authority,
                [*addressed_by(globs), *piped] if gate is None else (),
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
                    observations=observations,
                    columns=columns,
                    wall_seconds=self._search_wall_seconds,
                    dialect_name=self._host.profile.name,
                    vector=vector,
                    ranker=self._ranker,
                    records=records,
                    scope=admitted,
                    mint=self._host.mint,
                ),
                scoped=gate,
            ),
        )

    async def _vector_leg_for(self, query: str, *, scoped: bool) -> tuple[VectorLeg | None, list[ResultError]]:
        """Embed *query* in the mount's space and name the tier that will serve it.

        No provider, a stale stored space, or a provider that fails to
        embed the query each answer ``None`` with a record — the lexical
        leg alone serves, and the envelope says why. The tier is inferred
        from configuration: ``native_ann`` where the profile declares an
        index the planner may use, one is provisioned, the scope does not
        defeat it and pgvector is 0.8 or later, whose iterative scan fills
        the window past ``ef_search``; ``native_exact`` otherwise.
        """
        provider = self._host.embedder
        if provider is None:
            note = classified(
                ErrorKind.unavailable,
                severity=Severity.info,
                detail="no embedding provider is configured; the lexical leg alone answered",
                data={"leg": "vector", "reason": "no_provider"},
            )
            return None, [note]
        stored = self._host.embedding_identity
        if self._host.embedding_stale and stored is not None:
            note = classified(
                ErrorKind.conflict,
                severity=Severity.warning,
                detail=(
                    f"the stored embeddings belong to {stored[0]!r} at {stored[1]} but the mount is configured for "
                    f"{provider.model_id!r}; the lexical leg alone answered; run rebuild to migrate"
                ),
                data={
                    "leg": "vector",
                    "reason": "stale_identity",
                    "stored": stored[0],
                    "configured": provider.model_id,
                },
            )
            return None, [note]
        try:
            embedded = await self._embed_query(provider, query)
        except Exception as exc:  # the provider's failure is an operating condition, never a raise
            note = classified(
                ErrorKind.unavailable,
                severity=Severity.warning,
                detail=f"embedding the query failed ({type(exc).__name__}: {exc}); the lexical leg alone answered",
                retryable=True,
                data={"leg": "vector", "reason": "embed_failed", "provider": provider.model_id},
            )
            return None, [note]
        profile = self._host.profile
        indexed = self._host.native_embedding is not None and self._ann_indexed()
        filled = (self._host.vector_version or ()) >= PGVECTOR_ANN_VERSION
        ann = profile.vector_distance == "ann" and indexed and filled and (not scoped or profile.ann_honours_scope)
        prelude = PGVECTOR_ITERATIVE_SCAN if ann else None
        return VectorLeg(embedded, provider.model_id, "native_ann" if ann else "native_exact", prelude), []

    def _ann_indexed(self) -> bool:
        """Whether the mount provisions an ANN index — pgvector's, within its width cap, today."""
        native = self._host.native_embedding
        return (
            self._host.profile.name == "postgresql"
            and native is not None
            and native.dimension <= PGVECTOR_INDEX_MAX_DIMENSION
        )

    async def _embed_query(self, provider: EmbeddingProvider, query: str) -> list[float]:
        """The query's unit vector, memoised per space under the search wall budget."""
        key = (provider.model_id, query)
        cached = self._query_vectors.get(key)
        if cached is not None:
            self._query_vectors.move_to_end(key)
            return cached
        vector = unit_vector(await asyncio.wait_for(provider.embed_query(query), self._search_wall_seconds))
        self._query_vectors[key] = vector
        while len(self._query_vectors) > QUERY_VECTOR_CACHE:
            self._query_vectors.popitem(last=False)
        return vector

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
    ) -> Rows[Observation]:
        host = self._host
        if request_key is not None and (unkeyed := self._replays.refusal("write", request_key, authority)) is not None:
            return unkeyed
        entries, refusals = await measured_entries(entries, offload_pool())
        if refusals:
            return refused("write", *refusals)
        if append and (len(entries) != 1 or entries[0].kind == "directory"):
            return refused("write", classified(ErrorKind.invalid, detail="an append takes one file"))
        if append and entries[0].executable is not None:
            return refused("write", classified(ErrorKind.invalid, detail=APPEND_STATES_NO_BIT))
        if append and (if_vids or {}).get(entries[0].path) == ABSENT:
            refusal = classified(
                ErrorKind.invalid, detail="an append takes no ABSENT: an append to an absent path already creates it"
            )
            return refused("write", refusal)
        # A write that only creates or only appends replaces no stored byte, so an occupied target is judged at
        # the rung of a creation; so is a call whose every file carries the mark, whose rung is the call's own.
        required = if_vids or {}
        marked = [required.get(e.path) == ABSENT for e in entries if e.kind != "directory"]
        needs = ADDITIVE_WRITE if if_absent or append or (marked and all(marked)) else VERB_RUNGS["write"]
        call = {"entries": entries, "if_vids": if_vids, "if_absent": if_absent, "append": append, "parents": parents}
        keyed = await self._keyed("write", request_key, authority, call)
        assert not isinstance(keyed, Rows), "a write's key was refused before its entries were measured"

        async def run(session: AsyncSession) -> Rows[Observation]:
            gate = await self._gate(session, authority, needs)
            if isinstance(gate, ResultError):
                return refused("write", gate)
            if refusals := await gate.targets(session, [e.path for e in entries], "upsert", parents=parents):
                return refused("write", *refusals)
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
                    authority=self._named(authority),
                    executor=offload_pool(),
                    primary=needs.primary,
                    mint=host.mint,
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
                authority=self._named(authority),
                if_vids=if_vids,
                mint=host.mint,
            )

        runner = self._execute_append if append else self._execute_file_write
        return await runner("write", run, keyed)

    async def chmod(
        self,
        *,
        executable: bool,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        targets = targets_of(path, observations)
        host = self._host

        async def run(session: AsyncSession) -> Rows[Observation]:
            gate = await self._gate(session, authority, VERB_RUNGS["chmod"])
            if isinstance(gate, ResultError):
                return refused("chmod", gate)
            return await chmod_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                targets=targets,
                executable=executable,
                gate=gate,
                mint=host.mint,
            )

        # The rows are locked and then read, so the reads must see what a rival committed while the lock waited.
        return await self._execute_topology("chmod", run)

    async def edit(
        self,
        *,
        edits: list[EditOperation],
        path: Path | None = None,
        observations: list[Observation] | None = None,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        targets = targets_of(path, observations)
        host = self._host
        call = {"targets": targets, "edits": edits, "if_vids": if_vids}
        if isinstance(keyed := await self._keyed("edit", request_key, authority, call), Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[Observation]:
            gate = await self._gate(session, authority, VERB_RUNGS["edit"])
            if isinstance(gate, ResultError):
                return refused("edit", gate)
            if refusals := await gate.targets(session, targets, "modify"):
                return refused("edit", *refusals)
            return await edit_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                edits=edits,
                targets=targets,
                authority=self._named(authority),
                executor=offload_pool(),
                if_vids=if_vids,
                mint=host.mint,
            )

        return await self._execute_file_write("edit", run, keyed)

    async def delete(
        self,
        *,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        cascade: bool = True,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        targets = targets_of(path, observations)
        call = {"targets": targets, "cascade": cascade, "if_vids": if_vids}
        if isinstance(keyed := await self._keyed("delete", request_key, authority, call), Rows):
            return keyed

        async def gate(session: AsyncSession) -> list[ResultError]:
            checks = await self._gate(session, authority, VERB_RUNGS["delete"])
            if isinstance(checks, ResultError):
                return [checks]
            if refusals := await checks.targets(session, targets, "modify"):
                return refusals
            return await checks.subtrees(session, targets, checks.needs.primary) if cascade else []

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
                authority=authority,
                gate=gate,
                if_vids=if_vids,
                mint=self._host.mint,
            ),
            keyed,
        )

    async def restore(
        self,
        *,
        path: Path | None = None,
        observations: list[Observation] | None = None,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        targets = targets_of(path, observations)
        call = {"targets": targets, "if_vids": if_vids}
        if isinstance(keyed := await self._keyed("restore", request_key, authority, call), Rows):
            return keyed
        checks: WriteGate | None = None

        async def gate(session: AsyncSession) -> list[ResultError]:
            nonlocal checks
            resolved = await self._gate(session, authority, VERB_RUNGS["restore"])
            if isinstance(resolved, ResultError):
                return [resolved]
            checks = resolved
            return await checks.anonymous(session, targets)

        async def permit(
            session: AsyncSession, target: Path, row: Mapping[Any, Any] | None, verdict: ResultError | None
        ) -> ResultError | None:
            """The caller's verdict on one target, worded from the path it sent.

            A deleted row is judged at its own path with the label it kept; a live occupant the caller may
            see is left to the ladder's exists. A row it cannot see is absent, or denied on the road.
            """
            assert checks is not None
            if checks.whole:
                return None
            if (trashed := address_of(str(target)).trashed) and (row is None or not checks.view.shows(row)):
                return classified(ErrorKind.not_found, target)
            if row is None or not checks.view.shows(row):
                door = row is not None and row["kind"] == "directory"
                if door and await checks.view.road(session, [target], trashed=True):
                    return denied(target)
                return await checks.missing(session, target)
            if row["deleted_at"] is None:
                return None
            refusal = checks.row(target, row["path"], row["owner_id"], row["everyone_level"], checks.needs.primary)
            if refusal is None and row["kind"] == "directory":
                beneath = await checks.subtrees(session, [Path._brand(row["path"])], checks.needs.primary)
                refusal = denied(target) if beneath else None
            if refusal is None and verdict is not None and verdict.path != target and not trashed:
                # The ladder named an ancestor: it is worded over what the caller may see.
                return await checks.missing(session, target)
            return refusal

        return await self._execute_topology(
            "restore",
            lambda session: restore_rows(
                session,
                self._host.tables,
                self._host.profile,
                self._host.parameter_budget,
                self._host.membership_budget,
                targets=targets,
                authority=authority,
                gate=gate,
                permit=permit,
                reach=lambda row: checks is None or checks.whole or checks.view.holds(row, checks.needs.primary),
                hint=lambda session, errors: cast("WriteGate", checks).view.hint(session, errors),
                if_vids=if_vids,
                mint=self._host.mint,
            ),
            keyed,
        )

    async def destroy(
        self,
        *,
        path: Path,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        checks: WriteGate | None = None

        async def gate(session: AsyncSession) -> list[ResultError]:
            nonlocal checks
            resolved = await self._gate(session, authority, VERB_RUNGS["destroy"])
            if isinstance(resolved, ResultError):
                return [resolved]
            checks = resolved
            stored = Path._brand(address_of(str(path)).stored)
            return [] if path == TRASH_ROOT else await checks.anonymous(session, [stored])

        outcome = await self._execute_topology(
            "destroy",
            lambda session: destroy_rows(
                session,
                self._host.tables,
                self._host.profile,
                self._host.membership_budget,
                path=path,
                trash_days=self._trash_days,
                authority=self._named(authority),
                gate=gate,
                shows=lambda row: checks is None or checks.whole or checks.view.shows(row),
                mint=self._host.mint,
            ),
        )
        # The retention pass at the trash's head also gives back the space of expired kept answers.
        return await self._replays.reclaim(outcome, self._execute_maintenance) if path == TRASH_ROOT else outcome

    async def mkdir(
        self,
        *,
        path: Path,
        parents: bool = False,
        exist_ok: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        host = self._host
        call = {"path": path, "parents": parents, "exist_ok": exist_ok}
        if isinstance(keyed := await self._keyed("mkdir", request_key, authority, call), Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[Observation]:
            gate = await self._gate(session, authority, VERB_RUNGS["mkdir"])
            if isinstance(gate, ResultError):
                return refused("mkdir", gate)
            if refusals := await gate.targets(session, [path], "create", parents=parents):
                return refused("mkdir", *refusals)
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

        return await self._execute_file_write("mkdir", run, keyed)

    async def move(
        self,
        *,
        operations: list[ResolvedPair],
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        call = {"operations": operations, "if_vids": if_vids}
        if isinstance(keyed := await self._keyed("move", request_key, authority, call), Rows):
            return keyed
        return await self._execute_transfer("move", operations, if_vids=if_vids, authority=authority, keyed=keyed)

    async def copy(
        self,
        *,
        operations: list[ResolvedPair],
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        if isinstance(keyed := await self._keyed("copy", request_key, authority, {"operations": operations}), Rows):
            return keyed
        return await self._execute_transfer("copy", operations, authority=authority, keyed=keyed)

    async def mkedge(
        self,
        *,
        edges: list[Edge],
        provenance: str = "system",
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        host = self._host
        call = {"edges": edges, "provenance": provenance}
        if isinstance(keyed := await self._keyed("mkedge", request_key, authority, call), Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[Observation]:
            gate = await self._gate(session, authority, VERB_RUNGS["mkedge"])
            if isinstance(gate, ResultError):
                return refused("mkedge", gate)
            refusals = await gate.targets(session, [edge.source for edge in edges], "modify")
            refusals += await gate.targets(session, [edge.target for edge in edges], "read")
            if refusals:
                return refused("mkedge", *refusals)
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

        return await self._execute_file_write("mkedge", run, keyed)

    async def rmedge(
        self,
        *,
        edges: list[Edge],
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Observation]:
        host = self._host
        if isinstance(keyed := await self._keyed("rmedge", request_key, authority, {"edges": edges}), Rows):
            return keyed

        async def run(session: AsyncSession) -> Rows[Observation]:
            gate = await self._gate(session, authority, VERB_RUNGS["rmedge"])
            if isinstance(gate, ResultError):
                return refused("rmedge", gate)
            if refusals := await gate.targets(session, [edge.source for edge in edges], "modify"):
                return refused("rmedge", *refusals)
            # A target the caller cannot name is folded into the per-row record an absent one gets.
            targets = [edge.target for edge in edges]
            unnamed = {str(target) for target in targets} - await gate.named(session, targets)
            return await rmedge_rows(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                edges=edges,
                authority=authority,
                unnamed=unnamed,
            )

        return await self._execute_file_write("rmedge", run, keyed)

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
    ) -> Rows[Observation]:
        """Give *principal* (a ``sub`` or a ``group:`` id) *level* on *path* and below."""
        principal, level = plain(principal), cast("GrantLevel", plain(level))
        call = {"path": path, "principal": principal, "level": level}
        if isinstance(keyed := await self._keyed("grant", request_key, authority, call), Rows):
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
    ) -> Rows[Observation]:
        """Remove *principal*'s row on *path*; a missing row is a warning."""
        principal = plain(principal)
        call = {"path": path, "principal": principal}
        if isinstance(keyed := await self._keyed("revoke", request_key, authority, call), Rows):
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

    async def set_posture(
        self, *, path: Path, posture: Posture, authority: Authority | None = None
    ) -> Rows[Observation]:
        """Set what everyone holds at *path* and below, named by the rung: ``none`` up to ``read_write``.

        The posture row commits first and is in force from then on; the
        verb then waits while the labels beneath it are rewritten, one
        bounded chunk per transaction, finishing any relabel an earlier
        call left pending on the way. The result reports the rows
        rewritten, the statements and the transactions it took.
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

    async def grants(self, *, path: Path, authority: Authority | None = None) -> Rows[Observation]:
        """The grant rows on *path* and its ancestors this authority may see."""
        who = self._named(authority)
        return await self._execute("grants", lambda session: listed_grants(session, self._host, self._gate, who, path))

    async def holds(self, *, path: Path, level: Rung, authority: Authority | None = None) -> Rows[Observation]:
        """Say whether ``authority`` holds ``level`` at ``path``. Nothing is written. A failed result says why not."""
        who = self._named(authority)
        return await self._execute(HOLDS, lambda session: held(session, self._host, self._gate, who, path, level))

    async def add_member(self, *, group: str, member: str, authority: Authority | None = None) -> Rows[Observation]:
        """Make *member* a direct member of *group* — the system actor only."""
        host = self._host
        who = self._named(authority)
        return await self._execute_write(
            "add_member",
            lambda session: add_member_rows(
                session, host.tables, host.profile, host.membership_budget, group=group, member=member, authority=who
            ),
        )

    async def remove_member(self, *, group: str, member: str, authority: Authority | None = None) -> Rows[Observation]:
        """Remove *member*'s direct membership of *group* — the system actor only."""
        who = self._named(authority)
        return await self._execute_write(
            "remove_member",
            lambda session: remove_member_rows(session, self._host.tables, group=group, member=member, authority=who),
        )

    # -------------------------------------------------------------------
    # Admin verbs — beside close(), outside the routed surface
    # -------------------------------------------------------------------

    async def first_touch(self) -> Outcome:
        """Provision-or-verify now instead of at the first routed op."""
        if (refusal := await self._host.ensure_ready()) is not None:
            return Outcome(ops=("first_touch",), errors=[refusal])
        return Outcome(ops=("first_touch",))

    async def install_extensions(self) -> Rows[Observation]:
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
        return Rows[Observation](ops=("install_extensions",))

    async def rebuild(self) -> Rows[Observation]:
        """The full index pass; its contract is :class:`~vfs.storage.protocol.SupportsRebuild`'s."""
        return await rebuild(self._maintenance())

    async def refresh(self) -> Rows[Observation]:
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
            execute=self._execute,
            execute_maintenance=self._execute_maintenance,
            execute_leased=self._execute_leased,
            rows=self._rows,
            verb=verb,
        )

    async def close(self) -> None:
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
        return await resolve_authority(
            session,
            host.tables,
            host.profile,
            host.membership_budget,
            self._named(authority),
            self._rights if cached else None,
        )

    def _viewed(
        self,
        op: Op,
        authority: Authority | None,
        addressed: Iterable[str],
        build: Callable[[AsyncSession, Visibility | None], Awaitable[Rows[Observation]]],
        *,
        scoped: ScopedGate | None = None,
    ) -> Callable[[AsyncSession], Awaitable[Rows[Observation]]]:
        """A read body run under the call's view — ``None`` when the view is the whole mount.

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

        async def run(session: AsyncSession) -> Rows[Observation]:
            resolution = await self._resolution(session, who)
            if isinstance(resolution, ResultError):
                return refused(op, resolution)
            if scoped is not None:
                refusals = await scoped_refusals(session, host, who, scoped, rung)
            else:
                refusals = await unauthenticated_refusals(
                    session, host.tables, host.profile, host.membership_budget, who, judged, rung
                )
            if refusals:
                return refused(op, *refusals)
            if resolution.at("read").whole:
                return await build(session, None)
            view = Visibility(
                resolution,
                rung,
                host.tables,
                host.profile,
                host.membership_budget,
                host.parameter_budget,
                road=not who.is_anonymous,
                owner=None if who.is_system else who.owner_subject,
            )
            await view.prepare(session)
            return await build(session, view)

        return run

    async def _gate(
        self, session: AsyncSession, authority: Authority | None, needs: Needs, *, cached: bool = True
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
        body: Callable[[AsyncSession, WriteGate, Authority, int], Awaitable[Rows[Observation]]],
        keyed: KeyedCall | None = None,
    ) -> Rows[Observation]:
        """A grant-table write in one writer transaction: the lock, then the gate, then the body.

        The revision bump is the transaction's first statement, so rival
        admin writes serialize behind it; the gate is resolved under it,
        uncached, and judges what those rivals committed.
        """
        who = self._named(authority)
        tables = self._host.tables

        async def run(session: AsyncSession) -> Rows[Observation]:
            await seam("grants:before-lock")
            revision = await bump_revision(session, tables)
            gate = await self._gate(session, who, VERB_RUNGS[op], cached=False)
            if isinstance(gate, ResultError):
                return refused(op, gate)
            await seam("grants:before-write")
            return await body(session, gate, who, revision)

        return await self._execute_write(op, run, keyed)

    async def _settled(self, written: Rows[Observation]) -> Rows[Observation]:
        """*written*, a posture verb's result, once every pending relabel has run to its end.

        One chunk per writer transaction, each bounded by the dialect's
        piece and row caps, so no transaction holds a subtree's worth of
        locks; a chunk that fails leaves its mark for the next call. The
        warnings *written* carried ride out on the final answer.
        """
        host = self._host
        relabeller = Relabeller(host.tables, host.profile, host.membership_budget)
        grants = (written.model_extra or {}).get("grants")
        done = Relabel(0, 0, 0)
        step: Relabel | None = None

        async def chunk(session: AsyncSession) -> Rows[Observation]:
            nonlocal step
            step = await relabeller.step(session)
            return Rows[Observation](ops=("set_posture",))

        while True:
            outcome = await self._execute_maintenance("set_posture", chunk)
            if not outcome.success:
                failed = [*written.errors, *outcome.errors]
                return Rows[Observation](ops=("set_posture",), grants=grants, errors=failed)
            if step is None:
                break
            done = done.plus(step)
            await seam("relabel:after-chunk")
        errors, relabel = list(written.errors), done._asdict()
        return Rows[Observation](ops=("set_posture",), grants=grants, errors=errors, relabel=relabel)

    async def _execute(self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]]) -> Rows[Observation]:
        """One op = one session under retry; failures come back classified.

        A declared op-isolation pin is stamped on the connection up front
        so every chunked statement observes one committed snapshot.
        """
        if (refusal := await self._host.ensure_ready()) is not None:
            return refused(op, refusal)
        try:
            return await self._rows(op, fn)
        except (StaleSnapshot, SQLAlchemyError, OSError) as exc:
            # SQLAlchemyError and not just DBAPIError: pool exhaustion is an operating condition, never a raise.
            return refused(op, self._host.classify_failure(exc, context=op))

    async def _rows(self, op: str, fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
        """One read session under retry, answering whatever *fn* answers; driver failures escape raw.

        ``_execute`` wraps this with first touch and classification for the verbs; the embed step calls it
        bare, past first touch, for selects that answer rows rather than envelopes.
        """

        async def attempt() -> T:
            async with self._host.session_factory() as session:
                if options := op_execution_options(self._host.profile, writer=False):
                    await session.connection(execution_options=options)
                return await fn(session)

        return await self._host.with_retry(attempt)

    async def _keyed(
        self, op: str, request_key: str | None, authority: Authority | None, arguments: Mapping[str, object]
    ) -> KeyedCall | Rows[Observation] | None:
        """A keyed call's refusal or its digests, from its effective *arguments*; ``None`` for a keyless call."""
        return None if request_key is None else await self._replays.prepare(op, request_key, authority, arguments)

    async def _execute_write(
        self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]], keyed: KeyedCall | None = None
    ) -> Rows[Observation]:
        """A public verb's batch = one writer transaction, committed iff the plan succeeded.

        The connection carries ``vfs_writer`` so SQLite opens the transaction ``BEGIN IMMEDIATE`` — the write lock is
        held from the plan's first read. This is the public verbs' runner, so the answer takes the host's held
        advisories at its one return; a maintenance commit, whose answer discards its errors, goes through
        :meth:`_execute_maintenance` and never does. Grants, membership and posture run here at the op pin.
        """
        options = op_execution_options(self._host.profile, writer=True)
        outcome = await self._mutate(op, fenced(self._replays.kept(fn, keyed), self._host), options, keyed)
        return self._host.take_advisories(outcome)

    async def _execute_file_write(
        self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]], keyed: KeyedCall | None = None
    ) -> Rows[Observation]:
        """:meth:`_execute_write` at the declared write level, where a create waits for a sibling's parent bump."""
        options = write_execution_options(self._host.profile)
        outcome = await self._mutate(op, fenced(self._replays.kept(fn, keyed), self._host), options, keyed)
        return self._host.take_advisories(outcome)

    async def _execute_maintenance(
        self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]]
    ) -> Rows[Observation]:
        """An internal commit = one writer transaction whose answer is the caller's to fold or discard.

        The unfenced rebuild phases, in ``maintenance.py``, the lease's claim, beat and release, and the posture verb's
        relabel chunks commit here. Their answers never carry a held advisory: the phase folds or drops its errors, and
        a fact about the store's health must reach a caller, so it waits for the public verb that returns next.
        """
        return await self._mutate(op, fn, op_execution_options(self._host.profile, writer=True))

    async def _execute_leased(
        self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]]
    ) -> Rows[Observation]:
        """A lease-held commit under the topology pin, never the op snapshot: its fence and guards read the
        latest commit, so none fails against the run's own heartbeat."""
        return await self._mutate(op, fn, topology_execution_options(self._host.profile))

    async def _execute_transfer(
        self,
        op: Literal["move", "copy"],
        operations: list[ResolvedPair],
        *,
        if_vids: Mapping[Path, Vid | Literal["absent"]] | None = None,
        authority: Authority | None,
        keyed: KeyedCall | None = None,
    ) -> Rows[Observation]:
        """Move or copy under the gate: a moved source is modified and a copied one read, whole
        subtrees included; every destination is a creation."""
        needs = VERB_RUNGS[op]
        passing: Rung = needs.primary if op == "move" else needs.passing or needs.primary

        async def gate(session: AsyncSession) -> list[ResultError]:
            checks = await self._gate(session, authority, needs)
            if isinstance(checks, ResultError):
                return [checks]
            sources = [pair.src for pair in operations]
            refusals = await checks.targets(session, sources, "modify" if op == "move" else "read")
            refusals += await checks.targets(
                session, [pair.dest for pair in operations if pair.dest != pair.src], "create"
            )
            refusals = refusals or await checks.subtrees(session, sources, passing)
            return refusals or await admit_destinations(session, self._host, checks, op, operations)

        return await self._execute_topology(
            op,
            lambda session: transfer_rows(
                session,
                self._host.tables,
                self._host.profile,
                self._host.parameter_budget,
                self._host.membership_budget,
                op=op,
                operations=operations,
                authority=authority,
                gate=gate,
                if_vids=if_vids,
                mint=self._host.mint,
            ),
            keyed,
        )

    async def _execute_append(
        self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]], keyed: KeyedCall | None = None
    ) -> Rows[Observation]:
        """An append = one writer transaction under the topology verbs' isolation, with no serialization point.

        An append locks its row and then reads its body. That read must see what a rival committed while the lock was
        waited for, which the op snapshot, taken before the wait, would hide.
        """
        return await self._execute_topology(op, fn, keyed)

    async def _execute_topology(
        self, op: str, fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]], keyed: KeyedCall | None = None
    ) -> Rows[Observation]:
        """One batch = one serialized transaction; the point is its first statement.

        Topology options trade the op snapshot for the serialization
        point: the writer marker plus the declared topology-isolation
        pin, never ``op_isolation``. Every topology verb is public, so
        its answer takes the host's held advisories here.
        """
        options = topology_execution_options(self._host.profile)
        outcome = await self._mutate(op, fenced(self._replays.kept(fn, keyed), self._host), options, keyed)
        return self._host.take_advisories(outcome)

    async def _mutate(
        self,
        op: str,
        fn: Callable[[AsyncSession], Awaitable[Rows[Observation]]],
        options: dict[str, str | bool],
        keyed: KeyedCall | None = None,
    ) -> Rows[Observation]:
        """The shared mutation runner: commit iff the batch succeeded.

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
            return refused(op, refusal)
        due: frozenset[str] | ResultError = frozenset()

        async def attempt() -> Rows[Observation]:
            nonlocal due
            due = frozenset()
            miss = None if keyed is None else await self._replays.lookup(keyed)
            if isinstance(miss, Rows):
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
            return refused(op, self._host.classify_failure(exc, context=op))
        if isinstance(due, frozenset) and due:
            self._host.request_analysis()
        return result
