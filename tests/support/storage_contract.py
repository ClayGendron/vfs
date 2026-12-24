"""Backend-agnostic storage conformance suite — the behavior contract.

``StorageContract`` holds every test a ``StorageBackend`` must pass
identically regardless of engine: the POSIX parent/site rules, the shared
error-ordering descent ladder and per-verb leaf tables, read/ls/tree
shapes, move/copy subtree semantics, edit/delete atomicity, glob/grep
modes, per-row batch classification, version stamping, and the
populated-field mask. **Zero per-engine conditional assertions** — a
backend that needs a special case here is out of contract.

Usage: subclass in a ``test_*`` file and provide the ``storage`` fixture
yielding a fresh backend per test (dispose in the fixture when the backend
owns resources)::

    class TestMemoryConformance(StorageContract):
        @pytest.fixture
        async def storage(self) -> AsyncIterator[InMemoryStorage]:
            storage = InMemoryStorage()
            yield storage
            await storage.close()

Per-family opt-in is declared, not sniffed: tests marked
``@needs("write", ...)`` skip when the backend's ``capabilities()`` lacks
any required op — partial backends are first-class.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, Protocol, cast

import pytest
from sqlalchemy import delete as sql_delete
from sqlalchemy import insert, select, update
from ulid import ULID

from tests.support.cancelled_callers import turns_of_the_loop
from tests.support.documents import docx_bytes, pdf_bytes, pptx_bytes, xlsx_bytes
from tests.support.kernel_store import Connections
from tests.support.oracles import glob as glob_oracle
from tests.support.oracles import graph_walk, meeting_subgraph
from tests.support.plan_store import (
    ENTRY_JOIN,
    FACTS_CONJUNCT,
    REFRESH_INDEXES,
    PlanBackend,
    PlanReadings,
    bounded_access,
    carries_rights,
    decoded,
    entry_access,
    plan_readings,
)
from tests.support.shared_builds import build_once, shared_directory
from tests.support.statements import recorded as recorded_statements
from tests.support.tokens import lawful_claims
from vfs import AsyncVirtualFileSystem, _native
from vfs.authority import Authority, Principal, authority_from_token
from vfs.call_ids import Call, call_scope, ulid_at
from vfs.embedding import EmbeddingProvider
from vfs.models import (
    MEASURED_BODY,
    BodyMetrics,
    Edge,
    Entry,
    EntryRow,
    GrepHit,
    measure_bytes,
    measure_text,
)
from vfs.paths import TRASH_ROOT, TRASH_VIEW, Path
from vfs.pattern_matching import ScopeChannel, canonical_pattern, composed_pattern, escape_glob
from vfs.results import ErrorKind, Graph, Outcome, Ranking, Rows, Severity
from vfs.storage import (
    TRAIT_KEYS,
    TRAIT_VALUES,
    ResolvedPair,
    StorageBackend,
    SupportsClose,
    SupportsHistory,
    SupportsMutation,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsRebuild,
    SupportsTraits,
    SupportsTraversal,
)
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.backends.database.dialects import op_execution_options
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

needs = pytest.mark.needs
"""Ops a test requires; the gate fixture skips when capabilities lack any."""


class ConformanceBackend(
    StorageBackend,
    SupportsHistory,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsTraversal,
    SupportsMutation,
    SupportsClose,
    Protocol,
):
    """The full verb surface the suite may call; capability gating trims per test."""


def _indexed_grep_tier(storage: ConformanceBackend) -> bool:
    """Whether the backend declares the indexed grep tier (refusal gate).

    Absence fails loudly: dropping the trait would silently flip every
    tier row to a skip, which is exactly the blind spot this guards.
    Only an explicit ``"scan"`` opts a backend out of the tier rows.
    """
    tier = storage.traits().get("grep_tier") if isinstance(storage, SupportsTraits) else None
    if tier not in ("indexed", "scan"):
        pytest.fail(f"backend declares grep_tier={tier!r}; every backend must declare 'indexed' or 'scan'")
    return tier == "indexed"


def _embedder_of(storage: ConformanceBackend) -> EmbeddingProvider:
    """The backend's embedding provider; backends without one skip these rows."""
    provider = getattr(storage, "embedder", None)
    if provider is None:
        pytest.skip("backend has no embedding provider")
    return provider


async def _impatient(storage: ConformanceBackend) -> ConformanceBackend:
    """The same backend with no retention window: a deleted row expires at once."""
    set_trash_days = getattr(storage, "set_trash_days", None)
    if set_trash_days is None:
        pytest.skip("backend declares no retention window")
    assert (await set_trash_days(0)).success is True
    return storage


# What a closed storage answers, in every backend's words the same.
_IS_CLOSED = "Backend unavailable: the storage is closed; its host starts it again with first_touch()"


def _starter_of(storage: ConformanceBackend) -> Callable[[], Awaitable[Outcome]]:
    """The backend's explicit start, the one way back from ``close()``; backends without one skip these rows."""
    start = getattr(storage, "first_touch", None)
    if start is None:
        pytest.skip("backend declares no start of its own")
    return start


def _rebuilder_of(storage: ConformanceBackend) -> SupportsRebuild:
    """The backend's rebuild surface; backends without one skip these rows."""
    if not isinstance(storage, SupportsRebuild):
        pytest.skip("backend does not expose rebuild")
    return storage


async def _rows_at(storage: ConformanceBackend, path: str) -> tuple[int, int]:
    """The live and the deleted rows stored at *path*, counted in the entry table."""
    host = cast("Any", storage)._host
    entry = host.tables.entry
    stmt = select(entry.c.deleted_at.is_(None)).where(entry.c.path == path)
    async with host.session_factory() as session:
        flags = list((await session.execute(stmt)).scalars())
    return sum(flags), len(flags) - sum(flags)


def _file(path: str, body: str | bytes) -> Entry:
    """A file entry at *path* that holds *body*, as text or as bytes."""
    return Entry(path=Path(path), data=body) if isinstance(body, bytes) else Entry(path=Path(path), content=body)


async def _set_ids(storage: ConformanceBackend, root: str) -> list[str]:
    """The entry ids of the deleted set whose root is the newest deleted row at *root*."""
    host = cast("Any", storage)._host
    entry = host.tables.entry
    newest = select(entry.c.entry_id).where(entry.c.path == root, entry.c.trash_root_id == entry.c.entry_id)
    newest = newest.order_by(entry.c.deleted_at.desc(), entry.c.name_generation.desc()).limit(1)
    stmt = select(entry.c.entry_id).where(entry.c.trash_root_id == newest.scalar_subquery())
    async with host.session_factory() as session:
        return list((await session.execute(stmt)).scalars())


async def _family_rows(storage: ConformanceBackend, ids: list[str]) -> int:
    """The rows of every family table, edges included at either end, that name one of *ids*."""
    host = cast("Any", storage)._host
    t = host.tables
    family = [t.entry, t.content, t.blobs, t.versions, t.version_subjects, t.chunks, t.segments]
    total = 0
    async with host.session_factory() as session:
        for table in family:
            total += len((await session.execute(select(table.c.entry_id).where(table.c.entry_id.in_(ids)))).all())
        ends = t.edges.c.source_id.in_(ids) | t.edges.c.target_id.in_(ids)
        total += len((await session.execute(select(t.edges.c.id).where(ends))).all())
    return total


async def _edges_from_no_entry(storage: ConformanceBackend) -> int:
    """The edge rows whose source names no entry row."""
    host = cast("Any", storage)._host
    entry, edges = host.tables.entry, host.tables.edges
    orphaned = ~select(entry.c.id).where(entry.c.entry_id == edges.c.source_id).exists()
    async with host.session_factory() as session:
        return len((await session.execute(select(edges.c.id).where(orphaned))).all())


async def _live_id(storage: ConformanceBackend, path: str) -> str:
    """The entry id of the live row at *path*."""
    host = cast("Any", storage)._host
    entry = host.tables.entry
    stmt = select(entry.c.entry_id).where(entry.c.path == path, entry.c.deleted_at.is_(None))
    async with host.session_factory() as session:
        return (await session.execute(stmt)).scalar_one()


async def _fs_sources_of(storage: ConformanceBackend, path: str) -> list[str]:
    """The sources of the fs mirror edges that run to the live row at *path*."""
    host = cast("Any", storage)._host
    edges = host.tables.edges
    target = await _live_id(storage, path)
    stmt = select(edges.c.source_id).where(edges.c.edge_type == "fs", edges.c.target_id == target)
    async with host.session_factory() as session:
        return list((await session.execute(stmt)).scalars())


async def _revision_of(storage: ConformanceBackend, path: str) -> int:
    result = await storage.stat(path=Path(path))
    version = result.rows[0].version
    assert version is not None
    return version


async def _vid_of(storage: ConformanceBackend, path: str) -> str:
    """The vid a ``stat`` of *path* returns now; a row with a version always has one."""
    vid = (await storage.stat(path=Path(path))).rows[0].vid
    assert vid is not None
    return vid


# Directory names holding a LIKE metacharacter, beside the near-miss
# decoys an unescaped prefix pattern would erroneously match.
METACHAR_DIRS = ("a%b", "a_b", "a\\b", "a[1]b")
DECOY_DIRS = ("aXb", "ab", "a1b")


async def _mint_metachar_tree(storage: ConformanceBackend) -> None:
    for name in (*METACHAR_DIRS, *DECOY_DIRS):
        result = await storage.write(entries=[Entry(path=Path(f"/{name}/inner.txt"), content=name)], parents=True)
        assert result.success is True


# The graph world every graph row builds: six files under /g and nine
# authored edges, with a cycle (d → a), a cross-link (c → b) and a spur.
GRAPH_FILES: tuple[str, ...] = tuple(f"/g/{name}.md" for name in "abcdef")
GRAPH_EDGES: list[tuple[str, str, str]] = [
    ("/g/a.md", "/g/b.md", "imports"),
    ("/g/a.md", "/g/c.md", "imports"),
    ("/g/b.md", "/g/d.md", "imports"),
    ("/g/c.md", "/g/d.md", "imports"),
    ("/g/c.md", "/g/b.md", "imports"),
    ("/g/d.md", "/g/a.md", "imports"),
    ("/g/d.md", "/g/e.md", "imports"),
    ("/g/e.md", "/g/f.md", "imports"),
    ("/g/b.md", "/g/f.md", "refs"),
]


# The meeting world: a shared dependency (a → x ← b), a chain with a spur
# (c → d → e → f ← g), two routes between p and q with a third seed s on
# one of them, and a node with no edges.
MEET_FILES: tuple[str, ...] = tuple(
    f"/m/{name}.md" for name in ("a", "b", "x", "c", "d", "e", "f", "g", "p", "q", "s", "u", "v", "lone")
)
MEET_EDGES: list[tuple[str, str, str]] = [
    ("/m/a.md", "/m/x.md", "uses"),
    ("/m/b.md", "/m/x.md", "uses"),
    ("/m/c.md", "/m/d.md", "r"),
    ("/m/d.md", "/m/e.md", "r"),
    ("/m/e.md", "/m/f.md", "r"),
    ("/m/g.md", "/m/f.md", "r"),
    ("/m/p.md", "/m/u.md", "r"),
    ("/m/u.md", "/m/q.md", "r"),
    ("/m/p.md", "/m/v.md", "r"),
    ("/m/v.md", "/m/q.md", "r"),
    ("/m/s.md", "/m/v.md", "r"),
]


async def _meet_world(storage: ConformanceBackend) -> None:
    entries = [Entry(path=Path(path), content="m") for path in MEET_FILES]
    assert (await storage.write(entries=entries, parents=True)).success is True
    edges = [Edge(source=Path(source), target=Path(target), edge_type=kind) for source, target, kind in MEET_EDGES]
    assert (await storage.mkedge(edges=edges)).success is True


def _seeds(*paths: str) -> list[Path]:
    return [Path(path) for path in paths]


async def _graph_world(storage: ConformanceBackend) -> None:
    entries = [Entry(path=Path(path), content=f"body {path}") for path in GRAPH_FILES]
    assert (await storage.write(entries=entries, parents=True)).success is True
    edges = [
        Edge(source=Path(source), target=Path(target), edge_type=edge_type, weight=0.5 if target == "/g/b.md" else None)
        for source, target, edge_type in GRAPH_EDGES
    ]
    assert (await storage.mkedge(edges=edges)).success is True


async def _anchor_world(storage: ConformanceBackend) -> None:
    """A file, a row stored through the seam beneath the meta root, and an authored edge from one to the other."""
    entries = [Entry(path=Path("/docs/a.md"), content="a"), Entry(path=Path("/.vfs/bin/x"), content="")]
    assert (await storage.write(entries=entries, parents=True)).success is True
    edge = Edge(source=Path("/docs/a.md"), target=Path("/.vfs/bin/x"), edge_type="uses")
    assert (await storage.mkedge(edges=[edge])).success is True


def _nodes(result: Graph) -> dict[str, int]:
    """``path → depth`` over the nodes of a walk."""
    return {str(node.path): node.depth for node in result.nodes}


def _edges(result: Graph) -> set[tuple[str, str, str]]:
    return {(str(edge.source), str(edge.target), edge.type) for edge in result.edges}


# The scope channel's equivalence battery: each root, one at a time, under
# every arm set and exclusion set, against the same patterns composed.
SCOPE_ROOTS: tuple[str, ...] = ("/a", "/a/b", "/[x]", "/a*", "/é", "/.vfs/state")
SCOPE_ARM_SETS: tuple[tuple[str, ...], ...] = (
    ("**",),
    ("*.py",),
    ("src/**",),
    ("*.py", "src/*.md"),
    ("**/y.txt",),
    ("[ab]*",),
    ("b/**",),
    ("x/*", "*.md"),
)
SCOPE_EXCLUSION_SETS: tuple[tuple[str, ...], ...] = ((), ("*.md",), ("b/**",))
SCOPE_TRASH_ROOTS: tuple[str, ...] = ("/.vfs/trash/t", "/.vfs/trash/t/b")
SCOPE_FILES: tuple[str, ...] = ("x.py", "src/y.md", "src/z.py", "b/y.txt", "x/q.md", "a1.txt", "b2.py")
SCOPE_DECOYS: tuple[str, ...] = ("/ab/x.py", "/x/x.py", "/e/x.py", "/aa/src/z.py")


class ScopeCase(NamedTuple):
    """One equivalence case: the roots, the arms and the exclusion arms, uncomposed."""

    roots: tuple[str, ...]
    arms: tuple[str, ...]
    arms_not: tuple[str, ...]

    def composed(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The same scope as the router composes it: every root joined with every arm and exclusion arm."""
        roots = [Path(root) for root in self.roots]
        return (
            tuple(composed_pattern(root, arm) for root in roots for arm in self.arms),
            tuple(composed_pattern(root, arm) for root in roots for arm in self.arms_not),
        )

    def channel(self) -> ScopeChannel:
        return ScopeChannel(roots=tuple(Path(root) for root in self.roots), arms=self.arms, arms_not=self.arms_not)


SCOPE_CASES: tuple[ScopeCase, ...] = tuple(
    ScopeCase((root,), arms, arms_not)
    for root in SCOPE_ROOTS
    for arms in SCOPE_ARM_SETS
    for arms_not in SCOPE_EXCLUSION_SETS
)
# Several roots in one scope: one OR of root clauses, merged by path, nested and metacharacter roots together.
SCOPE_MULTI_ROOT_CASES: tuple[ScopeCase, ...] = (
    ScopeCase(("/a", "/a/b"), ("*.py",), ("b/**",)),
    ScopeCase(("/a", "/[x]", "/é", "/a*"), ("src/**",), ()),
    ScopeCase(SCOPE_ROOTS, ("**",), ("*.md",)),
)
SCOPE_TRASH_CASES: tuple[ScopeCase, ...] = tuple(
    ScopeCase((root,), arms, ()) for root in SCOPE_TRASH_ROOTS for arms in SCOPE_ARM_SETS
)
# The two prefilters a scope can take. Every case holds at most six pairs of root
# and arm, so at the declared limit all compose and only a forced plan reaches the fan.
SCOPE_PLANS: tuple[str, ...] = ("composed", "fan")


async def _scope_world(storage: ConformanceBackend) -> None:
    """The battery's tree: every root holds every scope file, decoys sit beside, and ``/t`` is deleted whole."""
    roots = [*SCOPE_ROOTS, "/t", "/t/b"]
    paths = [f"{root}/{name}" for root in roots for name in SCOPE_FILES] + list(SCOPE_DECOYS)
    entries = [Entry(path=Path(path), content=f"needle {path}") for path in dict.fromkeys(paths)]
    assert (await storage.write(entries=entries, parents=True)).success is True
    assert (await storage.delete(path=Path("/t"))).success is True


def _skip_a_proven_engine(contract: StorageContract) -> None:
    """Skip an engine-proof battery on a leg whose engine another leg already proves."""
    proven = type(contract).engine_proven_by
    if proven is not None:
        pytest.skip(f"the engine is proven by {proven}; this leg re-runs the same SQL")


def _scoped_paths(result: Rows[EntryRow] | Rows[GrepHit] | Ranking) -> list[str]:
    assert result.success is True, result.errors
    return [str(row.path) for row in result.rows]


def _hold_prefilter_plan(monkeypatch: pytest.MonkeyPatch, plan: str) -> None:
    """Hold every scope to *plan*: ``fan`` sets the composed prefilter's limit to 0, ``composed`` leaves it declared.

    Every leg's backend is the database adapter, so the one patch reaches each of them.
    """
    if plan == "fan":
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)


