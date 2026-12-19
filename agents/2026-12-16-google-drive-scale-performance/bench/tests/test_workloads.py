"""The workloads as data: the default-call front calls ``traverse`` as an agent does when it names nothing."""

from __future__ import annotations

import asyncio
import itertools
import shutil
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from sqlalchemy import distinct, func, select

from vfs import Authority, Entry, Path, Principal

from .. import shapes
from ..corpus import open_storage
from ..gate import GROUP_RUNG, SCATTER_RUNG, rung_label
from ..workloads import AFTER_MARK, FRONTS, PASS_FILES, authority

if TYPE_CHECKING:
    import pathlib

    from vfs.storage.backends.database import DatabaseStorage


class _Recorder:
    """A storage that records the keyword arguments of each ``traverse`` call."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def traverse(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)


def _manifest() -> Any:
    seeds = {"gdrive_250": ["/users/u0002/own.c", "/shared/a.c", "/shared/b.c"]}
    return SimpleNamespace(traverse_seeds=seeds, shapes={"reader": shapes.READER})


def test_the_default_front_names_no_depth_and_no_limit() -> None:
    workloads = FRONTS["default"].workloads(_manifest())
    recorder = _Recorder()
    for workload in workloads:
        asyncio.run(workload.call(recorder))  # ty: ignore[invalid-argument-type]
    assert {frozenset(call) for call in recorder.calls} == {frozenset({"method", "path", "authority"})}


def test_the_default_front_walks_each_direction_from_a_leaf_a_star_and_the_hub() -> None:
    workloads = FRONTS["default"].workloads(_manifest())
    recorder = _Recorder()
    for workload in workloads:
        asyncio.run(workload.call(recorder))  # ty: ignore[invalid-argument-type]
    seen = {(call["method"], str(call["path"]), call["authority"]) for call in recorder.calls}
    nodes = (shapes.narrow_file(0), f"{shapes.GRAPH}/star.md", f"{shapes.GRAPH}/hub.md")
    for method in ("outbound", "inbound", "neighborhood"):
        for node in nodes:
            assert (method, node, authority("system")) in seen
        assert (method, f"{shapes.GRAPH}/hub.md", Authority.of(Principal(shapes.READER))) in seen
        assert (method, "/users/u0002/own.c", authority("gdrive_250")) in seen
    assert len({workload.name for workload in workloads}) == len(workloads) == 17


def test_the_default_front_walks_both_ways_from_a_neighbour_of_the_hub() -> None:
    workloads = FRONTS["default"].workloads(_manifest())
    recorder = _Recorder()
    for workload in workloads:
        asyncio.run(workload.call(recorder))  # ty: ignore[invalid-argument-type]
    seen = {(call["method"], str(call["path"]), call["authority"]) for call in recorder.calls}
    for who in (authority("system"), Authority.of(Principal(shapes.READER))):
        assert ("neighborhood", shapes.wide_file(0), who) in seen
    names = {workload.name for workload in workloads}
    assert {"default_neighborhood_hub_neighbour_system", "default_neighborhood_hub_neighbour_reader"} <= names


# ---------------------------------------------------------------------------
# The searches after a day's writes, on a miniature corpus on SQLite
# ---------------------------------------------------------------------------

AFTER_FRONTS = (
    "aftersearch_0",
    "aftersearch_overwrite_1000",
    "aftersearch_move_1000",
    "aftersearch_passes_1",
    "aftersearch_passes_32",
)
TEAM_FILES = 1_100


def _after_manifest() -> Any:
    rungs = {
        rung_label(n): {"principal": shapes.rung_principal(rung_label(n)), "first": shapes.common_file(0)}
        for n in (1, 1_000)
    }
    return SimpleNamespace(shapes={"rungs": rungs})


async def _miniature(path: pathlib.Path) -> None:
    """Team files no ladder caller sees, the ladder's common files, and the two rungs' grants, indexed."""
    storage = open_storage("sqlite", sqlite_path=path)
    system = Authority.system()
    try:
        entries = [
            Entry(path=Path(f"/teams/team-{i % 10:03d}/src/f{i:04d}.c"), content=f"int teamword{i:04d} = {i};\n")
            for i in range(TEAM_FILES)
        ]
        entries += [
            Entry(path=Path(shapes.common_file(k)), content=f"common {k}\n{shapes.COMMON_WORDS}\n") for k in range(3)
        ]
        entries += [Entry(path=Path(shapes.ladder_file(i)), content=f"ladder {i}\n") for i in range(20)]
        assert (await storage.write(entries=entries, parents=True, authority=system)).success
        for rung, held in (
            (rung_label(1), [shapes.COMMON]),
            (rung_label(1_000), [shapes.ladder_file(3), shapes.COMMON]),
        ):
            for prefix in held:
                granted = await storage.grant(
                    path=Path(prefix), principal=shapes.rung_principal(rung), level="read", authority=system
                )
                assert granted.success, granted.errors
        assert (await storage.rebuild()).success
    finally:
        await storage.close()


async def _run_front(name: str, path: pathlib.Path) -> tuple[dict[str, list[str]], pathlib.Path]:
    """Each workload's answered paths on a copy of the miniature after the front's setup, and the copy."""
    plan = FRONTS[name]
    copy = path.with_name(f"{name}.db")
    shutil.copy(path, copy)
    storage = open_storage("sqlite", sqlite_path=copy)
    lexical = open_storage("sqlite", sqlite_path=copy, embed_dim=None)
    try:
        assert plan.setup is not None and plan.setup_embedder
        await plan.setup(storage)
        answers = {}
        for workload in plan.workloads(_after_manifest()):
            found = await workload.call(storage if workload.embedder else lexical)
            assert found.success, (workload.name, found.errors)
            answers[workload.name.removeprefix(f"{name}_")] = [str(row.path) for row in found.rows]
    finally:
        await lexical.close()
        await storage.close()
    return answers, copy


def test_each_front_after_writes_answers_its_searches_the_same_and_rewrites_or_moves_1000_hidden_files(
    tmp_path: pathlib.Path,
) -> None:
    async def scenario() -> None:
        await _miniature(tmp_path / "mini.db")
        system = Authority.system()
        before = await _team_files(tmp_path / "mini.db")
        answers = {}
        for name in AFTER_FRONTS:
            answers[name], copy = await _run_front(name, tmp_path / "mini.db")
            storage = open_storage("sqlite", sqlite_path=copy, embed_dim=None)
            try:
                after = {str(row.path): row.content for row in (await _read_all(storage, system)).rows}
                found = await storage.search(query=AFTER_MARK, limit=5, authority=system)
                rewritten = {p for p, body in after.items() if body != before.get(p)}
                # The partial pass ran: the index answers a moved file's own word at its new path.
                word = min(rewritten or before).removesuffix(".c")[-4:]
                hit = await storage.search(query=f"teamword{word}", limit=5, authority=system)
            finally:
                await storage.close()
            assert [str(row.path) for row in hit.rows] == [min(rewritten or before)], name
            if name == "aftersearch_0":
                assert after == before and not found.rows
            elif name == "aftersearch_overwrite_1000":
                assert set(after) == set(before) and len(rewritten) == 1_000
                assert all(after[p].endswith(before[p]) for p in rewritten) and len(found.rows) == 5
            elif name.startswith("aftersearch_passes_"):
                passes = int(name.rsplit("_", 1)[1])
                assert set(after) == set(before) and len(rewritten) == passes * PASS_FILES
                assert await _epochs(copy) == 1 + passes
            else:
                gone, new = set(before) - set(after), set(after) - set(before)
                assert len(gone) == len(new) == 1_000 and rewritten == new
                assert {p.rsplit("/", 1)[0] for p in gone} == {p.rsplit("/", 1)[0] for p in new}
                assert sorted(before[p] for p in gone) == sorted(after[p] for p in new)
        searches = {f"{search}_{rung}" for search in ("lexical", "vector", "hybrid") for rung in ("g00001", "g01000")}
        for name in AFTER_FRONTS:
            assert set(answers[name]) == searches, name
            assert answers[name] == answers["aftersearch_0"], name
        assert all(paths for key, paths in answers["aftersearch_0"].items() if not key.startswith("vector"))

    asyncio.run(scenario())


def test_the_scattered_rung_holds_5000_grants_no_two_of_them_adjacent_in_path_order() -> None:
    paths = shapes.rung_paths(SCATTER_RUNG)
    assert len(paths) == len(set(paths)) == 5_000 and paths[-1] == shapes.COMMON
    ladder = sorted(shapes.ladder_file(i) for i in range(shapes.LADDER_FILES))
    held = sorted(ladder.index(p) for p in paths[:-1])
    assert all(later - earlier > 1 for earlier, later in itertools.pairwise(held))
    assert SCATTER_RUNG in shapes.all_rungs() and shapes.all_rungs()[-1] == GROUP_RUNG


def test_the_ladder_front_measures_every_read_verb_by_the_scattered_rung() -> None:
    rungs = {SCATTER_RUNG: {"principal": shapes.rung_principal(SCATTER_RUNG), "first": shapes.common_file(0)}}
    manifest: Any = SimpleNamespace(shapes={"rungs": rungs})
    names = {workload.name for workload in FRONTS["ladder"].workloads(manifest)}
    assert {"ladder_search_lexical_scatter5000_warm", "ladder_search_vector_scatter5000_cold"} <= names
    assert len(names) == 16


async def _epochs(path: pathlib.Path) -> int:
    storage = open_storage("sqlite", sqlite_path=path, embed_dim=None)
    ranges = storage._host.tables.lex_entry_ranges
    try:
        async with storage._host.session_factory() as session:
            return (await session.execute(select(func.count(distinct(ranges.c.epoch))))).scalar_one()
    finally:
        await storage.close()


async def _team_files(path: pathlib.Path) -> dict[str, str]:
    storage = open_storage("sqlite", sqlite_path=path, embed_dim=None)
    try:
        return {str(row.path): row.content for row in (await _read_all(storage, Authority.system())).rows}
    finally:
        await storage.close()


async def _read_all(storage: DatabaseStorage, who: Authority) -> Any:
    listed = await storage.glob(patterns=("/teams/**",), kind="file", authority=who)
    return await storage.read(paths=[row.path for row in listed.rows], authority=who)
