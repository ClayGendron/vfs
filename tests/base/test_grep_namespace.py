"""Namespace-coordinate grep over real storages — the placement-invariance law.

Grep's analog of the glob namespace battery: the same logical tree
answers the same call identically whether a subtree is plain
directories or a mount, with scoping and the glob channels crossing the
seam as composed pattern text.
"""

from __future__ import annotations

import asyncio
import pathlib
from typing import TYPE_CHECKING, Any

import pytest
import pytest_asyncio

from tests.support.base_doubles import NO_TOOLS, RecorderStorage
from tests.support.scope_worlds import (
    DIRECTORIES,
    NESTED_HOST,
    POSTURE_DIRECTORIES,
    TRASH_ROOTS,
    ShapeCall,
    ShapeWorlds,
    build_world_files,
    open_worlds,
)
from tests.support.shared_builds import build_once, shared_directory
from vfs import base as base_module
from vfs import chain as chain_module
from vfs import fanout as fanout_module
from vfs.base import AsyncVirtualFileSystem
from vfs.deadline import Deadline
from vfs.models import GrepHit
from vfs.offload import offload_pool
from vfs.params import INT_CEILING
from vfs.pattern_matching import glob as glob_module
from vfs.results import ErrorKind, Rows
from vfs.results.kinds import Severity
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

# The demo tree: needle sits at every level; decoy never matches.
TREE = (("/notes.txt", "needle root"), ("/data/a.txt", "needle a"), ("/data/deep/b.py", "needle b"))


async def _plain_world() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for path, content in TREE:
        await fs.write(path=path, content=content, parents=True)
    return fs


async def _mounted_world() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.write(path="/notes.txt", content="needle root")
    await fs.add_mount(InMemoryStorage(), "/data")
    await fs.write(path="/data/a.txt", content="needle a")
    await fs.write(path="/data/deep/b.py", content="needle b", parents=True)
    return fs


INVARIANCE_BATTERY: tuple[dict[str, Any], ...] = (
    {},  # unscoped, unfiltered
    {"paths": ("/data",)},  # scope root at the mount point
    {"paths": ("/data/deep",)},  # scope root inside the mount
    {"paths": ("/data/a.txt", "/notes.txt")},  # file operands
    {"globs": ("*.txt",)},  # name-arm filter
    {"globs": ("/data/**",)},  # path-arm filter across the seam
    {"paths": ("/data",), "globs": ("*.py",)},  # scope with filter
    {"globs_not": ("*.py",)},  # exclusion channel
    {"paths": ("/data",), "globs_not": ("deep/**",)},  # composed exclusion
)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def plain_world() -> AsyncIterator[AsyncVirtualFileSystem]:
    """The plain world once per module; the invariance battery only reads it."""
    fs = await _plain_world()
    yield fs
    await fs.close()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def mounted_world() -> AsyncIterator[AsyncVirtualFileSystem]:
    """The mounted world once per module; the invariance battery only reads it."""
    fs = await _mounted_world()
    yield fs
    await fs.close()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.parametrize("kwargs", INVARIANCE_BATTERY)
async def test_mount_placement_is_invisible_to_grep(
    kwargs: dict[str, Any], plain_world: AsyncVirtualFileSystem, mounted_world: AsyncVirtualFileSystem
) -> None:
    plain = await plain_world.grep("needle", **kwargs)
    mounted = await mounted_world.grep("needle", **kwargs)
    assert plain.success is True and mounted.success is True
    assert sorted(plain.paths) == sorted(mounted.paths)


async def test_a_scoped_call_carries_only_its_own_op_and_renders_natively() -> None:
    # The scope-root probe is a stat on the router's behalf, not a verb of
    # its own: a scoped grep still says ``grep`` and prints rg-style lines.
    fs = await _mounted_world()
    scoped = await fs.grep("needle", paths=("/data",))
    assert scoped.ops == ("grep",) and scoped.op == "grep"
    assert scoped.to_str() == "/data/a.txt:1:needle a\n/data/deep/b.py:1:needle b"
    found = await fs.glob("**/*.txt", paths=("/data",))
    assert found.ops == ("glob",) and found.to_str() == "/data/a.txt"
    await fs.close()


