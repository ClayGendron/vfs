"""The ranked verb through the router: one answering entry stands, several
merge through ``vfs.rerank`` — the fan-out depth, the order law, the
truncation record, the explanation, and the stage seam on the instance."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
import pytest_asyncio

from tests.support.base_doubles import NO_TOOLS, BindableStorage, CannedStorage, RecorderStorage
from tests.support.lantern_files import lantern_body
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Entry, SearchHit, SearchRegion
from vfs.paths import Path
from vfs.rerank import FANOUT_CAP, BM25Rerank, Candidate
from vfs.results import ErrorKind, Ranking
from vfs.storage import storage_ops
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

STATS = {"n_docs": 50, "avg_dl": 3.0, "terms": {"lease": {"df": 5, "idf": 0.0}}}


def _row(path: str, score: float, text: str | None = None) -> SearchHit:
    regions = () if text is None else (SearchRegion(start=1, end=1, content=text, score=score),)
    return SearchHit(path=Path(path), score=score, regions=regions)


def _mount(rows: list[SearchHit], **facts: Any) -> CannedStorage:
    return CannedStorage({"search": Ranking(ops=("search",), rows=rows, **facts)})


def _record_search(storage: InMemoryStorage, mount: str, asked: list[tuple[str, int, int]]) -> None:
    """Note each search *storage* serves: its mount, the limit it was asked for, and the regions it answered with."""
    real = storage.search

    async def noted(**kwargs: Any) -> Ranking:
        answer = await real(**kwargs)
        asked.append((mount, kwargs["limit"], sum(len(row.regions) for row in answer.rows)))
        return answer

    storage.search = noted


def _limits(storage: RecorderStorage) -> list[int]:
    return [kwargs["limit"] for op, kwargs in storage.calls if op == "search"]


def _roots(storage: RecorderStorage) -> list[list[str]]:
    """The roots each search call's scope carried, as the storage sees them."""
    return [[str(root) for root in kwargs["scope"].roots] for op, kwargs in storage.calls if op == "search"]


def _members(storage: RecorderStorage) -> list[tuple[str, ...]]:
    """The ``globs`` each search call carried: the roots admitted as their own exact paths."""
    return [kwargs["globs"] for op, kwargs in storage.calls if op == "search"]


def _legs(result: Ranking) -> dict[str, Any]:
    assert result.legs is not None
    return result.legs


def _paths(result: Ranking) -> list[str]:
    return [str(path) for path in result.paths]


async def _two_mounts(
    rerankers: tuple[Any, ...] | None = None, *, tool_vectors: bool = True
) -> tuple[AsyncVirtualFileSystem, CannedStorage, CannedStorage]:
    if rerankers is None:
        root = AsyncVirtualFileSystem(tool_vectors=tool_vectors)
    else:
        root = AsyncVirtualFileSystem(rerankers=rerankers, tool_vectors=tool_vectors)
    low = _mount(
        [_row("/l1", 0.2, "lease lease lease"), _row("/l2", 0.1, "nothing")], lexical_stats=STATS, legs={"m": 1}
    )
    high = _mount([_row("/h1", 0.9, "unrelated"), _row("/h2", 0.8, "a lease")], lexical_stats=STATS, legs={"m": 2})
    await root.add_mount(low, "/low")
    await root.add_mount(high, "/high")
    return root, low, high


# ---------------------------------------------------------------------------
# The merge
# ---------------------------------------------------------------------------


async def test_two_mounts_merge_by_the_query_not_by_their_own_scores() -> None:
    # The unscoped merge's answerers are pinned; a manual's vector would answer "lease" from /bin.
    root, low, high = await _two_mounts(tool_vectors=False)
    result = await root.search("lease", limit=3)
    assert result.success is True
    assert result.paths == ("/low/l1", "/high/h1", "/high/h2")
    assert result.rows[0].score == 1.0
    legs = _legs(result)
    assert legs["merge"]["mounts"] == ["/low", "/high"] and legs["merge"]["depth"] == 9
    assert legs["mounts"] == {"/low": {"m": 1}, "/high": {"m": 2}}
    assert _limits(low) == [9] and _limits(high) == [9]