class StorageContract:
    """The shared behavior contract. Subclass per backend; see module docstring."""

    @pytest.fixture
    def storage(self) -> ConformanceBackend:
        raise NotImplementedError("conformance subclasses must provide the storage fixture")

    @pytest.fixture(autouse=True)
    def _capability_gate(self, request: pytest.FixtureRequest, storage: ConformanceBackend) -> None:
        marker = request.node.get_closest_marker("needs")
        if marker is None:
            return
        missing = frozenset(marker.args) - storage.capabilities()
        if missing:
            pytest.skip(f"backend does not declare: {', '.join(sorted(missing))}")

    # ------------------------------------------------------------------
    # POSIX parent/site rules — write and mkdir
    # ------------------------------------------------------------------

    @needs("write", "stat")
    async def test_write_without_parents_missing_ancestor_is_not_found(self, storage: ConformanceBackend) -> None:
        result = await storage.write(entries=[Entry(path=Path("/a/b/c.txt"), content="hi")])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/a"

    @needs("write", "stat")
    async def test_write_with_parents_mints_the_missing_chain(self, storage: ConformanceBackend) -> None:
        result = await storage.write(entries=[Entry(path=Path("/a/b/c.txt"), content="hi")], parents=True)
        assert result.success is True
        assert result.rows[0].status == "created"
        # The minted ancestors are not echoed on this result, but they now exist.
        ancestor = await storage.stat(path=Path("/a/b"))
        assert ancestor.success is True
        assert ancestor.rows[0].kind == "directory"

    @needs("mkdir")
    async def test_mkdir_with_parents_reports_every_created_ancestor(self, storage: ConformanceBackend) -> None:
        result = await storage.mkdir(path=Path("/a/b/c"), parents=True)
        assert result.success is True
        assert [o.path for o in result.rows] == ["/a", "/a/b", "/a/b/c"]
        assert all(o.status == "created" for o in result.rows)

    @needs("mkdir")
    async def test_mkdir_without_parents_missing_ancestor_is_not_found(self, storage: ConformanceBackend) -> None:
        result = await storage.mkdir(path=Path("/a/b"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/a"

    @needs("write")
    async def test_ancestor_stored_as_a_file_is_wrong_kind_without_parents(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f"), content="x")])
        result = await storage.write(entries=[Entry(path=Path("/f/sub.txt"), content="x")])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind
        assert result.errors[0].path == "/f"

    @needs("write", "mkdir")
    async def test_ancestor_stored_as_a_file_is_wrong_kind_even_with_parents(self, storage: ConformanceBackend) -> None:
        # Unconditional: parents=True mints missing ancestors, it never coerces one.
        await storage.write(entries=[Entry(path=Path("/f"), content="x")])
        result = await storage.mkdir(path=Path("/f/sub"), parents=True)
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind
        assert result.errors[0].path == "/f"

    @needs("write", "mkdir")
    async def test_write_onto_a_directory_is_wrong_kind(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/d"))
        result = await storage.write(entries=[Entry(path=Path("/d"), content="x")])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind

    @needs("write", "stat", "read")
    async def test_a_create_only_write_over_a_live_file_is_exists_and_names_what_is_there(
        self, storage: ConformanceBackend
    ) -> None:
        # The create leaf table: existence outranks everything else at the leaf.
        await storage.write(entries=[_file("/a.txt", "first")])
        stored = (await storage.stat(path=Path("/a.txt"))).rows[0]
        result = await storage.write(entries=[_file("/a.txt", "second")], if_absent=True)
        assert result.success is False and result.rows == ()
        (error,) = result.errors
        assert (error.kind, error.path, error.retryable) == (ErrorKind.exists, "/a.txt", False)
        assert error.data == {"kind": "file", "version": 1, "content_hash": stored.content_hash, "vid": stored.vid}
        # The same body is refused too, or two callers that create one lock file would both hold it.
        same = await storage.write(entries=[_file("/a.txt", "first")], if_absent=True)
        assert [e.kind for e in same.errors] == [ErrorKind.exists]
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "first"
        assert await _revision_of(storage, "/a.txt") == 1

    @needs("write", "read")
    async def test_a_create_only_write_of_an_absent_file_creates_it(self, storage: ConformanceBackend) -> None:
        result = await storage.write(entries=[_file("/d/a.txt", "body")], if_absent=True, parents=True)
        assert result.success is True, result.errors
        assert [(o.path, o.status, o.version) for o in result.rows] == [("/d/a.txt", "created", 1)]
        assert (await storage.read(path=Path("/d/a.txt"))).rows[0].content == "body"

    @needs("write", "mkdir", "stat")
    async def test_a_create_only_write_is_exists_over_any_occupant(self, storage: ConformanceBackend) -> None:
        # Occupied is answered before the occupant's kind is, as O_EXCL answers EEXIST over a directory.
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[_file("/f.txt", "body")])
        directory = Entry(path=Path("/d"), kind="directory")
        for entry in (_file("/d", "body"), directory, Entry(path=Path("/f.txt"), kind="directory")):
            result = await storage.write(entries=[entry], if_absent=True)
            assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.exists, entry.path)], entry
        # Without the flag a directory entry at a directory is forgiven, and a file at one is the wrong kind.
        assert (await storage.write(entries=[directory])).success is True
        assert (await storage.write(entries=[_file("/d", "body")])).errors[0].kind == ErrorKind.wrong_kind

    @needs("write", "stat")
    async def test_a_create_only_batch_that_names_a_path_twice_is_refused_whole(
        self, storage: ConformanceBackend
    ) -> None:
        # The second entry meets the first, which is staged and not stored: there is no version to name.
        twice = [_file("/a.txt", "first"), _file("/b.txt", "other"), _file("/a.txt", "second")]
        result = await storage.write(entries=twice, if_absent=True)
        assert [(e.kind, e.path, e.data) for e in result.errors] == [(ErrorKind.exists, "/a.txt", None)]
        assert (await storage.stat(path=Path("/a.txt"))).success is False
        assert (await storage.stat(path=Path("/b.txt"))).success is False

    @needs("write", "read")
    async def test_twenty_create_only_writes_of_one_path_admit_one(self, storage: ConformanceBackend) -> None:
        claims = [storage.write(entries=[_file("/lock", f"holder {n}")], if_absent=True) for n in range(20)]
        results = await asyncio.gather(*claims)
        won = [n for n, result in enumerate(results) if result.success]
        assert len(won) == 1, [result.errors for result in results]
        assert {error.kind for result in results for error in result.errors} == {ErrorKind.exists}
        assert (await storage.read(path=Path("/lock"))).rows[0].content == f"holder {won[0]}"

    @needs("write", "mkdir")
    async def test_write_entries_creates_and_forgives_directories(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/existing"))
        result = await storage.write(
            entries=[Entry(path=Path("/existing"), kind="directory"), Entry(path=Path("/new"), kind="directory")]
        )
        assert result.success is True
        assert {o.path: o.status for o in result.rows} == {"/existing": "unchanged", "/new": "created"}

    @needs("write")
    async def test_write_entries_classifies_directory_failures_per_entry(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f"), content="x")])
        result = await storage.write(
            entries=[
                Entry(path=Path("/f"), kind="directory"),
                Entry(path=Path("/ghost/sub"), kind="directory"),
            ]
        )
        assert result.success is False
        kinds = {str(e.path): e.kind for e in result.errors}
        assert kinds["/f"] == ErrorKind.wrong_kind
        assert kinds["/ghost"] == ErrorKind.not_found

    @needs("mkdir")
    async def test_mkdir_on_occupied_site_is_exists(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        result = await storage.mkdir(path=Path("/a"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists

    @needs("mkdir")
    async def test_mkdir_exist_ok_on_a_directory_occupant_is_unchanged(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        result = await storage.mkdir(path=Path("/a"), exist_ok=True)
        assert result.success is True
        assert result.rows[0].status == "unchanged"

    @needs("write", "mkdir")
    async def test_mkdir_exist_ok_on_a_file_occupant_still_exists(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a"), content="x")])
        result = await storage.mkdir(path=Path("/a"), exist_ok=True)
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists

    # ------------------------------------------------------------------
    # ls / read / tree / stat shapes
    # ------------------------------------------------------------------

    @needs("write", "mkdir", "ls")
    async def test_ls_directory_lists_children(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")])
        result = await storage.ls(path=Path("/a"))
        assert result.success is True
        assert [o.path for o in result.rows] == ["/a/f.txt"]

    @needs("write", "ls")
    async def test_ls_file_lists_itself(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.ls(path=Path("/a.txt"))
        assert result.success is True
        assert result.rows[0].path == "/a.txt"

    @needs("write", "ls")
    async def test_ls_without_a_target_defaults_to_the_root(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.ls()
        assert result.success is True
        assert [o.path for o in result.rows] == ["/a.txt"]

    @needs("ls")
    async def test_ls_missing_is_not_found(self, storage: ConformanceBackend) -> None:
        result = await storage.ls(path=Path("/nope"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    @needs("mkdir", "ls")
    async def test_ls_of_an_empty_directory_is_an_empty_success(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/empty"))
        result = await storage.ls(path=Path("/empty"))
        assert result.success is True
        assert result.rows == ()

    @needs("mkdir", "tree")
    async def test_tree_of_an_empty_directory_is_an_empty_success(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/empty"))
        result = await storage.tree(path=Path("/empty"))
        assert result.success is True
        assert result.rows == ()

    @needs("write", "read", "stat")
    async def test_repeated_batch_targets_observe_per_occurrence(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        twice = [Path("/a.txt"), Path("/a.txt")]
        read = await storage.read(paths=twice)
        assert [str(o.path) for o in read.rows] == ["/a.txt", "/a.txt"]
        stat = await storage.stat(paths=twice)
        assert [str(o.path) for o in stat.rows] == ["/a.txt", "/a.txt"]

    @needs("mkdir", "read")
    async def test_read_on_a_directory_is_wrong_kind(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        result = await storage.read(path=Path("/a"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind

    @needs("write", "mkdir", "tree")
    async def test_tree_max_depth_budgets_the_subtree(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a/b/c"), parents=True)
        await storage.write(entries=[Entry(path=Path("/a/b/c/d.txt"), content="x")])

        shallow = await storage.tree(path=Path("/a"), max_depth=1)
        assert [o.path for o in shallow.rows] == ["/a/b"]

        deeper = await storage.tree(path=Path("/a"), max_depth=2)
        assert [o.path for o in deeper.rows] == ["/a/b", "/a/b/c"]

        full = await storage.tree(path=Path("/a"))
        assert [o.path for o in full.rows] == ["/a/b", "/a/b/c", "/a/b/c/d.txt"]

    @needs("write", "tree")
    async def test_tree_on_a_file_returns_just_that_row(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.tree(path=Path("/a.txt"))
        assert [o.path for o in result.rows] == ["/a.txt"]

    @needs("tree")
    async def test_tree_rejects_a_sub_one_max_depth(self, storage: ConformanceBackend) -> None:
        result = await storage.tree(path=Path("/"), max_depth=0)
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid

    @needs("tree")
    async def test_tree_missing_is_not_found(self, storage: ConformanceBackend) -> None:
        result = await storage.tree(path=Path("/nope"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkdir", "stat")
    async def test_stat_row_shapes(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="hello")])
        file_row = (await storage.stat(path=Path("/a.txt"))).rows[0]
        assert file_row.kind == "file"
        assert file_row.content is None  # stat never carries content
        assert file_row.size_bytes == len(b"hello")

        await storage.mkdir(path=Path("/d"))
        dir_row = (await storage.stat(path=Path("/d"))).rows[0]
        assert dir_row.kind == "directory"
        assert dir_row.size_bytes is None

    # ------------------------------------------------------------------
    # The shared descent ladder — first failing boundary wins
    # ------------------------------------------------------------------

    @needs("write", "read", "stat", "ls", "tree")
    async def test_missing_ancestor_classifies_not_found_at_that_component(self, storage: ConformanceBackend) -> None:
        # Positional precedence: the walk stops at the leftmost failing
        # boundary; deeper conditions (the missing leaf) never surface.
        await storage.write(entries=[Entry(path=Path("/top.txt"), content="x")])
        for verb in (storage.read, storage.stat, storage.ls, storage.tree):
            result = await verb(path=Path("/ghost/deep/x.txt"))
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.not_found
            assert result.errors[0].path == "/ghost"

    @needs("write", "read", "stat", "ls", "tree")
    async def test_file_ancestor_classifies_wrong_kind_at_that_component(self, storage: ConformanceBackend) -> None:
        # Wrong-kind on a node beats everything deeper — the V7
        # access-clobbers-ENOTDIR bug is the counterexample on record.
        await storage.write(entries=[Entry(path=Path("/f"), content="x")])
        for verb in (storage.read, storage.stat, storage.ls, storage.tree):
            result = await verb(path=Path("/f/deep/x.txt"))
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.wrong_kind
            assert result.errors[0].path == "/f"

    @needs("write", "edit", "delete")
    async def test_mutation_misses_classify_the_first_failing_boundary(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f"), content="x")])
        edited = await storage.edit(edits=[EditOperation(old="a", new="b")], path=Path("/ghost/a.txt"))
        assert edited.errors[0].kind == ErrorKind.not_found
        assert edited.errors[0].path == "/ghost"
        deleted = await storage.delete(path=Path("/f/deep/a.txt"))
        assert deleted.errors[0].kind == ErrorKind.wrong_kind
        assert deleted.errors[0].path == "/f"

    # ------------------------------------------------------------------
    # move / copy subtree semantics and the move leaf table
    # ------------------------------------------------------------------

    @needs("write", "mkdir", "move", "stat")
    async def test_move_rewrites_the_subtree_prefix(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/x.txt"), content="x")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/b"))])
        assert result.success is True
        assert (await storage.stat(path=Path("/a"))).success is False
        assert (await storage.stat(path=Path("/b"))).success is True
        assert (await storage.stat(path=Path("/b/x.txt"))).success is True

    @needs("write", "mkdir", "copy", "stat")
    async def test_copy_rewrites_the_subtree_prefix_and_keeps_the_source(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/x.txt"), content="x")])
        result = await storage.copy(operations=[ResolvedPair(src=Path("/a"), dest=Path("/b"))])
        assert result.success is True
        assert (await storage.stat(path=Path("/a/x.txt"))).success is True
        assert (await storage.stat(path=Path("/b/x.txt"))).success is True

    @needs("mkdir", "move")
    async def test_move_into_own_descendant_is_one_cycle_kind_at_any_depth(self, storage: ConformanceBackend) -> None:
        # Both a depth-1 and a depth-2 destination refuse with the same
        # kind — cycle refusal is one classification, not two.
        await storage.mkdir(path=Path("/a/b"), parents=True)
        shallow = await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/a/sub"))])
        deep = await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/a/b/c"))])
        assert shallow.success is False and deep.success is False
        assert shallow.errors[0].kind == ErrorKind.invalid
        assert deep.errors[0].kind == ErrorKind.invalid

    @needs("write", "move", "read")
    async def test_move_to_the_same_path_is_a_no_op(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="keep")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/a.txt"))])
        assert result.success is True
        assert result.rows[0].status == "unchanged"
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "keep"

    @needs("write", "move")
    async def test_move_source_missing_wins_over_occupied_destination(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/dest.txt"), content="x")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/ghost.txt"), dest=Path("/dest.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkdir", "move")
    async def test_move_into_itself_is_invalid(self, storage: ConformanceBackend) -> None:
        # An unoccupied destination inside the source: the cycle refusal
        # (the Linux rename ladder's trap check), one ``invalid`` kind.
        await storage.mkdir(path=Path("/a"))
        result = await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/a/inner"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid

    @needs("write", "mkdir", "move")
    async def test_move_onto_an_occupied_descendant_is_exists_before_the_cycle(
        self, storage: ConformanceBackend
    ) -> None:
        # Destination both occupied AND inside the source: with no
        # transfer replacing, RENAME_NOREPLACE's EEXIST precedes the trap
        # check, exactly as do_renameat2 orders it before vfs_rename.
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/a/f.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists

    @needs("write", "mkdir", "move")
    async def test_move_onto_own_ancestor_is_exists(self, storage: ConformanceBackend) -> None:
        # An ancestor is an occupant before it is a cycle — it always
        # exists — so this direction never reaches a cycle check.
        await storage.mkdir(path=Path("/a/b"), parents=True)
        result = await storage.move(operations=[ResolvedPair(src=Path("/a/b"), dest=Path("/a"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists

    @needs("write", "mkdir", "move")
    async def test_move_onto_an_occupied_destination_is_exists_before_kind(self, storage: ConformanceBackend) -> None:
        # Existence outranks kind translation — no transfer replaces, so
        # the RENAME_NOREPLACE EEXIST fires before any type check.
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        onto_dir = await storage.move(operations=[ResolvedPair(src=Path("/f.txt"), dest=Path("/d"))])
        onto_file = await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/f.txt"))])
        assert onto_dir.errors[0].kind == ErrorKind.exists
        assert onto_file.errors[0].kind == ErrorKind.exists

    @needs("write", "mkdir", "move", "stat")
    async def test_move_dir_over_empty_dir_is_exists(self, storage: ConformanceBackend) -> None:
        # POSIX rename would replace an empty target directory; vfs never
        # displaces an occupant — the caller deletes it (trashing it) first.
        await storage.mkdir(path=Path("/src"))
        await storage.write(entries=[Entry(path=Path("/src/f.txt"), content="x")])
        await storage.mkdir(path=Path("/empty"))
        result = await storage.move(operations=[ResolvedPair(src=Path("/src"), dest=Path("/empty"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists
        assert (await storage.stat(path=Path("/empty"))).success is True
        assert (await storage.stat(path=Path("/src/f.txt"))).success is True

    @needs("write", "mkdir", "copy", "stat")
    async def test_copy_dir_over_empty_dir_is_exists(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/src"))
        await storage.write(entries=[Entry(path=Path("/src/f.txt"), content="x")])
        await storage.mkdir(path=Path("/empty"))
        result = await storage.copy(operations=[ResolvedPair(src=Path("/src"), dest=Path("/empty"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists
        assert (await storage.stat(path=Path("/empty/f.txt"))).success is False
        assert (await storage.stat(path=Path("/src/f.txt"))).success is True

    @needs("write", "mkdir", "move", "stat")
    async def test_move_dir_over_non_empty_dir_is_exists(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/src"))
        await storage.mkdir(path=Path("/dst"))
        await storage.write(entries=[Entry(path=Path("/dst/keep.txt"), content="x")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/src"), dest=Path("/dst"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists
        assert (await storage.stat(path=Path("/dst/keep.txt"))).success is True

    @needs("write", "move")
    async def test_move_file_over_file_is_exists(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists

    @needs("write", "mkdir", "move", "copy", "read")
    async def test_transfer_classifies_a_row_that_overflows_at_the_destination(
        self, storage: ConformanceBackend
    ) -> None:
        # Both pair paths are individually valid; only a deep row's minted
        # destination exceeds the limit — refuse the pair, never raise.
        tail = "x" * 200 + ".txt"
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/" + tail), content="deep")])
        parent = "/" + "/".join(["p" * 200 for _ in range(4)])
        await storage.mkdir(path=Path(parent), parents=True)
        dest = Path(parent + "/" + "q" * 100)
        for op in (storage.move, storage.copy):
            result = await op(operations=[ResolvedPair(src=Path("/d"), dest=dest)])
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.unaddressable
        assert (await storage.read(path=Path("/d/" + tail))).success is True

    @needs("mkdir", "move")
    async def test_transfers_involving_the_root_are_invalid(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        as_source = await storage.move(operations=[ResolvedPair(src=Path("/"), dest=Path("/a/root"))])
        as_target = await storage.move(operations=[ResolvedPair(src=Path("/a"), dest=Path("/"))])
        assert as_source.errors[0].kind == ErrorKind.invalid
        assert as_target.errors[0].kind == ErrorKind.invalid

    @needs("write", "move")
    async def test_move_destination_under_a_missing_parent_is_not_found(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/ghost/a.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/ghost"

    @needs("write", "move", "stat")
    async def test_move_batch_is_staged_atomic(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        operations = [
            ResolvedPair(src=Path("/a.txt"), dest=Path("/moved.txt")),
            ResolvedPair(src=Path("/missing.txt"), dest=Path("/also-moved.txt")),
        ]
        result = await storage.move(operations=operations)
        assert result.success is False
        # Nothing committed: the first pair's effect never lands.
        assert (await storage.stat(path=Path("/a.txt"))).success is True
        assert (await storage.stat(path=Path("/moved.txt"))).success is False

    # ------------------------------------------------------------------
    # edit — sequential, atomic
    # ------------------------------------------------------------------

    @needs("write", "edit", "read")
    async def test_edit_applies_operations_sequentially(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="hello world")])
        edits = [EditOperation(old="hello", new="hi"), EditOperation(old="hi world", new="hi there")]
        result = await storage.edit(edits=edits, path=Path("/a.txt"))
        assert result.success is True
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "hi there"

    @needs("write", "edit", "read")
    async def test_edit_batch_is_atomic_on_a_failed_match(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="hello world")])
        edits = [EditOperation(old="hello", new="hi"), EditOperation(old="nonexistent", new="x")]
        result = await storage.edit(edits=edits, path=Path("/a.txt"))
        assert result.success is False
        # The first edit's effect never lands either.
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "hello world"

    @needs("write", "edit", "read")
    async def test_edit_result_reenters_entry_validation(self, storage: ConformanceBackend) -> None:
        # Writes only accept validated entries; edits synthesize content, so
        # the result re-enters the same gate (null bytes are unstorable).
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="clean text")])
        result = await storage.edit(edits=[EditOperation(old="clean", new="cl\x00ean")], path=Path("/a.txt"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "clean text"

    @needs("mkdir", "edit")
    async def test_edit_on_a_directory_is_wrong_kind(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/d"))
        result = await storage.edit(edits=[EditOperation(old="a", new="b")], path=Path("/d"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind

    # ------------------------------------------------------------------
    # delete — the leaf table
    # ------------------------------------------------------------------

    @needs("delete")
    async def test_delete_root_is_invalid(self, storage: ConformanceBackend) -> None:
        result = await storage.delete(path=Path("/"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid

    @needs("delete")
    async def test_delete_missing_victim_is_not_found_first(self, storage: ConformanceBackend) -> None:
        result = await storage.delete(path=Path("/ghost.txt"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkdir", "delete", "stat")
    async def test_delete_non_empty_directory_without_cascade_is_not_empty(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")])
        result = await storage.delete(path=Path("/a"), cascade=False)
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_empty
        assert (await storage.stat(path=Path("/a/f.txt"))).success is True

    @needs("write", "mkdir", "delete", "stat")
    async def test_delete_cascades_by_default(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")])
        result = await storage.delete(path=Path("/a"))
        assert result.success is True
        assert (await storage.stat(path=Path("/a"))).success is False
        assert (await storage.stat(path=Path("/a/f.txt"))).success is False

    @needs("write", "delete", "read", "stat")
    async def test_a_single_target_delete_reports_when_and_restores_at_its_path(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="body")])
        result = await storage.delete(path=Path("/a.txt"))
        assert result.success is True
        obs = result.rows[0]
        assert obs.status == "deleted" and obs.deleted_at is not None and "deleted_at" in obs.populated
        missing = await storage.stat(path=Path("/a.txt"))
        assert missing.success is False and missing.errors[0].kind == ErrorKind.not_found
        assert (missing.errors[0].data or {}).get("vfs.trashed") is True
        assert (await storage.restore(path=Path("/a.txt"))).success is True
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "body"

    @needs("write", "mkdir", "delete", "read", "stat")
    async def test_a_covered_target_rides_with_its_root_and_restores_selectively(
        self, storage: ConformanceBackend
    ) -> None:
        # Deleting /d deletes /d/f.txt alongside it. Restoring /d/f.txt without a live parent
        # blames /d with the trashed hint; restoring with parents=True or to= brings only /d/f.txt back.
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="deep")])
        await storage.write(entries=[Entry(path=Path("/d/sib.txt"), content="sibling")])
        targets = [Path("/d/f.txt"), Path("/d")]
        result = await storage.delete(paths=targets)
        assert result.success is True
        assert all(o.deleted_at is not None for o in result.rows)
        assert (await storage.read(path=Path("/.vfs/trash/d/f.txt"))).rows[0].content == "deep"
        refused = await storage.restore(path=Path("/d/f.txt"))
        assert refused.success is False
        assert refused.errors[0].kind == ErrorKind.not_found and refused.errors[0].path == "/d"
        assert (refused.errors[0].data or {}).get("vfs.trashed") is True
        assert (refused.errors[0].data or {}).get("vfs.trash_path") == "/.vfs/trash/d"
        # Selective restore to another path keeps /d and /d/sib.txt deleted in trash.
        moved = await storage.restore(path=Path("/d/f.txt"), to=Path("/rescued.txt"))
        assert moved.success is True
        assert (await storage.read(path=Path("/rescued.txt"))).rows[0].content == "deep"
        assert (await storage.stat(path=Path("/d/sib.txt"))).success is False
        # Restoring /d brings /d and its remaining sibling back.
        assert (await storage.restore(path=Path("/d"))).success is True
        assert (await storage.read(path=Path("/d/sib.txt"))).rows[0].content == "sibling"

    @needs("write", "delete", "stat")
    async def test_the_trash_view_is_never_a_write_target(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/keep.txt"), content="x")])
        assert (await storage.delete(path=Path("/keep.txt"))).success is True
        for target in (Path("/.vfs/trash"), Path("/.vfs/trash/keep.txt"), Path("/.vfs/trash/new.txt")):
            written = await storage.write(entries=[Entry(path=target, content="x")], parents=True)
            assert written.success is False
            assert written.errors[0].kind == ErrorKind.invalid
            made = await storage.mkdir(path=target, parents=True)
            assert made.success is False and made.errors[0].kind == ErrorKind.invalid
        # The deleted row is untouched and still listed by the view.
        listed = await storage.ls(path=Path("/.vfs/trash"))
        assert [str(o.path) for o in listed.rows] == ["/.vfs/trash/keep.txt"]

    @needs("write", "delete", "stat")
    async def test_a_delete_under_a_deleted_directory_is_not_found_at_the_directory(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        assert (await storage.delete(path=Path("/d"))).success is True
        refused = await storage.write(entries=[Entry(path=Path("/d/new.txt"), content="x")])
        assert refused.success is False
        assert refused.errors[0].kind == ErrorKind.not_found and refused.errors[0].path == "/d"
        assert (refused.errors[0].data or {}).get("vfs.trashed") is True
        assert (await storage.stat(path=Path("/d/new.txt"))).success is False
        # With parents the directory is made again beside the deleted one.
        made = await storage.write(entries=[Entry(path=Path("/d/new.txt"), content="x")], parents=True)
        assert made.success is True
        assert (await storage.stat(path=Path("/d/f.txt"))).success is False

    # ------------------------------------------------------------------
    # restore — the trash contract
    # ------------------------------------------------------------------

    @needs("write", "delete", "read", "stat")
    async def test_restore_round_trips_at_the_rows_own_path(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="body")])
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        result = await storage.restore(path=Path("/a.txt"))
        assert result.success is True
        assert result.rows[0].path == "/a.txt"
        assert result.rows[0].status == "created"
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "body"
        assert (await storage.ls(path=Path("/.vfs/trash"))).rows == ()

    @needs("write", "delete", "read", "restore", "ls")
    async def test_a_write_at_a_deleted_path_makes_a_new_file(self, storage: ConformanceBackend) -> None:
        """Mutation guarded: a write that lands on the deleted row reports ``updated`` and leaves one row."""
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        made = await storage.write(entries=[Entry(path=Path("/a.txt"), content="two")], if_absent=True)
        assert [(o.status, o.version) for o in made.rows] == [("created", 1)]
        assert await _rows_at(storage, "/a.txt") == (1, 1)
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "two"
        listed = (await storage.ls(path=Path("/.vfs/trash"))).rows
        assert [str(o.path) for o in listed] == ["/.vfs/trash/a.txt"]
        held = await storage.restore(path=Path("/a.txt"))
        assert held.success is False and held.errors[0].kind == ErrorKind.exists

    @pytest.mark.parametrize("form", ["plain", "if_absent", "mark", "append", "vid", "vid_append"])
    @needs("write", "delete", "read", "ls")
    async def test_no_write_brings_a_deleted_row_back(self, storage: ConformanceBackend, form: str) -> None:
        """Four forms make a new row beside the deleted one; a required vid makes nothing and hears the hint."""
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="old")])
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        listed = (await storage.ls(path=Path("/.vfs/trash"))).rows
        trashed_vid = listed[0].vid
        assert trashed_vid is not None
        entry = [Entry(path=Path("/a.txt"), content="new")]
        keyed = {Path("/a.txt"): trashed_vid}
        calls = {
            "plain": lambda: storage.write(entries=entry),
            "if_absent": lambda: storage.write(entries=entry, if_absent=True),
            "mark": lambda: storage.write(entries=entry, if_vids={Path("/a.txt"): ABSENT}),
            "append": lambda: storage.write(entries=entry, append=True),
            "vid": lambda: storage.write(entries=entry, if_vids=keyed),
            "vid_append": lambda: storage.write(entries=entry, if_vids=keyed, append=True),
        }
        result = await calls[form]()
        if form.startswith("vid"):
            assert [(e.kind, (e.data or {}).get("vfs.trashed")) for e in result.errors] == [(ErrorKind.not_found, True)]
            assert await _rows_at(storage, "/a.txt") == (0, 1)
            return
        assert [(o.status, o.version) for o in result.rows] == [("created", 1)]
        assert await _rows_at(storage, "/a.txt") == (1, 1)
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "new"

    @needs("write", "mkdir", "delete", "stat")
    async def test_a_directory_is_made_again_at_a_deleted_name(self, storage: ConformanceBackend) -> None:
        assert (await storage.mkdir(path=Path("/d"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        again = await storage.mkdir(path=Path("/d"))
        assert [o.status for o in again.rows] == ["created"]
        assert (await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")])).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        beneath = await storage.write(entries=[Entry(path=Path("/d/g.txt"), content="y")], parents=True)
        assert beneath.success is True
        assert await _rows_at(storage, "/d") == (1, 2)
        assert await _rows_at(storage, "/d/g.txt") == (1, 0)
        assert (await storage.mkdir(path=Path("/e"))).success is True
        assert (await storage.delete(path=Path("/e"))).success is True
        file = await storage.write(entries=[Entry(path=Path("/e"), content="z")])
        assert [o.status for o in file.rows] == ["created"]

    @needs("write", "delete", "move", "copy", "read")
    async def test_a_transfer_lands_on_a_deleted_name(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[_file("/a.txt", "old"), _file("/b.txt", "moved"), _file("/c.txt", "copied")])
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        moved = await storage.move(operations=[ResolvedPair(src=Path("/b.txt"), dest=Path("/a.txt"))])
        assert moved.success is True
        assert await _rows_at(storage, "/a.txt") == (1, 1)
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "moved"
        assert (await storage.delete(path=Path("/b.txt"))).success is False
        await storage.write(entries=[_file("/x.txt", "gone")])
        assert (await storage.delete(path=Path("/x.txt"))).success is True
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/c.txt"), dest=Path("/x.txt"))])
        assert copied.success is True
        assert await _rows_at(storage, "/x.txt") == (1, 1)

    @pytest.mark.parametrize("verb", ["copy", "move"])
    @needs("write", "delete", "destroy", "move", "copy", "read", "stat", "ls", "glob", "restore")
    async def test_a_transfer_over_a_deleted_file_that_outlived_its_parent(
        self, storage: ConformanceBackend, verb: str
    ) -> None:
        # The directory's own delete is the older, so the retention pass takes it and leaves its child.
        assert (await storage.write(entries=[_file("/d/x.txt", "old")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/x.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        host = cast("Any", storage)._host
        aged = update(host.tables.entry).where(host.tables.entry.c.path == "/d")
        async with host.session_factory() as session, session.begin():
            await session.execute(aged.values(deleted_at=datetime.now(UTC) - timedelta(days=200)))
        assert (await storage.destroy(path=Path("/.vfs/trash"))).success is True
        assert await _rows_at(storage, "/d/x.txt") == (0, 1)
        assert (await storage.write(entries=[_file("/src/x.txt", "new")], parents=True)).success is True
        transfer = storage.copy if verb == "copy" else storage.move
        assert (await transfer(operations=[ResolvedPair(src=Path("/src"), dest=Path("/d"))])).success is True
        assert await _rows_at(storage, "/d/x.txt") == (1, 1)
        assert (await storage.read(path=Path("/d/x.txt"))).rows[0].content == "new"
        assert [o.content for o in (await storage.stat(path=Path("/d/x.txt"))).rows] == [None]
        assert [str(o.path) for o in (await storage.ls(path=Path("/d"))).rows] == ["/d/x.txt"]
        assert (await storage.delete(path=Path("/d/x.txt"))).success is True
        assert await _rows_at(storage, "/d/x.txt") == (0, 2)
        viewed = (await storage.ls(path=Path("/.vfs/trash"))).rows
        assert [str(o.path) for o in viewed] == ["/.vfs/trash/d/x.txt"]
        globbed = (await storage.glob(patterns=("/.vfs/trash/**",))).rows
        assert [str(o.path) for o in globbed] == ["/.vfs/trash/d/x.txt"]
        assert (await storage.restore(path=Path("/d/x.txt"))).success is True
        assert (await storage.read(path=Path("/d/x.txt"))).rows[0].content == "new"
        assert await _rows_at(storage, "/d/x.txt") == (1, 1)

    @needs("write", "delete", "restore", "move", "read")
    async def test_restore_brings_back_the_newest_and_then_the_next(self, storage: ConformanceBackend) -> None:
        for body in ("first", "second"):
            assert (await storage.write(entries=[_file("/a.txt", body)])).success is True
            assert (await storage.delete(path=Path("/a.txt"))).success is True
        assert (await storage.restore(path=Path("/a.txt"))).success is True
        aside = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/newest.txt"))])
        assert aside.success is True
        assert (await storage.restore(path=Path("/a.txt"))).success is True
        bodies = [(await storage.read(path=Path(path))).rows[0].content for path in ("/newest.txt", "/a.txt")]
        assert bodies == ["second", "first"]
        assert await _rows_at(storage, "/a.txt") == (1, 0)

    @needs("write", "delete", "restore", "stat")
    async def test_restore_onto_a_live_row_is_exists(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "old")])).success is True
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        assert (await storage.write(entries=[_file("/a.txt", "new")])).success is True
        occupant = (await storage.stat(path=Path("/a.txt"))).rows[0]
        refused = await storage.restore(path=Path("/a.txt"))
        assert [error.kind for error in refused.errors] == [ErrorKind.exists]
        assert (refused.errors[0].data or {}).get("version") == occupant.version
        assert await _rows_at(storage, "/a.txt") == (1, 1)
        assert (await storage.stat(path=Path("/a.txt"))).rows[0].version == occupant.version

    @needs("write", "delete", "restore", "move", "mkdir", "ls")
    async def test_restore_lands_under_the_directory_now_at_its_parent_path(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/d/a.txt", "body")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert (await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/away"))])).success is True
        assert (await storage.mkdir(path=Path("/d"))).success is True
        assert (await storage.restore(path=Path("/d/a.txt"))).success is True
        assert [str(o.path) for o in (await storage.ls(path=Path("/d"))).rows] == ["/d/a.txt"]
        host = cast("Any", storage)._host
        entry, edges = host.tables.entry, host.tables.edges
        parent = select(entry.c.entry_id).where(entry.c.path == "/d", entry.c.deleted_at.is_(None))
        child = select(entry.c.entry_id).where(entry.c.path == "/d/a.txt", entry.c.deleted_at.is_(None))
        mirrored = select(edges.c.id).where(edges.c.edge_type == "fs", edges.c.target_id == child.scalar_subquery())
        async with host.session_factory() as session:
            sources = list((await session.execute(select(edges.c.source_id).where(edges.c.id.in_(mirrored)))).scalars())
            assert sources == [(await session.execute(parent)).scalar_one()]

    @needs("write", "delete", "restore")
    async def test_restore_of_a_directory_with_a_live_row_beneath_is_exists(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/d/a.txt", "body")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        # Only a row left behind by a rival's window lies live beneath a deleted directory.
        host = cast("Any", storage)._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await session.connection(execution_options=op_execution_options(host.profile, writer=True))
            parent = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/d"))).scalar_one()
            now = datetime.now(UTC)
            left = {"path": "/d/left.txt", "name": "left.txt", "kind": "file", "version": 1, "parent_id": parent}
            stamps = {"everyone_level": LEVEL_RANK["read_write"], "created_at": now, "updated_at": now}
            await session.execute(entry.insert().values(entry_id=str(ULID()), **left, **stamps))
            await session.commit()
        refused = await storage.restore(path=Path("/d"))
        assert [(error.kind, error.path) for error in refused.errors] == [(ErrorKind.exists, "/d/left.txt")]
        assert await _rows_at(storage, "/d") == (0, 1)
        assert await _rows_at(storage, "/d/a.txt") == (0, 1)

    @needs("write", "delete", "restore", "read")
    async def test_restore_takes_either_spelling(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "a"), _file("/b.txt", "b")])).success is True
        assert (await storage.delete(paths=[Path(p) for p in ("/a.txt", "/b.txt")])).success
        assert (await storage.restore(path=Path("/a.txt"))).success is True
        assert (await storage.restore(path=Path("/.vfs/trash/b.txt"))).success is True
        assert [await _rows_at(storage, path) for path in ("/a.txt", "/b.txt")] == [(1, 0), (1, 0)]

    @pytest.mark.parametrize("spelling", ["own", "trash"])
    @needs("write", "delete", "restore", "stat", "read")
    async def test_a_vid_given_to_restore_guards_the_row_reached(
        self, storage: ConformanceBackend, spelling: str
    ) -> None:
        own, trash = Path("/a.txt"), Path("/.vfs/trash/a.txt")
        target = own if spelling == "own" else trash
        assert (await storage.write(entries=[_file("/a.txt", "first")])).success is True
        assert (await storage.delete(path=own)).success is True
        first = (await storage.stat(path=trash)).rows[0].vid
        assert first is not None
        assert (await storage.write(entries=[_file("/a.txt", "second")])).success is True
        reported = (await storage.delete(path=own)).rows[0].vid
        assert reported is not None
        for stale in (first, reported):
            refused = await storage.restore(path=target, if_vids={target: stale})
            assert [error.kind for error in refused.errors] == [ErrorKind.conflict]
            assert await _rows_at(storage, "/a.txt") == (0, 2)
        newest = (await storage.stat(path=trash)).rows[0].vid
        assert newest is not None
        assert (await storage.restore(path=target, if_vids={target: newest})).success is True
        assert (await storage.read(path=own)).rows[0].content == "second"
        assert await _rows_at(storage, "/a.txt") == (1, 1)

    @needs("write", "delete", "restore", "move", "ls", "tree", "glob")
    async def test_the_trash_view_shows_the_newest_deleted_row_at_each_path(self, storage: ConformanceBackend) -> None:
        for body in ("one", "two", "three"):
            assert (await storage.write(entries=[_file("/d/a.txt", body)], parents=True)).success is True
            assert (await storage.delete(path=Path("/d/a.txt"))).success is True

        async def shown() -> list[tuple[str, ...]]:
            calls = (
                storage.ls(path=Path("/.vfs/trash")),
                storage.tree(path=Path("/.vfs/trash")),
                storage.glob(patterns=("/.vfs/trash/**",)),
            )
            return [tuple(str(o.path) for o in (await call).rows) for call in calls]

        # /d was never deleted, so the tree alone names it, as the directory above the row.
        row = "/.vfs/trash/d/a.txt"
        once = [(row,), ("/.vfs/trash/d", row), (row,)]
        assert await shown() == once
        assert (await storage.restore(path=Path("/d/a.txt"))).success is True
        aside = await storage.move(operations=[ResolvedPair(src=Path("/d/a.txt"), dest=Path("/d/three.txt"))])
        assert aside.success is True
        assert await shown() == once
        assert await _rows_at(storage, "/d/a.txt") == (0, 2)

    @needs("write", "delete", "move", "mkdir", "ls")
    async def test_a_trash_directory_lists_its_deleted_rows_one_level_down_by_path(
        self, storage: ConformanceBackend
    ) -> None:
        # /d/a.txt is deleted alone, its directory moves away, and a new /d is deleted with two rows of its own.
        assert (await storage.write(entries=[_file("/d/a.txt", "a")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert (await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))])).success is True
        made = [_file("/d/b.txt", "b"), _file("/d/sub/c.txt", "c")]
        assert (await storage.write(entries=made, parents=True)).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        expected = ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/b.txt", "/.vfs/trash/d/sub"]
        whole = await storage.ls(path=Path("/.vfs/trash/d"))
        assert [str(o.path) for o in whole.rows] == expected
        paged: list[str] = []
        after: Path | None = None
        while True:
            page = await storage.ls(path=Path("/.vfs/trash/d"), after=after, limit=1)
            paged += [str(o.path) for o in page.rows]
            if page.next_after is None:
                break
            after = page.next_after
        assert paged == expected

    @needs("write", "delete", "stat", "ls", "tree")
    async def test_a_path_above_a_deleted_row_is_a_directory_of_the_trash(self, storage: ConformanceBackend) -> None:
        # Two files are deleted alone beneath a live /é; one name is another's directory with a byte below "/" after it.
        made = [_file("/é/ü%_/ö.txt", "a"), _file("/é/ü%_.txt", "b"), _file("/é/ü%_/kept.txt", "c")]
        assert (await storage.write(entries=made, parents=True)).success is True
        for path in ("/é/ü%_/ö.txt", "/é/ü%_.txt"):
            assert (await storage.delete(path=Path(path))).success is True
        head = "/.vfs/trash"
        for path in (f"{head}/é", f"{head}/é/ü%_"):
            [row] = (await storage.stat(path=Path(path))).rows
            assert (str(row.path), row.kind, row.populated) == (path, "directory", {"path", "kind"})
        children = [f"{head}/é/ü%_", f"{head}/é/ü%_.txt"]
        assert [str(o.path) for o in (await storage.ls(path=Path(f"{head}/é"))).rows] == children
        first = await storage.ls(path=Path(f"{head}/é"), limit=1)
        assert [str(o.path) for o in first.rows] == children[:1] and first.next_after == children[0]
        rest = await storage.ls(path=Path(f"{head}/é"), after=first.next_after, limit=1)
        assert [str(o.path) for o in rest.rows] == children[1:] and rest.next_after is None
        beneath = [*children, f"{head}/é/ü%_/ö.txt"]
        for root, expected in ((head, [f"{head}/é", *beneath]), (f"{head}/é", beneath)):
            assert [str(o.path) for o in (await storage.tree(path=Path(root))).rows] == expected
            paged: list[str] = []
            after: Path | None = None
            while True:
                page = await storage.tree(path=Path(root), after=after, limit=1)
                paged += [str(o.path) for o in page.rows]
                if (after := page.next_after) is None:
                    break
            assert paged == expected
        for ghost in (f"{head}/é/nope", f"{head}/é/ü"):
            assert [(e.kind, e.path) for e in (await storage.stat(path=Path(ghost))).errors] == [
                (ErrorKind.not_found, ghost)
            ]

    @needs("write", "delete", "stat", "read", "ls", "tree", "glob", "grep")
    async def test_a_trash_view_row_reports_its_trash_path(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/d/a.txt", "needle")], parents=True)).success is True
        rebuilder = _rebuilder_of(storage)
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await rebuilder.rebuild()).success is True
        calls = (
            storage.stat(path=Path("/.vfs/trash/d/a.txt")),
            storage.read(path=Path("/.vfs/trash/d/a.txt")),
            storage.ls(path=Path("/.vfs/trash/d")),
            storage.tree(path=Path("/.vfs/trash")),
            storage.glob(patterns=("/.vfs/trash/**",)),
            storage.grep(pattern="needle", globs=("/.vfs/trash/**",)),
        )
        for call in calls:
            rows = (await call).rows
            assert rows and all(str(o.path).startswith("/.vfs/trash/") for o in rows), rows

    @needs("write", "delete", "ls")
    async def test_a_live_listing_and_a_trash_listing_of_one_stored_path_never_pair(
        self, storage: ConformanceBackend
    ) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "old")])).success is True
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        assert (await storage.write(entries=[_file("/a.txt", "new")])).success is True
        live = await storage.ls(path=Path("/"))
        trash = await storage.ls(path=Path("/.vfs/trash"))
        assert [len(live | trash), len(live - trash), len(live & trash)] == [2, 1, 0]

    @needs("write", "delete", "ls")
    async def test_a_listing_less_a_deletes_rows_is_what_remains(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file(f"/d/{n}.txt", n) for n in "abc"], parents=True)).success
        listed = await storage.ls(path=Path("/d"))
        deleted = await storage.delete(path=Path("/d/b.txt"))
        assert sorted(str(o.path) for o in (listed - deleted).rows) == ["/d/a.txt", "/d/c.txt"]

    @needs("write", "delete", "grep")
    async def test_a_scoped_grep_at_a_path_with_deleted_rows_keeps_its_side(self, storage: ConformanceBackend) -> None:
        for body in ("needle one", "needle two", "needle live"):
            assert (await storage.write(entries=[_file("/a.txt", body)])).success is True
            if body != "needle live":
                assert (await storage.delete(path=Path("/a.txt"))).success is True
        assert (await _rebuilder_of(storage).rebuild()).success is True
        live = await storage.grep(pattern="needle", globs=("/a.txt",), output_mode="lines")
        assert [str(o.path) for o in live.rows] == ["/a.txt"]
        assert [match.content for match in live.rows[0].lines or []] == ["needle live"]
        trashed = await storage.grep(pattern="needle", globs=("/.vfs/trash/a.txt",), output_mode="lines")
        assert [str(o.path) for o in trashed.rows] == ["/.vfs/trash/a.txt"]
        assert [match.content for match in trashed.rows[0].lines or []] == ["needle two"]

    @needs("write", "delete", "move", "mkdir", "restore", "read")
    async def test_a_move_leaves_deleted_rows_where_they_were_deleted(self, storage: ConformanceBackend) -> None:
        live = [_file(f"/d/live{n:03}.txt", "live") for n in range(100)]
        gone = [_file(f"/d/gone{n:03}.txt", f"gone {n}") for n in range(100)]
        assert (await storage.write(entries=[*live, *gone], parents=True)).success is True
        assert (await storage.delete(paths=[entry.path for entry in gone])).success is True
        host = cast("Any", storage)._host
        entry = host.tables.entry

        async def paths() -> dict[str, tuple[str, bool]]:
            async with host.session_factory() as session:
                rows = await session.execute(select(entry.c.entry_id, entry.c.path, entry.c.deleted_at.is_not(None)))
                return {str(entry_id): (path, deleted) for entry_id, path, deleted in rows}

        before = await paths()
        assert (await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))])).success is True
        after = await paths()
        changed = [before[key][1] for key in before if before[key][0] != after[key][0]]
        assert (len(changed), sum(changed)) == (101, 0)
        assert await _rows_at(storage, "/d/gone000.txt") == (0, 1)
        assert (await storage.mkdir(path=Path("/d"))).success is True
        assert (await storage.restore(path=Path("/d/gone000.txt"))).success is True
        assert (await storage.read(path=Path("/d/gone000.txt"))).rows[0].content == "gone 0"

    @needs("write", "delete", "move", "mkdir")
    async def test_a_move_beside_another_directorys_deleted_rows_tears_no_set(
        self, storage: ConformanceBackend
    ) -> None:
        # A deleted /d with its file, then a live /d with one live file and one deleted alone; the live /d moves.
        assert (await storage.write(entries=[_file("/d/a", "a")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.write(entries=[_file("/d/b", "b"), _file("/d/c", "c")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/c"))).success is True
        assert (await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))])).success is True
        host = cast("Any", storage)._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            rows = (await session.execute(select(entry.c.entry_id, entry.c.path, entry.c.trash_root_id))).all()
        by_id = {row.entry_id: row for row in rows}
        members = [row for row in rows if row.trash_root_id is not None and row.trash_root_id != row.entry_id]
        torn = [row.path for row in members if not row.path.startswith(by_id[row.trash_root_id].path + "/")]
        assert (len([row for row in rows if row.path != "/"]), len(members), torn) == (5, 1, [])
        assert sorted(row.path for row in rows if row.path != "/") == ["/d", "/d/a", "/d/c", "/e", "/e/b"]

    @needs("write", "delete", "ls")
    async def test_a_name_written_and_deleted_fifty_times_holds_fifty_deleted_rows(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.mkdir(path=Path("/d"))
        for n in range(50):
            assert (await storage.write(entries=[_file("/d/a.txt", f"body {n}")])).success is True
            assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert await _rows_at(storage, "/d/a.txt") == (0, 50)
        assert (await storage.ls(path=Path("/d"))).rows == ()
        last = await storage.write(entries=[_file("/d/a.txt", "fifty-first")])
        assert [(o.status, o.version) for o in last.rows] == [("created", 1)]

    @needs("write", "delete", "stat", "mkdir")
    async def test_a_miss_carries_the_newest_deleted_row(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[_file("/a.txt", "one")])
        first = (await storage.delete(path=Path("/a.txt"))).rows[0].deleted_at
        await storage.write(entries=[_file("/a.txt", "two")])
        second = (await storage.delete(path=Path("/a.txt"))).rows[0].deleted_at
        assert first is not None and second is not None and second >= first
        missed = await storage.stat(path=Path("/a.txt"))
        assert [e.kind for e in missed.errors] == [ErrorKind.not_found]
        hint = (missed.errors[0].data or {}).get("vfs.deleted_at")
        assert isinstance(hint, str)
        assert datetime.fromisoformat(hint).replace(tzinfo=None) == second.replace(tzinfo=None)
        # A mkdir under a deleted directory is refused at that directory with its hint.
        assert (await storage.mkdir(path=Path("/x"))).success is True
        gone = (await storage.delete(path=Path("/x"))).rows[0].deleted_at
        made = await storage.mkdir(path=Path("/x/y"))
        assert [(e.kind, str(e.path)) for e in made.errors] == [(ErrorKind.not_found, "/x")]
        mkdir_hint = (made.errors[0].data or {}).get("vfs.deleted_at")
        assert gone is not None and isinstance(mkdir_hint, str)
        assert datetime.fromisoformat(mkdir_hint).replace(tzinfo=None) == gone.replace(tzinfo=None)

    @needs("write", "delete", "restore")
    async def test_batch_refusals_onto_one_destination_stay_distinct(self, storage: ConformanceBackend) -> None:
        # Two restores refusing on their own rows each carry their own
        # attribution — two errors, never one.
        entries = [Entry(path=Path("/f.txt"), content="one"), Entry(path=Path("/g.txt"), content="two")]
        await storage.write(entries=entries)
        result = await storage.restore(paths=[Path("/f.txt"), Path("/g.txt")])
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.exists] * 2
        assert {str(e.path) for e in result.errors} == {"/f.txt", "/g.txt"}

    @needs("write", "mkdir", "move")
    async def test_move_refusals_onto_one_destination_carry_their_sources(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/s1"))
        await storage.mkdir(path=Path("/s2"))
        await storage.write(entries=[Entry(path=Path("/d/kid.txt"), content="x")], parents=True)
        pairs = [ResolvedPair(src=Path("/s1"), dest=Path("/d")), ResolvedPair(src=Path("/s2"), dest=Path("/d"))]
        result = await storage.move(operations=pairs)
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.exists] * 2
        assert {e.data["vfs.target"] for e in result.errors if e.data} == {"/s1", "/s2"}

    @needs("move")
    async def test_moving_the_root_carries_its_source_target(self, storage: ConformanceBackend) -> None:
        result = await storage.move(operations=[ResolvedPair(src=Path("/"), dest=Path("/copy"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid
        assert result.errors[0].path == "/"
        assert result.errors[0].data == {"vfs.target": "/copy"}

    @needs("write", "move")
    async def test_unaddressable_move_carries_its_source_target(self, storage: ConformanceBackend) -> None:
        # A subtree whose deepest path fits only under its short root:
        # rebasing under a longer destination overflows the path cap.
        deep = Path("/s/" + "/".join(["a" * 200] * 5))
        await storage.write(entries=[Entry(path=deep, content="x")], parents=True)
        result = await storage.move(operations=[ResolvedPair(src=Path("/s"), dest=Path("/" + "d" * 30))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unaddressable
        assert result.errors[0].data == {"vfs.target": "/s"}

    @needs("write", "delete", "read")
    async def test_restore_of_a_live_row_is_exists(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="live")])
        refused = await storage.restore(path=Path("/a.txt"))
        assert refused.success is False
        assert refused.errors[0].kind == ErrorKind.exists
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "live"

    async def test_restore_with_no_row_is_not_found(self, storage: ConformanceBackend) -> None:
        result = await storage.restore(path=Path("/ghost.txt"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    async def test_restore_through_the_trash_view_is_not_a_write_target(self, storage: ConformanceBackend) -> None:
        result = await storage.restore(path=Path("/.vfs/trash/ghost"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkdir", "delete", "stat")
    async def test_restore_of_a_directory_brings_the_subtree(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="deep")])
        await storage.delete(path=Path("/d"))
        assert (await storage.restore(path=Path("/d"))).success is True
        assert (await storage.stat(path=Path("/d/f.txt"))).success is True

    @needs("write", "mkdir", "delete", "read")
    async def test_failed_restore_keeps_the_row_deleted(self, storage: ConformanceBackend) -> None:
        # Fail-and-keep: a deleted parent refuses at the parent, the row intact.
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")])
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        refused = await storage.restore(path=Path("/d/f.txt"))
        assert refused.success is False
        assert refused.errors[0].kind == ErrorKind.not_found and refused.errors[0].path == "/d"
        assert (await storage.read(path=Path("/.vfs/trash/d/f.txt"))).rows[0].content == "x"

    # ------------------------------------------------------------------
    # destroy — reclamation
    # ------------------------------------------------------------------

    @needs("write", "mkdir", "delete", "stat")
    async def test_destroy_drops_expired_roots_with_their_sets(self, storage: ConformanceBackend) -> None:
        impatient = await _impatient(storage)
        await impatient.mkdir(path=Path("/d"))
        entries = [Entry(path=Path("/d/f.txt"), content="x"), Entry(path=Path("/a.txt"), content="y")]
        await impatient.write(entries=entries)
        assert (await impatient.delete(path=Path("/d"))).success is True
        assert (await impatient.delete(path=Path("/a.txt"))).success is True
        result = await impatient.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        assert [str(o.path) for o in result.rows] == ["/.vfs/trash/a.txt", "/.vfs/trash/d"]
        assert all(o.status == "destroyed" and o.deleted_at is not None for o in result.rows)
        for path in ("/.vfs/trash/d", "/.vfs/trash/d/f.txt", "/.vfs/trash/a.txt"):
            assert (await impatient.stat(path=Path(path))).success is False
        assert (await impatient.ls(path=Path("/.vfs/trash"))).rows == ()

    @needs("write", "delete", "stat")
    async def test_destroy_retains_young_roots(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        assert result.rows == ()
        assert (await storage.stat(path=Path("/.vfs/trash/a.txt"))).success is True

    async def test_destroy_of_a_never_used_trash_is_an_idempotent_no_op(self, storage: ConformanceBackend) -> None:
        for _ in range(2):
            result = await storage.destroy(path=Path("/.vfs/trash"))
            assert result.success is True
            assert result.rows == ()
            assert result.errors == []

    @pytest.mark.parametrize("address", ["live-file", "live-dir", "deleted-own-path", "live-above-deleted", "root"])
    @needs("write", "delete")
    async def test_destroy_takes_no_address_of_a_live_row(self, storage: ConformanceBackend, address: str) -> None:
        files = [_file("/f.txt", "x"), _file("/d/a.txt", "a"), _file("/d/b.txt", "b")]
        await storage.write(entries=files, parents=True)
        await storage.write(entries=[_file("/gone.txt", "g"), _file("/over.txt", "old")])
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        assert (await storage.delete(path=Path("/over.txt"))).success is True
        await storage.write(entries=[_file("/over.txt", "new")])
        paths = {"live-file": "/f.txt", "live-dir": "/d", "deleted-own-path": "/gone.txt"}
        path = {**paths, "live-above-deleted": "/over.txt", "root": "/"}[address]
        before = [await _rows_at(storage, p) for p in ("/f.txt", "/d", "/d/a.txt", "/gone.txt", "/over.txt")]
        result = await storage.destroy(path=Path(path))
        assert [e.kind for e in result.errors] == [ErrorKind.invalid]
        assert [await _rows_at(storage, p) for p in ("/f.txt", "/d", "/d/a.txt", "/gone.txt", "/over.txt")] == before

    @needs("write", "delete", "read")
    async def test_destroy_beneath_a_live_file_leaves_the_live_file(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[_file("/f.txt", "old")])
        assert (await storage.delete(path=Path("/f.txt"))).success is True
        await storage.write(entries=[_file("/f.txt", "new")])
        result = await storage.destroy(path=Path("/.vfs/trash/f.txt"))
        assert [(str(o.path), o.status) for o in result.rows] == [("/.vfs/trash/f.txt", "destroyed")]
        assert await _rows_at(storage, "/f.txt") == (1, 0)
        assert (await storage.read(path=Path("/f.txt"))).rows[0].content == "new"

    @needs("write", "delete", "mkdir", "ls", "mkedge")
    async def test_destroy_at_a_trash_path_removes_the_newest_deleted_root_and_its_set(
        self, storage: ConformanceBackend
    ) -> None:
        files = [_file("/d/a.txt", "a"), _file("/d/b.txt", "b"), _file("/d/old.txt", "old")]
        assert (await storage.write(entries=files, parents=True)).success is True
        assert (await storage.delete(path=Path("/d/old.txt"))).success is True
        assert (await storage.write(entries=[_file("/d/c.txt", "c")])).success is True
        await storage.mkedge(edges=[Edge(source=Path("/d/a.txt"), target=Path("/d/b.txt"), edge_type="cites")])
        assert (await storage.delete(path=Path("/d"))).success is True
        ids = await _set_ids(storage, "/d")
        result = await storage.destroy(path=Path("/.vfs/trash/d"))
        assert result.success is True, result.errors
        observed = sorted((str(o.path), o.status, o.deleted_at is not None) for o in result.rows)
        assert observed == [(f"/.vfs/trash{p}", "destroyed", True) for p in ("/d", "/d/a.txt", "/d/b.txt", "/d/c.txt")]
        assert len(ids) == 4
        assert await _family_rows(storage, ids) == 0
        # A deleted row of another set beneath the path remains.
        assert await _rows_at(storage, "/d/old.txt") == (0, 1)
        for body in ("first", "second"):
            assert (await storage.mkdir(path=Path("/e"))).success is True
            assert (await storage.write(entries=[_file("/e/f.txt", body)])).success is True
            assert (await storage.delete(path=Path("/e"))).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/e"))).success is True
        assert await _rows_at(storage, "/e") == (0, 1)
        shown = (await storage.read(path=Path("/.vfs/trash/e/f.txt"))).rows
        assert [o.content for o in shown] == ["first"]

    @needs("write", "delete")
    async def test_an_edge_rebuild_after_a_destroy_reports_no_drift(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        assert (await storage.write(entries=[_file("/d/f.txt", "x")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/d"))).success is True
        for _ in range(2):
            rebuilt = await rebuilder.rebuild()
            assert rebuilt.success is True
            assert rebuilt.errors == []
        assert await _edges_from_no_entry(storage) == 0

    @needs("write", "delete", "mkdir", "restore", "ls")
    async def test_restore_after_the_parent_row_was_destroyed(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/d/f.txt", "x")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/d"))).success is True
        assert (await storage.mkdir(path=Path("/d"))).success is True
        assert (await storage.restore(path=Path("/d/f.txt"))).success is True
        assert [str(o.path) for o in (await storage.ls(path=Path("/d"))).rows] == ["/d/f.txt"]
        assert await _fs_sources_of(storage, "/d/f.txt") == [await _live_id(storage, "/d")]

    @needs("write", "delete")
    async def test_destroy_inside_a_deleted_tree_names_its_root(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/d/f.txt", "x")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        result = await storage.destroy(path=Path("/.vfs/trash/d/f.txt"))
        assert [e.kind for e in result.errors] == [ErrorKind.not_found]
        assert "vfs.trash_root" in (result.errors[0].data or {})
        assert await _rows_at(storage, "/d/f.txt") == (0, 1)

    @needs("write", "delete", "stat")
    async def test_destroy_bumps_no_parent(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/d/f.txt", "x")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        before = (await storage.stat(path=Path("/d"))).rows[0].version
        assert (await storage.destroy(path=Path("/.vfs/trash/d/f.txt"))).success is True
        assert (await storage.stat(path=Path("/d"))).rows[0].version == before

    async def test_destroy_of_the_root_is_invalid(self, storage: ConformanceBackend) -> None:
        result = await storage.destroy(path=Path("/"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid

    async def test_destroy_of_a_missing_address_is_not_found(self, storage: ConformanceBackend) -> None:
        result = await storage.destroy(path=Path("/.vfs/trash/ghost"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkdir", "glob")
    async def test_glob_matches_by_name_without_a_slash_in_the_pattern(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a/b"), parents=True)
        await storage.write(entries=[Entry(path=Path("/a/b/x.py"), content="x")])
        result = await storage.glob(patterns=("x.py",))
        assert [o.path for o in result.rows] == ["/a/b/x.py"]

    @needs("write", "mkdir", "glob")
    async def test_glob_matches_full_path_when_pattern_has_a_slash(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a/b"), parents=True)
        await storage.write(entries=[Entry(path=Path("/a/b/x.py"), content="x")])
        result = await storage.glob(patterns=("**/x.py",))
        assert [o.path for o in result.rows] == ["/a/b/x.py"]

    @needs("write", "mkdir", "glob")
    async def test_glob_segment_semantics_acceptance_table(self, storage: ConformanceBackend) -> None:
        # The spec's demo tree: * within a segment, ** across segments,
        # any / anchors at the root, no / floats by name.
        await storage.mkdir(path=Path("/docs/deep/nested"), parents=True)
        for path in ("/notes.txt", "/docs/a.txt", "/docs/deep/nested/b.txt"):
            await storage.write(entries=[Entry(path=Path(path), content="x")])

        async def paths(pattern: str) -> list[str]:
            return [str(o.path) for o in (await storage.glob(patterns=(pattern,))).rows]

        assert await paths("/docs/*.txt") == ["/docs/a.txt"]
        assert await paths("*/b.txt") == []  # depth one, not any depth
        assert await paths("*/a.txt") == ["/docs/a.txt"]
        assert await paths("docs/*.txt") == ["/docs/a.txt"]  # implicit anchor
        assert await paths("docs/[ab].txt") == ["/docs/a.txt"]  # class fallback stays anchored
        assert await paths("/docs/**/*.txt") == ["/docs/a.txt", "/docs/deep/nested/b.txt"]
        assert await paths("*.txt") == ["/docs/a.txt", "/docs/deep/nested/b.txt", "/notes.txt"]
        assert await paths("**/*.txt") == ["/docs/a.txt", "/docs/deep/nested/b.txt", "/notes.txt"]
        assert await paths("/*.txt") == ["/notes.txt"]

    FOLDED_TREE = (
        "/docs/readme.md",
        "/Docs/README.MD",
        "/DOCS/a/Readme.md",
        "/caf\u00e9/\u00c9t\u00e9.txt",
        "/CAF\u00c9/\u00e9t\u00e9.txt",
        # Path stores a Kelvin sign as K (NFC), so no stored path holds one.
        "/k/Kelvin.md",
        "/K/kelvin.md",
        "/s/\u017fong.md",
        "/\u03c3/\u03a3.md",
        "/x/\u00df.md",
        "/x/\u1e9e.md",
        "/x/ss.md",
        "/2024/pub/x.md",
        "/2024/PUB/y.MD",
    )
    FOLDED_PATTERNS = (
        "readme.md",
        "/docs/**",
        "/DOCS/*/*.md",
        "*.MD",
        "/caf\u00e9/*",
        "kelvin.md",
        "/S/*",
        "song.md",
        "/S/song.md",
        "/\u03a3/\u03c3.md",
        "\u00df.md",
        "/2024/pub/**",
        "*e*",
        "[r]eadme.md",
    )

    @needs("write", "glob")
    async def test_glob_case_insensitive_matches_the_folded_oracle(self, storage: ConformanceBackend) -> None:
        """Guards: a case-bearing SQL fact that drops a row the fold admits, on any engine leg."""
        entries = [Entry(path=Path(path), content="x") for path in self.FOLDED_TREE]
        assert (await storage.write(entries=entries, parents=True)).success is True
        rows = [(str(o.path), o.path.name) for o in (await storage.glob(patterns=("**",))).rows]
        assert len(rows) > len(self.FOLDED_TREE)
        for pattern in self.FOLDED_PATTERNS:
            canonical = [canonical_pattern(pattern)]
            expected = sorted(
                path
                for path, name in rows
                if glob_oracle.passes_filters(
                    path,
                    name,
                    None,
                    canonical,
                    [],
                    frozenset(),
                    frozenset(),
                    marked=lambda text: text.startswith("/.vfs"),
                    marked_only=False,
                    fold=True,
                )
            )
            result = await storage.glob(patterns=(pattern,), case_mode="insensitive")
            assert result.success is True and sorted(str(o.path) for o in result.rows) == expected, pattern
        dropped = await storage.glob(patterns=("*.md",), globs_not=("README*",), case_mode="insensitive")
        assert not any(o.path.name.lower().startswith("readme") for o in dropped.rows)

    @needs("write", "glob")
    async def test_glob_case_insensitive_issues_one_fan_statement(self, storage: ConformanceBackend) -> None:
        entries = [Entry(path=Path(path), content="x") for path in self.FOLDED_TREE]
        assert (await storage.write(entries=entries, parents=True)).success is True
        statements = recorded_statements(cast("Any", storage))
        result = await storage.glob(patterns=("readme.md",), case_mode="insensitive")
        assert len(result.rows) == 3
        assert len([sql for sql in statements if sql.startswith("SELECT") and "lower(" in sql]) == 1

    @needs("write", "glob")
    async def test_glob_case_insensitive_keeps_roots_and_the_meta_head_exact(self, storage: ConformanceBackend) -> None:
        written = [Entry(path=Path(path), content="x") for path in ("/repo/a.md", "/Repo/b.md", "/.VFS/c.md")]
        assert (await storage.write(entries=written, parents=True)).success is True
        scope = ScopeChannel(roots=(Path("/Repo"),), arms=("*.MD",))
        rooted = await storage.glob(patterns=(), scope=scope, case_mode="insensitive")
        assert [str(o.path) for o in rooted.rows] == ["/Repo/b.md"]
        meta = await storage.glob(patterns=("/.vfs/**",), case_mode="insensitive")
        assert not any(str(o.path).startswith("/.VFS") for o in meta.rows)
        upper = await storage.glob(patterns=("/.VFS/**",), case_mode="insensitive")
        assert [str(o.path) for o in upper.rows] == ["/.VFS/c.md"]

    @needs("write", "glob")
    async def test_glob_stays_case_sensitive_by_default(self, storage: ConformanceBackend) -> None:
        entries = [Entry(path=Path(path), content="x") for path in self.FOLDED_TREE]
        assert (await storage.write(entries=entries, parents=True)).success is True
        for result in (
            await storage.glob(patterns=("readme.md",)),
            await storage.glob(patterns=("readme.md",), case_mode="sensitive"),
        ):
            assert [str(o.path) for o in result.rows] == ["/docs/readme.md"]

    @needs("write", "mkdir", "glob")
    async def test_glob_double_star_zero_depth_match_is_not_lost(self, storage: ConformanceBackend) -> None:
        # The only match sits at zero depth under ** — the row a broken
        # prefilter silently loses before the verifier can see it.
        await storage.mkdir(path=Path("/docs"))
        await storage.write(entries=[Entry(path=Path("/docs/a.txt"), content="x")])
        result = await storage.glob(patterns=("/docs/**/*.txt",))
        assert [str(o.path) for o in result.rows] == ["/docs/a.txt"]

    @needs("write", "glob")
    async def test_glob_mid_component_double_star_classifies_invalid(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/axxb.txt"), content="x")])
        for pattern in ("a**b.txt", "/x/a**b.txt", "***"):
            result = await storage.glob(patterns=(pattern,))
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.invalid
            assert result.rows == ()

    @needs("write", "glob")
    async def test_glob_empty_component_classifies_invalid(self, storage: ConformanceBackend) -> None:
        # No stored path has an empty segment; silent empty success (or a
        # normalized match the authority rejects) would be a false friend.
        await storage.write(entries=[Entry(path=Path("/data.txt"), content="x")])
        for pattern in ("/data/", "data/", "//x", "/*/", "/"):
            result = await storage.glob(patterns=(pattern,))
            assert result.success is False, pattern
            assert result.errors[0].kind == ErrorKind.invalid
            assert result.rows == ()

    @needs("write", "glob")
    async def test_glob_bare_double_star_name_pattern_behaves_as_star(self, storage: ConformanceBackend) -> None:
        for name in ("a.py", "b.txt"):
            await storage.write(entries=[Entry(path=Path(f"/{name}"), content="x")])
        starred = await storage.glob(patterns=("*",))
        doubled = await storage.glob(patterns=("**",))
        assert [o.path for o in doubled.rows] == [o.path for o in starred.rows]

    @needs("write", "glob")
    async def test_glob_dotfiles_match_wildcards(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/.env"), content="x")])
        await storage.write(entries=[Entry(path=Path("/real.txt"), content="x")])
        result = await storage.glob(patterns=("*",))
        assert [str(o.path) for o in result.rows] == ["/.env", "/real.txt"]

    @needs("write", "glob")
    async def test_glob_pure_dotfile_matches_the_pattern_but_not_the_ext_filter(
        self, storage: ConformanceBackend
    ) -> None:
        # A file literally named ".txt": the pattern matches it, while the
        # ext filter drops it — its lexical extension is None, not "txt".
        await storage.write(entries=[Entry(path=Path("/.txt"), content="x")])
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        matched = await storage.glob(patterns=("*.txt",))
        assert [str(o.path) for o in matched.rows] == ["/.txt", "/a.txt"]
        filtered = await storage.glob(patterns=("*.txt",), ext=("txt",))
        assert [str(o.path) for o in filtered.rows] == ["/a.txt"]

    @needs("write", "glob")
    async def test_glob_ext_filter_agrees_with_a_divergent_explicit_ext(self, storage: ConformanceBackend) -> None:
        # The model normalizes ext to the lexical value, so the stored
        # column and the path-derived gate agree on every row.
        result = await storage.write(entries=[Entry(path=Path("/b.txt"), content="x", ext="png")])
        assert result.success is True
        kept = await storage.glob(patterns=("*",), ext=("txt",))
        assert [str(o.path) for o in kept.rows] == ["/b.txt"]
        dropped = await storage.glob(patterns=("*",), ext=("png",))
        assert dropped.rows == ()

    @needs("write", "move", "glob")
    async def test_move_rederives_the_stored_ext_at_the_new_name(self, storage: ConformanceBackend) -> None:
        # A rename changes the lexical extension; the stored column must
        # follow it or the ext filter silently loses the row.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        moved = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.png"))])
        assert moved.success is True
        kept = await storage.glob(patterns=("*",), ext=("png",))
        assert [str(o.path) for o in kept.rows] == ["/b.png"]
        assert (await storage.glob(patterns=("*",), ext=("txt",))).rows == ()

    @needs("write", "copy", "glob")
    async def test_copy_rederives_the_stored_ext_at_the_new_name(self, storage: ConformanceBackend) -> None:
        # The renamed root re-derives its stored ext from the new name.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.png"))])
        assert copied.success is True
        fresh = await storage.glob(patterns=("*",), ext=("png",))
        assert [str(o.path) for o in fresh.rows] == ["/b.png"]

    @needs("write", "mkdir", "copy", "glob")
    async def test_copy_keeps_interior_row_ext_under_a_renamed_root(self, storage: ConformanceBackend) -> None:
        # Only the renamed root re-derives; interior rows keep their own
        # names, and their stored ext must keep feeding the pushdown.
        await storage.mkdir(path=Path("/src"))
        await storage.write(entries=[Entry(path=Path("/src/x.py"), content="x")])
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/src"), dest=Path("/d.png"))])).success is True
        kept = await storage.glob(patterns=("**",), ext=("py",))
        assert [str(o.path) for o in kept.rows] == ["/d.png/x.py", "/src/x.py"]

    @needs("write", "mkdir", "move", "glob")
    async def test_move_keeps_interior_row_ext_under_a_renamed_root(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/src"))
        await storage.write(entries=[Entry(path=Path("/src/x.py"), content="x")])
        assert (await storage.move(operations=[ResolvedPair(src=Path("/src"), dest=Path("/d.png"))])).success is True
        kept = await storage.glob(patterns=("**",), ext=("py",))
        assert [str(o.path) for o in kept.rows] == ["/d.png/x.py"]

    @needs("write", "glob")
    async def test_glob_filters_by_extension(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.glob(patterns=("a.*",), ext=("py",))
        assert [o.path for o in result.rows] == ["/a.py"]

    @needs("write", "glob")
    async def test_glob_respects_max_count(self, storage: ConformanceBackend) -> None:
        for name in ("a.py", "b.py", "c.py"):
            await storage.write(entries=[Entry(path=Path(f"/{name}"), content="x")])
        result = await storage.glob(patterns=("*.py",), max_count=2)
        assert len(result.rows) == 2

    @needs("write", "glob")
    async def test_glob_max_count_takes_the_first_n_in_path_order(self, storage: ConformanceBackend) -> None:
        for name in ("a.py", "b.py", "c.py", "d.py"):
            await storage.write(entries=[Entry(path=Path(f"/{name}"), content="x")])
        result = await storage.glob(patterns=("*.py",), max_count=2)
        assert [o.path for o in result.rows] == ["/a.py", "/b.py"]

    @needs("write", "glob")
    async def test_glob_question_mark_matches_exactly_one_character(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/ab.py"), content="x")])
        result = await storage.glob(patterns=("?.py",))
        assert [o.path for o in result.rows] == ["/a.py"]

    @needs("write", "glob")
    async def test_glob_ext_filter_normalizes_dot_and_case(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/notes.md"), content="x")])
        await storage.write(entries=[Entry(path=Path("/a.py"), content="x")])
        result = await storage.glob(patterns=("*",), ext=(".MD",))
        assert [o.path for o in result.rows] == ["/notes.md"]

    @needs("write", "mkdir", "glob")
    async def test_glob_ext_matches_the_path_derived_extension(self, storage: ConformanceBackend) -> None:
        # One lexical law for every kind: a dot-named directory stores
        # ext "py" and the filter (gate and pushdown alike) honors it.
        await storage.mkdir(path=Path("/v1.py"))
        await storage.write(entries=[Entry(path=Path("/v1.py/a.py"), content="x")])
        result = await storage.glob(patterns=("*",), ext=("py",))
        assert [o.path for o in result.rows] == ["/v1.py", "/v1.py/a.py"]

    @needs("write", "mkdir", "glob")
    async def test_glob_batches_patterns_as_one_any_match_call(self, storage: ConformanceBackend) -> None:
        # The batched contract: one call, rows matching any pattern,
        # overlapping patterns yielding each row exactly once.
        await storage.write(entries=[Entry(path=Path("/docs/a.txt"), content="x")], parents=True)
        await storage.write(entries=[Entry(path=Path("/docs/b.md"), content="x")])
        await storage.write(entries=[Entry(path=Path("/other.py"), content="x")])
        result = await storage.glob(patterns=("/docs/**/*.txt", "/docs/*.md", "*.txt"))
        assert [str(o.path) for o in result.rows] == ["/docs/a.txt", "/docs/b.md"]

    @needs("write", "glob")
    async def test_glob_one_defective_pattern_refuses_the_batch_whole(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.glob(patterns=("*.txt", "a**b"))
        assert result.success is False
        assert result.rows == ()
        assert [e.kind for e in result.errors] == [ErrorKind.invalid]

    @needs("write", "mkdir", "glob")
    async def test_glob_exclusions_gate_beside_the_authority(self, storage: ConformanceBackend) -> None:
        # Exclusions never prefilter in SQL — an over-approximating NOT
        # LIKE would wrongly exclude — so the compiled gates decide.
        await storage.mkdir(path=Path("/src/tests"), parents=True)
        await storage.write(entries=[Entry(path=Path("/src/a.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/src/tests/b.py"), content="x")])
        result = await storage.glob(patterns=("/src/**/*.py",), globs_not=("/src/tests/**",))
        assert [str(o.path) for o in result.rows] == ["/src/a.py"]
        by_name = await storage.glob(patterns=("*.py",), globs_not=("b.*",))
        assert [str(o.path) for o in by_name.rows] == ["/src/a.py"]

    @needs("write", "glob")
    async def test_glob_ext_not_drops_the_derived_extension(self, storage: ConformanceBackend) -> None:
        for name in ("a.py", "b.txt"):
            await storage.write(entries=[Entry(path=Path(f"/{name}"), content="x")])
        result = await storage.glob(patterns=("*",), ext_not=(".PY",))
        assert [str(o.path) for o in result.rows] == ["/b.txt"]

    @needs("write", "mkdir", "glob")
    async def test_glob_kind_filters_rows_exactly(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/dir"))
        await storage.write(entries=[Entry(path=Path("/file.txt"), content="x")])
        directories = await storage.glob(patterns=("*",), kind="directory")
        assert [str(o.path) for o in directories.rows] == ["/dir"]
        files = await storage.glob(patterns=("*",), kind="file")
        assert [str(o.path) for o in files.rows] == ["/file.txt"]

    @needs("write", "glob")
    async def test_glob_seam_admits_the_full_language_braces_expand(self, storage: ConformanceBackend) -> None:
        # The seam runs the same admission call as the router: a brace
        # pattern arriving unexpanded alternates — never a silent literal.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x"), Entry(path=Path("/b.md"), content="y")])
        await storage.write(entries=[Entry(path=Path("/{a,b}.txt"), content="z")])
        result = await storage.glob(patterns=("*.{txt,md}",), globs_not=("{a,b}.txt",))
        assert result.success is True
        assert sorted(str(o.path) for o in result.rows) == ["/b.md", "/{a,b}.txt"]
        literal = await storage.glob(patterns=("*.txt",), globs_not=(escape_glob("{a,b}.txt"),))
        assert sorted(str(o.path) for o in literal.rows) == ["/a.txt"]
        over_cap = await storage.glob(patterns=("{a,b}{c,d}{e,f}{g,h}{i,j}{k,l}{m,n}",))
        assert over_cap.success is False
        assert [e.kind for e in over_cap.errors] == [ErrorKind.invalid]
        assert "arm cap" in over_cap.errors[0].message

    @needs("write", "glob")
    async def test_glob_defective_exclusion_refuses_the_call_whole(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.glob(patterns=("*.txt",), globs_not=("a**b",))
        assert result.success is False
        assert result.rows == ()
        assert [e.kind for e in result.errors] == [ErrorKind.invalid]

    # ------------------------------------------------------------------
    # The scope channel — roots beside the arms answer as composition does
    # ------------------------------------------------------------------

    @pytest.mark.slow
    @needs("write", "delete", "glob")
    @pytest.mark.parametrize("plan", SCOPE_PLANS)
    async def test_scope_channel_answers_as_composition(
        self, storage: ConformanceBackend, monkeypatch: pytest.MonkeyPatch, plan: str
    ) -> None:
        """Guards: any row the scope channel admits or excludes differently from
        the same roots and arms composed into pattern text, under either
        prefilter plan."""
        _skip_a_proven_engine(self)
        _hold_prefilter_plan(monkeypatch, plan)
        await _scope_world(storage)
        for case in (*SCOPE_CASES, *SCOPE_MULTI_ROOT_CASES, *SCOPE_TRASH_CASES):
            patterns, globs_not = case.composed()
            composed = _scoped_paths(await storage.glob(patterns=patterns, globs_not=globs_not))
            channel = _scoped_paths(await storage.glob(patterns=(), scope=case.channel()))
            assert channel == composed, case
        assert len(SCOPE_CASES) == 144 and len(SCOPE_TRASH_CASES) == 16

    @pytest.mark.slow
    @needs("write", "delete", "grep")
    @pytest.mark.parametrize("plan", SCOPE_PLANS)
    async def test_scope_channel_greps_as_composition(
        self, storage: ConformanceBackend, monkeypatch: pytest.MonkeyPatch, plan: str
    ) -> None:
        """Guards: a grep tier (allow-list, pushdown, scan fan, gates) reading
        the scope channel differently from the composed globs, under either
        prefilter plan."""
        _skip_a_proven_engine(self)
        _hold_prefilter_plan(monkeypatch, plan)
        await _scope_world(storage)
        rebuilder = _rebuilder_of(storage)
        for _world in ("overlay", "indexed"):
            for case in (*SCOPE_CASES, *SCOPE_MULTI_ROOT_CASES, *SCOPE_TRASH_CASES):
                globs, globs_not = case.composed()
                composed = _scoped_paths(await storage.grep(pattern="needle", globs=globs, globs_not=globs_not))
                channel = _scoped_paths(await storage.grep(pattern="needle", scope=case.channel()))
                assert channel == composed, case
            assert (await rebuilder.rebuild()).success is True

    @pytest.mark.slow
    @needs("write", "delete", "search")
    @pytest.mark.parametrize("plan", SCOPE_PLANS)
    async def test_scope_channel_searches_as_composition(
        self, storage: ConformanceBackend, monkeypatch: pytest.MonkeyPatch, plan: str
    ) -> None:
        """Guards: search's rungs reading the scope channel differently from the
        composed globs, under either prefilter plan."""
        _skip_a_proven_engine(self)
        _hold_prefilter_plan(monkeypatch, plan)
        await _scope_world(storage)
        rebuilder = _rebuilder_of(storage)
        for _world in ("overlay", "indexed"):
            for case in (*SCOPE_CASES, *SCOPE_MULTI_ROOT_CASES, *SCOPE_TRASH_CASES):
                globs, globs_not = case.composed()
                composed = await storage.search(query="needle", limit=100, globs=globs, globs_not=globs_not)
                channel = await storage.search(query="needle", limit=100, scope=case.channel())
                assert _scoped_paths(channel) == _scoped_paths(composed), case
            assert (await rebuilder.rebuild()).success is True

    plan_backend: ClassVar[PlanBackend | None] = None
    """Where this leg's plan store lives; ``None`` for a leg that plan-pins no engine of its own."""

    engine_proven_by: ClassVar[str | None] = None
    """The leg that already proves this one's engine, so the engine-proof batteries skip here; ``None``: run them."""

    @pytest.fixture(scope="class")
    def plan_store(self, tmp_path_factory: pytest.TempPathFactory) -> PlanReadings:
        """The plan pins' readings of the 50,000-file store on this leg's engine, built once per session."""
        backend = type(self).plan_backend
        if backend is None:
            pytest.skip("this leg's engine is plan-pinned by another leg")
        shared = shared_directory(tmp_path_factory)
        return decoded(build_once(shared, f"plan-store-{backend.key}", partial(plan_readings, backend)))

    @pytest.mark.slow
    @needs("write", "glob")
    def test_the_roots_alone_plan_is_index_served(self, plan_store: PlanReadings) -> None:
        """Guards: a profile declaring the facts conjunct on an engine whose
        root OR of strict-descendant LIKEs is not even index-served alone."""
        reading = plan_store.roots_alone
        assert reading.served or not plan_store.declares, reading.plan

    @pytest.mark.slow
    @needs("write", "glob")
    def test_the_scope_fan_plan_is_index_served(self, plan_store: PlanReadings) -> None:
        """Guards: the facts conjunct riding beside the root OR on an engine
        whose planner then stops serving the OR from the path index."""
        if plan_store.declares:
            assert plan_store.with_facts.served, plan_store.with_facts.plan
            return
        assert plan_store.statements
        assert not any(FACTS_CONJUNCT.search(statement) for statement in plan_store.statements)

    @pytest.mark.slow
    @needs("write", "search")
    def test_the_chunk_page_plan_is_the_engines_own(self, plan_store: PlanReadings) -> None:
        """Guards: the build's chunk page reading the entry table again, or the embed step's taking the other
        shape than its profile declares — SQLite joining the entries, a per-page filter build, or Postgres
        taking the probe its JIT turns into a regression.

        The build's page reads the chunk table alone on every engine, on
        Postgres one range on the chunk primary key. Of the embed step's, a
        profile that declares the probe reads it and no filter step; one that
        keeps the join reads the join, Postgres as the chunk primary-key range
        and no subplan, and the others' plans are what the landing notes read
        for a per-page build.
        """
        assert set(plan_store.chunk_pages) == set(plan_store.chunk_statements) == {"build", "embed"}
        for page, plan in plan_store.chunk_pages.items():
            statement = plan_store.chunk_statements[page]
            lines = plan.splitlines()
            assert plan.strip(), (page, statement)
            if page == "build":
                assert "vfs_entries" not in statement, statement
                if plan_store.engine == "postgresql":
                    assert sum("Index Scan using vfs_chunks_pkey" in line for line in lines) == 1, plan
                continue
            if plan_store.probes:
                assert "JOIN" not in statement, statement
                assert not any("BLOOM FILTER" in line for line in lines), (page, plan)
                assert any("CORRELATED SCALAR SUBQUERY" in line for line in lines), (page, plan)
                continue
            assert ENTRY_JOIN.search(statement), statement
            if plan_store.engine == "postgresql":
                assert not any("SubPlan" in line for line in lines), (page, plan)
                assert sum("Index Scan using vfs_chunks_pkey" in line for line in lines) == 1, (page, plan)

    @pytest.mark.slow
    @needs("write", "grep", "grant")
    def test_the_refresh_selection_plans_seek(self, plan_store: PlanReadings) -> None:
        """A refresh's render read, slice read and two delta scans, and its embed step's read of the pass's rows,
        its probe of their refusals and its page by id, each seek their index and walk no vfs table, the refusal
        table among them, which holds thousands of rows for this model and another."""
        assert set(plan_store.refresh_plans) == set(REFRESH_INDEXES)
        walks = {
            "sqlite": r"\bSCAN vfs_\w+",
            "postgresql": r"Seq Scan on vfs_\w+",
        }[plan_store.engine]
        for name, plan in plan_store.refresh_plans.items():
            table, index = REFRESH_INDEXES[name]
            shape = {
                "sqlite": rf"SEARCH {table} USING (?:COVERING )?(?:INDEX )?{index} \(",
                "postgresql": rf"(?:Index (?:Only )?Scan (?:Backward )?using|Bitmap Index Scan on) {index}",
            }[plan_store.engine]
            assert re.search(shape, plan, flags=re.IGNORECASE | re.DOTALL), (name, plan)
            assert not re.search(walks, plan, flags=re.IGNORECASE), (name, plan)

    def test_every_callers_scan_statement_only_seeks(self, plan_store: PlanReadings) -> None:
        """Guards: a scan-tier statement, a whole caller's or one carrying a partial caller's packed rights, planned
        as a scan of the entries table, a walk of one of its indexes, or a range over a path index; the mutants are
        the packed group left out, and the group loop stopping at its first.

        The world holds no row awaiting the index after the rebuild and
        exactly one after the late write, which the plan store asserts; the
        partial callers are the 300-root one and the half one, whose grants
        cover about half the rows. Every access must be a seek the scan tier
        means (:func:`~tests.support.plan_store.bounded_access`): of the
        ``(encoded, kind)`` index, or an equality seek of the owner index or
        the path index.
        """
        assert plan_store.overlay_whole, "the whole caller's grep issued no scan-tier statement"
        # Range-source engines fold partial-caller scan rights into one single-statement predicate.
        assert len(plan_store.overlay_partial) == 1, plan_store.overlay_partial
        assert len(plan_store.overlay_half) == 1, plan_store.overlay_half
        ridden = [statement for statement, _plan in plan_store.overlay_whole if carries_rights(statement)]
        assert ridden == [], ridden
        for statement, _plan in [*plan_store.overlay_partial, *plan_store.overlay_half]:
            assert carries_rights(statement), statement
        for _statement, plan in [*plan_store.overlay_whole, *plan_store.overlay_partial, *plan_store.overlay_half]:
            accesses = entry_access(plan_store.engine, plan)
            assert accesses, plan
            strays = [access for access in accesses if not bounded_access(access)]
            assert strays == [], (strays, plan)

    # ------------------------------------------------------------------
    # LIKE metacharacters in stored paths — near-miss decoys never leak
    # ------------------------------------------------------------------

    @needs("write", "read")
    async def test_metachar_paths_write_and_read_exactly(self, storage: ConformanceBackend) -> None:
        await _mint_metachar_tree(storage)
        for name in METACHAR_DIRS:
            result = await storage.read(path=Path(f"/{name}/inner.txt"))
            assert result.rows[0].content == name

    @needs("write", "tree")
    async def test_tree_under_a_metachar_name_excludes_like_near_misses(self, storage: ConformanceBackend) -> None:
        # An unescaped "/a%b/%" or "/a_b/%" prefix would sweep in the
        # decoys' children; "/a\b/%" would collapse onto "/ab/%".
        await _mint_metachar_tree(storage)
        for name in METACHAR_DIRS:
            result = await storage.tree(path=Path(f"/{name}"))
            assert [str(o.path) for o in result.rows] == [f"/{name}/inner.txt"]

    @needs("write", "glob")
    async def test_glob_pattern_prefix_with_metachars_stays_inside_its_subtree(
        self, storage: ConformanceBackend
    ) -> None:
        # The pattern's literal prefix must escape LIKE metachars, or
        # the decoy siblings' children leak into the fan. Glob metachars
        # in the stored name cross as escaped pattern text — the form
        # every composed scope root arrives in.
        await _mint_metachar_tree(storage)
        for name in METACHAR_DIRS:
            result = await storage.glob(patterns=(escape_glob(f"/{name}") + "/**/*",))
            assert [str(o.path) for o in result.rows] == [f"/{name}/inner.txt"]

    @needs("write", "glob")
    async def test_glob_pattern_with_literal_metachars_matches_literally(self, storage: ConformanceBackend) -> None:
        for name in ("100%.txt", "100p.txt", "x_y.txt", "xzy.txt"):
            result = await storage.write(entries=[Entry(path=Path(f"/m/{name}"), content="x")], parents=True)
            assert result.success is True
        percent = await storage.glob(patterns=("100%*",))
        assert [str(o.path) for o in percent.rows] == ["/m/100%.txt"]
        underscore = await storage.glob(patterns=("x_y*",))
        assert [str(o.path) for o in underscore.rows] == ["/m/x_y.txt"]

    @needs("write", "delete", "tree", "stat")
    async def test_cascade_delete_of_a_metachar_directory_takes_only_its_subtree(
        self, storage: ConformanceBackend
    ) -> None:
        # The cascade marks by prefix, and the trash view walks the same
        # escaped prefix — neither takes a sibling the metachars would match.
        await _mint_metachar_tree(storage)
        result = await storage.delete(path=Path("/a%b"))
        assert result.success is True
        for name in (*(n for n in METACHAR_DIRS if n != "a%b"), *DECOY_DIRS):
            assert (await storage.stat(path=Path(f"/{name}/inner.txt"))).success is True
        trashed = await storage.tree(path=Path("/.vfs/trash/a%b"))
        assert [str(o.path) for o in trashed.rows] == ["/.vfs/trash/a%b/inner.txt"]

    @needs("write", "delete", "tree", "stat")
    async def test_cascade_delete_of_a_bracket_directory_leaves_no_orphans(self, storage: ConformanceBackend) -> None:
        # A LIKE that read [...] as a class would mark the root but strand its
        # live descendants — the orphan shape. The subtree must be marked whole.
        await _mint_metachar_tree(storage)
        result = await storage.delete(path=Path("/a[1]b"))
        assert result.success is True
        assert (await storage.stat(path=Path("/a[1]b/inner.txt"))).success is False
        trashed = await storage.tree(path=Path("/.vfs/trash/a[1]b"))
        assert [str(o.path) for o in trashed.rows] == ["/.vfs/trash/a[1]b/inner.txt"]
        for name in (*(n for n in METACHAR_DIRS if n != "a[1]b"), *DECOY_DIRS):
            assert (await storage.stat(path=Path(f"/{name}/inner.txt"))).success is True

    @needs("write", "move", "tree", "stat")
    async def test_move_of_a_bracket_directory_carries_its_whole_subtree(self, storage: ConformanceBackend) -> None:
        # Move composes the same descendant filter; the class miss would
        # leave the child behind under a path that no longer exists.
        await _mint_metachar_tree(storage)
        result = await storage.move(operations=[ResolvedPair(src=Path("/a[1]b"), dest=Path("/moved"))])
        assert result.success is True
        assert (await storage.stat(path=Path("/a[1]b/inner.txt"))).success is False
        assert (await storage.stat(path=Path("/moved/inner.txt"))).success is True
        for name in DECOY_DIRS:
            assert (await storage.stat(path=Path(f"/{name}/inner.txt"))).success is True

    # ------------------------------------------------------------------
    # Enumeration liveness — the /.vfs meta scope
    # ------------------------------------------------------------------

    @needs("write", "ls", "tree", "glob")
    async def test_default_enumeration_hides_the_meta_subtree(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/real.txt"), content="x")])
        await storage.write(entries=[Entry(path=Path("/.vfs/state/s.txt"), content="m")], parents=True)
        assert [o.path for o in (await storage.ls(path=Path("/"))).rows] == ["/real.txt"]
        assert [o.path for o in (await storage.tree(path=Path("/"))).rows] == ["/real.txt"]
        assert [o.path for o in (await storage.glob(patterns=("*",))).rows] == ["/real.txt"]

    @needs("write", "ls", "glob")
    async def test_meta_addressing_serves_its_own_subtree(self, storage: ConformanceBackend) -> None:
        # The glob bypass is a property of what the caller wrote: a
        # meta literal prefix lifts the exclusion; a wildcard head
        # never does.
        await storage.write(entries=[Entry(path=Path("/.vfs/state/s.txt"), content="m")], parents=True)
        listing = await storage.ls(path=Path("/.vfs/state"))
        assert [o.path for o in listing.rows] == ["/.vfs/state/s.txt"]
        literal = await storage.glob(patterns=("/.vfs/state/**/*",))
        assert [o.path for o in literal.rows] == ["/.vfs/state/s.txt"]
        wildcard = await storage.glob(patterns=("/.v*/state/**/*",))
        assert wildcard.success is True
        assert wildcard.rows == ()

    @needs("write", "grep")
    async def test_default_grep_hides_the_meta_subtree(self, storage: ConformanceBackend) -> None:
        # The lift is a property of what the caller wrote: a meta-literal
        # glob opens the subtree; a wildcard-headed glob never does.
        await storage.write(entries=[Entry(path=Path("/real.txt"), content="needle in the open")])
        await storage.write(entries=[Entry(path=Path("/.vfs/state/s.txt"), content="needle hidden")], parents=True)
        default = await storage.grep(pattern="needle")
        assert [o.path for o in default.rows] == ["/real.txt"]
        literal = await storage.grep(pattern="needle", globs=("/.vfs/state/**",))
        assert [o.path for o in literal.rows] == ["/.vfs/state/s.txt"]
        wildcard = await storage.grep(pattern="needle", globs=("/.v*/state/**",))
        assert wildcard.success is True
        assert wildcard.rows == ()

    @needs("write", "grep")
    async def test_grep_default_case_mode_is_sensitive(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="hello world")])
        result = await storage.grep(pattern="Hello")
        assert result.rows == ()

    @needs("write", "grep")
    async def test_grep_insensitive_case_mode_ignores_case(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="hello world")])
        result = await storage.grep(pattern="HELLO", case_mode="insensitive")
        assert [o.path for o in result.rows] == ["/a.txt"]

    @needs("write", "grep")
    async def test_grep_smart_case_mode_is_insensitive_for_a_lowercase_pattern(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="Hello World")])
        result = await storage.grep(pattern="hello", case_mode="smart")
        assert [o.path for o in result.rows] == ["/a.txt"]

    @needs("write", "grep")
    async def test_grep_fixed_strings_treats_the_pattern_literally(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/dot.txt"), content="a.b")])
        await storage.write(entries=[Entry(path=Path("/any.txt"), content="axb")])
        result = await storage.grep(pattern="a.b", fixed_strings=True)
        assert [o.path for o in result.rows] == ["/dot.txt"]

    @needs("write", "grep")
    async def test_grep_word_regexp_matches_whole_words_only(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/whole.txt"), content="cat scratched")])
        await storage.write(entries=[Entry(path=Path("/sub.txt"), content="concatenate")])
        result = await storage.grep(pattern="cat", word_regexp=True)
        assert [o.path for o in result.rows] == ["/whole.txt"]

    @needs("write", "grep")
    async def test_grep_invert_match_returns_non_matching_lines(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="keep\nmatch")])
        result = await storage.grep(pattern="match", invert_match=True)
        matches = result.rows[0].lines
        assert matches is not None
        assert len(matches) == 1
        assert matches[0].content == "keep"

    @needs("write", "grep")
    async def test_grep_output_mode_files_omits_content(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle")])
        result = await storage.grep(pattern="needle", output_mode="files")
        row = result.rows[0]
        assert row.content is None
        assert row.lines is None

    @needs("write", "grep")
    async def test_grep_output_mode_count_reports_match_count(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle\nneedle\nneedle")])
        result = await storage.grep(pattern="needle", output_mode="count")
        row = result.rows[0]
        assert (row.count, type(row.count)) == (3, int)
        assert row.content is None

    @needs("write", "grep")
    async def test_grep_max_count_limits_matches_per_row(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle\nneedle\nneedle")])
        result = await storage.grep(pattern="needle", output_mode="count", max_count=1)
        assert result.rows[0].count == 1

    @needs("grep")
    async def test_grep_rejects_an_uncompilable_pattern_as_invalid(self, storage: ConformanceBackend) -> None:
        result = await storage.grep(pattern="(")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid

    @needs("write", "grep")
    async def test_grep_accepts_allow_scan(self, storage: ConformanceBackend) -> None:
        # The opt-out into an index-refusing backend's scan tier; a
        # scan-tier backend accepts it as a no-op. An indexable pattern
        # succeeds under it everywhere.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle here")])
        result = await storage.grep(pattern="needle", allow_scan=True)
        assert result.success is True
        assert [o.path for o in result.rows] == ["/a.txt"]

    # ------------------------------------------------------------------
    # Grep pattern-class taxonomy — fully / partially / unindexable
    # ------------------------------------------------------------------

    @needs("write", "grep")
    async def test_grep_fully_indexable_patterns_serve_under_the_default_gate(
        self, storage: ConformanceBackend
    ) -> None:
        # Long literals and alternations of long literals carry required
        # grams — no opt-out needed on any tier.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="alpha line")])
        await storage.write(entries=[Entry(path=Path("/b.txt"), content="beta line")])
        literal = await storage.grep(pattern="alpha")
        assert [o.path for o in literal.rows] == ["/a.txt"]
        alternation = await storage.grep(pattern="alpha|beta")
        assert sorted(o.path for o in alternation.rows) == ["/a.txt", "/b.txt"]

    @needs("write", "grep")
    async def test_grep_partially_indexable_pattern_serves_under_the_default_gate(
        self, storage: ConformanceBackend
    ) -> None:
        # Literals embedded among match-anything runs still plan grams;
        # the wildcard gap is verified, not planned.
        await storage.write(entries=[Entry(path=Path("/hit.txt"), content="alpha bridge omega")])
        await storage.write(entries=[Entry(path=Path("/half.txt"), content="alpha only")])
        result = await storage.grep(pattern="alpha.*omega")
        assert [o.path for o in result.rows] == ["/hit.txt"]

    @needs("write", "grep")
    async def test_grep_unindexable_patterns_refuse_loudly_on_the_indexed_tier(
        self, storage: ConformanceBackend
    ) -> None:
        # Sub-gram literals, match-all shapes, and an alternation with an
        # unindexable branch: a classified refusal, never a silent [].
        if not _indexed_grep_tier(storage):
            pytest.skip("scan-tier backends serve every compilable pattern")
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="ab alpha")])
        for pattern in ("ab", ".*", "alpha|ab"):
            result = await storage.grep(pattern=pattern)
            assert result.success is False, pattern
            assert result.errors[0].kind == ErrorKind.unindexable_pattern
            assert "allow_scan" in result.errors[0].message and "=True" not in result.errors[0].message
            assert result.rows == ()

    @needs("write", "grep")
    async def test_grep_fold_shortening_flips_indexable_to_refused(self, storage: ConformanceBackend) -> None:
        # 'ẞ' is three raw bytes but folds to two ('ss') — the folded
        # index cannot serve it; the opt-out still answers sensitively.
        if not _indexed_grep_tier(storage):
            pytest.skip("scan-tier backends serve every compilable pattern")
        await storage.write(entries=[Entry(path=Path("/sharp.txt"), content="GROẞE")])
        await storage.write(entries=[Entry(path=Path("/fold.txt"), content="grosse")])
        refused = await storage.grep(pattern="ẞ")
        assert refused.success is False
        assert refused.errors[0].kind == ErrorKind.unindexable_pattern
        scanned = await storage.grep(pattern="ẞ", allow_scan=True)
        assert [o.path for o in scanned.rows] == ["/sharp.txt"]

    # ------------------------------------------------------------------
    # Rebuild — the index tier actually builds and serves, per engine
    # ------------------------------------------------------------------

    @needs("write", "grep")
    async def test_rebuild_builds_and_the_indexed_tier_serves(self, storage: ConformanceBackend) -> None:
        # After a successful build the row is index-partitioned — the
        # scan side excludes it, so only a live index can serve it.
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/idx.txt"), content="magnet needle here")])
        assert (await rebuilder.rebuild()).success is True
        found = await storage.grep(pattern="magnet")
        assert [o.path for o in found.rows] == ["/idx.txt"]

    async def test_a_rebuilder_declares_refresh(self, storage: ConformanceBackend) -> None:
        # A backend that exposes the full pass exposes the incremental one beside it.
        rebuilder = _rebuilder_of(storage)
        assert callable(rebuilder.refresh)
        await storage.write(entries=[Entry(path=Path("/base.txt"), content="magnet base here")])
        assert (await rebuilder.rebuild()).success is True
        await storage.write(entries=[Entry(path=Path("/late.txt"), content="magnet late here")])
        refreshed = await rebuilder.refresh()
        assert (refreshed.success, refreshed.ops) == (True, ("refresh",)), refreshed.errors
        found = await storage.grep(pattern="magnet")
        assert sorted(str(o.path) for o in found.rows) == ["/base.txt", "/late.txt"]

    @needs("write", "grep")
    async def test_grep_posting_blobs_reach_the_engine_as_bytes(
        self, storage: ConformanceBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The candidate kernel borrows ``bytes`` without a copy and copies
        # anything else; every driver must hand LargeBinary back as bytes.
        if not _indexed_grep_tier(storage):
            pytest.skip("scan-tier backends fetch no posting blobs")
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/idx.txt"), content="magnet needle here")])
        assert (await rebuilder.rebuild()).success is True
        seen: list[type] = []
        real = _native.candidate_ids

        def spy(groups: list[list[bytes]], allow: list[int] | None, cap: int) -> tuple[list[int], int]:
            seen.extend(type(blob) for group in groups for blob in group)
            return real(groups, allow, cap)

        monkeypatch.setattr(_native, "candidate_ids", spy)
        found = await storage.grep(pattern="magnet")
        assert [o.path for o in found.rows] == ["/idx.txt"]
        assert seen and set(seen) == {bytes}

    @needs("write", "grep")
    async def test_grep_mixed_channel_serves_the_fact_free_arm_in_both_worlds(
        self, storage: ConformanceBackend
    ) -> None:
        # globs mixing a fact-carrying arm (*.py pins ext) with a
        # fact-free arm (docs/** pins no column fact): both rows serve.
        rebuilder = _rebuilder_of(storage)
        files = (("/src/a.py", "needle py"), ("/docs/readme.md", "needle md"), ("/notes.txt", "needle txt"))
        for text, content in files:
            written = await storage.write(entries=[Entry(path=Path(text), content=content)], parents=True)
            assert written.success is True
        expected = ["/docs/readme.md", "/src/a.py"]
        scanned = await storage.grep(pattern="needle", globs=("*.py", "docs/**"))
        assert [o.path for o in scanned.rows] == expected
        assert (await rebuilder.rebuild()).success is True
        indexed = await storage.grep(pattern="needle", globs=("*.py", "docs/**"))
        assert [o.path for o in indexed.rows] == expected

    @needs("write", "grep")
    async def test_grep_a_wide_ext_channel_survives_a_saturated_fetch(self, storage: ConformanceBackend) -> None:
        # The engine-cap shape: enough candidates to fill an id chunk
        # plus a 40-member ext ride — the arithmetic must charge the
        # ride's true width so no statement crosses a parameter cap.
        rebuilder = _rebuilder_of(storage)
        entries = [Entry(path=Path(f"/w/f{i}.x{i % 40:02d}"), content="needle body") for i in range(2_200)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        assert (await rebuilder.rebuild()).success is True
        wanted = tuple(f"x{i:02d}" for i in range(40))
        found = await storage.grep(pattern="needle", ext=wanted, output_mode="files")
        assert found.success is True, found.errors
        assert len(found.rows) == 2_200

    @needs("write", "grep")
    async def test_rebuild_twice_then_a_rewrite_advances_the_epoch(self, storage: ConformanceBackend) -> None:
        # The second build runs the pending probe against a live epoch —
        # a statement surface the first build never reaches.
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/idx.txt"), content="first magnet")])
        assert (await rebuilder.rebuild()).success is True
        assert (await rebuilder.rebuild()).success is True
        rewrite = Entry(path=Path("/idx.txt"), content="second lodestone")
        assert (await storage.write(entries=[rewrite])).success is True
        assert (await rebuilder.rebuild()).success is True
        stale = await storage.grep(pattern="magnet")
        assert stale.success is True and stale.rows == ()
        fresh = await storage.grep(pattern="lodestone")
        assert [o.path for o in fresh.rows] == ["/idx.txt"]

    @needs("write", "grep", "delete", "restore")
    async def test_restored_content_stays_greppable_after_a_rebuild(self, storage: ConformanceBackend) -> None:
        # The forbidden state: delete → rebuild → restore leaving a live
        # row invisible to both tiers. Coverage exit must demote.
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/gone.txt"), content="buried needle")])
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        await storage.write(entries=[Entry(path=Path("/other.txt"), content="steady text")])
        assert (await rebuilder.rebuild()).success is True  # a rebuild without the deleted row
        assert (await storage.restore(path=Path("/gone.txt"))).success is True
        found = await storage.grep(pattern="buried")
        assert [o.path for o in found.rows] == ["/gone.txt"]
        assert (await rebuilder.rebuild()).success is True  # and the next build re-covers it
        found = await storage.grep(pattern="buried")
        assert [o.path for o in found.rows] == ["/gone.txt"]

    @needs("write", "grep", "delete")
    async def test_trash_scoped_grep_serves_a_trashed_root_after_a_rebuild(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/gone.txt"), content="buried needle")])
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.grep(pattern="buried")).rows == ()  # default scope hides the deleted
        found = await storage.grep(pattern="buried", globs=("/.vfs/trash/gone.txt",))
        assert [str(o.path) for o in found.rows] == ["/.vfs/trash/gone.txt"]

    @needs("write", "grep")
    async def test_a_needle_straddling_the_split_cut_is_served_after_rebuild(self, storage: ConformanceBackend) -> None:
        # The minimal boundary shape: the needle's bytes sit on both
        # sides of a 2048 split cut; nomination must be immune to it.
        rebuilder = _rebuilder_of(storage)
        body = "a" * 2045 + "straddle_needle" + "b" * 3000
        await storage.write(entries=[Entry(path=Path("/cut.txt"), content=body)])
        assert (await rebuilder.rebuild()).success is True
        found = await storage.grep(pattern="straddle_needle")
        assert [o.path for o in found.rows] == ["/cut.txt"]

    @needs("write", "grep")
    async def test_long_single_line_bodies_stay_greppable_after_rebuild(self, storage: ConformanceBackend) -> None:
        # The ETL corpus shape: lines longer than any split budget
        # (minified JSON, long log lines) keep every match after a build.
        rebuilder = _rebuilder_of(storage)
        minified = "{" + ",".join(f'"key_{i}":"{"x" * 40}"' for i in range(60)) + "}"
        log_line = "ts=17 level=info " + "f" * 4096 + " marker_after_4k trailer"
        entries = [Entry(path=Path("/data.json"), content=minified), Entry(path=Path("/app.log"), content=log_line)]
        await storage.write(entries=entries)
        assert (await rebuilder.rebuild()).success is True
        assert [o.path for o in (await storage.grep(pattern="key_59")).rows] == ["/data.json"]
        assert [o.path for o in (await storage.grep(pattern="marker_after_4k")).rows] == ["/app.log"]

    # ------------------------------------------------------------------
    # search — ranked search, one row per entry, in both worlds
    # ------------------------------------------------------------------

    @needs("search")
    async def test_search_rejects_a_query_with_no_term_as_invalid(self, storage: ConformanceBackend) -> None:
        result = await storage.search(query="... !!!")
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid

    @needs("write", "search")
    async def test_search_answers_entries_not_chunks_in_both_worlds(self, storage: ConformanceBackend) -> None:
        # A long body splits into several chunks at rebuild; the answer
        # is still one row per entry, its best chunks riding as regions.
        rebuilder = _rebuilder_of(storage)
        sections = "".join(f"## Section {i}\n\nlantern words in section {i}, plain prose.\n\n" for i in range(120))
        await storage.write(entries=[Entry(path=Path("/long.md"), content=sections)])
        await storage.write(entries=[Entry(path=Path("/short.md"), content="one lantern here\n")])
        overlay = await storage.search(query="lantern")
        assert sorted(str(o.path) for o in overlay.rows) == ["/long.md", "/short.md"]
        assert (await rebuilder.rebuild()).success is True
        indexed = await storage.search(query="lantern")
        assert sorted(str(o.path) for o in indexed.rows) == ["/long.md", "/short.md"]
        [long_row] = [o for o in indexed.rows if str(o.path) == "/long.md"]
        bounds = [(m.start, m.end) for m in long_row.regions]
        assert len(bounds) >= 2 and len(set(bounds)) == len(bounds)

    @needs("write", "search")
    async def test_an_answer_holds_at_most_six_regions_a_file_asked_for(self, storage: ConformanceBackend) -> None:
        """Guards: an answer as long as its files, or a region named at lines that do not hold the word."""
        rebuilder = _rebuilder_of(storage)
        files = {
            "/long.md": "".join(f"Part {n} holds the lantern. {'other words ' * 150}\n\n" for n in range(30)),
            "/short.md": "one lantern here\n",
        }
        await storage.write(entries=[Entry(path=Path(path), content=body) for path, body in files.items()])
        for _world in ("overlay", "indexed"):
            found = await storage.search(query="lantern", limit=2)
            assert found.success is True, found.errors
            held = {str(row.path): row.regions for row in found.rows}
            assert {path: len(regions) for path, regions in held.items()} == {"/long.md": 11, "/short.md": 1}
            for path, regions in held.items():
                lines = files[path].splitlines()
                assert all("lantern" in "\n".join(lines[region.start - 1 : region.end]) for region in regions)
                assert len({(region.start, region.end) for region in regions}) == len(regions)
            assert (await rebuilder.rebuild()).success is True

    @needs("write", "search")
    async def test_search_scores_are_unit_scaled_best_first_with_path_ties(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        files = {"/b.txt": "same words here", "/a.txt": "same words here", "/c.txt": "same words, same words"}
        await storage.write(entries=[Entry(path=Path(path), content=body) for path, body in files.items()])
        for _world in ("overlay", "indexed"):
            result = await storage.search(query="same words")
            assert result.success is True, result.errors
            scores = [o.score for o in result.rows]
            assert scores[0] == 1.0 and scores == sorted(scores, reverse=True)
            assert [str(o.path) for o in result.rows][1:] == ["/a.txt", "/b.txt"]  # the tie breaks by path
            assert (await rebuilder.rebuild()).success is True

    @needs("write", "search")
    async def test_search_scope_is_exact_in_both_worlds(self, storage: ConformanceBackend) -> None:
        # Whichever rung the ladder takes, a scoped call never returns an
        # out-of-scope entry, and the gates compose as grep's do.
        rebuilder = _rebuilder_of(storage)
        for path in ("/src/a.txt", "/src/deep/c.txt", "/docs/b.txt", "/src/d.md"):
            await storage.write(entries=[Entry(path=Path(path), content="needle body")], parents=True)
        for _world in ("overlay", "indexed"):
            scoped = await storage.search(query="needle", globs=("src/**",))
            assert sorted(str(o.path) for o in scoped.rows) == ["/src/a.txt", "/src/d.md", "/src/deep/c.txt"]
            narrowed = await storage.search(query="needle", globs=("src/**",), ext=("txt",), globs_not=("src/deep/**",))
            assert [str(o.path) for o in narrowed.rows] == ["/src/a.txt"]
            excluded = await storage.search(query="needle", ext_not=("txt",))
            assert [str(o.path) for o in excluded.rows] == ["/src/d.md"]
            assert (await rebuilder.rebuild()).success is True

    @needs("write", "search")
    async def test_search_scoped_to_files_admits_their_own_paths(self, storage: ConformanceBackend) -> None:
        # The call the router sends for file roots: each root as its own literal glob, beside the scope.
        rebuilder = _rebuilder_of(storage)
        for path in ("/a.txt", "/b.txt", "/c.txt"):
            await storage.write(entries=[Entry(path=Path(path), content="needle body")])
        assert (await rebuilder.rebuild()).success is True
        found = await storage.search(query="needle")
        assert len(found.rows) == 3
        handed = found.paths[:2]
        literals = tuple(escape_glob(str(path)) for path in handed)
        scoped = await storage.search(query="needle", globs=literals, scope=ScopeChannel(roots=handed, arms=("**",)))
        assert sorted(str(o.path) for o in scoped.rows) == sorted(str(path) for path in handed)

    @needs("write", "search")
    async def test_search_renders_rank_ordered_bolded_previews_in_both_worlds(
        self, storage: ConformanceBackend
    ) -> None:
        # /z outranks /a; the text never renders path-sorted, and every
        # region carries a preview cut inside its own bounds.
        rebuilder = _rebuilder_of(storage)
        files = {"/z.txt": "beacon beacon beacon\n", "/a.txt": "one beacon, then filler words here\n"}
        await storage.write(entries=[Entry(path=Path(path), content=body) for path, body in files.items()])
        for _world in ("overlay", "indexed"):
            result = await storage.search(query="beacon")
            assert [str(o.path) for o in result.rows] == ["/z.txt", "/a.txt"]
            text = result.to_str()
            assert text.index("/z.txt") < text.index("/a.txt")
            assert "> **beacon** **beacon** **beacon**" in text and "/z.txt:1-1" in text
            for row in result.rows:
                for match in row.regions:
                    assert match.preview is not None and "**beacon**" in match.preview
                    assert match.preview_start is not None and match.preview_end is not None
                    assert match.start <= match.preview_start <= match.preview_end <= match.end
            assert (await rebuilder.rebuild()).success is True

    @needs("write", "search")
    async def test_search_serves_the_dirty_set_and_partitions_the_index(self, storage: ConformanceBackend) -> None:
        # A row written since the last build answers from its live text;
        # a rewritten row's stale postings never answer for it.
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/idx.txt"), content="first magnet")])
        assert (await rebuilder.rebuild()).success is True
        await storage.write(entries=[Entry(path=Path("/fresh.txt"), content="late magnet")])
        found = await storage.search(query="magnet")
        assert sorted(str(o.path) for o in found.rows) == ["/fresh.txt", "/idx.txt"]
        assert (await rebuilder.rebuild()).success is True
        found = await storage.search(query="magnet")
        assert sorted(str(o.path) for o in found.rows) == ["/fresh.txt", "/idx.txt"]
        rewrite = Entry(path=Path("/idx.txt"), content="second lodestone")
        assert (await storage.write(entries=[rewrite])).success is True
        stale = await storage.search(query="magnet")
        assert [str(o.path) for o in stale.rows] == ["/fresh.txt"]
        fresh = await storage.search(query="lodestone")
        # The rewritten row answers first from its fresh text; a hybrid
        # mount's vector leg may rank other neighbours below it.
        assert str(fresh.rows[0].path) == "/idx.txt" and fresh.rows[0].score == 1.0
        assert "/fresh.txt" not in [str(o.path) for o in fresh.rows if o.score == 1.0]

    @needs("write", "search")
    async def test_search_counts_the_pending_binaries_in_its_scope_until_a_pass_settles_them(
        self, storage: ConformanceBackend
    ) -> None:
        """Guards: the count missing on this engine, lost under a projection, or left on after a pass."""
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/idx.txt"), content="first magnet")])
        assert (await rebuilder.rebuild()).success is True
        binaries = [Entry(path=Path(f"/bin/b{n}.bin"), data=b"\x00\x01 opaque %d" % n) for n in range(2)]
        assert (await storage.write(entries=binaries, parents=True)).success is True
        expected = {"reason": "pending_rendering", "unrendered": 2, "exact": True}
        for columns in (None, frozenset({"path"})):
            found = await storage.search(query="magnet", columns=columns)
            assert [str(o.path) for o in found.rows] == ["/idx.txt"]
            assert [e.data for e in found.errors if (e.data or {}).get("unrendered")] == [expected], found.errors
        assert (await rebuilder.rebuild()).success is True
        settled = await storage.search(query="magnet")
        assert [e for e in settled.errors if (e.data or {}).get("reason") == "pending_rendering"] == []

    @pytest.mark.slow
    @needs("write", "grep", "search")
    async def test_both_verbs_see_the_six_hundred_and_first_dirty_row(self, storage: ConformanceBackend) -> None:
        """Guards: either verb cutting the path-ordered dirty rows at a count of its own below the shared one,
        so a file written past the old overlay count is grepped but not ranked."""
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="indexed filler")])
        assert (await rebuilder.rebuild()).success is True
        dirty = [Entry(path=Path(f"/dirty/f{i:03}.txt"), content=f"filler number {i}") for i in range(600)]
        dirty.append(Entry(path=Path("/dirty/last.txt"), content="the zymurgy sentinel"))
        assert (await storage.write(entries=dirty, parents=True)).success is True
        grepped = await storage.grep(pattern="zymurgy")
        assert [str(o.path) for o in grepped.rows] == ["/dirty/last.txt"]
        searched = await storage.search(query="zymurgy")
        # The sentinel ranks first from its live text; a hybrid mount's vector leg may rank neighbours below it.
        assert str(searched.rows[0].path) == "/dirty/last.txt" and searched.rows[0].score == 1.0
        assert not any("overlay budget" in e.message for e in searched.errors), searched.errors

    @needs("write", "search")
    async def test_default_search_hides_the_meta_subtree(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/real.txt"), content="needle in the open")])
        await storage.write(entries=[Entry(path=Path("/.vfs/state/s.txt"), content="needle hidden")], parents=True)
        default = await storage.search(query="needle")
        assert [str(o.path) for o in default.rows] == ["/real.txt"]
        literal = await storage.search(query="needle", globs=("/.vfs/state/**",))
        assert [str(o.path) for o in literal.rows] == ["/.vfs/state/s.txt"]
        wildcard = await storage.search(query="needle", globs=("/.v*/state/**",))
        assert wildcard.success is True
        assert wildcard.rows == ()

    @needs("write", "search", "delete")
    async def test_trash_scoped_search_serves_a_trashed_root_after_a_rebuild(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        await storage.write(entries=[Entry(path=Path("/gone.txt"), content="buried needle")])
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.search(query="buried")).rows == ()  # default scope hides the deleted
        found = await storage.search(query="buried", globs=("/.vfs/trash/gone.txt",))
        assert [str(o.path) for o in found.rows] == ["/.vfs/trash/gone.txt"]

    @needs("write", "grep", "search", "delete")
    async def test_a_literal_glob_beneath_a_directory_finds_its_row(self, storage: ConformanceBackend) -> None:
        # A path beneath a directory is nominated by its path: a file's own,
        # a directory's beside its subtree, and a deleted file's in the trash view.
        rebuilder = _rebuilder_of(storage)
        files = ("/lit/dir/a.txt", "/lit/dir/b.txt", "/lit/other.txt", "/lit/dir2/a.txt")
        await storage.write(entries=[Entry(path=Path(path), content="buried needle") for path in files], parents=True)
        assert (await rebuilder.rebuild()).success is True
        cases = (
            (("/lit/dir/a.txt",), ["/lit/dir/a.txt"]),
            (("/lit/dir", "/lit/dir/**"), ["/lit/dir/a.txt", "/lit/dir/b.txt"]),
        )
        for globs, rows in cases:
            grepped = await storage.grep(pattern="buried", globs=globs)
            assert sorted(str(o.path) for o in grepped.rows) == rows, globs
            searched = await storage.search(query="buried", globs=globs)
            assert sorted(str(o.path) for o in searched.rows) == rows, globs
        assert (await storage.delete(path=Path("/lit/dir/a.txt"))).success is True
        assert (await rebuilder.rebuild()).success is True
        assert (await storage.grep(pattern="buried", globs=("/lit/dir/a.txt",))).rows == ()
        trashed = ("/.vfs/trash/lit/dir/a.txt",)
        grepped = await storage.grep(pattern="buried", globs=trashed)
        assert [str(o.path) for o in grepped.rows] == ["/.vfs/trash/lit/dir/a.txt"]
        searched = await storage.search(query="buried", globs=trashed)
        assert [str(o.path) for o in searched.rows] == ["/.vfs/trash/lit/dir/a.txt"]

    @needs("write", "search")
    async def test_search_accepts_an_authority_and_applies_no_grant(self, storage: ConformanceBackend) -> None:
        # Row-level grants are a later concern of their own; today every
        # read on a backend accepts an ``authority`` and scopes nothing by it.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle body")])
        anonymous = await storage.search(query="needle")
        named = await storage.search(query="needle", authority=Authority.of(Principal("someone-else")))
        assert named.success is True
        assert [str(o.path) for o in named.rows] == [str(o.path) for o in anonymous.rows] == ["/a.txt"]

    @needs("write", "grep")
    async def test_a_needle_with_interior_whitespace_survives_a_rebuild(self, storage: ConformanceBackend) -> None:
        # Splitters may drop whitespace-only spans; extraction must see
        # every byte of the body, interior space runs included.
        rebuilder = _rebuilder_of(storage)
        body = "pad = '" + "p" * 2030 + "'\nleft_anchor      right_anchor\n"
        await storage.write(entries=[Entry(path=Path("/mod.py"), content=body)])
        assert (await rebuilder.rebuild()).success is True
        found = await storage.grep(pattern="left_anchor      right_anchor")
        assert [o.path for o in found.rows] == ["/mod.py"]

    # ------------------------------------------------------------------
    # mkedge
    # ------------------------------------------------------------------

    @needs("write", "mkedge")
    async def test_mkedge_requires_both_endpoints_to_exist(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        result = await storage.mkedge(edges=[edge])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/dst.py"

    @needs("write", "mkedge")
    async def test_mkedge_observes_the_source_entry_with_the_edge_type(self, storage: ConformanceBackend) -> None:
        # An edge is entry-scoped metadata, not a namespace row: the
        # observation names the owning source entry, never a derived path.
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/dst.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports", weight=0.5)
        result = await storage.mkedge(edges=[edge])
        assert result.success is True
        row = result.rows[0]
        assert row.path == "/src.py"
        assert row.target == "/dst.py"
        assert row.type == "imports"
        assert row.weight == 0.5
        assert row.status == "created"

    @needs("write", "mkedge")
    async def test_mkedge_second_call_reports_updated(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/dst.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        await storage.mkedge(edges=[edge])
        touched = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports", weight=2.0)
        result = await storage.mkedge(edges=[touched])
        assert result.rows[0].status == "updated"
        assert result.rows[0].weight == 2.0

    @needs("write", "mkedge", "rmedge")
    async def test_rmedge_removes_by_triple_and_missing_is_a_warning(self, storage: ConformanceBackend) -> None:
        # Removal by exact creating coordinates; what is absent is a
        # per-row warning, never a batch error.
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/dst.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        assert (await storage.mkedge(edges=[edge])).success is True
        removed = await storage.rmedge(edges=[edge])
        assert removed.success is True
        assert removed.rows[0].status == "deleted"
        again = await storage.rmedge(edges=[edge])
        assert again.success is True
        assert again.rows == ()
        assert again.errors[0].kind == ErrorKind.not_found
        assert again.errors[0].severity == Severity.warning

    @needs("write", "mkedge", "rmedge", "delete")
    async def test_delete_cascades_edges_naming_the_deleted_entry_as_source(self, storage: ConformanceBackend) -> None:
        # An authored edge dies when either endpoint is deleted — soft
        # delete included — never surviving as a dangling reference.
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/dst.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        assert (await storage.mkedge(edges=[edge])).success is True
        assert (await storage.delete(path=Path("/src.py"))).success is True
        gone = await storage.rmedge(edges=[edge])
        assert gone.rows == ()
        assert gone.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkedge", "rmedge", "delete")
    async def test_delete_cascades_edges_naming_the_deleted_entry_as_target(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/dst.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        assert (await storage.mkedge(edges=[edge])).success is True
        assert (await storage.delete(path=Path("/dst.py"))).success is True
        gone = await storage.rmedge(edges=[edge])
        assert gone.rows == ()
        assert gone.errors[0].kind == ErrorKind.not_found

    @needs("write", "mkedge", "rmedge", "delete", "restore")
    async def test_an_authored_edge_waits_with_a_deleted_endpoint_and_returns_with_it(
        self, storage: ConformanceBackend
    ) -> None:
        # Nothing moves on delete, so nothing cascades: the edge is hidden
        # with its endpoint and comes back when the endpoint does.
        await storage.write(entries=[Entry(path=Path("/src.py"), content="x")])
        await storage.write(entries=[Entry(path=Path("/dst.py"), content="x")])
        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        assert (await storage.mkedge(edges=[edge])).success is True
        assert (await storage.delete(path=Path("/src.py"))).success is True
        hidden = await storage.rmedge(edges=[edge])
        assert hidden.rows == () and hidden.errors[0].kind == ErrorKind.not_found
        assert (await storage.restore(path=Path("/src.py"))).success is True
        gone = await storage.rmedge(edges=[edge])
        assert [o.status for o in gone.rows] == ["deleted"] and gone.errors == []

    # ------------------------------------------------------------------
    # traverse — the frontier walk and the meeting subgraph
    # ------------------------------------------------------------------

    @needs("write", "mkedge", "traverse")
    @pytest.mark.parametrize("method", ["outbound", "inbound", "neighborhood"])
    @pytest.mark.parametrize("depth", [1, 2, 3, None])
    async def test_a_walk_equals_the_breadth_first_oracle(
        self, storage: ConformanceBackend, method: str, depth: int | None
    ) -> None:
        # Mutant: swap the membership column (near for far) in the hop.
        await _graph_world(storage)
        result = await storage.traverse(method=method, path=Path("/g/a.md"), depth=depth, limit=None)
        assert result.success is True, result.errors
        expected = graph_walk.walk(GRAPH_EDGES, ["/g/a.md"], method, depth)
        assert _nodes(result) == expected
        assert _edges(result) == graph_walk.induced(GRAPH_EDGES, expected)

    @needs("write", "mkedge", "traverse")
    async def test_a_joint_walk_is_the_union_of_its_seeds_at_the_minimum_depth(
        self, storage: ConformanceBackend
    ) -> None:
        # Mutant: let a later hop overwrite a visited node's depth.
        await _graph_world(storage)
        joint = await storage.traverse(method="outbound", paths=_seeds("/g/a.md", "/g/d.md"), depth=2, limit=None)
        assert joint.success is True, joint.errors
        expected = graph_walk.walk(GRAPH_EDGES, ["/g/a.md", "/g/d.md"], "outbound", 2)
        assert _nodes(joint) == expected
        assert _nodes(joint)["/g/d.md"] == 0  # a seed reached from another seed stays a seed

    @needs("write", "mkedge", "traverse")
    async def test_seeds_that_do_not_resolve_start_no_hop(self, storage: ConformanceBackend) -> None:
        # An unknown seed, a tombstoned seed and a seed under /.vfs: the
        # first two yield nothing, the third is invalid at the backend.
        await _graph_world(storage)
        unknown = await storage.traverse(method="outbound", path=Path("/g/nope.md"))
        assert unknown.nodes == () and unknown.edges == ()
        assert (await storage.delete(path=Path("/g/a.md"))).success is True
        tombstoned = await storage.traverse(method="outbound", path=Path("/g/a.md"))
        assert tombstoned.nodes == () and tombstoned.edges == ()
        meta = await storage.traverse(method="outbound", path=Path("/.vfs/trash/g/a.md"))
        assert meta.success is False and meta.errors[0].kind == ErrorKind.invalid

    @needs("write", "mkedge", "traverse")
    async def test_a_walk_reaches_a_stored_meta_row_by_an_authored_edge(self, storage: ConformanceBackend) -> None:
        # Mutant: keep the hop's meta exclusion for every edge type.
        await _anchor_world(storage)
        outbound = await storage.traverse(method="outbound", path=Path("/docs/a.md"), limit=None)
        assert outbound.success is True, outbound.errors
        assert _nodes(outbound) == {"/docs/a.md": 0, "/.vfs/bin/x": 1}
        assert _edges(outbound) == {("/docs/a.md", "/.vfs/bin/x", "uses")}
        inbound = await storage.traverse(method="inbound", path=Path("/.vfs/bin/x"), limit=None)
        assert inbound.success is True, inbound.errors
        assert _nodes(inbound) == {"/.vfs/bin/x": 0, "/docs/a.md": 1}

    @needs("write", "mkedge", "traverse")
    async def test_an_fs_edge_reaches_nothing_beneath_the_meta_root(self, storage: ConformanceBackend) -> None:
        # Mutant: drop the fs half of the hop's meta term.
        await _anchor_world(storage)
        tree = await storage.traverse(method="outbound", path=Path("/"), edge_types=("fs",), depth=5, limit=None)
        assert tree.success is True, tree.errors
        assert "/docs/a.md" in _nodes(tree)
        assert not any(path == "/.vfs" or path.startswith("/.vfs/") for path in _nodes(tree))
        seeded = await storage.traverse(
            method="neighborhood", path=Path("/.vfs/bin/x"), edge_types=("fs",), depth=3, limit=None
        )
        assert seeded.success is True, seeded.errors
        assert _nodes(seeded) == {"/.vfs/bin/x": 0}

    @needs("write", "mkedge", "traverse")
    async def test_a_seed_in_the_trash_view_is_still_refused(self, storage: ConformanceBackend) -> None:
        await _anchor_world(storage)
        for seed in ("/.vfs", "/.vfs/trash", "/.vfs/trash/docs/a.md"):
            result = await storage.traverse(method="outbound", path=Path(seed))
            assert result.success is False and result.errors[0].kind == ErrorKind.invalid, seed
            assert result.errors[0].path == seed

    @needs("write", "mkedge", "traverse", "delete", "restore")
    async def test_a_tombstoned_node_cuts_the_walk_until_it_is_restored(self, storage: ConformanceBackend) -> None:
        # Mutant: drop the liveness term from the hop statement.
        await _graph_world(storage)
        assert (await storage.delete(path=Path("/g/b.md"))).success is True
        cut = await storage.traverse(method="outbound", path=Path("/g/a.md"), depth=None, limit=None)
        live = [edge for edge in GRAPH_EDGES if "/g/b.md" not in edge[:2]]
        assert _nodes(cut) == graph_walk.walk(live, ["/g/a.md"], "outbound", None)
        assert (await storage.restore(path=Path("/g/b.md"))).success is True
        back = await storage.traverse(method="outbound", path=Path("/g/a.md"), depth=None, limit=None)
        assert _nodes(back) == graph_walk.walk(GRAPH_EDGES, ["/g/a.md"], "outbound", None)

    @needs("write", "mkedge", "traverse")
    async def test_the_type_filters_select_the_edges_a_walk_follows(self, storage: ConformanceBackend) -> None:
        # The default follows every authored type and never fs; naming fs
        # walks the tree; naming one type follows and returns nothing else.
        await _graph_world(storage)
        authored = await storage.traverse(method="outbound", path=Path("/g"), depth=None, limit=None)
        assert _nodes(authored) == {"/g": 0}
        tree = await storage.traverse(method="outbound", path=Path("/g"), edge_types=("fs",), depth=None, limit=None)
        assert set(_nodes(tree)) == {"/g", *GRAPH_FILES}
        assert {edge[2] for edge in _edges(tree)} == {"fs"}
        refs = await storage.traverse(method="outbound", path=Path("/g/b.md"), edge_types=("refs",), limit=None)
        assert _nodes(refs) == {"/g/b.md": 0, "/g/f.md": 1}
        assert _edges(refs) == {("/g/b.md", "/g/f.md", "refs")}
        skipped = await storage.traverse(method="outbound", path=Path("/g/b.md"), edge_types_not=("refs",), limit=None)
        assert _nodes(skipped) == {"/g/b.md": 0, "/g/d.md": 1}

    @needs("write", "mkedge", "traverse")
    async def test_every_selected_edge_among_the_returned_nodes_is_a_row(self, storage: ConformanceBackend) -> None:
        # Mutant: restrict the induced fetch's far endpoint to the last level.
        # At depth 2 from a: the cross-link c→b, the last level's d→e, and
        # the back-edge d→a all appear although no hop from d ever ran.
        await _graph_world(storage)
        result = await storage.traverse(method="outbound", path=Path("/g/a.md"), depth=2, limit=None)
        edges = _edges(result)
        assert {("/g/c.md", "/g/b.md", "imports"), ("/g/d.md", "/g/a.md", "imports")} <= edges
        assert ("/g/d.md", "/g/e.md", "imports") not in edges  # e is beyond depth 2
        row = next(edge for edge in result.edges if edge.target == "/g/b.md" and edge.source == "/g/a.md")
        assert row.type == "imports" and row.weight == 0.5 and not hasattr(row, "status")
        # An edge has no mask: the fields that hold a value are its names and its weight.
        assert set(row.model_dump(exclude_none=True)) == {"path", "source", "type", "target", "weight"}
        assert row.path == row.source
        nodes = result.nodes
        assert [o.depth for o in nodes] == sorted(o.depth for o in nodes)
        assert all(o.populated >= {"path", "kind", "depth"} for o in nodes)

    @needs("write", "mkedge", "traverse")
    async def test_limit_keeps_the_nearest_nodes_and_no_dangling_edge(self, storage: ConformanceBackend) -> None:
        # Mutant: drop the early stop — the walk would still cut, but the
        # warning's nodes_found would count the whole reach.
        await _graph_world(storage)
        result = await storage.traverse(method="outbound", path=Path("/g/a.md"), depth=None, limit=2)
        assert result.success is True
        assert _nodes(result) == {"/g/a.md": 0, "/g/b.md": 1}
        shown = set(_nodes(result))
        assert all(edge[0] in shown and edge[1] in shown for edge in _edges(result))
        (warning,) = result.errors
        assert warning.kind == ErrorKind.truncated and warning.severity == Severity.warning
        assert warning.data == {"limit": 2, "nodes_found": 3, "depth_reached": 1}
        whole = await storage.traverse(method="outbound", path=Path("/g/a.md"), depth=None, limit=None)
        assert whole.errors == [] and len(_nodes(whole)) == len(GRAPH_FILES)

    @needs("write", "mkedge", "traverse")
    async def test_meet_keeps_the_shared_dependency(self, storage: ConformanceBackend) -> None:
        # Mutant: directed stripping — it deletes x in a → x ← b.
        await _meet_world(storage)
        met = await storage.traverse(method="meet", paths=_seeds("/m/a.md", "/m/b.md"), depth=None, limit=None)
        assert met.success is True and met.errors == []
        assert _nodes(met) == {"/m/a.md": 0, "/m/b.md": 0, "/m/x.md": 1}
        assert _edges(met) == {("/m/a.md", "/m/x.md", "uses"), ("/m/b.md", "/m/x.md", "uses")}
        chain = await storage.traverse(method="meet", paths=_seeds("/m/c.md", "/m/f.md"), depth=None, limit=None)
        assert _nodes(chain) == {"/m/c.md": 0, "/m/d.md": 1, "/m/e.md": 1, "/m/f.md": 0}
        assert len(_edges(chain)) == 3
        for seeds in (("/m/a.md", "/m/b.md"), ("/m/c.md", "/m/f.md")):
            found = await storage.traverse(method="meet", paths=_seeds(*seeds), depth=None, limit=None)
            assert _nodes(found) == meeting_subgraph.meet(MEET_EDGES, list(seeds)).depths

    @needs("write", "mkedge", "traverse")
    async def test_meet_reports_the_components_when_the_seeds_do_not_join(self, storage: ConformanceBackend) -> None:
        # One resolved seed is itself; two seeds with no route stay apart
        # and the info record says so; a spent radius names its depth.
        # Mutant: skip the boundary hop — c and f, three edges apart, would
        # no longer meet at depth 1.
        await _meet_world(storage)
        alone = await storage.traverse(method="meet", path=Path("/m/a.md"), depth=None)
        assert _nodes(alone) == {"/m/a.md": 0} and alone.errors == []
        apart = await storage.traverse(method="meet", paths=_seeds("/m/a.md", "/m/lone.md"), depth=None)
        (record,) = apart.errors
        assert record.kind == ErrorKind.not_found and record.severity == Severity.info
        assert record.data == {"seeds": 2, "components": 2}
        assert _nodes(apart) == {"/m/a.md": 0, "/m/lone.md": 0} and _edges(apart) == set()
        spent = await storage.traverse(method="meet", paths=_seeds("/m/c.md", "/m/g.md"), depth=1)
        (record,) = spent.errors
        assert record.data == {"seeds": 2, "components": 2, "depth": 1}
        boundary = await storage.traverse(method="meet", paths=_seeds("/m/c.md", "/m/f.md"), depth=1)
        assert boundary.errors == [] and _nodes(boundary) == {"/m/c.md": 0, "/m/d.md": 1, "/m/e.md": 1, "/m/f.md": 0}
        joined = await storage.traverse(method="meet", paths=_seeds("/m/c.md", "/m/g.md"), depth=2)
        assert joined.errors == [] and set(_nodes(joined)) == {"/m/c.md", "/m/d.md", "/m/e.md", "/m/f.md", "/m/g.md"}

    @needs("write", "mkedge", "traverse")
    async def test_minimal_meet_drops_a_route_the_seeds_do_not_need(self, storage: ConformanceBackend) -> None:
        # p→u→q and p→v→q both join p and q; s→v makes v a bridge too, so
        # both routes are kept and u is a non-articulation node: minimal
        # drops it. Mutant: skip the articulation check.
        await _meet_world(storage)
        seeds = _seeds("/m/p.md", "/m/q.md", "/m/s.md")
        both = await storage.traverse(method="meet", paths=seeds, depth=None, limit=None)
        minimal = await storage.traverse(method="meet", paths=seeds, depth=None, limit=None, minimal=True)
        assert set(_nodes(both)) == {"/m/p.md", "/m/q.md", "/m/s.md", "/m/u.md", "/m/v.md"}
        assert set(_nodes(minimal)) == {"/m/p.md", "/m/q.md", "/m/s.md", "/m/v.md"}
        assert _edges(minimal) == {
            ("/m/p.md", "/m/v.md", "r"),
            ("/m/v.md", "/m/q.md", "r"),
            ("/m/s.md", "/m/v.md", "r"),
        }
        names = ["/m/p.md", "/m/q.md", "/m/s.md"]
        assert _nodes(both) == meeting_subgraph.meet(MEET_EDGES, names).depths
        assert _nodes(minimal) == meeting_subgraph.meet(MEET_EDGES, names, minimal=True).depths

    # ------------------------------------------------------------------
    # Per-row classification for batched reads
    # ------------------------------------------------------------------

    @needs("write", "read")
    async def test_read_batch_classifies_each_row_and_keeps_the_good_ones(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")])
        result = await storage.read(paths=[Path("/a.txt"), Path("/missing.txt"), Path("/b.txt")])
        assert result.success is False
        assert {o.path: o.content for o in result.rows} == {"/a.txt": "a", "/b.txt": "b"}
        assert len(result.errors) == 1
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/missing.txt"

    @needs("write", "mkdir", "read")
    async def test_read_batch_classifies_a_wrong_kind_row_alongside_good_ones(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        await storage.mkdir(path=Path("/d"))
        result = await storage.read(paths=[Path("/a.txt"), Path("/d")])
        assert result.success is False
        assert len(result.rows) == 1
        assert result.errors[0].kind == ErrorKind.wrong_kind
        assert result.errors[0].path == "/d"

    @needs("read")
    async def test_read_single_path_keeps_the_fail_whole_shape(self, storage: ConformanceBackend) -> None:
        result = await storage.read(path=Path("/missing.txt"))
        assert result.success is False
        assert result.rows == ()
        assert len(result.errors) == 1

    @needs("write", "stat")
    async def test_stat_batch_classifies_each_row(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        result = await storage.stat(paths=[Path("/a.txt"), Path("/missing.txt")])
        assert result.success is False
        assert [o.path for o in result.rows] == ["/a.txt"]
        assert len(result.errors) == 1
        assert result.errors[0].path == "/missing.txt"

    @needs("stat")
    async def test_a_membership_batch_past_the_chunk_finds_every_path_including_non_latin(
        self, storage: ConformanceBackend
    ) -> None:
        # One call, more paths than any engine's membership chunk, with
        # names outside Latin-1: every key survives the trip to the engine
        # and back, whatever form the dialect spells the predicate in.
        canaries = ["/keys/café.txt", "/keys/日本語.txt", "/keys/🚀.txt", "/keys/Ünïcødé ß.txt"]
        paths = [f"/keys/k{i:05d}.txt" for i in range(2_003)] + canaries
        entries = [Entry(path=Path(path), content=f"body {i}") for i, path in enumerate(paths)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        stats = await storage.stat(paths=[Path(path) for path in paths])
        assert stats.success is True, stats.errors[:3]
        assert sorted(o.path for o in stats.rows) == sorted(paths)
        read = await storage.read(paths=[Path(path) for path in canaries])
        assert read.success is True, read.errors[:3]
        assert {o.path: o.content for o in read.rows} == {path: f"body {paths.index(path)}" for path in canaries}

    @needs("stat")
    async def test_stat_single_path_keeps_the_fail_whole_shape(self, storage: ConformanceBackend) -> None:
        result = await storage.stat(path=Path("/missing.txt"))
        assert result.success is False
        assert result.rows == ()

    @needs("write", "ls")
    async def test_ls_batch_groups_children_under_their_own_parents(self, storage: ConformanceBackend) -> None:
        await storage.write(
            entries=[
                Entry(path=Path("/a/n.txt"), content="1"),
                Entry(path=Path("/a/m.txt"), content="2"),
                Entry(path=Path("/b/z.txt"), content="3"),
                Entry(path=Path("/b/y.txt"), content="4"),
            ],
            parents=True,
        )
        result = await storage.ls(paths=[Path("/b"), Path("/a")])
        assert result.success is True
        # Each child under its own anchor, anchors in target order,
        # children name-ordered within each parent.
        assert [str(o.path) for o in result.rows] == ["/b/y.txt", "/b/z.txt", "/a/m.txt", "/a/n.txt"]

    @needs("write", "mkdir", "ls")
    async def test_ls_batch_classifies_each_row(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")])
        result = await storage.ls(paths=[Path("/a"), Path("/missing")])
        assert result.success is False
        assert [o.path for o in result.rows] == ["/a/f.txt"]
        assert len(result.errors) == 1
        assert result.errors[0].path == "/missing"

    @needs("ls")
    async def test_ls_single_path_keeps_the_fail_whole_shape(self, storage: ConformanceBackend) -> None:
        result = await storage.ls(path=Path("/missing"))
        assert result.success is False
        assert result.rows == ()

    # ------------------------------------------------------------------
    # Version stamping and the populated mask
    # ------------------------------------------------------------------

    @needs("write", "mkdir", "stat", "read", "ls", "tree", "glob", "grep")
    async def test_every_observation_carries_revision_and_the_identity_mask(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")])
        for result in (
            await storage.stat(path=Path("/a/f.txt")),
            await storage.read(path=Path("/a/f.txt")),
            await storage.ls(path=Path("/a")),
            await storage.tree(path=Path("/a")),
            await storage.glob(patterns=("*.txt",)),
            await storage.grep(pattern="x"),
        ):
            for o in result.rows:
                assert o.version is not None
                assert {"path", "kind", "version"} <= o.populated

    @needs("write", "stat", "read", "ls", "glob", "grep", "search")
    async def test_the_mask_never_omits_a_populated_field(self, storage: ConformanceBackend) -> None:
        # The mask may exceed the non-null fields (fetched-but-null is
        # legal) but must never omit a field that carries a value. The
        # narrow-columns rows referee the pattern verbs' internal rides:
        # a value hoisted past the mask surfaces here as a valued field
        # outside ``populated``.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="needle body")])
        pattern_results = (
            await storage.glob(patterns=("*.txt",)),
            await storage.glob(patterns=("*.txt",), columns=frozenset({"path"})),
            await storage.grep(pattern="needle"),
            await storage.grep(pattern="needle", columns=frozenset({"path"})),
            await storage.search(query="needle"),
            await storage.search(query="needle", columns=frozenset({"path"})),
        )
        for result in pattern_results:
            assert result.rows, result.errors  # a vacuous row referees nothing
        for result in (
            await storage.stat(path=Path("/a.txt")),
            await storage.read(path=Path("/a.txt")),
            await storage.ls(path=Path("/")),
            *pattern_results,
        ):
            for o in result.rows:
                fields = set(type(o).model_fields) - {"populated"}
                valued = {f for f in fields if getattr(o, f) is not None}
                assert valued <= o.populated, f"mask omits populated fields: {valued - o.populated}"

    @needs("write", "stat")
    async def test_material_writes_stamp_strictly_increasing_revisions(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="1")])
        first = await _revision_of(storage, "/a.txt")
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="2")])
        second = await _revision_of(storage, "/a.txt")
        assert second > first

    @needs("write", "mkdir", "stat")
    async def test_namespace_create_bumps_the_parent_but_overwrite_does_not(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/docs"))
        before = await _revision_of(storage, "/docs")
        await storage.write(entries=[Entry(path=Path("/docs/a.md"), content="1")])
        after_create = await _revision_of(storage, "/docs")
        assert after_create > before
        await storage.write(entries=[Entry(path=Path("/docs/a.md"), content="2")])
        assert await _revision_of(storage, "/docs") == after_create

    @needs("write", "mkdir", "edit", "stat")
    async def test_edit_bumps_the_target_not_the_parent(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/docs"))
        await storage.write(entries=[Entry(path=Path("/docs/a.md"), content="old text")])
        parent = await _revision_of(storage, "/docs")
        target = await _revision_of(storage, "/docs/a.md")
        await storage.edit(path=Path("/docs/a.md"), edits=[EditOperation(old="old", new="new")])
        assert await _revision_of(storage, "/docs/a.md") > target
        assert await _revision_of(storage, "/docs") == parent

    @needs("write", "mkdir", "delete", "stat")
    async def test_delete_bumps_the_parent(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/docs"))
        await storage.write(entries=[Entry(path=Path("/docs/a.md"), content="x")])
        before = await _revision_of(storage, "/docs")
        await storage.delete(path=Path("/docs/a.md"))
        assert await _revision_of(storage, "/docs") > before

    @needs("write", "mkdir", "move", "stat")
    async def test_move_stamps_the_root_keeps_descendants_and_bumps_both_parents(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.mkdir(path=Path("/src"))
        await storage.mkdir(path=Path("/dst"))
        await storage.mkdir(path=Path("/src/sub"))
        await storage.write(entries=[Entry(path=Path("/src/sub/f.txt"), content="x")])
        moved_before = await _revision_of(storage, "/src/sub")
        child_before = await _revision_of(storage, "/src/sub/f.txt")
        src_parent_before = await _revision_of(storage, "/src")
        dst_parent_before = await _revision_of(storage, "/dst")
        await storage.move(operations=[ResolvedPair(src=Path("/src/sub"), dest=Path("/dst/sub"))])
        assert await _revision_of(storage, "/dst/sub") > moved_before
        assert await _revision_of(storage, "/dst/sub/f.txt") == child_before
        assert await _revision_of(storage, "/src") > src_parent_before
        assert await _revision_of(storage, "/dst") > dst_parent_before

    @needs("write", "mkdir", "copy", "stat")
    async def test_copy_mints_fresh_revisions_on_every_copied_row(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/src"))
        await storage.write(entries=[Entry(path=Path("/src/f.txt"), content="x")])
        source = await _revision_of(storage, "/src/f.txt")
        await storage.copy(operations=[ResolvedPair(src=Path("/src"), dest=Path("/dst"))])
        # Copied rows are fresh nodes: per-entry versions start at 1, and
        # the source keeps its own value untouched.
        assert await _revision_of(storage, "/dst") == 1
        assert await _revision_of(storage, "/dst/f.txt") == 1
        assert await _revision_of(storage, "/src/f.txt") == source

    @needs("write", "mkdir", "delete", "stat")
    async def test_failed_batch_leaves_revisions_untouched(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/docs"))
        await storage.write(entries=[Entry(path=Path("/docs/a.md"), content="x")])
        parent = await _revision_of(storage, "/docs")
        target = await _revision_of(storage, "/docs/a.md")
        result = await storage.delete(paths=[Path("/docs/a.md"), Path("/missing")])
        assert result.success is False
        assert await _revision_of(storage, "/docs") == parent
        assert await _revision_of(storage, "/docs/a.md") == target

    # ------------------------------------------------------------------
    # A write of the body a row already holds is unchanged
    # ------------------------------------------------------------------

    @needs("write", "stat", "read")
    @pytest.mark.parametrize("body", ["one\n", b"\x00one"], ids=["text", "bytes"])
    async def test_an_identical_write_is_unchanged_and_keeps_its_version(
        self, storage: ConformanceBackend, body: str | bytes
    ) -> None:
        entry = _file("/a.dat", body)
        assert (await storage.write(entries=[entry])).success is True
        before = (await storage.stat(path=Path("/a.dat"))).rows[0]
        again = await storage.write(entries=[_file("/a.dat", body)])
        assert again.success is True
        assert [(str(o.path), o.status, o.version) for o in again.rows] == [("/a.dat", "unchanged", 1)]
        after = (await storage.stat(path=Path("/a.dat"))).rows[0]
        assert (after.version, after.content_hash, after.updated_at) == (1, before.content_hash, before.updated_at)

    @needs("write", "stat", "read")
    async def test_a_mixed_batch_writes_only_what_changed(self, storage: ConformanceBackend) -> None:
        paths = [f"/f{i}.txt" for i in range(6)]
        assert (await storage.write(entries=[_file(path, "old") for path in paths])).success is True
        bodies = ["new", "old", "new", "old", "new", "old"]
        result = await storage.write(entries=[_file(path, body) for path, body in zip(paths, bodies, strict=True)])
        assert result.success is True
        assert [o.status for o in result.rows] == ["updated", "unchanged"] * 3
        assert [o.version for o in result.rows] == [2, 1] * 3
        for path, body in zip(paths, bodies, strict=True):
            assert (await storage.read(path=Path(path))).rows[0].content == body
            assert await _revision_of(storage, path) == (2 if body == "new" else 1)

    @needs("write", "stat", "read")
    async def test_a_batch_that_writes_a_path_back_to_its_body_is_unchanged(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "stored")])).success is True
        result = await storage.write(entries=[_file("/a.txt", "other"), _file("/a.txt", "stored")])
        assert result.success is True
        assert [(o.status, o.version) for o in result.rows] == [("unchanged", 1)] * 2
        assert await _revision_of(storage, "/a.txt") == 1
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "stored"

    @needs("write", "stat")
    async def test_the_same_body_under_a_new_type_or_source_is_an_update(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "body")])).success is True
        typed = await storage.write(entries=[Entry(path=Path("/a.txt"), content="body", mime_type="text/x-log")])
        assert [(o.status, o.version) for o in typed.rows] == [("updated", 2)]
        as_bytes = await storage.write(entries=[Entry(path=Path("/a.txt"), data=b"body", mime_type="text/x-log")])
        assert [(o.status, o.version) for o in as_bytes.rows] == [("updated", 3)]
        assert (await storage.stat(path=Path("/a.txt"))).rows[0].source == "bytes"

    @needs("write", "edit", "stat", "read")
    async def test_an_edit_whose_steps_cancel_out_is_unchanged(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "one two")])).success is True
        there_and_back = [EditOperation(old="two", new="2"), EditOperation(old="2", new="two")]
        result = await storage.edit(path=Path("/a.txt"), edits=there_and_back)
        assert result.success is True
        assert [(o.status, o.version) for o in result.rows] == [("unchanged", 1)]
        assert await _revision_of(storage, "/a.txt") == 1
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "one two"

    # ------------------------------------------------------------------
    # A write that requires the vid of what it replaces
    # ------------------------------------------------------------------

    @needs("write", "stat", "read")
    async def test_a_stale_vid_is_conflict_and_writes_nothing(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "one")])).success is True
        seen = await _vid_of(storage, "/a.txt")
        assert (await storage.write(entries=[_file("/a.txt", "two")])).success is True
        result = await storage.write(entries=[_file("/a.txt", "three")], if_vids={Path("/a.txt"): seen})
        assert result.success is False and result.rows == ()
        (error,) = result.errors
        now = {"version": 2, "vid": await _vid_of(storage, "/a.txt")}
        assert (error.kind, error.path, error.data, error.retryable) == (ErrorKind.conflict, "/a.txt", now, False)
        assert error.message.endswith("the vid required is not the vid of what is stored")
        assert await _revision_of(storage, "/a.txt") == 2
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "two"

    @needs("write", "stat", "read")
    async def test_a_matching_vid_updates(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "one")])).success is True
        seen = await _vid_of(storage, "/a.txt")
        result = await storage.write(entries=[_file("/a.txt", "two")], if_vids={Path("/a.txt"): seen})
        assert result.success is True, result.errors
        assert [(o.status, o.version) for o in result.rows] == [("updated", 2)]
        assert result.rows[0].vid == await _vid_of(storage, "/a.txt") != seen
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "two"

    @needs("write", "stat")
    async def test_a_write_with_a_vid_sent_twice_is_unchanged(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "one")])).success is True
        seen = {Path("/a.txt"): await _vid_of(storage, "/a.txt")}
        assert (await storage.write(entries=[_file("/a.txt", "two")], if_vids=seen)).success is True
        # The reply was lost and the call is sent again: it meets its own body.
        replay = await storage.write(entries=[_file("/a.txt", "two")], if_vids=seen)
        assert replay.success is True, replay.errors
        assert [(o.status, o.version) for o in replay.rows] == [("unchanged", 2)]
        other = await storage.write(entries=[_file("/a.txt", "three")], if_vids=seen)
        now = {"version": 2, "vid": await _vid_of(storage, "/a.txt")}
        assert [(e.kind, e.data) for e in other.errors] == [(ErrorKind.conflict, now)]

    @needs("write", "delete", "stat")
    async def test_a_vid_on_no_live_row_is_not_found(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "one")])).success is True
        seen = await _vid_of(storage, "/a.txt")
        assert seen is not None
        absent = await storage.write(entries=[_file("/nope.txt", "x")], if_vids={Path("/nope.txt"): seen})
        assert [(e.kind, e.path) for e in absent.errors] == [(ErrorKind.not_found, "/nope.txt")]
        # A row that is required to exist has its parents, so the parents are never made for it.
        orphan = await storage.write(
            entries=[_file("/no/dir/f.txt", "x")], if_vids={Path("/no/dir/f.txt"): seen}, parents=True
        )
        assert [(e.kind, e.path) for e in orphan.errors] == [(ErrorKind.not_found, "/no")]
        assert (await storage.stat(path=Path("/no"))).success is False
        assert (await storage.delete(path=Path("/a.txt"))).success is True
        tombstone = (await storage.stat(path=Path("/.vfs/trash/a.txt"))).rows[0].vid
        assert tombstone is not None
        for required in (seen, tombstone):
            gone = await storage.write(entries=[_file("/a.txt", "two")], if_vids={Path("/a.txt"): required})
            (error,) = gone.errors
            assert (error.kind, error.path) == (ErrorKind.not_found, "/a.txt")
            assert (error.data or {}).get("vfs.trashed") is True
        assert (await storage.stat(path=Path("/a.txt"))).success is False

    @needs("write", "stat", "read")
    async def test_stale_keys_refuse_the_whole_batch_and_each_is_named(self, storage: ConformanceBackend) -> None:
        paths = ["/a.txt", "/b.txt", "/c.txt", "/d.txt"]
        assert (await storage.write(entries=[_file(path, "old") for path in paths])).success is True
        seen = {Path(path): await _vid_of(storage, path) for path in paths}
        moved_on = [_file("/b.txt", "rival"), _file("/d.txt", "rival")]
        assert (await storage.write(entries=moved_on)).success is True
        result = await storage.write(entries=[_file(path, "new") for path in paths], if_vids=seen)
        assert result.success is False and result.rows == ()
        named = [(e.kind, e.path, e.data) for e in sorted(result.errors, key=lambda e: e.path or "")]
        assert named == [
            (ErrorKind.conflict, "/b.txt", {"version": 2, "vid": await _vid_of(storage, "/b.txt")}),
            (ErrorKind.conflict, "/d.txt", {"version": 2, "vid": await _vid_of(storage, "/d.txt")}),
        ]
        bodies = [(await storage.read(path=Path(path))).rows[0].content for path in paths]
        assert bodies == ["old", "rival", "old", "rival"]

    @needs("write", "stat")
    async def test_a_key_covers_its_own_row_and_no_other(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/a.txt", "old"), _file("/b.txt", "old")])).success is True
        seen = await _vid_of(storage, "/a.txt")
        assert (await storage.write(entries=[_file("/b.txt", "rival")])).success is True
        # /b.txt moved on, and no key names it: it is replaced, as a plain write replaces.
        result = await storage.write(
            entries=[_file("/a.txt", "new"), _file("/b.txt", "new")], if_vids={Path("/a.txt"): seen}
        )
        assert result.success is True, result.errors
        assert [(o.status, o.version) for o in result.rows] == [("updated", 2), ("updated", 3)]

    # ------------------------------------------------------------------
    # An append adds to the end of one file, and loses no line to a rival
    # ------------------------------------------------------------------

    @needs("write", "read")
    @pytest.mark.parametrize("seeded", [True, False], ids=["a-file-that-is-there", "an-absent-path"])
    async def test_twenty_concurrent_appends_keep_every_line(self, storage: ConformanceBackend, seeded: bool) -> None:
        if seeded:
            assert (await storage.write(entries=[_file("/log.txt", "line0\n")])).success is True
        appends = [storage.write(entries=[_file("/log.txt", f"{n}\n")], append=True) for n in range(20)]
        results = await asyncio.gather(*appends)
        assert [result.errors for result in results] == [[]] * 20
        body = (await storage.read(path=Path("/log.txt"))).rows[0].content
        assert body is not None
        lines = body.splitlines()
        assert sorted(lines) == sorted((["line0"] if seeded else []) + [str(n) for n in range(20)])
        assert await _revision_of(storage, "/log.txt") == len(lines)

    @needs("write", "read", "stat")
    async def test_an_append_reports_what_it_did_to_the_row(self, storage: ConformanceBackend) -> None:
        made = await storage.write(entries=[_file("/d/log.txt", "one\n")], append=True, parents=True)
        assert [(o.path, o.status, o.version) for o in made.rows] == [("/d/log.txt", "created", 1)]
        grown = await storage.write(entries=[_file("/d/log.txt", "two\n")], append=True)
        assert [(o.status, o.version, o.size_bytes) for o in grown.rows] == [("updated", 2, 8)]
        assert (await storage.read(path=Path("/d/log.txt"))).rows[0].content == "one\ntwo\n"
        # An empty tail leaves the body as it is.
        same = await storage.write(entries=[_file("/d/log.txt", "")], append=True)
        assert [(o.status, o.version) for o in same.rows] == [("unchanged", 2)]

    @needs("write", "read", "stat")
    async def test_an_append_keeps_the_rows_source_when_the_body_allows(self, storage: ConformanceBackend) -> None:
        both = frozenset({"content", "data"})
        cases: list[tuple[str | bytes, str | bytes, str, str | None, bytes | None]] = [
            ("caf", "é".encode(), "text", "café", None),
            ("old ", b"\xff\xfe", "bytes", None, b"old \xff\xfe"),
            (b"\x00\x01", b"\x02", "bytes", None, b"\x00\x01\x02"),
            (b"\x00\x01", "é", "bytes", None, b"\x00\x01\xc3\xa9"),
        ]
        for n, (stored, tail, source, content, data) in enumerate(cases):
            path = f"/f{n}"
            assert (await storage.write(entries=[_file(path, stored)])).success is True
            assert (await storage.write(entries=[_file(path, tail)], append=True)).success is True
            row = (await storage.read(path=Path(path), columns=both)).rows[0]
            assert (row.content, row.data) == (content, data), (stored, tail)
            stat = (await storage.stat(path=Path(path))).rows[0]
            assert (stat.source, stat.version) == (source, 2), (stored, tail)
            body = stored if isinstance(stored, bytes) else stored.encode()
            body += tail if isinstance(tail, bytes) else tail.encode()
            assert (stat.content_hash, stat.size_bytes) == (measure_bytes(body).content_hash, len(body))

    @needs("write", "stat")
    async def test_an_append_keeps_the_rows_declared_type(self, storage: ConformanceBackend) -> None:
        typed = Entry(path=Path("/log.txt"), content="one\n", mime_type="text/x-log")
        assert (await storage.write(entries=[typed])).success is True
        tail = Entry(path=Path("/log.txt"), content="two\n", mime_type="text/plain")
        assert (await storage.write(entries=[tail], append=True)).success is True
        stat = (await storage.stat(path=Path("/log.txt"))).rows[0]
        assert (stat.mime_type, stat.version) == ("text/x-log", 2)

    @needs("write", "mkdir", "delete", "read")
    async def test_an_append_judges_its_target_as_a_write_does(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/d"))
        onto_directory = await storage.write(entries=[_file("/d", "x")], append=True)
        assert [(e.kind, e.path) for e in onto_directory.errors] == [(ErrorKind.wrong_kind, "/d")]
        orphan = await storage.write(entries=[_file("/no/log.txt", "x")], append=True)
        assert [(e.kind, e.path) for e in orphan.errors] == [(ErrorKind.not_found, "/no")]
        # A deleted file holds no name: the tail is the whole body of a new file.
        assert (await storage.write(entries=[_file("/gone.txt", "old ")])).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        back = await storage.write(entries=[_file("/gone.txt", "new")], append=True)
        assert back.success is True and back.rows[0].status == "created"
        assert (await storage.read(path=Path("/gone.txt"))).rows[0].content == "new"

    @needs("write", "read", "stat")
    async def test_an_append_with_a_vid_lands_at_most_once(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[_file("/log.txt", "one\n")])).success is True
        seen = {Path("/log.txt"): await _vid_of(storage, "/log.txt")}
        first = await storage.write(entries=[_file("/log.txt", "two\n")], append=True, if_vids=seen)
        assert first.success is True, first.errors
        # The reply was lost and the call is sent again: the vid moved on, and nothing is added twice.
        again = await storage.write(entries=[_file("/log.txt", "two\n")], append=True, if_vids=seen)
        now = {"version": 2, "vid": await _vid_of(storage, "/log.txt")}
        assert [(e.kind, e.data) for e in again.errors] == [(ErrorKind.conflict, now)]
        assert (await storage.read(path=Path("/log.txt"))).rows[0].content == "one\ntwo\n"
        elsewhere = {Path("/none.txt"): seen[Path("/log.txt")]}
        absent = await storage.write(entries=[_file("/none.txt", "x")], append=True, if_vids=elsewhere)
        assert [e.kind for e in absent.errors] == [ErrorKind.not_found]

    @needs("write", "stat")
    async def test_an_append_takes_one_file(self, storage: ConformanceBackend) -> None:
        two = [_file("/a.txt", "x"), _file("/b.txt", "x")]
        for entries in (two, [], [Entry(path=Path("/d"), kind="directory")]):
            refused = await storage.write(entries=entries, append=True)
            assert [e.kind for e in refused.errors] == [ErrorKind.invalid], entries
        assert (await storage.stat(path=Path("/a.txt"))).success is False
        assert (await storage.stat(path=Path("/d"))).success is False

    # ------------------------------------------------------------------
    # Batch observations reflect committed state, never a mid-batch one
    # ------------------------------------------------------------------
    # A version value is never observable before the state it stamps: a
    # later entry/pair in the same batch may re-stamp a row staged earlier
    # (sibling parent bumps, repeated targets), so every observation a
    # successful batch returns must equal a post-commit stat of its path.

    @needs("write", "stat")
    async def test_batch_write_observations_match_the_committed_state(self, storage: ConformanceBackend) -> None:
        result = await storage.write(
            entries=[
                Entry(path=Path("/a"), kind="directory"),
                Entry(path=Path("/a/x.txt"), content="x"),
                Entry(path=Path("/a/y.txt"), content="y"),
            ]
        )
        assert result.success is True
        for o in result.rows:
            committed = (await storage.stat(path=o.path)).rows[0]
            assert o.version == committed.version

    @needs("write", "stat", "read")
    async def test_batch_write_repeated_path_reports_the_committed_row(self, storage: ConformanceBackend) -> None:
        result = await storage.write(
            entries=[Entry(path=Path("/f.txt"), content="first"), Entry(path=Path("/f.txt"), content="second")]
        )
        assert result.success is True
        committed = (await storage.stat(path=Path("/f.txt"))).rows[0]
        assert all(o.version == committed.version for o in result.rows)
        assert (await storage.read(path=Path("/f.txt"))).rows[0].content == "second"

    @needs("write", "mkdir", "move", "stat")
    async def test_batch_move_observations_match_the_committed_state(self, storage: ConformanceBackend) -> None:
        # Pair 2 creates under pair 1's destination, bumping the directory
        # row pair 1 already staged.
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/x.txt"), content="x")])
        await storage.mkdir(path=Path("/dst"))
        result = await storage.move(
            operations=[
                ResolvedPair(src=Path("/a"), dest=Path("/dst/a")),
                ResolvedPair(src=Path("/x.txt"), dest=Path("/dst/a/x.txt")),
            ]
        )
        assert result.success is True
        for o in result.rows:
            committed = (await storage.stat(path=o.path)).rows[0]
            assert o.version == committed.version

    @needs("write", "mkdir", "copy", "stat")
    async def test_batch_copy_observations_match_the_committed_state(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.write(entries=[Entry(path=Path("/x.txt"), content="x")])
        await storage.mkdir(path=Path("/dst"))
        result = await storage.copy(
            operations=[
                ResolvedPair(src=Path("/a"), dest=Path("/dst/a")),
                ResolvedPair(src=Path("/x.txt"), dest=Path("/dst/a/x.txt")),
            ]
        )
        assert result.success is True
        for o in result.rows:
            committed = (await storage.stat(path=o.path)).rows[0]
            assert o.version == committed.version

    @needs("write", "mkdir", "stat")
    async def test_batch_unchanged_directory_reports_the_bumped_revision(self, storage: ConformanceBackend) -> None:
        # A pre-existing directory forgiven as "unchanged" is still bumped
        # when a later entry creates a child under it — its observation
        # must carry the bump, not its pre-batch version.
        await storage.mkdir(path=Path("/d"))
        result = await storage.write(
            entries=[Entry(path=Path("/d"), kind="directory"), Entry(path=Path("/d/child.txt"), content="x")]
        )
        assert result.success is True
        unchanged = next(o for o in result.rows if str(o.path) == "/d")
        assert unchanged.status == "unchanged"
        committed = (await storage.stat(path=Path("/d"))).rows[0]
        assert unchanged.version == committed.version

    @needs("write", "edit", "stat")
    async def test_batch_edit_repeated_target_reports_the_committed_revision(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="aa")])
        targets = [Path("/f.txt"), Path("/f.txt")]
        result = await storage.edit(edits=[EditOperation(old="a", new="aa", replace_all=True)], paths=targets)
        assert result.success is True
        committed = (await storage.stat(path=Path("/f.txt"))).rows[0]
        assert all(o.version == committed.version for o in result.rows)

    # ------------------------------------------------------------------
    # Overlapping batch targets are order-independent
    # ------------------------------------------------------------------
    # A cascade delete subsumes requested descendants and repeats, judged
    # against committed state (the S3/fsspec norm); a move refuses
    # duplicate sources and a source inside another moved source as a
    # batch-shape conflict. Per-target errors stamp the requested target
    # into ``data`` so value-identical failures survive merge dedup.

    @needs("write", "mkdir", "delete", "stat")
    async def test_delete_subsumes_a_descendant_of_another_target_in_either_order(
        self, storage: ConformanceBackend
    ) -> None:
        for order in (("/a", "/a/b/c.txt"), ("/a/b/c.txt", "/a")):
            await storage.mkdir(path=Path("/a"))
            await storage.mkdir(path=Path("/a/b"))
            await storage.write(entries=[Entry(path=Path("/a/b/c.txt"), content="x")])
            result = await storage.delete(paths=[Path(p) for p in order])
            assert result.success is True
            assert {str(o.path) for o in result.rows} == {"/a", "/a/b/c.txt"}
            assert (await storage.stat(path=Path("/a"))).success is False

    @needs("mkdir", "delete", "stat")
    async def test_delete_covered_miss_classifies_the_requested_target(self, storage: ConformanceBackend) -> None:
        # /a/ghost sits inside /a's cascade but never existed: the error
        # names the requested target, never the cascade root.
        await storage.mkdir(path=Path("/a"))
        result = await storage.delete(paths=[Path("/a"), Path("/a/ghost")])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/a/ghost"
        assert (await storage.stat(path=Path("/a"))).success is True

    @needs("write", "delete", "stat")
    async def test_delete_repeated_target_reports_each_occurrence(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        result = await storage.delete(paths=[Path("/f.txt"), Path("/f.txt")])
        assert result.success is True
        assert [str(o.path) for o in result.rows] == ["/f.txt", "/f.txt"]
        assert (await storage.stat(path=Path("/f.txt"))).success is False

    @needs("delete")
    async def test_delete_sibling_misses_under_one_dead_ancestor_stay_distinct(
        self, storage: ConformanceBackend
    ) -> None:
        result = await storage.delete(paths=[Path("/dead/x"), Path("/dead/y")])
        assert result.success is False
        assert len(result.errors) == 2
        assert {e.path for e in result.errors} == {"/dead"}
        assert {(e.data or {}).get("vfs.target") for e in result.errors} == {"/dead/x", "/dead/y"}

    @needs("mkdir", "move", "stat")
    async def test_move_refuses_a_source_inside_another_moved_source_in_either_order(
        self, storage: ConformanceBackend
    ) -> None:
        await storage.mkdir(path=Path("/a"))
        await storage.mkdir(path=Path("/a/b"))
        await storage.mkdir(path=Path("/dst"))
        pairs = [
            ResolvedPair(src=Path("/a"), dest=Path("/dst/a")),
            ResolvedPair(src=Path("/a/b"), dest=Path("/dst/b")),
        ]
        for operations in (pairs, list(reversed(pairs))):
            result = await storage.move(operations=operations)
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.invalid
            assert result.errors[0].path == "/a/b"
            assert (await storage.stat(path=Path("/a/b"))).success is True

    @needs("write", "mkdir", "move")
    async def test_move_refuses_duplicate_sources(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        await storage.mkdir(path=Path("/d1"))
        await storage.mkdir(path=Path("/d2"))
        result = await storage.move(
            operations=[
                ResolvedPair(src=Path("/f.txt"), dest=Path("/d1/f.txt")),
                ResolvedPair(src=Path("/f.txt"), dest=Path("/d2/f.txt")),
            ]
        )
        assert result.success is False
        assert all(e.kind == ErrorKind.invalid for e in result.errors)

    @needs("move")
    async def test_move_duplicate_missing_source_classifies_the_miss(self, storage: ConformanceBackend) -> None:
        # The miss outranks the batch-shape conflict: a duplicated source
        # that never existed classifies not_found at each occurrence.
        result = await storage.move(
            operations=[
                ResolvedPair(src=Path("/ghost"), dest=Path("/a")),
                ResolvedPair(src=Path("/ghost"), dest=Path("/b")),
            ]
        )
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.not_found, ErrorKind.not_found]
        assert {str(e.path) for e in result.errors} == {"/ghost"}

    @needs("write", "copy", "read")
    async def test_copy_allows_the_same_source_to_fan_out(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        result = await storage.copy(
            operations=[
                ResolvedPair(src=Path("/f.txt"), dest=Path("/c1.txt")),
                ResolvedPair(src=Path("/f.txt"), dest=Path("/c2.txt")),
            ]
        )
        assert result.success is True
        assert (await storage.read(path=Path("/c1.txt"))).rows[0].content == "x"
        assert (await storage.read(path=Path("/c2.txt"))).rows[0].content == "x"

    # ------------------------------------------------------------------
    # Occupant identity, delete observations, unicode round trips
    # ------------------------------------------------------------------

    @needs("write", "delete", "stat")
    async def test_delete_observes_the_pre_delete_row(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/obs.txt"), content="12345")])
        before = (await storage.stat(path=Path("/obs.txt"))).rows[0]
        result = await storage.delete(path=Path("/obs.txt"))
        assert result.success is True
        observed = result.rows[0]
        assert str(observed.path) == "/obs.txt"
        assert observed.status == "deleted"
        assert observed.kind == "file"
        assert observed.version == before.version
        assert observed.size_bytes == before.size_bytes

    @needs("mkdir", "delete", "stat")
    async def test_deleting_an_empty_directory_without_cascade_succeeds(self, storage: ConformanceBackend) -> None:
        await storage.mkdir(path=Path("/empty"))
        assert (await storage.delete(path=Path("/empty"), cascade=False)).success is True
        assert (await storage.stat(path=Path("/empty"))).success is False

    @needs("write", "mkdir", "delete", "stat")
    async def test_delete_batch_may_empty_a_directory_then_delete_it_without_cascade(
        self, storage: ConformanceBackend
    ) -> None:
        # Occupancy reads live state: a target emptied earlier in the
        # batch deletes cleanly even under cascade=False.
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")])
        result = await storage.delete(paths=[Path("/d/f.txt"), Path("/d")], cascade=False)
        assert result.success is True, result.errors
        assert (await storage.stat(path=Path("/d"))).success is False

    @needs("write", "move")
    async def test_move_destination_through_a_file_is_wrong_kind(self, storage: ConformanceBackend) -> None:
        await storage.write(
            entries=[Entry(path=Path("/f.txt"), content="x"), Entry(path=Path("/blocker.txt"), content="x")]
        )
        result = await storage.move(operations=[ResolvedPair(src=Path("/f.txt"), dest=Path("/blocker.txt/f.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind
        assert result.errors[0].path == "/blocker.txt"

    @needs("write", "move", "read", "stat")
    async def test_move_file_over_an_occupied_file_touches_nothing(self, storage: ConformanceBackend) -> None:
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="alpha")])
        await storage.write(entries=[Entry(path=Path("/b.txt"), content="beta")])
        result = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists
        assert (await storage.read(path=Path("/b.txt"))).rows[0].content == "beta"
        assert (await storage.read(path=Path("/a.txt"))).rows[0].content == "alpha"

    @needs("write", "copy", "read", "stat")
    async def test_copy_file_over_an_occupied_file_touches_nothing(self, storage: ConformanceBackend) -> None:
        # The occupant keeps its identity, body, and revision — the copy
        # refuses rather than clobbering material in place.
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="alpha")])
        await storage.write(entries=[Entry(path=Path("/b.txt"), content="beta")])
        before = await _revision_of(storage, "/b.txt")
        result = await storage.copy(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.exists
        assert await _revision_of(storage, "/b.txt") == before
        assert (await storage.read(path=Path("/b.txt"))).rows[0].content == "beta"

    @needs("write", "read", "stat", "move", "copy", "delete")
    async def test_non_latin1_names_round_trip_through_every_verb(self, storage: ConformanceBackend) -> None:
        # Multibyte names must survive byte-for-byte on every engine — a
        # backend that stores a lossy transcription is out of contract.
        source = Path("/名前/🚀 données.txt")
        moved = Path("/名前/移動-🌕.md")
        copied = Path("/名前/प्रतिलिपि.txt")
        written = await storage.write(entries=[Entry(path=source, content="unicode ✓ содержимое")], parents=True)
        assert written.success is True, written.errors
        assert (await storage.stat(path=source)).success is True
        assert (await storage.read(path=source)).rows[0].content == "unicode ✓ содержимое"
        assert (await storage.move(operations=[ResolvedPair(src=source, dest=moved)])).success is True
        assert (await storage.read(path=moved)).rows[0].content == "unicode ✓ содержимое"
        assert (await storage.copy(operations=[ResolvedPair(src=moved, dest=copied)])).success is True
        listing = await storage.ls(path=Path("/名前"))
        assert sorted(str(o.path) for o in listing.rows) == sorted([str(moved), str(copied)])
        assert (await storage.delete(path=copied)).success is True
        assert (await storage.stat(path=copied)).success is False

    # ------------------------------------------------------------------
    # Lifecycle — a closed storage stays closed until its host starts it
    # ------------------------------------------------------------------

    @needs("write", "delete", "glob", "grep")
    async def test_a_closed_storage_refuses_every_verb_until_its_host_starts_it(
        self, storage: ConformanceBackend
    ) -> None:
        """Guards a verb that opens a closed storage again, and a start that leaves it closed.

        Whether the files are there after the start is the backend's own story; the contract is service.
        """
        held = Path("/held.txt")
        entries = [Entry(path=held, content="needle body")]
        assert (await storage.write(entries=entries)).success is True
        assert (await storage.grep(pattern="needle")).success is True
        await storage.close()
        connections = Connections(cast("DatabaseStorage", storage))
        answers = [
            await storage.stat(path=held),
            await storage.read(path=held),
            await storage.ls(path=Path("/")),
            await storage.glob(patterns=("*.txt",)),
            await storage.grep(pattern="needle"),
            await storage.write(entries=entries),
            await storage.delete(path=held),
        ]
        assert [[error.kind for error in answer.errors] for answer in answers] == [[ErrorKind.backend_unavailable]] * 7
        assert {answer.errors[0].message for answer in answers} == {_IS_CLOSED}
        await storage.close()
        assert connections.opened == []
        assert (await _starter_of(storage)()).success is True
        globbed = await storage.glob(patterns=("*.txt",))
        assert globbed.success is True, globbed.errors
        grepped = await storage.grep(pattern="needle")
        assert grepped.success is True, grepped.errors
        assert sorted(str(o.path) for o in grepped.rows) == sorted(str(o.path) for o in globbed.rows)

    @needs("write", "glob", "grep")
    @pytest.mark.parametrize("verb", ["stat", "read", "glob", "grep", "write"])
    async def test_a_verb_a_close_overtakes_is_refused_and_opens_nothing(
        self, storage: ConformanceBackend, verb: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a verb past its first touch as the close lands: the session it asks for next opened the database."""
        held = Path("/held.txt")
        assert (await storage.write(entries=[Entry(path=held, content="needle body")])).success is True
        verbs: dict[str, Callable[[], Awaitable[Any]]] = {
            "stat": lambda: storage.stat(path=held),
            "read": lambda: storage.read(path=held),
            "glob": lambda: storage.glob(patterns=("*.txt",)),
            "grep": lambda: storage.grep(pattern="needle"),
            "write": lambda: storage.write(entries=[Entry(path=Path("/late.txt"), content="late")]),
        }
        host = cast("Any", storage)._host
        ready, past, closed = host.ensure_ready, asyncio.Event(), asyncio.Event()

        async def overtaken() -> Any:
            refusal = await ready()
            past.set()
            await closed.wait()
            return refusal

        monkeypatch.setattr(host, "ensure_ready", overtaken)
        call = asyncio.ensure_future(verbs[verb]())
        await past.wait()
        await storage.close()
        connections = Connections(cast("DatabaseStorage", storage))
        closed.set()
        answer = await call
        assert [(error.kind, error.message) for error in answer.errors] == [(ErrorKind.backend_unavailable, _IS_CLOSED)]
        assert connections.opened == []

    @needs("write")
    async def test_a_close_waits_for_the_transaction_in_hand_and_no_later_one_begins(
        self, storage: ConformanceBackend
    ) -> None:
        """Guards a close that disposes the engine beneath a transaction: its connection is left open, or never ends."""
        connections = Connections(cast("DatabaseStorage", storage))
        assert (await storage.write(entries=[Entry(path=Path("/warm.txt"), content="warm")])).success is True
        inside, release = asyncio.Event(), asyncio.Event()

        async def hold() -> None:
            inside.set()
            await release.wait()

        returned: list[str] = []

        async def named(name: str, answer: Awaitable[Any]) -> Any:
            # Named inside its own task: a task's callbacks run a turn after it is done, and may miss the check.
            answered = await answer
            returned.append(name)
            return answered

        in_hand = [Entry(path=Path("/in-hand.txt"), content="x")]
        with seams.installed("write:before-apply", hold):
            call = asyncio.ensure_future(named("write", storage.write(entries=in_hand)))
            await inside.wait()
            before = len(connections.opened)
            closing = asyncio.ensure_future(named("close", storage.close()))
            await turns_of_the_loop()
            late = await storage.stat(path=Path("/warm.txt"))
            beside = list(returned)
            release.set()
            landed = await call
            await closing
        assert beside == [], "the close returned beside a transaction in hand"
        assert landed.success is True, landed.errors
        assert [error.kind for error in late.errors] == [ErrorKind.backend_unavailable]
        assert (returned, len(connections.opened), connections.open) == (["write", "close"], before, 0)

    # ------------------------------------------------------------------
    # rebuild — the embed step, on every leg through the hashing provider
    # ------------------------------------------------------------------

    @needs("write")
    async def test_rebuild_embeds_every_chunk_and_reports_the_space(self, storage: ConformanceBackend) -> None:
        rebuilder, provider = _rebuilder_of(storage), _embedder_of(storage)
        files = {"/e/a.txt": "alpha bravo\n", "/e/b.txt": "charlie delta\n", "/e/c.txt": "echo foxtrot\n"}
        await storage.write(entries=[Entry(path=Path(p), content=b) for p, b in files.items()], parents=True)
        result = await rebuilder.rebuild()
        assert result.success is True, result.errors
        report = result.embedding
        assert report is not None
        assert report.model == provider.model_id
        assert (report.embedded, report.cached, report.unembedded) == (3, 0, 0)
        assert report.requests >= 1 and report.tokens >= 3
        again = await rebuilder.rebuild()
        assert again.success is True
        assert again.embedding is not None
        assert (again.embedding.embedded, again.embedding.requests) == (0, 0)

    @needs("write")
    async def test_a_rewrite_re_embeds_only_the_changed_entry(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        _embedder_of(storage)
        pair = [Entry(path=Path("/a.txt"), content="alpha"), Entry(path=Path("/b.txt"), content="bravo")]
        await storage.write(entries=pair)
        assert (await rebuilder.rebuild()).success is True
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="alpha changed")])
        result = await rebuilder.rebuild()
        assert result.success is True
        assert result.embedding is not None
        assert (result.embedding.embedded, result.embedding.unembedded) == (1, 0)

    @needs("write")
    async def test_identical_bodies_share_one_embedding(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        _embedder_of(storage)
        copies = [Entry(path=Path(f"/v{i}/LICENSE"), content="license text\n") for i in range(3)]
        await storage.write(entries=copies, parents=True)
        result = await rebuilder.rebuild()
        assert result.success is True
        assert result.embedding is not None
        assert (result.embedding.embedded, result.embedding.cached) == (1, 2)

    # ------------------------------------------------------------------
    # Declared traits
    # ------------------------------------------------------------------

    async def test_declared_traits_stay_within_the_vocabulary(self, storage: ConformanceBackend) -> None:
        if not isinstance(storage, SupportsTraits):
            pytest.skip("backend declares no traits")
        for key, value in storage.traits().items():
            assert key in TRAIT_KEYS, f"undeclared trait key {key!r}"
            assert value in TRAIT_VALUES[key], f"trait {key!r} value {value!r} outside the vocabulary"

    @needs("write")
    async def test_a_mutating_backend_declares_the_call_as_its_atomic_unit(self, storage: ConformanceBackend) -> None:
        if not isinstance(storage, SupportsTraits):
            pytest.fail("a backend that writes must declare its atomic unit")
        assert storage.traits().get("atomic_unit") == "call"

    @needs("grep")
    async def test_grep_tier_traits_are_declared(self, storage: ConformanceBackend) -> None:
        # The battery gates its tier rows on these traits: popping them
        # must fail here, never silently flip those rows to skips.
        if not isinstance(storage, SupportsTraits):
            pytest.fail("a grep-capable backend must declare its tier traits")
        traits = storage.traits()
        assert traits.get("grep_tier") in ("indexed", "scan")
        assert traits.get("grep_staleness") in ("overlay", "none")

    @needs("search")
    async def test_search_traits_are_declared(self, storage: ConformanceBackend) -> None:
        # A search-capable backend names its signals and its freshness
        # posture; popping either must fail here, never skip silently.
        if not isinstance(storage, SupportsTraits):
            pytest.fail("a search-capable backend must declare its search traits")
        traits = storage.traits()
        assert traits.get("search_signals") in TRAIT_VALUES["search_signals"]
        assert traits.get("search_staleness") in TRAIT_VALUES["search_staleness"]

    # ------------------------------------------------------------------
    # Bytes bodies — a binary is an entry whose text is a rendering
    # ------------------------------------------------------------------

    @needs("write", "read", "stat")
    async def test_bytes_round_trip_byte_identical_with_the_bytes_metrics(self, storage: ConformanceBackend) -> None:
        body = bytes(range(256)) * 40 + b"\x00\xff"
        written = await storage.write(entries=[Entry(path=Path("/docs/r.pdf"), data=body)], parents=True)
        assert written.success is True
        assert written.rows[0].status == "created"
        assert written.rows[0].size_bytes == len(body)
        back = await storage.read(path=Path("/docs/r.pdf"), columns=frozenset({"data", "content_hash", "size_bytes"}))
        assert back.success is True
        [row] = back.rows
        assert row.data == body
        assert row.size_bytes == len(body)
        assert row.content_hash == Entry(path=Path("/x"), data=body).content_hash
        stat = (await storage.stat(path=Path("/docs/r.pdf"))).rows[0]
        assert (stat.source, stat.render_status, stat.kind) == ("bytes", "pending", "file")
        assert stat.mime_type == "application/octet-stream"
        assert "data" not in stat.populated

    @needs("write", "read")
    async def test_a_binary_not_yet_rendered_reads_as_no_text_with_a_transient_note(
        self, storage: ConformanceBackend
    ) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=b"%PDF-1.4\n")])).success is True
        result = await storage.read(path=Path("/r.pdf"))
        assert result.success is True
        [row] = result.rows
        assert row.content is None and "content" in row.populated
        assert row.mime_type == "application/pdf"
        [note] = result.errors
        assert (note.kind, note.severity, note.retryable) == (ErrorKind.unavailable, Severity.warning, True)
        assert note.path == "/r.pdf"

    @needs("write", "read", "stat")
    async def test_a_write_switches_the_source_both_ways(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/f"), content="text")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/f"), data=b"\x00\x01")])).success is True
        stat = (await storage.stat(path=Path("/f"))).rows[0]
        assert (stat.source, stat.render_status, stat.version) == ("bytes", "pending", 2)
        assert (await storage.read(path=Path("/f"), columns=frozenset({"data"}))).rows[0].data == b"\x00\x01"
        assert (await storage.read(path=Path("/f"))).rows[0].content is None
        assert (await storage.write(entries=[Entry(path=Path("/f"), content="again")])).success is True
        stat = (await storage.stat(path=Path("/f"))).rows[0]
        assert (stat.source, stat.render_status, stat.version) == ("text", None, 3)
        read = await storage.read(path=Path("/f"), columns=frozenset({"data", "content"}))
        assert (read.rows[0].content, read.rows[0].data) == ("again", None)
        assert read.errors == []

    @needs("write", "edit")
    async def test_edit_refuses_a_binary_and_names_write(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=b"%PDF-1.4")])).success is True
        result = await storage.edit(path=Path("/r.pdf"), edits=[EditOperation(old="PDF", new="x")])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind
        assert result.errors[0].message == "Wrong kind: binary body; replace the bytes through write"
        back = await storage.read(path=Path("/r.pdf"), columns=frozenset({"data"}))
        assert back.rows[0].data == b"%PDF-1.4"

    @needs("write", "read", "copy", "stat")
    async def test_copy_carries_the_bytes_and_the_render_state(self, storage: ConformanceBackend) -> None:
        body = b"\x89PNG\r\n\x1a\n" + bytes(64)
        assert (await storage.write(entries=[Entry(path=Path("/img/a.png"), data=body)], parents=True)).success
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/img/a.png"), dest=Path("/img/b.png"))])
        assert copied.success is True
        twin = await storage.read(path=Path("/img/b.png"), columns=frozenset({"data", "mime_type"}))
        assert twin.rows[0].data == body
        assert twin.rows[0].mime_type == "image/png"
        stat = (await storage.stat(path=Path("/img/b.png"))).rows[0]
        assert (stat.source, stat.render_status) == ("bytes", "pending")

    @needs("write", "read", "delete", "restore")
    async def test_delete_and_restore_keep_the_bytes(self, storage: ConformanceBackend) -> None:
        body = b"GIF89a" + bytes(32)
        assert (await storage.write(entries=[Entry(path=Path("/g.gif"), data=body)])).success is True
        deleted = await storage.delete(path=Path("/g.gif"))
        assert deleted.success is True
        restored = await storage.restore(path=Path("/g.gif"))
        assert restored.success is True
        back = await storage.read(path=Path("/g.gif"), columns=frozenset({"data"}))
        assert back.rows[0].data == body

    @needs("write", "ls")
    async def test_listings_show_the_source_and_render_state_without_bodies(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/d/t.md"), content="t")], parents=True)).success
        assert (await storage.write(entries=[Entry(path=Path("/d/b.bin"), data=b"\x00")], parents=True)).success
        listing = await storage.ls(path=Path("/d"))
        by_name = {row.path.name: row for row in listing.rows}
        assert (by_name["t.md"].source, by_name["t.md"].render_status) == ("text", None)
        assert (by_name["b.bin"].source, by_name["b.bin"].render_status) == ("bytes", "pending")
        assert all(row.data is None and "data" not in row.populated for row in listing.rows)

    @needs("write", "read", "stat", "grep")
    async def test_rebuild_renders_binaries_and_grep_hits_inside_them(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        documents = {
            "/docs/q.pdf": (pdf_bytes(["The quokka smiles"]), "quokka", "<!-- page 1 -->"),
            "/docs/w.docx": (docx_bytes(["A wombat digs"]), "wombat", None),
            "/docs/n.xlsx": (xlsx_bytes({"Budget": {"A1": "numbat"}}), "numbat", "<!-- sheet 1: Budget -->"),
            "/docs/e.pptx": (pptx_bytes([("Echidna", ["spines"])]), "spines", "<!-- slide 1 -->"),
        }
        entries = [Entry(path=Path(path), data=data) for path, (data, _, _) in documents.items()]
        written = await storage.write(entries=entries, parents=True)
        assert written.success is True
        for path, (data, needle, _) in documents.items():
            back = await storage.read(path=Path(path), columns=frozenset({"data"}))
            assert back.rows[0].data == data
            assert (await storage.stat(path=Path(path))).rows[0].render_status == "pending"
            assert (await storage.grep(pattern=needle)).rows == ()
        assert (await rebuilder.rebuild()).success is True
        for path, (_, needle, marker) in documents.items():
            hits = await storage.grep(pattern=needle)
            assert [str(row.path) for row in hits.rows] == [path]
            text = (await storage.read(path=Path(path))).rows[0].content
            assert text is not None and needle in text
            matches = hits.rows[0].lines
            assert matches is not None and matches[0].number is not None
            if marker is not None:
                assert marker in text.splitlines()[: matches[0].number - 1]
            assert (await storage.stat(path=Path(path))).rows[0].render_status == "ok"

    # ------------------------------------------------------------------
    # Storage measures the body it stores
    # ------------------------------------------------------------------

    @needs("write", "stat")
    async def test_a_write_stores_its_own_measurement_not_the_entrys(self, storage: ConformanceBackend) -> None:
        entry = Entry(path=Path("/a.txt"), content="hello")
        entry.content_hash = "f" * 64
        entry.size_bytes = 1
        assert (await storage.write(entries=[entry])).success is True
        row = (await storage.stat(path=Path("/a.txt"))).one()
        assert row.content_hash == measure_text("hello").content_hash
        assert row.size_bytes == 5

    @needs("write", "stat")
    async def test_a_vouched_measurement_is_not_trusted_by_storage(self, storage: ConformanceBackend) -> None:
        vouched = Entry.model_validate(
            {"path": "/a.txt", "content": "hello"}, context={MEASURED_BODY: BodyMetrics("0" * 64, 1, 1)}
        )
        assert (await storage.write(entries=[vouched])).success is True
        row = (await storage.stat(path=Path("/a.txt"))).one()
        measured = measure_text("hello")
        assert (row.content_hash, row.size_bytes) == (measured.content_hash, measured.size_bytes)

    @needs("write", "stat", "read")
    async def test_a_bodiless_file_write_is_refused_whole(self, storage: ConformanceBackend) -> None:
        batch = [
            Entry(path=Path("/a.txt"), content="x"),
            Entry(path=Path("/b.pdf"), source="bytes"),
            Entry(path=Path("/d.pdf"), source="bytes", content="hello"),
        ]
        refused = await storage.write(entries=batch)
        assert refused.success is False
        assert {str(error.path) for error in refused.errors} == {"/b.pdf", "/d.pdf"}
        assert all(error.kind == ErrorKind.invalid for error in refused.errors)
        assert all("a file write needs a body: content or data" in error.message for error in refused.errors)
        for path in ("/a.txt", "/b.pdf", "/d.pdf"):
            assert (await storage.stat(path=Path(path))).errors[0].kind == ErrorKind.not_found
        original = b"%PDF-1.4 original"
        assert (await storage.write(entries=[Entry(path=Path("/c.pdf"), data=original)])).success is True
        bodiless = Entry(path=Path("/c.pdf"), source="bytes")
        bodiless.content_hash = "e" * 64
        assert (await storage.write(entries=[bodiless])).success is False
        row = (await storage.stat(path=Path("/c.pdf"))).one()
        assert row.content_hash == measure_bytes(original).content_hash
        back = await storage.read(path=Path("/c.pdf"), columns=frozenset({"data"}))
        assert back.rows[0].data == original

    @needs("write", "stat", "mkdir")
    async def test_each_file_of_a_mixed_batch_stores_its_own_measurement(self, storage: ConformanceBackend) -> None:
        entries: list[Entry] = []
        for n in range(5):
            entries.append(Entry(path=Path(f"/mix/d{n}"), kind="directory"))
            forged = Entry(path=Path(f"/mix/f{n}.txt"), content=f"body number {n}")
            forged.content_hash = "a" * 64
            entries.append(forged)
        assert (await storage.write(entries=entries, parents=True)).success is True
        for n in range(5):
            row = (await storage.stat(path=Path(f"/mix/f{n}.txt"))).one()
            assert row.content_hash == measure_text(f"body number {n}").content_hash

    @needs("write", "read", "stat")
    async def test_a_rendering_is_never_lent_across_different_bodies(self, storage: ConformanceBackend) -> None:
        rebuilder = _rebuilder_of(storage)
        carol = pdf_bytes(["carol keeps this page"])
        dave = pdf_bytes(["dave wrote his own page"])
        assert (await storage.write(entries=[Entry(path=Path("/carol/n.pdf"), data=carol)], parents=True)).success
        assert (await rebuilder.rebuild()).success is True
        named = Entry(path=Path("/dave/y.pdf"), data=dave)
        named.content_hash = measure_bytes(carol).content_hash
        assert (await storage.write(entries=[named], parents=True)).success is True
        row = (await storage.stat(path=Path("/dave/y.pdf"))).one()
        assert row.content_hash == measure_bytes(dave).content_hash
        assert (await rebuilder.rebuild()).success is True
        text = (await storage.read(path=Path("/dave/y.pdf"))).one().content
        assert text is not None and "dave wrote" in text and "carol" not in text

    # ------------------------------------------------------------------
    # Replacing transfers (replace=True)
    # ------------------------------------------------------------------

    @needs("write", "move", "restore", "read", "stat", "versions", "chmod", "mkedge", "traverse")
    async def test_a_replacing_move_keeps_identity_and_trashes_occupant(self, storage: ConformanceBackend) -> None:
        alice = Authority.of(Principal("alice"))
        bob = Authority.of(Principal("bob"))
        assert (await storage.write(entries=[Entry(path=Path("/ref.txt"), content="ref")])).success is True
        assert (
            await storage.write(entries=[Entry(path=Path("/a.txt"), content="a1", executable=True)], authority=alice)
        ).success is True
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a2")], authority=alice)).success
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b1")], authority=bob)).success is True
        assert (
            await storage.mkedge(
                edges=[
                    Edge(source=Path("/a.txt"), target=Path("/ref.txt"), edge_type="cites"),
                    Edge(source=Path("/b.txt"), target=Path("/ref.txt"), edge_type="refs"),
                ]
            )
        ).success is True
        a_before = (await storage.stat(path=Path("/a.txt"))).one()
        moved = await storage.move(operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt"))], replace=True)
        assert moved.success is True, moved.errors
        row = moved.one()
        assert (row.path, row.status, row.version) == (Path("/b.txt"), "created", (a_before.version or 0) + 1)
        assert (await storage.stat(path=Path("/a.txt"))).errors[0].kind == ErrorKind.not_found
        b_after = (await storage.stat(path=Path("/b.txt"))).one()
        assert b_after.executable is True
        assert (await storage.read(path=Path("/b.txt"))).one().content == "a2"
        hist = await storage.versions(path=Path("/b.txt"))
        assert hist.success is True and [v.version for v in hist.rows] == [2, 1]
        edges = await storage.traverse(method="outbound", path=Path("/b.txt"))
        assert {e.type for e in edges.edges} == {"cites"}
        trashed = await storage.stat(path=Path("/.vfs/trash/b.txt"))
        assert trashed.success is True and trashed.one().deleted_at is not None
        blocked = await storage.restore(path=Path("/b.txt"))
        assert blocked.success is False and blocked.errors[0].kind == ErrorKind.exists
        assert (await storage.move(operations=[ResolvedPair(Path("/b.txt"), Path("/c.txt"))])).success is True
        restored = await storage.restore(path=Path("/b.txt"))
        assert restored.success is True
        assert (await storage.read(path=Path("/b.txt"))).one().content == "b1"
        restored_edges = await storage.traverse(method="outbound", path=Path("/b.txt"))
        assert {e.type for e in restored_edges.edges} == {"refs"}

    @needs("write", "copy", "read", "stat", "versions", "chmod")
    async def test_a_replacing_copy_keeps_destination_identity_and_archives_body(
        self, storage: ConformanceBackend
    ) -> None:
        alice = Authority.of(Principal("alice"))
        bob = Authority.of(Principal("bob"))
        assert (await storage.write(entries=[Entry(path=Path("/src.txt"), content="new 1\nnew 2\n")])).success is True
        assert (
            await storage.write(
                entries=[Entry(path=Path("/dst.txt"), content="old 1\n", executable=True)], authority=bob
            )
        ).success is True
        dst_before = (await storage.stat(path=Path("/dst.txt"))).one()
        copied = await storage.copy(
            operations=[ResolvedPair(Path("/src.txt"), Path("/dst.txt"))], replace=True, authority=alice
        )
        assert copied.success is True, copied.errors
        row = copied.one()
        assert (row.path, row.status, row.version) == (Path("/dst.txt"), "updated", (dst_before.version or 0) + 1)
        dst_after = (await storage.stat(path=Path("/dst.txt"))).one()
        assert dst_after.executable is True
        assert dst_after.created_at == dst_before.created_at
        assert (await storage.read(path=Path("/dst.txt"))).one().content == "new 1\nnew 2\n"
        hist = await storage.versions(path=Path("/dst.txt"))
        assert hist.success is True and len(hist.rows) == 2
        v2, v1 = hist.rows
        assert (v2.version, v2.actor, v2.lines_added, v2.lines_removed) == (2, "alice", 2, 1)
        assert (v1.version, v1.actor) == (1, "bob")
        old_read = await storage.read(path=Path("/dst.txt"), version=1)
        assert old_read.success is True and old_read.one().content == "old 1\n"
        resend = await storage.copy(
            operations=[ResolvedPair(Path("/src.txt"), Path("/dst.txt"))], replace=True, authority=alice
        )
        assert resend.success is True
        assert (resend.one().status, resend.one().version) == ("unchanged", 2)
        assert len((await storage.versions(path=Path("/dst.txt"))).rows) == 2
        # Pure mime_type change keeps the existing live-body version row.
        assert (
            await storage.write(
                entries=[Entry(path=Path("/src_mime.txt"), content="new 1\nnew 2\n", mime_type="text/markdown")]
            )
        ).success is True
        mime_copy = await storage.copy(
            operations=[ResolvedPair(Path("/src_mime.txt"), Path("/dst.txt"))], replace=True, authority=alice
        )
        assert mime_copy.success is True and (mime_copy.one().status, mime_copy.one().version) == ("updated", 3)
        assert (await storage.stat(path=Path("/dst.txt"))).one().mime_type == "text/markdown"
        assert [v.version for v in (await storage.versions(path=Path("/dst.txt"))).rows] == [2, 1]

    @needs("write", "mkdir", "move", "copy", "stat")
    async def test_replace_free_dest_self_rename_and_directory_refusals(self, storage: ConformanceBackend) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
        assert (await storage.mkdir(path=Path("/d1"))).success is True
        assert (await storage.mkdir(path=Path("/d2"))).success is True
        # Free destination: plain transfer.
        copied = await storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/free_copy.txt"))], replace=True)
        assert copied.success is True and copied.one().status == "created"
        moved = await storage.move(
            operations=[ResolvedPair(Path("/free_copy.txt"), Path("/free_move.txt"))], replace=True
        )
        assert moved.success is True and moved.one().status == "created"
        # Rename-to-self: unchanged.
        self_move = await storage.move(operations=[ResolvedPair(Path("/a.txt"), Path("/a.txt"))], replace=True)
        self_copy = await storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/a.txt"))], replace=True)
        assert self_move.success is True and self_move.one().status == "unchanged"
        assert self_copy.success is True and self_copy.one().status == "unchanged"
        # All 6 directory combinations refuse exists with zero mutation.
        pairs = [
            (Path("/d1"), Path("/d2")),
            (Path("/a.txt"), Path("/d2")),
            (Path("/d1"), Path("/a.txt")),
        ]
        versions_before = {p: (await storage.stat(path=Path(p))).one().version for p in ("/a.txt", "/d1", "/d2")}
        for op in (storage.move, storage.copy):
            for src, dest in pairs:
                refused = await op(operations=[ResolvedPair(src, dest)], replace=True)
                assert refused.success is False
                assert [(e.kind, e.path) for e in refused.errors] == [(ErrorKind.exists, str(dest))]
        versions_after = {p: (await storage.stat(path=Path(p))).one().version for p in ("/a.txt", "/d1", "/d2")}
        assert versions_after == versions_before
        assert (await storage.ls(path=Path("/.vfs/trash"))).rows == ()

    @needs("write", "move", "copy", "read", "stat")
    async def test_replacing_batch_own_guard_pair_order_and_move_resend(self, storage: ConformanceBackend) -> None:
        for path, body in (("/a.txt", "a"), ("/b.txt", "b"), ("/c.txt", "c"), ("/same.txt", "b")):
            assert (await storage.write(entries=[Entry(path=Path(path), content=body)])).success is True
        # Replacing a file this call already moved or wrote over fails whole with invalid.
        bad_move = await storage.move(
            operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/c.txt"), Path("/b.txt"))],
            replace=True,
        )
        assert bad_move.success is False and [(e.kind, e.path) for e in bad_move.errors] == [
            (ErrorKind.invalid, "/b.txt")
        ]
        assert (await storage.read(path=Path("/b.txt"))).one().content == "b"
        bad_copy = await storage.copy(
            operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/c.txt"), Path("/b.txt"))],
            replace=True,
        )
        assert bad_copy.success is False and [(e.kind, e.path) for e in bad_copy.errors] == [
            (ErrorKind.invalid, "/b.txt")
        ]
        assert (await storage.read(path=Path("/b.txt"))).one().content == "b"
        # Same-body unchanged copy still claims own so a second pair cannot overwrite it.
        bad_same = await storage.copy(
            operations=[ResolvedPair(Path("/same.txt"), Path("/b.txt")), ResolvedPair(Path("/c.txt"), Path("/b.txt"))],
            replace=True,
        )
        assert bad_same.success is False and [(e.kind, e.path) for e in bad_same.errors] == [
            (ErrorKind.invalid, "/b.txt")
        ]
        assert (await storage.read(path=Path("/b.txt"))).one().content == "b"
        # Chained pairs execute in order, leaving both replaced files in trash.
        chained = await storage.move(
            operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/b.txt"), Path("/c.txt"))],
            replace=True,
        )
        assert chained.success is True, chained.errors
        assert (await storage.read(path=Path("/c.txt"))).one().content == "a"
        assert (await storage.stat(path=Path("/a.txt"))).errors[0].kind == ErrorKind.not_found
        assert (await storage.stat(path=Path("/b.txt"))).errors[0].kind == ErrorKind.not_found
        assert (await storage.stat(path=Path("/.vfs/trash/b.txt"))).success is True
        assert (await storage.stat(path=Path("/.vfs/trash/c.txt"))).success is True
        # Resending move(replace=True) fails not_found at source and touches nothing.
        resend = await storage.move(operations=[ResolvedPair(Path("/a.txt"), Path("/c.txt"))], replace=True)
        assert resend.success is False and [(e.kind, e.path) for e in resend.errors] == [
            (ErrorKind.not_found, "/a.txt")
        ]

    @needs("write", "copy", "stat", "read")
    async def test_a_pair_that_changed_nothing_leaves_its_path_open_to_a_later_condition(
        self, storage: ConformanceBackend
    ) -> None:
        """A copy onto itself, or a replacing copy of an equal body, changes no row: a later pair may require a vid."""
        for path in ("/a.txt", "/same.txt"):
            assert (await storage.write(entries=[_file(path, "a")])).success is True
        a_vid = await _vid_of(storage, "/a.txt")
        for replace, dest in ((False, "/plain.txt"), (True, "/replacing.txt")):
            onto_itself = await storage.copy(
                operations=[ResolvedPair(Path("/a.txt"), Path("/a.txt")), ResolvedPair(Path("/a.txt"), Path(dest))],
                replace=replace,
                if_vids={Path("/a.txt"): a_vid},
            )
            assert onto_itself.success is True, onto_itself.errors
            assert {str(row.path): row.status for row in onto_itself.rows} == {"/a.txt": "unchanged", dest: "created"}
        same_vid = await _vid_of(storage, "/same.txt")
        equal_body = await storage.copy(
            operations=[
                ResolvedPair(Path("/a.txt"), Path("/same.txt")),
                ResolvedPair(Path("/same.txt"), Path("/next.txt")),
            ],
            replace=True,
            if_vids={Path("/same.txt"): same_vid},
        )
        assert equal_body.success is True, equal_body.errors
        assert {str(row.path): row.status for row in equal_body.rows} == {
            "/same.txt": "unchanged",
            "/next.txt": "created",
        }
        assert await _vid_of(storage, "/same.txt") == same_vid
        assert (await storage.read(path=Path("/next.txt"))).one().content == "a"

    @needs("write", "mkdir", "move", "copy", "stat")
    async def test_replacing_transfer_parent_version_bumps(self, storage: ConformanceBackend) -> None:
        for path in ("/d1/a.txt", "/d1/b.txt", "/d2/c.txt", "/d2/d.txt"):
            assert (await storage.write(entries=[Entry(path=Path(path), content=path)], parents=True)).success is True
        d1_v = (await storage.stat(path=Path("/d1"))).one().version or 0
        d2_v = (await storage.stat(path=Path("/d2"))).one().version or 0
        # Cross-directory replacing move: +1 on source parent, +1 on dest parent.
        assert (
            await storage.move(operations=[ResolvedPair(Path("/d1/a.txt"), Path("/d2/c.txt"))], replace=True)
        ).success is True
        assert (await storage.stat(path=Path("/d1"))).one().version == d1_v + 1
        assert (await storage.stat(path=Path("/d2"))).one().version == d2_v + 1
        # Same-directory replacing move: +2 on shared parent (matches plain move).
        assert (
            await storage.move(operations=[ResolvedPair(Path("/d2/c.txt"), Path("/d2/d.txt"))], replace=True)
        ).success is True
        assert (await storage.stat(path=Path("/d2"))).one().version == d2_v + 3
        # Replacing copy: 0 parent version bumps.
        assert (
            await storage.copy(operations=[ResolvedPair(Path("/d1/b.txt"), Path("/d2/d.txt"))], replace=True)
        ).success is True
        assert (await storage.stat(path=Path("/d1"))).one().version == d1_v + 1
        assert (await storage.stat(path=Path("/d2"))).one().version == d2_v + 3

    @needs("move", "copy")
    async def test_the_transfer_replace_trait_is_declared(self, storage: ConformanceBackend) -> None:
        if not isinstance(storage, SupportsTraits):
            pytest.fail("a transfer backend must declare transfer_replace")
        assert storage.traits().get("transfer_replace") == "undoable"

    # ------------------------------------------------------------------
    # Trash history
    # ------------------------------------------------------------------

    @staticmethod
    async def _trash_history(
        storage: DatabaseStorage,
    ) -> tuple[list[dict[str, Any]], list[tuple[str, str]], list[dict[str, Any]]]:
        """Read (changes, subjects, entries) from the three trash-history tables in key order."""
        t = storage._host.tables
        h, s, e = t.trash_history, t.trash_history_subjects, t.trash_history_entries
        async with storage._host.session_factory() as session:
            changes = [dict(r) for r in (await session.execute(select(h).order_by(h.c.change_id))).mappings().all()]
            subjects = [
                (str(r.change_id), str(r.principal_id))
                for r in (
                    await session.execute(
                        select(s.c.change_id, s.c.principal_id).order_by(s.c.change_id, s.c.principal_id)
                    )
                ).all()
            ]
            entries = [
                dict(r) for r in (await session.execute(select(e).order_by(e.c.change_id, e.c.path))).mappings().all()
            ]
        return changes, subjects, entries

    @staticmethod
    async def _entry_id_at(storage: DatabaseStorage, path: str, *, trashed: bool = False) -> str:
        """Read one entry's ``entry_id`` from ``vfs_entries`` by mount-relative path."""
        entry = storage._host.tables.entry
        side = entry.c.deleted_at.is_not(None) if trashed else entry.c.deleted_at.is_(None)
        async with storage._host.session_factory() as session:
            return str((await session.execute(select(entry.c.entry_id).where(entry.c.path == path, side))).scalar_one())

    @needs("write", "delete", "move", "restore", "destroy")
    async def test_each_trash_change_writes_its_caller_once_and_a_row_for_each_file(
        self, storage: ConformanceBackend
    ) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice@example.com"))
        bob = Authority.of(Principal("bob@example.com"))
        for p in ("/a.txt", "/b.txt", "/src.txt", "/occ.txt", "/exp.txt"):
            assert (await storage.write(entries=[Entry(path=Path(p), content=p)], authority=alice)).success is True
        a_id = await self._entry_id_at(storage, "/a.txt")
        b_id = await self._entry_id_at(storage, "/b.txt")
        occ_id = await self._entry_id_at(storage, "/occ.txt")
        exp_id = await self._entry_id_at(storage, "/exp.txt")

        # 1. delete batch of 2 files -> 1 change row, 1 subject row, 2 file rows, changed_at == deleted_at.
        deleted = await storage.delete(paths=[Path("/a.txt"), Path("/b.txt")], authority=alice)
        assert deleted.success is True
        a_del_at = (await storage.stat(path=Path("/.vfs/trash/a.txt"))).one().deleted_at

        # 2. replacing move -> 1 move change row, 1 subject row, 1 file row for /occ.txt, changed_at == deleted_at.
        moved = await storage.move(
            operations=[ResolvedPair(Path("/src.txt"), Path("/occ.txt"))], replace=True, authority=bob
        )
        assert moved.success is True
        occ_del_at = (await storage.stat(path=Path("/.vfs/trash/occ.txt"))).one().deleted_at

        # 3. restore to another path -> 1 restore change row with path and to_path.
        restored = await storage.restore(path=Path("/a.txt"), to=Path("/a_moved.txt"), authority=alice)
        assert restored.success is True

        # 4. destroy /b.txt -> 1 destroy change row.
        destroyed = await storage.destroy(path=Path("/.vfs/trash/b.txt"), authority=bob)
        assert destroyed.success is True

        # 5. delete + age + expire /exp.txt -> 1 delete row then 1 expire row.
        assert (await storage.delete(path=Path("/exp.txt"), authority=alice)).success is True
        entry = storage._host.tables.entry
        aged = datetime.now(UTC) - timedelta(days=100)
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(update(entry).where(entry.c.entry_id == exp_id).values(deleted_at=aged))
        expired = await storage.destroy(path=Path(TRASH_ROOT), authority=bob)
        assert expired.success is True and [str(r.path) for r in expired.rows] == ["/.vfs/trash/exp.txt"]

        changes, subjects, files = await self._trash_history(storage)
        cids = [c["change_id"] for c in changes]
        assert cids == sorted(cids) and len(set(cids)) == 6
        assert [(c["verb"], c["actor"], c["actor_kind"], c["provenance"], c["source_identity"]) for c in changes] == [
            ("delete", "alice@example.com", "user", "constructed", None),
            ("move", "bob@example.com", "user", "constructed", None),
            ("restore", "alice@example.com", "user", "constructed", None),
            ("destroy", "bob@example.com", "user", "constructed", None),
            ("delete", "alice@example.com", "user", "constructed", None),
            ("expire", "bob@example.com", "user", "constructed", None),
        ]
        assert changes[0]["changed_at"] == a_del_at
        assert changes[1]["changed_at"] == occ_del_at
        assert subjects == [
            (cids[0], "alice@example.com"),
            (cids[1], "bob@example.com"),
            (cids[2], "alice@example.com"),
            (cids[3], "bob@example.com"),
            (cids[4], "alice@example.com"),
            (cids[5], "bob@example.com"),
        ]
        assert [(f["change_id"], f["entry_id"], f["kind"], f["path"], f["to_path"]) for f in files] == [
            (cids[0], a_id, "file", "/a.txt", None),
            (cids[0], b_id, "file", "/b.txt", None),
            (cids[1], occ_id, "file", "/occ.txt", None),
            (cids[2], a_id, "file", "/a.txt", "/a_moved.txt"),
            (cids[3], b_id, "file", "/b.txt", None),
            (cids[4], exp_id, "file", "/exp.txt", None),
            (cids[5], exp_id, "file", "/exp.txt", None),
        ]

    @needs("write", "delete")
    async def test_a_deleted_directory_is_one_file_row(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice@example.com"))
        entries = [
            Entry(path=Path("/dir/a.txt"), content="a"),
            Entry(path=Path("/dir/sub/b.txt"), content="b"),
            Entry(path=Path("/dir2/x.txt"), content="x"),
            Entry(path=Path("/dir2/y.txt"), content="y"),
        ]
        assert (await storage.write(entries=entries, parents=True, authority=alice)).success is True
        dir_id = await self._entry_id_at(storage, "/dir")
        dir2_id = await self._entry_id_at(storage, "/dir2")

        assert (await storage.delete(path=Path("/dir"), authority=alice)).success is True
        assert (
            await storage.delete(paths=[Path("/dir2"), Path("/dir2/x.txt"), Path("/dir2/y.txt")], authority=alice)
        ).success is True

        changes, _, files = await self._trash_history(storage)
        assert [c["verb"] for c in changes] == ["delete", "delete"]
        assert [(f["entry_id"], f["kind"], f["path"], f["to_path"]) for f in files] == [
            (dir_id, "directory", "/dir", None),
            (dir2_id, "directory", "/dir2", None),
        ]

    @needs("write", "move")
    async def test_a_move_that_replaces_a_live_file_records_the_file_it_replaced(
        self, storage: ConformanceBackend
    ) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice@example.com"))
        for p in ("/free.txt", "/s1.txt", "/t1.txt", "/s2.txt", "/t2.txt", "/s3.txt", "/t3.txt"):
            assert (await storage.write(entries=[Entry(path=Path(p), content=p)], authority=alice)).success is True
        t1_id = await self._entry_id_at(storage, "/t1.txt")
        t2_id = await self._entry_id_at(storage, "/t2.txt")
        t3_id = await self._entry_id_at(storage, "/t3.txt")

        # Non-replacing move writes no trash history.
        assert (
            await storage.move(operations=[ResolvedPair(Path("/free.txt"), Path("/moved.txt"))], authority=alice)
        ).success is True
        assert await self._trash_history(storage) == ([], [], [])

        # Single replacing move -> 1 change, 1 file row.
        assert (
            await storage.move(
                operations=[ResolvedPair(Path("/s1.txt"), Path("/t1.txt"))], replace=True, authority=alice
            )
        ).success is True
        # Multi-pair replacing move -> 1 change, 2 file rows.
        assert (
            await storage.move(
                operations=[
                    ResolvedPair(Path("/s2.txt"), Path("/t2.txt")),
                    ResolvedPair(Path("/s3.txt"), Path("/t3.txt")),
                ],
                replace=True,
                authority=alice,
            )
        ).success is True

        changes, _, files = await self._trash_history(storage)
        assert [c["verb"] for c in changes] == ["move", "move"]
        assert [(f["change_id"], f["entry_id"], f["kind"], f["path"], f["to_path"]) for f in files] == [
            (changes[0]["change_id"], t1_id, "file", "/t1.txt", None),
            (changes[1]["change_id"], t2_id, "file", "/t2.txt", None),
            (changes[1]["change_id"], t3_id, "file", "/t3.txt", None),
        ]

    @needs("write", "delete", "restore")
    async def test_a_restore_to_another_path_records_both_paths(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice@example.com"))
        entries = [
            Entry(path=Path("/in_place.txt"), content="a"),
            Entry(path=Path("/same_to.txt"), content="b"),
            Entry(path=Path("/moved.txt"), content="c"),
            Entry(path=Path("/tree/a.txt"), content="ta"),
            Entry(path=Path("/tree/b.txt"), content="tb"),
        ]
        assert (await storage.write(entries=entries, parents=True, authority=alice)).success is True
        in_id = await self._entry_id_at(storage, "/in_place.txt")
        same_id = await self._entry_id_at(storage, "/same_to.txt")
        moved_id = await self._entry_id_at(storage, "/moved.txt")
        tree_id = await self._entry_id_at(storage, "/tree")
        ta_id = await self._entry_id_at(storage, "/tree/a.txt")

        assert (
            await storage.delete(
                paths=[Path("/in_place.txt"), Path("/same_to.txt"), Path("/moved.txt"), Path("/tree")], authority=alice
            )
        ).success is True

        assert (await storage.restore(path=Path("/in_place.txt"), authority=alice)).success is True
        assert (await storage.restore(path=Path("/same_to.txt"), to=Path("/same_to.txt"), authority=alice)).success
        assert (
            await storage.restore(
                path=Path("/moved.txt"), to=Path("/minted/sub/moved2.txt"), parents=True, authority=alice
            )
        ).success is True
        # Restoring one member inside a deleted directory, then restoring the directory itself.
        assert (
            await storage.restore(path=Path("/tree/a.txt"), to=Path("/elsewhere/a.txt"), parents=True, authority=alice)
        ).success is True
        assert (await storage.restore(path=Path("/tree"), authority=alice)).success is True

        changes, _, files = await self._trash_history(storage)
        restore_cids = [c["change_id"] for c in changes if c["verb"] == "restore"]
        assert len(restore_cids) == 5
        restore_files = [f for f in files if f["change_id"] in set(restore_cids)]
        assert [(f["entry_id"], f["kind"], f["path"], f["to_path"]) for f in restore_files] == [
            (in_id, "file", "/in_place.txt", None),
            (same_id, "file", "/same_to.txt", None),
            (moved_id, "file", "/moved.txt", "/minted/sub/moved2.txt"),
            (ta_id, "file", "/tree/a.txt", "/elsewhere/a.txt"),
            (tree_id, "directory", "/tree", None),
        ]

    @needs("write", "delete", "destroy")
    async def test_a_destroy_leaves_its_row_after_the_file_is_gone(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice@example.com"))
        entries = [Entry(path=Path("/gone/a.txt"), content="a"), Entry(path=Path("/gone/b.txt"), content="b")]
        assert (await storage.write(entries=entries, parents=True, authority=alice)).success is True
        gone_id = await self._entry_id_at(storage, "/gone")
        assert (await storage.delete(path=Path("/gone"), authority=alice)).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/gone"), authority=alice)).success is True

        t = storage._host.tables
        async with storage._host.session_factory() as session:
            remaining = (
                (await session.execute(select(t.entry.c.path).where(t.entry.c.path.like("/gone%")))).scalars().all()
            )
            by_path = (
                await session.execute(
                    select(
                        t.trash_history.c.verb,
                        t.trash_history.c.actor,
                        t.trash_history_entries.c.entry_id,
                        t.trash_history_entries.c.kind,
                        t.trash_history_entries.c.path,
                    )
                    .join(t.trash_history, t.trash_history.c.change_id == t.trash_history_entries.c.change_id)
                    .where(t.trash_history_entries.c.path == "/gone")
                    .order_by(t.trash_history_entries.c.change_id)
                )
            ).all()
        assert remaining == []
        assert [tuple(r) for r in by_path] == [
            ("delete", "alice@example.com", gone_id, "directory", "/gone"),
            ("destroy", "alice@example.com", gone_id, "directory", "/gone"),
        ]
        _, _, all_files = await self._trash_history(storage)
        assert [f["path"] for f in all_files] == ["/gone", "/gone"]

    @needs("write", "edit", "delete", "restore", "move", "copy", "destroy")
    async def test_a_call_that_changes_nothing_writes_no_history(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        alice = Authority.of(Principal("alice@example.com"))

        # Plain writes, edits, overwrites, non-replacing moves, replacing copies write zero history.
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="v1")], authority=alice)).success
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="v2")], authority=alice)).success
        assert (
            await storage.edit(path=Path("/a.txt"), edits=[EditOperation(old="v2", new="v3")], authority=alice)
        ).success
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")], authority=alice)).success
        assert (
            await storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt"))], replace=True, authority=alice)
        ).success
        assert (await storage.move(operations=[ResolvedPair(Path("/b.txt"), Path("/c.txt"))], authority=alice)).success
        # Refused delete writes zero history.
        assert (await storage.delete(path=Path("/missing.txt"), authority=alice)).success is False
        # Empty retention pass (including aged orphan body reclaim) writes zero history.
        aged = datetime.now(UTC) - timedelta(hours=25)
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(
                insert(storage._host.tables.content).values(entry_id=str(ULID()), created_at=aged, content="orphan")
            )
        assert (await storage.destroy(path=Path(TRASH_ROOT), authority=Authority.system())).success is True
        assert await self._trash_history(storage) == ([], [], [])

        # Keyed delete + resend -> only the first delete writes history.
        assert (await storage.delete(path=Path("/a.txt"), request_key="k-del", authority=alice)).success is True
        after_del = await self._trash_history(storage)
        assert len(after_del[0]) == 1
        resent_del = await storage.delete(path=Path("/a.txt"), request_key="k-del", authority=alice)
        assert resent_del.success is True
        assert await self._trash_history(storage) == after_del

        # Keyed restore + resend -> only the first restore writes history.
        assert (await storage.restore(path=Path("/a.txt"), request_key="k-res", authority=alice)).success is True
        after_res = await self._trash_history(storage)
        assert len(after_res[0]) == 2
        resent_res = await storage.restore(path=Path("/a.txt"), request_key="k-res", authority=alice)
        assert resent_res.success is True
        assert await self._trash_history(storage) == after_res

    @needs("write", "delete", "mkdir")
    async def test_the_trash_history_names_who_made_the_change(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        svc = Authority.on_behalf_of(
            {Principal("ann@example.com"), Principal("bob@example.com")},
            actor=Principal("bot-1", kind="service"),
            source_identity="idp|bot-1",
        )
        edge = authority_from_token(lawful_claims(sub="edge@example.com"))
        assert isinstance(edge, Authority)
        anon = Authority.anonymous()
        system = Authority.system()

        for p in ("/svc.txt", "/edge.txt", "/anon.txt", "/sys.txt"):
            assert (await storage.write(entries=[Entry(path=Path(p), content=p)], authority=system)).success is True

        assert (await storage.delete(path=Path("/svc.txt"), authority=svc)).success is True
        assert (await storage.delete(path=Path("/edge.txt"), authority=edge)).success is True
        assert (await storage.delete(path=Path("/anon.txt"), authority=anon)).success is True
        assert (await storage.delete(path=Path("/sys.txt"), authority=system)).success is True

        # Unmount deletes the mount point as Authority.system() with zero subject rows; keep fixture storage open.
        child = InMemoryStorage()
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            await fs.add_mount(child, "/sub", authority=system)
            removed = await fs.remove_mount("/sub", authority=Authority.of(Principal("alice@example.com")))
            assert str(removed.path) == "/sub"
        finally:
            await child.close()
            await fs._kernel_store.close()

        changes, subjects, files = await self._trash_history(storage)
        cids = [c["change_id"] for c in changes]
        assert [(c["verb"], c["actor"], c["actor_kind"], c["provenance"], c["source_identity"]) for c in changes] == [
            ("delete", "bot-1", "service", "constructed", "idp|bot-1"),
            ("delete", "edge@example.com", "user", "edge", edge.source_identity),
            ("delete", "anon", "anonymous", "constructed", None),
            ("delete", "system", "system", "system", None),
            ("delete", "system", "system", "system", None),
        ]
        assert subjects == [
            (cids[0], "ann@example.com"),
            (cids[0], "bob@example.com"),
            (cids[1], "edge@example.com"),
            (cids[2], "anon"),
        ]
        assert [(f["path"], f["kind"]) for f in files] == [
            ("/svc.txt", "file"),
            ("/edge.txt", "file"),
            ("/anon.txt", "file"),
            ("/sys.txt", "file"),
            ("/sub", "directory"),
        ]

    @needs("write", "delete", "destroy")
    async def test_the_retention_pass_records_every_root_it_destroys(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        rebuilder = _rebuilder_of(storage)
        pair = Authority.on_behalf_of(
            {Principal("ann@example.com"), Principal("bob@example.com")},
            actor=Principal("sweeper", kind="service"),
        )
        for p in ("/e3.txt", "/e1.txt", "/e2.txt"):
            assert (await storage.write(entries=[Entry(path=Path(p), content=p)])).success is True
            assert (await storage.delete(path=Path(p))).success is True
        entry = storage._host.tables.entry
        aged = datetime.now(UTC) - timedelta(days=100)
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(update(entry).where(entry.c.deleted_at.is_not(None)).values(deleted_at=aged))

        expired = await storage.destroy(path=Path(TRASH_ROOT), authority=pair)
        assert expired.success is True and len(expired.rows) == 3

        # Rebuild retention pass records expire under Authority.system() with zero subject rows.
        assert (await storage.write(entries=[Entry(path=Path("/e4.txt"), content="e4")])).success is True
        assert (await storage.delete(path=Path("/e4.txt"))).success is True
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(update(entry).where(entry.c.path == "/e4.txt").values(deleted_at=aged))
        rebuilt = await rebuilder.rebuild()
        assert rebuilt.success is True and rebuilt.retention is not None and rebuilt.retention.destroyed == 1

        changes, subjects, files = await self._trash_history(storage)
        expire_changes = [c for c in changes if c["verb"] == "expire"]
        assert [(c["actor"], c["actor_kind"], c["provenance"]) for c in expire_changes] == [
            ("sweeper", "service", "constructed"),
            ("system", "system", "system"),
        ]
        cid1, cid2 = expire_changes[0]["change_id"], expire_changes[1]["change_id"]
        assert [s for s in subjects if s[0] in (cid1, cid2)] == [
            (cid1, "ann@example.com"),
            (cid1, "bob@example.com"),
        ]
        assert [(f["change_id"], f["path"]) for f in files if f["change_id"] in (cid1, cid2)] == [
            (cid1, "/e1.txt"),
            (cid1, "/e2.txt"),
            (cid1, "/e3.txt"),
            (cid2, "/e4.txt"),
        ]

    # -------------------------------------------------------------------
    # Call id on version, rights-history, and trash-history rows
    # -------------------------------------------------------------------

    @staticmethod
    async def _call_ids_in_kernel_store(fs: AsyncVirtualFileSystem) -> list[tuple[str, str]]:
        await fs._kernel_store.drain()
        calls = fs._kernel_store.tables.calls

        async def read(transaction: Any) -> list[tuple[str, str]]:
            rows = (await transaction.execute(select(calls.c.verb, calls.c.call_id).order_by(calls.c.call_id))).all()
            return [(str(r[0]), str(r[1])) for r in rows]

        return await fs._kernel_store.query(read)

    @needs("write", "versions")
    @pytest.mark.parametrize(
        "count",
        [3, pytest.param(10_000, marks=pytest.mark.slow)],
        ids=["3-files", "10000-files"],
    )
    async def test_every_version_a_call_writes_names_that_call(self, storage: ConformanceBackend, count: int) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            entries = [Entry(path=Path(f"/c/{i:05d}.txt"), content=f"v-{i}") for i in range(count)]
            wrote = await fs.write(entries=entries, parents=True, authority=Authority.system())
            assert wrote.success is True and len(wrote) == count
            logged = await self._call_ids_in_kernel_store(fs)
        finally:
            await fs._kernel_store.close()

        assert len(logged) == 1 and logged[0][0] == "write"
        write_call_id = logged[0][1]
        versions = storage._host.tables.versions
        async with storage._host.session_factory() as session:
            found = (
                (await session.execute(select(versions.c.call_id).where(versions.c.call_id == write_call_id)))
                .scalars()
                .all()
            )
            total = (await session.execute(select(versions.c.call_id))).scalars().all()
        assert len(found) == count and len(total) == count

    @needs("write", "edit", "copy", "accept_body", "versions")
    async def test_an_overwrite_names_the_new_call_and_the_old_version_keeps_its_own(
        self, storage: ConformanceBackend
    ) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        system = Authority.system()
        fs = AsyncVirtualFileSystem(storage=storage)
        versions = storage._host.tables.versions
        try:
            assert (await fs.write(path="/f.txt", content="v1", authority=system)).success is True
            assert (await fs.edit(path="/f.txt", old="v1", new="v2", authority=system)).success is True
            assert (await fs.write(path="/src.txt", content="v3", authority=system)).success is True
            assert (await fs.copy(src="/src.txt", dest="/copied.txt", authority=system)).success is True
            assert (await fs.copy(src="/src.txt", dest="/f.txt", replace=True, authority=system)).success is True

            # Tamper the live content so accept_body creates v4 while preserving v3's call_id.
            entry_id = await self._entry_id_at(storage, "/f.txt")
            copied_id = await self._entry_id_at(storage, "/copied.txt")
            content_tbl = storage._host.tables.content
            async with storage._host.session_factory() as session, session.begin():
                await session.execute(
                    update(content_tbl).where(content_tbl.c.entry_id == entry_id).values(content="tampered")
                )
            assert (await fs.accept_body("/f.txt", authority=system)).success is True

            # Read v4's call_id immediately after accept_body before deleting v4 to force completed_fallback_row.
            async with storage._host.session_factory() as session:
                v4_cid_after_accept = (
                    await session.execute(
                        select(versions.c.call_id).where(
                            versions.c.entry_id == entry_id,
                            versions.c.version_number == 4,
                        )
                    )
                ).scalar_one()

            # Remove v4's live row to force completed_fallback_row on v5; fallback keeps call_id=None.
            async with storage._host.session_factory() as session, session.begin():
                await session.execute(
                    sql_delete(versions).where(versions.c.entry_id == entry_id, versions.c.version_number == 4)
                )
            assert (await fs.write(path="/f.txt", content="v5", authority=system)).success is True
            logged = await self._call_ids_in_kernel_store(fs)
        finally:
            await fs._kernel_store.close()

        # Verbs in order: write(/f.txt), edit(/f.txt), write(/src.txt), copy(new), copy(replace), accept_body, write.
        c_v1, c_v2, _c_src, c_copy, c_v3, c_v4, c_v5 = [cid for _verb, cid in logged]
        assert v4_cid_after_accept == c_v4
        async with storage._host.session_factory() as session:
            rows = (
                await session.execute(
                    select(versions.c.version_number, versions.c.call_id)
                    .where(versions.c.entry_id == entry_id)
                    .order_by(versions.c.version_number)
                )
            ).all()
            copied_cid = (
                await session.execute(
                    select(versions.c.call_id).where(versions.c.entry_id == copied_id, versions.c.version_number == 1)
                )
            ).scalar_one()
        assert copied_cid == c_copy
        assert [(int(num), cid) for num, cid in rows] == [
            (1, c_v1),
            (2, c_v2),
            (3, c_v3),
            (4, None),
            (5, c_v5),
        ]

    @needs("write", "delete", "grant", "destroy")
    async def test_a_write_on_a_storage_called_directly_names_no_call(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        system = Authority.system()
        assert (
            await storage.write(
                entries=[
                    Entry(path=Path("/direct-kept.txt"), content="kept"),
                    Entry(path=Path("/direct.txt"), content="d"),
                ],
                authority=system,
            )
        ).success
        assert (
            await storage.grant(path=Path("/"), principal="alice@example.com", level="read", authority=system)
        ).success
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            v_cids_before = (await session.execute(select(tables.versions.c.call_id))).scalars().all()
        assert v_cids_before == [None, None]
        assert (await storage.delete(path=Path("/direct.txt"), authority=system)).success

        # Rebuild retention expiry also runs directly on storage with no call_id.
        entry = tables.entry
        aged = datetime.now(UTC) - timedelta(days=100)
        async with storage._host.session_factory() as session, session.begin():
            await session.execute(update(entry).where(entry.c.deleted_at.is_not(None)).values(deleted_at=aged))
        rebuilt = await _rebuilder_of(storage).rebuild()
        assert rebuilt.success is True

        async with storage._host.session_factory() as session:
            v_cids = (await session.execute(select(tables.versions.c.call_id))).scalars().all()
            r_cids = (await session.execute(select(tables.rights_history.c.call_id))).scalars().all()
            t_cids = (await session.execute(select(tables.trash_history.c.call_id))).scalars().all()
        assert v_cids == [None]
        assert r_cids and all(cid is None for cid in r_cids)
        assert len(t_cids) == 2 and all(cid is None for cid in t_cids)

    @needs(
        "write", "delete", "move", "restore", "destroy", "grant", "revoke", "set_posture", "add_member", "remove_member"
    )
    async def test_a_rights_change_and_a_trash_change_name_their_call(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        system = Authority.system()
        child = InMemoryStorage(name="child")
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            assert (await fs.grant("/", "alice@example.com", "read_write", authority=system)).success
            assert (await fs.revoke("/", "alice@example.com", authority=system)).success
            assert (await fs.set_posture("/locked", "read", authority=system)).success
            assert (await fs.add_member("group:eng", "alice@example.com", authority=system)).success
            assert (await fs.remove_member("group:eng", "alice@example.com", authority=system)).success

            assert (await fs.write(path="/t1.txt", content="one", authority=system)).success
            assert (await fs.write(path="/t2.txt", content="two", authority=system)).success
            assert (await fs.write(path="/t3.txt", content="three", authority=system)).success
            assert (await fs.delete("/t1.txt", authority=system)).success
            assert (await fs.restore("/t1.txt", authority=system)).success
            assert (await fs.move(src="/t2.txt", dest="/t1.txt", replace=True, authority=system)).success
            assert (await fs.destroy(f"{TRASH_VIEW}/t1.txt", authority=system)).success
            assert (await fs.delete("/t3.txt", authority=system)).success

            entry = storage._host.tables.entry
            aged = datetime.now(UTC) - timedelta(days=100)
            async with storage._host.session_factory() as session, session.begin():
                await session.execute(update(entry).where(entry.c.deleted_at.is_not(None)).values(deleted_at=aged))
            assert (await fs.destroy(TRASH_VIEW, authority=system)).success

            # Multi-mount batch write stamps the same call_id on both mounts' version rows, while child's
            # lazy first_touch inside the call keeps call_id=None.
            await fs.add_mount(child, "/child", authority=system)
            multi = await fs.write(
                entries=[
                    Entry(path=Path("/root-multi.txt"), content="r"),
                    Entry(path=Path("/child/sub-multi.txt"), content="c"),
                ],
                authority=system,
            )
            assert multi.success
            logged = await self._call_ids_in_kernel_store(fs)
            async with child._host.session_factory() as session:
                child_multi_cid = (
                    await session.execute(
                        select(child._host.tables.versions.c.call_id)
                        .join(
                            child._host.tables.entry,
                            child._host.tables.entry.c.entry_id == child._host.tables.versions.c.entry_id,
                        )
                        .where(child._host.tables.entry.c.path == "/sub-multi.txt")
                    )
                ).scalar_one()
                child_rights_rows = (
                    await session.execute(
                        select(
                            child._host.tables.rights_history.c.verb,
                            child._host.tables.rights_history.c.call_id,
                        )
                    )
                ).all()
        finally:
            await child.close()
            await fs._kernel_store.close()
        assert [(str(v), cid) for v, cid in child_rights_rows] == [("first_touch", None)]

        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            rights_rows = (
                await session.execute(
                    select(tables.rights_history.c.verb, tables.rights_history.c.call_id).order_by(
                        tables.rights_history.c.revision, tables.rights_history.c.ordinal
                    )
                )
            ).all()
            trash_rows = (
                await session.execute(
                    select(tables.trash_history.c.verb, tables.trash_history.c.call_id).order_by(
                        tables.trash_history.c.change_id
                    )
                )
            ).all()
            root_multi_cid = (
                await session.execute(
                    select(tables.versions.c.call_id)
                    .join(tables.entry, tables.entry.c.entry_id == tables.versions.c.entry_id)
                    .where(tables.entry.c.path == "/root-multi.txt")
                )
            ).scalar_one()

        call_ids_by_idx = [cid for _verb, cid in logged]
        # first_touch has call_id=None; the 5 rights calls match logged[0..4].
        assert rights_rows[0] == ("first_touch", None)
        assert [(str(v), cid) for v, cid in rights_rows[1:]] == [
            ("grant", call_ids_by_idx[0]),
            ("revoke", call_ids_by_idx[1]),
            ("set_posture", call_ids_by_idx[2]),
            ("add_member", call_ids_by_idx[3]),
            ("remove_member", call_ids_by_idx[4]),
        ]
        # Trash changes match delete, restore, move(replace=True), destroy(path), delete, destroy(TRASH_VIEW).
        assert [(str(v), cid) for v, cid in trash_rows] == [
            ("delete", call_ids_by_idx[8]),
            ("restore", call_ids_by_idx[9]),
            ("move", call_ids_by_idx[10]),
            ("destroy", call_ids_by_idx[11]),
            ("delete", call_ids_by_idx[12]),
            ("expire", call_ids_by_idx[13]),
        ]
        multi_call_id = call_ids_by_idx[-1]
        assert root_multi_cid == multi_call_id and child_multi_cid == multi_call_id

    @needs("write")
    async def test_a_write_adds_no_statement_for_its_call_id(self, storage: ConformanceBackend) -> None:
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        system = Authority.system()
        # Warm up with one file so directory/statistics setup is settled for both measurements.
        assert (await storage.write(entries=[Entry(path=Path("/warm.txt"), content="w")], authority=system)).success
        await storage._host.settle_statistics()

        without_call = recorded_statements(storage)
        assert (await storage.write(entries=[Entry(path=Path("/no-call.txt"), content="a")], authority=system)).success
        await storage._host.settle_statistics()
        baseline_count = len(without_call.verbs())

        with_call = recorded_statements(storage)
        active = Call(call_id=ulid_at(datetime.now(UTC)), parent_call_id=None, kernel=object())
        with call_scope(active):
            assert (
                await storage.write(entries=[Entry(path=Path("/with-call.txt"), content="b")], authority=system)
            ).success
        await storage._host.settle_statistics()
        stamped_count = len(with_call.verbs())

        assert stamped_count == baseline_count

    @needs("write", "delete", "restore")
    async def test_repeated_subject_name_writes_one_subject_row_on_version_and_trash_changes(
        self, storage: ConformanceBackend
    ) -> None:
        """Two subject Principals sharing one sub with different kinds/scopes succeed and store one subject row."""
        assert isinstance(storage, DatabaseStorage)
        assert (await storage.first_touch()).success is True
        repeated = Authority.on_behalf_of(
            {Principal("alice"), Principal("alice", kind="service", scopes=frozenset({"x"}))},
            actor=Principal("bot", kind="service"),
        )
        assert len(repeated.subjects) == 2 and repeated.subject_names == ("alice",)
        assert (await storage.write(entries=[Entry(path=Path("/dup.txt"), content="ok")], authority=repeated)).success
        assert (await storage.delete(path=Path("/dup.txt"), authority=repeated)).success
        assert (await storage.restore(path=Path("/dup.txt"), authority=repeated)).success

        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            ver_subs = (await session.execute(select(tables.version_subjects.c.principal_id))).scalars().all()
            trash_subs = (
                await session.execute(
                    select(tables.trash_history.c.verb, tables.trash_history_subjects.c.principal_id)
                    .join(
                        tables.trash_history_subjects,
                        tables.trash_history_subjects.c.change_id == tables.trash_history.c.change_id,
                    )
                    .order_by(tables.trash_history.c.change_id)
                )
            ).all()
        assert ver_subs == ["alice"]
        assert [(row.verb, row.principal_id) for row in trash_subs] == [("delete", "alice"), ("restore", "alice")]