async def test_scoped_grep_reaches_across_the_seam() -> None:
    fs = await _mounted_world()
    result = await fs.grep("needle", paths=("/data",))
    assert sorted(result.paths) == ["/data/a.txt", "/data/deep/b.py"]


async def test_a_file_operand_is_grepped_itself() -> None:
    # find parity: the operand's own content joins the scan; a glob
    # filter the operand fails drops it as clean success.
    fs = await _mounted_world()
    hit = await fs.grep("needle", paths=("/data/a.txt",))
    assert hit.paths == ("/data/a.txt",)
    miss = await fs.grep("needle", paths=("/data/a.txt",), globs=("*.py",))
    assert miss.success is True and miss.paths == ()


async def test_missing_roots_stay_loud_per_root_assertions() -> None:
    fs = await _mounted_world()
    result = await fs.grep("needle", paths=("/data", "/data/nope"))
    assert result.success is False
    assert [(e.kind, e.path) for e in result.failures] == [(ErrorKind.not_found, "/data/nope")]
    assert sorted(result.paths) == ["/data/a.txt", "/data/deep/b.py"]


async def test_root_order_does_not_change_the_answer() -> None:
    fs = await _mounted_world()
    forward = await fs.grep("needle", paths=("/data", "/missing"))
    reverse = await fs.grep("needle", paths=("/missing", "/data"))
    assert sorted(forward.paths) == sorted(reverse.paths)
    assert forward.success is False and reverse.success is False
    assert [(e.kind, e.path) for e in forward.failures] == [(e.kind, e.path) for e in reverse.failures]


async def test_metachar_roots_scope_grep_to_their_own_subtree() -> None:
    # Roots are paths, never glob syntax — including the find-operand
    # rule, where the root's own path rides the batch as a literal.
    for fs in (await _plain_world(), await _mounted_world()):
        await fs.write(path="/data/[x]/n.txt", content="needle bracket", parents=True)
        await fs.write(path="/data/x/n.txt", content="needle sibling", parents=True)
        scoped = await fs.grep("needle", paths=("/data/[x]",))
        assert scoped.success is True
        assert scoped.paths == ("/data/[x]/n.txt",)
        operand = await fs.grep("needle", paths=("/data/[x]/n.txt",))
        assert operand.paths == ("/data/[x]/n.txt",)


async def test_defective_globs_refuse_before_any_dispatch() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    channels: tuple[dict[str, Any], ...] = ({"globs": ("a**b",)}, {"globs_not": ("x/",)})
    for channel in channels:
        result = await fs.grep("needle", **channel)
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.invalid


async def test_unscoped_glob_channels_cross_the_seam_composed() -> None:
    # Name-arm filters broadcast verbatim; path-arm filters residuate
    # into entry coordinates; exclusions ride the same composition.
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    recorder = RecorderStorage()
    await fs.add_mount(recorder, "/m")
    await fs.grep("needle", globs=("*.py", "/m/src/**"), globs_not=("*.log",))
    [(op, kwargs)] = recorder.calls
    assert op == "grep"
    assert kwargs["globs"] == ("*.py", "/src/**")
    assert kwargs["globs_not"] == ("*.log",)
    assert "paths" not in kwargs


async def test_a_dead_admission_set_is_routing_not_a_skip() -> None:
    # The path-arm glob cannot reach /m: the entry is simply not
    # dispatched, with no record minted — dead residuals are routing.
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    recorder = RecorderStorage()
    await fs.add_mount(recorder, "/m")
    result = await fs.grep("needle", globs=("/elsewhere/**",))
    assert result.success is True
    assert recorder.calls == []
    assert result.errors == []