async def test_the_law_holds_through_the_router() -> None:
    # /high said h1 > h2; the rerank prefers h2. h1 rides up beside it and
    # both stay in their mount's order.
    root, _low, _high = await _two_mounts()
    result = await root.search("lease", limit=4)
    paths = _paths(result)
    assert paths.index("/high/h1") < paths.index("/high/h2")
    assert paths.index("/low/l1") < paths.index("/low/l2")


async def test_one_answering_mount_stands_at_the_callers_limit() -> None:
    root = AsyncVirtualFileSystem()
    only = _mount([_row("/a", 0.9, "x"), _row("/b", 0.4, "y"), _row("/c", 0.1, "z")], legs={"lexical": {"hits": 3}})
    await root.add_mount(only, "/only")
    result = await root.search("x", limit=2)
    assert result.paths == ("/only/a", "/only/b")
    assert [o.score for o in result.rows] == [0.9, 0.4]
    assert _legs(result) == {"lexical": {"hits": 3}}
    # The root memory entry answers search too, so the fan-out asked for the depth.
    assert _limits(only) == [6]


async def test_a_mount_asked_alone_for_the_depth_answers_within_the_total() -> None:
    """Guards: a lone answer asked for the depth taken for one asked for the limit, and returned with three
    times the total: two mounts may answer, and the glob leaves one of them no path to be asked for."""
    unranked = BindableStorage(caps=storage_ops(BindableStorage()) - {"search"})
    root = AsyncVirtualFileSystem(storage=unranked)
    stores = {mount: InMemoryStorage() for mount in ("/x", "/y")}
    for mount, store in stores.items():
        entry = Entry(path=Path("/f1.md"), content=lantern_body(60_000))
        assert (await store.write(entries=[entry])).success is True
        assert (await store.rebuild()).success is True
        await root.add_mount(store, mount)
    asked: list[tuple[str, int, int]] = []
    for mount, store in stores.items():
        _record_search(store, mount, asked)
    found = await root.search("lantern", limit=2, globs=("/x/f1.md",))
    assert _paths(found) == ["/x/f1.md"]
    [(mount, limit, regions)] = asked
    assert (mount, limit) == ("/x", 6) and regions == 30  # every chunk of the file, more than the 12 of two files
    assert len(found.rows[0].regions) == 12
    await root.close()


async def test_a_scope_naming_one_mount_never_over_fetches_or_reranks() -> None:
    root, low, high = await _two_mounts()
    result = await root.search("lease", paths=("/high",), limit=2)
    assert result.paths == ("/high/h1", "/high/h2")
    assert [o.score for o in result.rows] == [0.9, 0.8]
    assert _limits(high) == [2] and _limits(low) == []


async def test_paths_across_mounts_merge_the_same_way() -> None:
    root, low, high = await _two_mounts()
    result = await root.search("lease", paths=("/low/l1", "/high/h2"), limit=3)
    assert result.paths == ("/low/l1", "/high/h1", "/high/h2")
    assert _limits(low) == [9] and _limits(high) == [9]
    assert "merge" in _legs(result)


async def test_a_mount_at_the_cap_leaves_a_truncation_warning() -> None:
    root = AsyncVirtualFileSystem()
    full = _mount([_row(f"/r{i}", 1.0 - i / 300, "lease") for i in range(FANOUT_CAP)])
    other = _mount([_row("/one", 0.5, "lease")])
    await root.add_mount(full, "/full")
    await root.add_mount(other, "/other")
    result = await root.search("lease", limit=100)
    assert result.success is True and len(result.rows) == 100
    [record] = [e for e in result.errors if e.kind is ErrorKind.truncated]
    assert record.data == {"mount": "/full", "cap": FANOUT_CAP}
    assert _limits(full) == [FANOUT_CAP]


async def test_a_dead_mount_among_answering_ones_is_loss_on_record() -> None:
    root = AsyncVirtualFileSystem()
    live = _mount([_row("/a", 0.5, "lease")])
    dead = CannedStorage({"search": Ranking(ops=("search",), errors=[])})
    dead.answers["search"] = Ranking.model_validate(
        {"ops": ["search"], "errors": [{"kind": "vfs.unavailable", "message": "down", "severity": "error"}]}
    )
    await root.add_mount(live, "/live")
    await root.add_mount(dead, "/dead")
    result = await root.search("lease", limit=5, globs_not=NO_TOOLS)
    assert result.success is True and result.paths == ("/live/a",)
    assert [e.kind for e in result.warnings] == [ErrorKind.unavailable]


