"""The answer of a search: ranked hits, with how the ranking was made as fields of the answer."""

from __future__ import annotations

from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Path, Principal, Ranking, Rows, SearchHit
from vfs.results import ANSWERS, ErrorKind, classified, refused


def _hit(path: str, score: float) -> SearchHit:
    return SearchHit(path=Path(path), score=score)


# ---------------------------------------------------------------------------
# The fields of a ranking
# ---------------------------------------------------------------------------


def test_a_ranking_is_rows_of_search_hits_with_two_fields_of_its_own() -> None:
    """Breaks if how a ranking was made goes back to an untyped extra, or a ranking stops being rows."""
    assert ANSWERS["search"] is Ranking
    assert issubclass(Ranking, Rows) and Ranking.row_type() is SearchHit
    assert set(Ranking.model_fields) - set(Rows[SearchHit].model_fields) == {"legs", "lexical_stats"}
    empty = refused("search", classified(ErrorKind.invalid, detail="no query"))
    assert type(empty) is Ranking
    assert (empty.rows, empty.legs, empty.lexical_stats, empty.model_extra) == ((), None, None, {})


def test_a_ranking_keeps_its_fields_through_a_rebase_and_a_payload() -> None:
    """Breaks if a mount's prefix or the wire drops how the ranking was made, or moves it to an extra."""
    legs = {"lexical": {"hits": 1, "terms": ["alpha"]}, "vector": None}
    stats = {"n_docs": 2, "avg_dl": 3.5, "terms": {"alpha": {"df": 1, "idf": 0.69}}}
    ranked = Ranking(ops=("search",), rows=(_hit("/a.md", 0.5),), legs=legs, lexical_stats=stats)
    mounted = ranked.with_mount("/m")
    assert type(mounted) is Ranking
    assert (mounted.paths, mounted.legs, mounted.lexical_stats) == ((Path("/m/a.md"),), legs, stats)
    payload = ranked.to_payload()
    assert (payload["legs"], payload["lexical_stats"]) == (legs, stats)
    back = Ranking.from_payload(payload, strict=True)
    assert back == ranked
    assert back.model_extra == {}


def test_what_joins_rankings_carries_neither_field() -> None:
    """Breaks if a merge or a combination claims the legs of one of the searches it joined."""
    first = Ranking(ops=("search",), rows=(_hit("/a.md", 0.5),), legs={"fused": "client"}, lexical_stats={"n_docs": 1})
    second = Ranking(ops=("search",), rows=(_hit("/b.md", 0.4),), legs={"fused": "client"}, lexical_stats={"n_docs": 3})
    merged = Ranking.merge([first, second])
    assert type(merged) is Ranking
    assert (merged.paths, merged.legs, merged.lexical_stats) == ((Path("/a.md"), Path("/b.md")), None, None)
    assert type(first | second) is Rows[SearchHit]


# ---------------------------------------------------------------------------
# A search over several mounts
# ---------------------------------------------------------------------------


async def test_a_merge_of_two_mounts_reads_legs_and_statistics_from_fields() -> None:
    """Breaks if the router's merge reads or writes how a ranking was made anywhere but the two fields."""
    root, mounted = InMemoryStorage(), InMemoryStorage()
    # The merge's answerers are pinned; a manual's vector would add /bin to them at a later search.
    fs = AsyncVirtualFileSystem(storage=root, tool_vectors=False)
    await fs.add_mount(mounted, "/m", parents=True)
    assert (await fs.write(path="/a.md", content="alpha beta\n")).success
    assert (await fs.write(path="/m/b.md", content="alpha gamma\n")).success
    # An index pass gives each mount the statistics the merge sums.
    assert (await root.rebuild()).success and (await mounted.rebuild()).success
    one = await fs.search("alpha", paths=("/m",))
    assert type(one) is Ranking and one.model_extra == {}
    assert one.legs is not None and {"lexical", "vector", "fusion"} <= set(one.legs)
    both = await fs.search("alpha")
    assert type(both) is Ranking and both.model_extra == {}
    assert set(both.paths) == {Path("/a.md"), Path("/m/b.md")}
    assert both.legs is not None and set(both.legs) == {"merge", "mounts"}
    assert set(both.legs["mounts"]) == {"/", "/m"}
    assert all({"lexical", "vector", "fusion"} <= set(legs) for legs in both.legs["mounts"].values())
    assert both.legs["merge"]["statistics"] == "corpus-wide"
    assert all(type(row) is SearchHit and row.regions for row in both.rows)


async def test_a_merge_for_a_partial_caller_sums_statistics_the_caller_is_never_sent() -> None:
    """Breaks if the merge stops reading the mounts' statistics for a caller the storages send none.

    bob reads one folder of each mount. Each storage sends him no ``lexical_stats`` when he calls it, yet the
    merge of his search still scores every row under the mounts' summed statistics, and the file system's
    answer, the one that leaves the process, holds none.
    """
    root, mounted = InMemoryStorage(), InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(mounted, "/m", parents=True)
    bob = Authority.of(Principal("bob"))
    for path, body in (("/a/x.md", "alpha beta\n"), ("/h/y.md", "alpha\n"), ("/m/a/z.md", "alpha gamma\n")):
        assert (await fs.write(path=path, content=body, parents=True)).success
    for storage, granted in ((root, "/a"), (mounted, "/a")):
        assert (await storage.set_posture(path=Path("/"), posture="none")).success
        assert (await storage.grant(path=Path(granted), principal="bob", level="read")).success
        assert (await storage.rebuild()).success
    direct = await mounted.search(query="alpha", authority=bob)
    assert direct.success and direct.rows and direct.lexical_stats is None
    both = await fs.search("alpha", authority=bob)
    assert both.success and set(both.paths) == {Path("/a/x.md"), Path("/m/a/z.md")}, both.errors
    assert both.legs is not None and both.legs["merge"]["statistics"] == "corpus-wide"
    assert both.lexical_stats is None
    one = await fs.search("alpha", paths=("/m",), authority=bob)
    assert one.success and one.paths == (Path("/m/a/z.md"),) and one.lexical_stats is None