async def test_ten_thousand_roots_stay_two_calls() -> None:
    """The ETL scale row: contract-scale root batches reach storage as
    exactly one grep call and one probe call — every root contributes
    its literal to the entry-wide globs, and rides the scope beside
    the one arm."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    data = RecorderStorage()
    await fs.add_mount(data, "/data")
    await fs.grep("needle", paths=tuple(f"/data/part{i:05}" for i in range(10_000)))
    assert [op for op, _ in data.calls] == ["stat", "grep"]
    [grep_call] = [kw for op, kw in data.calls if op == "grep"]
    assert len(grep_call["globs"]) == 10_000
    assert all("*" not in glob for glob in grep_call["globs"])
    scope = grep_call["scope"]
    assert len(scope.roots) == 10_000
    assert scope.arms == ("**",)
    [probe] = [kw for op, kw in data.calls if op == "stat"]
    assert len(probe["paths"]) == 10_000


async def test_ten_thousand_search_roots_stay_two_calls() -> None:
    """Guards: a search over a contract-scale hand-off that fails, calls its storage once per path, or drops roots.

    The same route as grep's: one probe of every root and one search, each root a literal beside the one arm.
    """
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    data = RecorderStorage()
    await fs.add_mount(data, "/data")
    handed = tuple(f"/data/part{i:05}" for i in range(10_000))
    result = await fs.search("needle", paths=handed)
    assert result.success is True, result.errors
    assert [op for op, _ in data.calls] == ["stat", "search"]
    [search_call] = [kw for op, kw in data.calls if op == "search"]
    assert len(search_call["globs"]) == 10_000
    assert all("*" not in glob for glob in search_call["globs"])
    scope = search_call["scope"]
    assert len(scope.roots) == 10_000
    assert scope.arms == ("**",)
    [probe] = [kw for op, kw in data.calls if op == "stat"]
    assert len(probe["paths"]) == 10_000
    await fs.close()


async def test_capability_skips_survive_only_where_the_globs_reach() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(RecorderStorage(caps=frozenset({"read"})), "/thin")
    reached = await fs.grep("needle")
    assert [e.path for e in reached.errors] == ["/thin"]
    unreached = await fs.grep("needle", globs=("/elsewhere/**",))
    assert unreached.errors == []


# ----------------------------------------------------------------------
# The integer channels — the shared ceiling, and context wider than a file
# ----------------------------------------------------------------------


async def test_int_channels_refuse_past_the_shared_ceiling() -> None:
    # The former raw-OverflowError shape: a router-admitted value the
    # FFI seam could not carry. Over-max now refuses typed invalid.
    fs = await _plain_world()
    over = await fs.grep("needle", before_context=2**32)
    assert over.success is False
    assert over.errors[0].kind is ErrorKind.invalid
    assert "before_context" in over.errors[0].message
    huge_count = await fs.grep("needle", max_count=2**64)
    assert huge_count.success is False
    assert huge_count.errors[0].kind is ErrorKind.invalid


async def test_the_ceiling_itself_is_served_on_the_live_engine() -> None:
    # The declared maximum is a lawful value: it must cross the engine
    # seam and answer, not refuse at one and overflow at the other.
    fs = await _plain_world()
    result = await fs.grep(
        "needle",
        before_context=INT_CEILING,
        after_context=INT_CEILING,
        max_count=INT_CEILING,
        globs_not=NO_TOOLS,
    )
    assert result.success is True
    assert sorted(result.paths) == ["/data/a.txt", "/data/deep/b.py", "/notes.txt"]


async def test_wide_context_returns_each_line_once() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    body = "x\n" * 2_000
    await fs.write(path="/w.txt", content=body)
    result = await fs.grep("x", paths=("/w.txt",), before_context=2_000, after_context=2_000, allow_scan=True)
    [row] = result.rows
    assert row.lines is not None and len(row.lines) == 2_000
    assert sum(len(line.content) for line in row.lines) <= len(body)
    await fs.close()


# ----------------------------------------------------------------------
# Off the loop: the router's glob judging runs on its pool
# ----------------------------------------------------------------------


def _spy_judges(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The executor each router judge hop ran on."""
    executors: list[Any] = []
    real = chain_module.judge_rows

    async def spied(executor: Any, gates: Any, rows: Any, *, deadline: Deadline) -> Any:
        executors.append(executor)
        return await real(executor, gates, rows, deadline=deadline)

    monkeypatch.setattr(chain_module, "judge_rows", spied)
    monkeypatch.setattr(base_module, "judge_rows", spied)
    return executors