# ---------------------------------------------------------------------------
# The stage seam
# ---------------------------------------------------------------------------


class _Reverse:
    """A stage that scores by the mount's reverse rank — the law must still hold."""

    async def rerank(self, query: str, candidates: list[Candidate], *, limit: int) -> list[Candidate]:
        return [c._replace(score=float(c.rank)) for c in candidates]

    def __repr__(self) -> str:
        return "_Reverse()"


async def test_stages_are_configured_on_the_instance_and_the_law_binds_them() -> None:
    root, _low, _high = await _two_mounts(rerankers=(BM25Rerank(), _Reverse()))
    result = await root.search("lease", limit=4, globs_not=NO_TOOLS)
    assert _legs(result)["merge"]["rerankers"] == ["BM25Rerank()", "_Reverse()"]
    paths = _paths(result)
    assert paths.index("/low/l1") < paths.index("/low/l2") and paths.index("/high/h1") < paths.index("/high/h2")


async def test_no_stages_means_the_mounts_scores_under_the_law() -> None:
    root, _low, _high = await _two_mounts(rerankers=())
    result = await root.search("lease", limit=4, globs_not=NO_TOOLS)
    assert result.paths == ("/high/h1", "/high/h2", "/low/l1", "/low/l2")


async def test_a_stage_that_is_not_one_is_refused_at_construction() -> None:
    with pytest.raises(TypeError, match="rerankers must implement rerank"):
        AsyncVirtualFileSystem(rerankers=(object(),))  # ty: ignore[invalid-argument-type]


async def test_a_stage_that_changes_the_row_set_is_an_error() -> None:
    class Dropper:
        async def rerank(self, query: str, candidates: list[Candidate], *, limit: int) -> list[Candidate]:
            return candidates[:1]

    root, _low, _high = await _two_mounts(rerankers=(Dropper(),))
    with pytest.raises(ValueError, match="reorders, never retrieves"):
        await root.search("lease", limit=4)


# ---------------------------------------------------------------------------
# Paths handed on and the file filters
# ---------------------------------------------------------------------------

MD_PATHS = ["/data/b.md", "/data/deep/c.md", "/y.md"]
# Each filter set over the two real mounts, and the sorted paths it keeps.
FILTERED = (
    ({"ext": ("md",)}, MD_PATHS),
    ({"ext": (".MD",)}, MD_PATHS),
    ({"ext_not": ("md",)}, ["/data/a.txt", "/x.txt"]),
    ({"globs": ("*.md",)}, MD_PATHS),
    ({"globs": ("*.{md,rst}",)}, MD_PATHS),
    ({"globs": ("/data/**",)}, ["/data/a.txt", "/data/b.md", "/data/deep/c.md"]),
    ({"globs": ("deep/*",)}, []),
    ({"globs_not": ("/data/**",)}, ["/x.txt", "/y.md"]),
    ({"globs": ("/data/**",), "ext_not": ("txt",)}, ["/data/b.md", "/data/deep/c.md"]),
)
HELD = ("/low/l1.md", "/low/l2.txt", "/high/h1.txt", "/high/h2.md")


def _no_search_calls(*storages: RecorderStorage) -> bool:
    return all(op != "search" for storage in storages for op, _kwargs in storage.calls)


async def _memory(files: dict[str, str], *, deleted: tuple[str, ...] = ()) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for path, content in files.items():
        assert (await fs.write(path=path, content=content, parents=True)).success is True
    for path in deleted:
        assert (await fs.delete(path)).success is True
    return fs


@pytest_asyncio.fixture
async def two_real_mounts() -> AsyncIterator[tuple[AsyncVirtualFileSystem, tuple[Path, ...]]]:
    """Two real mounts of five files, and the paths a first step found: every file."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/data")
    files = {
        "/x.txt": "alpha beta",
        "/y.md": "alpha gamma",
        "/data/a.txt": "alpha one",
        "/data/b.md": "alpha two alpha",
        "/data/deep/c.md": "alpha three",
    }
    for path, content in files.items():
        assert (await fs.write(path=path, content=content, parents=True)).success is True
    found = tuple(path for path in (await fs.glob("**/*", kind="file")).paths if not path.startswith("/bin/"))
    assert len(found) == 5
    yield fs, found
    await fs.close()


@pytest_asyncio.fixture
async def four_ranked() -> AsyncIterator[tuple[AsyncVirtualFileSystem, tuple[Path, ...]]]:
    """One mount of four files that rank in a known order, and the paths a first step found: every file."""
    fs = await _memory(
        {
            "/top.txt": "alpha alpha alpha alpha",
            "/next.txt": "alpha alpha alpha",
            "/third.md": "alpha" + " filler" * 5,
            "/fourth.md": "alpha" + " filler" * 8,
        }
    )
    yield fs, (await fs.glob("/*")).paths
    await fs.close()


@pytest.mark.parametrize(("filters", "expected"), FILTERED)
async def test_a_file_filter_keeps_only_the_files_it_admits(
    two_real_mounts: tuple[AsyncVirtualFileSystem, tuple[Path, ...]], filters: dict[str, Any], expected: list[str]
) -> None:
    fs, found = two_real_mounts
    result = await fs.search("alpha", paths=found, **filters)
    assert result.success is True and result.errors == []
    assert sorted(_paths(result)) == expected


@pytest.mark.parametrize("filters", [filters for filters, _expected in FILTERED] + [{"ext": ("rs",)}])
async def test_search_and_grep_keep_the_same_files_of_the_paths_handed_on(
    two_real_mounts: tuple[AsyncVirtualFileSystem, tuple[Path, ...]], filters: dict[str, Any]
) -> None:
    fs, found = two_real_mounts
    searched = await fs.search("alpha", paths=found, limit=50, **filters)
    grepped = await fs.grep("alpha", paths=found, **filters)
    assert set(searched.paths) == set(grepped.paths)


async def test_the_filter_runs_before_the_limit(four_ranked: tuple[AsyncVirtualFileSystem, tuple[Path, ...]]) -> None:
    fs, found = four_ranked
    assert (await fs.search("alpha", paths=found, limit=2)).paths == ("/top.txt", "/next.txt")
    filtered = await fs.search("alpha", paths=found, ext=("md",), limit=2)
    assert filtered.paths == ("/third.md", "/fourth.md")


async def test_a_filtered_call_answers_as_the_passing_paths_alone(
    four_ranked: tuple[AsyncVirtualFileSystem, tuple[Path, ...]],
) -> None:
    fs, found = four_ranked
    filtered = await fs.search("alpha", paths=found, ext=("md",), limit=2)
    alone = await fs.search("alpha", paths=tuple(path for path in found if path.endswith(".md")), limit=2)
    assert filtered.paths == alone.paths
    assert [row.score for row in filtered.rows] == [row.score for row in alone.rows]
    assert _legs(filtered) == _legs(alone)


async def test_paths_that_pass_the_globs_in_one_mount_still_ask_both_mounts_at_the_depth() -> None:
    """Guards: a mount left out because none of its roots passes the globs, when a root may be a directory
    with files beneath it that do; and a root that fails the globs searched as a file of its own."""
    root, low, high = await _two_mounts()
    result = await root.search("lease", paths=HELD, globs=("/low/**",), limit=3)
    assert _roots(low) == [["/l1.md", "/l2.txt"]] and _roots(high) == [["/h1.txt", "/h2.md"]]
    assert _members(low) == [("/l1.md", "/l2.txt")] and _members(high) == [()]
    assert _limits(low) == [9] and _limits(high) == [9]
    assert "merge" in _legs(result)


async def test_paths_in_two_mounts_merge_at_the_depth_and_the_filters_reach_each_storage() -> None:
    root, low, high = await _two_mounts()
    result = await root.search("lease", paths=HELD, ext=("md",), limit=3)
    assert _roots(low) == [["/l1.md", "/l2.txt"]] and _roots(high) == [["/h1.txt", "/h2.md"]]
    assert _limits(low) == [9] and _limits(high) == [9]
    assert "merge" in _legs(result)
    for storage in (low, high):
        [kwargs] = [kwargs for op, kwargs in storage.calls if op == "search"]
        assert kwargs["ext"] == ("md",)
        assert set(kwargs) == {"query", "limit", "columns", "globs", "globs_not", "ext", "ext_not", "scope"}


@pytest.mark.parametrize("channel", ["globs", "globs_not"])
async def test_a_glob_that_cannot_be_parsed_is_refused_once_in_the_verbs_own_name(channel: str) -> None:
    """Guards: a search refusal that names grep, or a bad glob refused by each mount and not once at the router."""
    root, low, high = await _two_mounts()
    bad: dict[str, Any] = {channel: ("{a",)}
    searched = await root.search("lease", paths=HELD, **bad)
    grepped = await root.grep("lease", paths=HELD, **bad)
    [error] = searched.errors
    [expected] = grepped.errors
    assert searched.success is False and error.kind is ErrorKind.invalid
    label = "search glob" if channel == "globs" else "glob exclusion"
    assert error.message == f"Invalid: {label} '{{a': unclosed '{{' — every brace group needs its '}}'"
    assert expected.message == error.message.replace("search glob", "grep glob")
    assert searched.ops == ("search",)
    assert low.calls == [] and high.calls == []


async def test_a_closed_kernel_is_unavailable_unless_a_glob_is_bad() -> None:
    root, _low, _high = await _two_mounts()
    await root.close()
    closed = await root.search("lease", paths=HELD, ext=("md",))
    assert [error.kind for error in closed.errors] == [ErrorKind.backend_unavailable]
    bad = await root.search("lease", paths=HELD, globs=("{a",))
    assert [error.kind for error in bad.errors] == [ErrorKind.invalid]


async def _with_mute() -> tuple[AsyncVirtualFileSystem, CannedStorage, CannedStorage, RecorderStorage]:
    root, low, high = await _two_mounts()
    mute = RecorderStorage(caps=frozenset({"read", "stat", "ls", "glob", "grep"}))
    await root.add_mount(mute, "/mute")
    return root, low, high, mute


async def test_a_path_in_a_mount_that_cannot_search_refuses_the_call() -> None:
    root, low, high, mute = await _with_mute()
    result = await root.search("lease", paths=(*HELD, "/mute/m.txt"), ext=("txt",))
    [error] = result.errors
    assert (error.kind, str(error.path)) == (ErrorKind.unsupported, "/mute")
    assert _no_search_calls(low, high, mute)


async def test_a_trash_path_handed_on_is_filtered_like_any_other() -> None:
    fs = await _memory({"/gone.md": "alpha trashed"}, deleted=("/gone.md",))
    held = ("/trash/gone.md",)
    plain = await fs.search("alpha", paths=held)
    assert len(plain.rows) == 1
    assert (await fs.search("alpha", paths=held, globs=("*.md",))).paths == plain.paths
    dropped = await fs.search("alpha", paths=held, globs_not=("*.md",))
    assert dropped.success is True and dropped.rows == ()
    await fs.close()


async def test_paths_on_both_sides_of_the_trash_view_are_refused_whatever_the_filter() -> None:
    """Guards: a filter read as dropping a root, so a call that names the trash view beside live paths is served."""
    fs = await _memory(
        {"/x.txt": "alpha beta", "/y.md": "alpha gamma", "/gone.md": "alpha trashed"}, deleted=("/gone.md",)
    )
    held = ("/trash/gone.md", "/x.txt", "/y.md")
    filters: tuple[dict[str, Any], ...] = ({}, {"globs_not": ("/trash/**",)})
    for chosen in filters:
        [error] = (await fs.search("alpha", paths=held, **chosen)).errors
        assert (error.kind, error.message) == (
            ErrorKind.invalid,
            "Invalid: a scope under '/trash' cannot mix with live paths",
        )
    await fs.close()


async def test_each_mounts_pending_binaries_are_reported_under_its_own_source() -> None:
    """Guards: one mount's pending count dropped by the merge, or two mounts' counts folded into one."""
    root = AsyncVirtualFileSystem()
    for mount, pending in (("/a", 1), ("/b", 2)):
        storage = InMemoryStorage()
        entries = [Entry(path=Path("/note.md"), content="a lease note")]
        entries += [Entry(path=Path(f"/p{n}.bin"), data=b"\x00\x01 opaque %d" % n) for n in range(pending)]
        assert (await storage.write(entries=entries)).success is True
        await root.add_mount(storage, mount)
    result = await root.search("lease", limit=5)
    assert result.success is True
    counts = sorted(
        (str(error.source), (error.data or {})["unrendered"])
        for error in result.errors
        if (error.data or {}).get("reason") == "pending_rendering"
    )
    assert counts == [("/a", 1), ("/b", 2)], result.errors