async def test_grep_root_admissions_judge_once_per_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: the admissions compiled and matched once per root per glob per entry.

    The non-path sets are the router's one for the root admissions and one
    per entry for its scope's name arm, which storage builds once per call.
    """
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for mount in ("/a", "/b"):
        await fs.add_mount(InMemoryStorage(), mount)
    roots = [f"/{mount}/f{i:02}.txt" for mount in "ab" for i in range(10)]
    for root in roots:
        assert (await fs.write(path=root, content="needle")).success is True
    executors = _spy_judges(monkeypatch)
    built: list[list[Any]] = []
    real = glob_module.glob_set

    def spied(programs: list[Any], groups: Any, *, budget: float | None, fold: bool = False) -> Any:
        built.append(programs)
        return real(programs, groups, budget=budget, fold=fold)

    monkeypatch.setattr(glob_module, "glob_set", spied)
    result = await fs.grep("needle", paths=tuple(roots), globs=("*.txt",))
    assert sorted(str(o.path) for o in result.rows) == sorted(roots)
    assert len(executors) == 1 and executors[0] is offload_pool()
    router_sets = [programs for programs in built if not any(by_path for _atoms, by_path in programs)]
    assert [len(programs) for programs in router_sets] == [1, 1, 1]
    await fs.close()


_SCOPED_GUIDANCE = "Truncated: at the wall-time budget; narrow the patterns, or scope with fewer paths"


async def _two_file_roots() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for path in ("/docs/a.md", "/docs/b.txt"):
        assert (await fs.write(path=path, content="needle", parents=True)).success is True
    return fs


async def test_an_unfinished_root_admission_hop_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: the admissions' wall record dropped when its hop did not finish."""

    async def unfinished(executor: Any, gates: Any, rows: Any, *, deadline: Deadline) -> Any:
        return [1] * len(rows), False

    monkeypatch.setattr(base_module, "judge_rows", unfinished)
    fs = await _two_file_roots()
    result = await fs.grep("needle", paths=("/docs/a.md", "/docs/b.txt"), globs=("*.txt",))
    walls = [error for error in result.errors if error.kind is ErrorKind.truncated]
    assert [(e.severity, e.message) for e in walls] == [(Severity.warning, _SCOPED_GUIDANCE)]
    await fs.close()


async def test_a_root_never_judged_is_never_admitted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: an unjudged root admitted as a literal member, serving a path the caller's globs exclude."""

    async def unjudged(executor: Any, gates: Any, rows: Any, *, deadline: Deadline) -> Any:
        return [None] * len(rows), False

    monkeypatch.setattr(base_module, "judge_rows", unjudged)
    fs = await _two_file_roots()
    result = await fs.grep("needle", paths=("/docs/a.md", "/docs/b.txt"), globs=("*.txt",))
    assert result.rows == ()
    [error] = result.errors
    assert (error.kind, error.severity, error.message) == (ErrorKind.truncated, Severity.warning, _SCOPED_GUIDANCE)
    await fs.close()


async def test_a_planning_stop_keeps_every_undecided_skip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: a stopped walk dropping the coverage records of the skips it never decided."""
    monkeypatch.setattr(base_module, "WALL_TIME_BUDGET", -1.0)
    monkeypatch.setattr(fanout_module, "WALL_TIME_BUDGET", -1.0)
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(RecorderStorage(caps=frozenset({"read", "stat"})), "/thin")
    result = await fs.grep("needle", paths=("/",))
    by_kind = sorted((e.kind, e.severity, str(e.path) if e.path else None) for e in result.errors)
    assert by_kind == sorted(
        [(ErrorKind.truncated, Severity.warning, None), (ErrorKind.unsupported, Severity.info, "/thin")]
    )
    await fs.close()


# ----------------------------------------------------------------------
# Both prefilters — the composed plan against the scope fan, one answer
# ----------------------------------------------------------------------

SCOPED_GREP_CALLS = (
    ShapeCall("plain", "grep", "needle", DIRECTORIES),
    ShapeCall("globs", "grep", "needle", DIRECTORIES, options=(("globs", ("*.py",)),)),
    ShapeCall("exclusion", "grep", "needle", DIRECTORIES, options=(("globs_not", ("*.md",)),)),
    ShapeCall("nested-mount", "grep", "needle", (NESTED_HOST, *DIRECTORIES[1:])),
    ShapeCall("whole-side-root", "grep", "needle", ("/m", *DIRECTORIES)),
    ShapeCall("trash-view", "grep", "needle", TRASH_ROOTS),
    ShapeCall("files-mode", "grep", "needle", DIRECTORIES, options=(("output_mode", "files"),)),
    ShapeCall("nested-roots", "grep", "needle", tuple(p for d in DIRECTORIES[:125] for p in (d, f"{d}/src"))),
    ShapeCall("anonymous-private-roots", "grep", "needle", POSTURE_DIRECTORIES, world="private_roots"),
    ShapeCall("anonymous-private-src", "grep", "needle", POSTURE_DIRECTORIES, world="private_src"),
    ShapeCall(
        "anonymous-path-arm-private-src",
        "grep",
        "needle",
        POSTURE_DIRECTORIES,
        world="private_src",
        options=(("globs", ("src/**",)),),
    ),
    ShapeCall(
        "anonymous-path-arm-private-roots",
        "grep",
        "needle",
        POSTURE_DIRECTORIES,
        world="private_roots",
        options=(("globs", ("src/**",)),),
    ),
)


# The calls the anonymous posture gate refuses whole, before any prefilter is chosen.
_REFUSED_WHOLE = frozenset({"anonymous-private-roots", "anonymous-private-src", "anonymous-path-arm-private-src"})


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def shape_worlds(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[ShapeWorlds]:
    """The both-prefilters worlds, built once per session, opened from copies per module; the rows only read them."""
    shared = shared_directory(tmp_path_factory)
    source = await asyncio.to_thread(build_once, shared, "scope-worlds", build_world_files)
    worlds = await open_worlds(pathlib.Path(source), tmp_path_factory.mktemp("shape-worlds"))
    yield worlds
    for fs in worlds:
        await fs.close()


@pytest.mark.slow
@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.parametrize("call", SCOPED_GREP_CALLS, ids=[call.name for call in SCOPED_GREP_CALLS])
async def test_both_prefilters_answer_alike(
    call: ShapeCall, shape_worlds: ShapeWorlds, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: any row, refusal or record that differs between prefiltering a scope
    with its root clauses and with its roots composed under its arms, or a side
    that takes the other plan than the limit names."""
    answers: list[Rows[GrepHit]] = []
    plans: list[set[bool]] = []
    real = reads_module.AdmittedScope.composed
    for limit in (0, 10**9):
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", limit)
        taken: set[bool] = set()

        def spied(self: Any, *, trashed: bool, taken: set[bool] = taken) -> Any:
            answer = real(self, trashed=trashed)
            if self.roots(trashed=trashed):
                taken.add(answer is not None)
            return answer

        monkeypatch.setattr(reads_module.AdmittedScope, "composed", spied)
        answers.append(await call.run(shape_worlds))
        plans.append(taken)
    fan, composed = answers
    assert plans == ([set(), set()] if call.name in _REFUSED_WHOLE else [{False}, {True}])
    assert fan.rows == composed.rows
    assert fan.errors == composed.errors
    assert composed.rows or composed.errors
    assert not any(error.kind is ErrorKind.truncated for error in composed.errors)
