"""The rows of an answer: an entry row, a change, an edge change, and which verb answers with which."""

from __future__ import annotations

from typing import Any

import pytest

from vfs import (
    AsyncVirtualFileSystem,
    Change,
    EdgeChange,
    EntryRow,
    GrepHit,
    GrepLine,
    InMemoryStorage,
    Observation,
    Path,
    Ranking,
    Rows,
    SearchHit,
    SearchRegion,
)
from vfs.results import ANSWERS

# What each row adds to the row it is built on.
_ENTRY_FACTS = frozenset(
    {
        "path",
        "kind",
        "content",
        "data",
        "source",
        "render_status",
        "content_hash",
        "mime_type",
        "size_bytes",
        "executable",
        "version",
        "vid",
        "created_at",
        "updated_at",
        "deleted_at",
        "range_start",
        "range_length",
        "populated",
    }
)
_WALKED = frozenset({"depth", "in_degree", "out_degree", "edge_type", "edge_target", "edge_weight", "edge_distance"})

# The row each verb of rows answers with.
_ROW_OF: dict[str, type] = {
    **dict.fromkeys(("read", "stat", "ls", "tree", "glob"), EntryRow),
    "grep": GrepHit,
    "search": SearchHit,
    "traverse": Observation,
    **dict.fromkeys(("write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy"), Change),
    **dict.fromkeys(("mkedge", "rmedge"), EdgeChange),
}


def _entry(path: str, **facts: Any) -> EntryRow:
    return EntryRow(path=Path(path), **facts)


def _cells(table: str) -> list[list[str]]:
    """The cells of a rendered Markdown table, row by row, without its rule line or a trailing note."""
    lines = [line for line in table.splitlines() if line.startswith("|")]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    return [row for row in rows if not all(set(cell) <= set("-:") for cell in row)]


# ---------------------------------------------------------------------------
# The row types
# ---------------------------------------------------------------------------


def test_each_row_holds_its_own_facts_and_no_other() -> None:
    """Breaks if an entry row carries what a verb found or did, or a change carries more than its status."""
    assert set(EntryRow.model_fields) == _ENTRY_FACTS
    assert set(Change.model_fields) == _ENTRY_FACTS | {"status"}
    assert set(GrepHit.model_fields) == _ENTRY_FACTS | {"lines", "count"}
    assert set(SearchHit.model_fields) == _ENTRY_FACTS | {"score", "regions"}
    assert set(Observation.model_fields) == _ENTRY_FACTS | _WALKED
    assert set(EdgeChange.model_fields) == {"path", "source", "type", "target", "weight", "distance", "status"}
    for row in (Change, GrepHit, SearchHit, Observation):
        assert issubclass(row, EntryRow), row
    assert not issubclass(EdgeChange, EntryRow)


def test_the_table_names_the_row_of_every_verb_of_rows() -> None:
    """Breaks if a verb's answer names another verb's row."""
    answer_of: dict[type, type] = {
        EntryRow: Rows[EntryRow],
        GrepHit: Rows[GrepHit],
        SearchHit: Ranking,
        Observation: Rows[Observation],
        Change: Rows[Change],
        EdgeChange: Rows[EdgeChange],
    }
    for op, row in _ROW_OF.items():
        assert ANSWERS[op] is answer_of[row], op


async def test_each_verb_answers_with_rows_of_its_own_type() -> None:
    """Breaks if a storage or the router builds one verb's rows as another's."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    answers = {
        "mkdir": await fs.mkdir(path="/d"),
        "write": await fs.write(path="/d/a.md", content="alpha one\n"),
        "copy": await fs.copy(src="/d/a.md", dest="/d/b.md"),
        "move": await fs.move(src="/d/b.md", dest="/d/c.md"),
        "edit": await fs.edit(path="/d/c.md", old="alpha", new="beta"),
        "chmod": await fs.chmod(path="/d/c.md", executable=True),
        "mkedge": await fs.mkedge(source="/d/a.md", target="/d/c.md", edge_type="ref"),
        "read": await fs.read(path="/d/a.md"),
        "stat": await fs.stat(paths=["/d/a.md", "/d/c.md"]),
        "ls": await fs.ls(path="/d"),
        "tree": await fs.tree(path="/"),
        "glob": await fs.glob("*.md"),
        "grep": await fs.grep("alpha"),
        "search": await fs.search("alpha"),
        "traverse": await fs.traverse("outbound", path="/d/a.md"),
        "rmedge": await fs.rmedge(source="/d/a.md", target="/d/c.md", edge_type="ref"),
        "delete": await fs.delete(path="/d/c.md"),
        "restore": await fs.restore(path="/d/c.md"),
    }
    assert (await fs.delete(path="/d/c.md")).success
    answers["destroy"] = await fs.destroy(path="/.vfs/trash/d/c.md")
    assert set(answers) == set(_ROW_OF)
    for op, answer in answers.items():
        assert answer.success, (op, answer.error_message)
        assert len(answer) > 0, op
        assert type(answer) is ANSWERS[op], op
        assert {type(row) for row in answer.rows} == {_ROW_OF[op]}, op
    assert [row.status for row in answers["write"].rows] == ["created"]
    assert [row.status for row in answers["destroy"].rows] == ["destroyed"]


async def test_grep_lines_and_search_regions_are_different_fields() -> None:
    """Breaks if a line ``grep`` found and a region ``search`` ranked share a field again, or a hit a score."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/d/a.md", content="one\nalpha two\nthree\nalpha four\n", parents=True)).success
    found = await fs.grep("alpha", after_context=1)
    assert type(found) is Rows[GrepHit]
    hit = found.one()
    assert hit.lines == (
        GrepLine(number=2, start=2, end=3, content="alpha two\nthree"),
        GrepLine(number=4, start=4, end=4, content="alpha four"),
    )
    assert hit.count is None
    assert {"lines"} <= hit.populated and not {"count", "score", "matches", "regions"} & hit.populated
    assert not hasattr(hit, "score") and not hasattr(hit, "matches") and not hasattr(hit, "regions")
    ranked = await fs.search("alpha")
    assert type(ranked) is Ranking
    top = ranked.one()
    assert type(top) is SearchHit and top.score > 0.0
    assert [type(region) for region in top.regions] == [SearchRegion]
    region = top.regions[0]
    assert (region.start, region.end, region.score) == (1, 4, top.score)
    assert region.preview is not None and "alpha" in region.preview
    assert {"score", "regions"} <= top.populated and not {"lines", "count", "matches"} & top.populated
    assert not hasattr(top, "lines") and not hasattr(top, "count") and not hasattr(top, "matches")


async def test_a_count_is_a_count_and_never_a_score() -> None:
    """Breaks if ``grep`` in the mode ``count`` reports its count as a score, or as anything but an ``int``."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/a.md", content="alpha\nbeta\nalpha\n")).success
    counted = (await fs.grep("alpha", output_mode="count")).one()
    assert (counted.count, type(counted.count), counted.lines) == (2, int, None)
    assert "count" in counted.populated and "lines" not in counted.populated
    assert "score" not in type(counted).model_fields
    again = await fs.grep("alpha", output_mode="count")
    assert "score" not in again.to_payload()["rows"][0]
    # A count prints as the whole number it is, in a table as in the shell.
    assert again.to_str(projection=("path", "count")).splitlines()[-1].split("|")[1:3] == [" /a.md ", "     2 "]


async def test_a_grep_in_the_mode_files_fills_neither_lines_nor_count() -> None:
    """Breaks if the files mode carries a line or a count: the row's being there is its answer."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/a.md", content="alpha\n")).success
    named = (await fs.grep("alpha", output_mode="files")).one()
    assert (named.lines, named.count) == (None, None)
    assert not {"lines", "count"} & named.populated


def test_two_rows_of_one_path_merge_by_the_mask_and_keep_the_first_hit() -> None:
    """Breaks if a merge of two hits of one path mixes their lines, or lets the second replace the first's."""
    first = GrepHit(path=Path("/a.md"), lines=(GrepLine(number=1, start=1, end=1, content="alpha"),))
    second = GrepHit(path=Path("/a.md"), kind="file", lines=(GrepLine(number=9, start=9, end=9, content="omega"),))
    merged = (
        Rows[GrepHit]
        .merge([Rows[GrepHit](ops=("grep",), rows=(first,)), Rows[GrepHit](ops=("grep",), rows=(second,))])
        .one()
    )
    assert (merged.lines, merged.kind) == (first.lines, "file")
    best = SearchHit(path=Path("/a.md"), score=0.9, regions=(SearchRegion(start=1, end=2, score=0.9),))
    other = SearchHit(path=Path("/a.md"), score=0.1, size_bytes=7, regions=(SearchRegion(start=5, end=6, score=0.1),))
    joined = (Rows[SearchHit](ops=("search",), rows=(best,)) | Rows[SearchHit](ops=("search",), rows=(other,))).one()
    assert (joined.score, joined.regions, joined.size_bytes) == (0.9, best.regions, 7)


def test_an_edge_change_is_addressed_by_its_source() -> None:
    """Breaks if an edge change's path is not its source, or it loses its weight, distance or status."""
    row = EdgeChange(source=Path("/a.md"), type="ref", target=Path("/b.md"), weight=2.0, distance=0.5, status="created")
    assert (row.path, row.source, row.target) == (Path("/a.md"), Path("/a.md"), Path("/b.md"))
    assert (row.type, row.weight, row.distance, row.status) == ("ref", 2.0, 0.5, "created")
    moved = row.with_mount("/m")
    assert (moved.path, moved.source, moved.target) == (Path("/m/a.md"), Path("/m/a.md"), Path("/m/b.md"))
    assert moved.without_mount("/m") == row
    answer = Rows[EdgeChange](ops=("mkedge",), rows=(row,))
    assert answer.paths == (Path("/a.md"),)
    assert Rows[EdgeChange].from_payload(answer.to_payload()) == answer
    with pytest.raises(ValueError, match="source"):
        EdgeChange(path=Path("/c.md"), source=Path("/a.md"), type="ref", target=Path("/b.md"), status="created")


def test_two_rows_of_one_path_merge_by_the_mask_and_keep_the_first_status() -> None:
    """Breaks if a merge of two changes of one path takes the later status, or drops a fetched fact."""
    first = Change(path=Path("/a.md"), status="created", version=1)
    second = Change(path=Path("/a.md"), status="updated", size_bytes=4, kind="file")
    merged = Rows[Change].merge(
        [Rows[Change](ops=("write",), rows=(first,)), Rows[Change](ops=("write",), rows=(second,))]
    )
    [row] = merged.rows
    assert (type(row), row.status, row.version, row.size_bytes) == (Change, "created", 1, 4)


def test_two_edge_changes_of_one_source_merge_to_the_first() -> None:
    """Breaks if a merge of two edge changes of one path mixes the fields of two edges into one row."""
    first = EdgeChange(source=Path("/a.md"), type="ref", target=Path("/b.md"), status="created")
    second = EdgeChange(source=Path("/a.md"), type="cites", target=Path("/c.md"), weight=2.0, status="updated")
    merged = Rows[EdgeChange].merge(
        [Rows[EdgeChange](ops=("mkedge",), rows=(first,)), Rows[EdgeChange](ops=("mkedge",), rows=(second,))]
    )
    assert merged.rows == (first,)
    assert first.without_bytes() is first


def test_an_answer_of_edge_changes_renders_under_every_projection() -> None:
    """Breaks if the renderer reads an entry's field off an edge change, which holds none of them."""
    made = EdgeChange(source=Path("/a.md"), type="ref", target=Path("/b.md"), status="created")
    gone = EdgeChange(source=Path("/c.md"), type="ref", target=Path("/b.md"), status="deleted")
    one = Rows[EdgeChange](ops=("mkedge",), rows=(made,))
    both = Rows[EdgeChange](ops=("mkedge", "rmedge"), rows=(made, gone))
    assert both.op is None
    for projection in (None, ("all",), ("default", "data"), ("path", "data", "content", "size_bytes")):
        assert one.to_str(projection=projection) == "Connected /a.md"
        assert both.to_str(projection=projection).splitlines()[0].startswith(("/a.md", "| path", "path"))
    assert "/c.md" in both.to_str(projection=("all",))


def test_a_projection_names_a_field_of_any_row() -> None:
    """Breaks if a change's status or an edge change's edge can no longer be asked for by name, or shown by ``all``."""
    wrote = Rows[Change](ops=("write",), rows=(Change(path=Path("/a.md"), kind="file", status="created"),))
    made = Rows[Change](ops=("mkdir",), rows=(Change(path=Path("/d"), kind="directory", status="unchanged"),))
    changed = wrote | made
    assert _cells(changed.to_str(projection=("path", "status"))) == [
        ["path", "status"],
        ["/a.md", "created"],
        ["/d", "unchanged"],
    ]
    assert _cells(changed.to_str(projection=("all",))) == [
        ["path", "kind", "status"],
        ["/a.md", "file", "created"],
        ["/d", "directory", "unchanged"],
    ]
    edge = EdgeChange(source=Path("/a.md"), type="ref", target=Path("/b.md"), weight=2.0, status="created")
    gone = EdgeChange(source=Path("/c.md"), type="ref", target=Path("/b.md"), status="deleted")
    edges = Rows[EdgeChange](ops=("mkedge", "rmedge"), rows=(edge, gone))
    assert _cells(edges.to_str(projection=("path", "type", "target", "status"))) == [
        ["path", "type", "target", "status"],
        ["/a.md", "ref", "/b.md", "created"],
        ["/c.md", "ref", "/b.md", "deleted"],
    ]
    # ``all`` over edge changes shows each field one of them holds, the path first.
    assert _cells(edges.to_str(projection=("all",)))[0] == ["path", "source", "status", "type", "target", "weight"]
    # A name no row has is still refused, and a field of another row reads empty.
    with pytest.raises(ValueError, match="unknown field 'colour'"):
        changed.to_str(projection=("path", "colour"))
    assert _cells(changed.to_str(projection=("path", "target")))[1] == ["/a.md", ""]


def test_a_write_renders_the_status_of_its_changes() -> None:
    """Breaks if the write summary stops reading a change's status."""
    rows = (
        Change(path=Path("/a.md"), kind="file", status="updated"),
        Change(path=Path("/b.md"), kind="file", status="created"),
        Change(path=Path("/c.md"), kind="file"),
    )
    assert Rows[Change](ops=("write",), rows=rows).to_str() == "write success: 3 files (2 created, 1 updated)"
    assert Rows[Change](ops=("write",), rows=rows[:1]).to_str() == "write success: 1 file\n\n  updated /a.md"


# ---------------------------------------------------------------------------
# The algebra
# ---------------------------------------------------------------------------


def test_the_algebra_joins_one_row_type_and_raises_between_two() -> None:
    """Breaks if ``&`` or ``|`` fuses rows of two verbs, or ``-`` stops taking any rows."""
    listed = Rows[EntryRow](ops=("ls",), rows=(_entry("/a.md", kind="file"), _entry("/b.md", kind="file")))
    found = Rows[EntryRow](ops=("glob",), rows=(_entry("/b.md", size_bytes=3), _entry("/c.md")))
    assert (listed & found).paths == (Path("/b.md"),)
    assert (listed | found).paths == (Path("/a.md"), Path("/b.md"), Path("/c.md"))
    assert (listed - found).paths == (Path("/a.md"),)
    assert all(type(answer) is Rows[EntryRow] for answer in (listed & found, listed | found, listed - found))
    assert (listed & found).one().size_bytes == 3
    deleted = Rows[Change](ops=("delete",), rows=(Change(path=Path("/b.md"), status="deleted"),))
    hits = Rows[GrepHit](ops=("grep",), rows=(GrepHit(path=Path("/b.md"), count=1),))
    walked = Rows[Observation](ops=("traverse",), rows=(Observation(path=Path("/b.md"), depth=1),))
    for other in (deleted, hits, walked):
        with pytest.raises(TypeError, match="two row types"):
            _ = listed & other  # ty: ignore[unsupported-operator]
        with pytest.raises(TypeError, match="two row types"):
            _ = listed | other  # ty: ignore[unsupported-operator]
        with pytest.raises(TypeError, match="two row types"):
            _ = other & listed  # ty: ignore[unsupported-operator]
    # A difference reads the right side's paths alone, so it takes any rows and keeps the left whole.
    left = listed - deleted
    assert (type(left), left.rows, left.ops) == (Rows[EntryRow], (listed.rows[0],), ("ls",))
    assert (deleted - listed).rows == ()
    # ``glob - grep`` answers, a line and a region never join, and a ranking joins plain rows of its own hit.
    assert (found - hits).paths == (Path("/c.md"),)
    ranked = Ranking(ops=("search",), rows=(SearchHit(path=Path("/b.md"), score=0.5),), legs={"lexical": {"hits": 1}})
    plain = Rows[SearchHit](ops=("search",), rows=(SearchHit(path=Path("/c.md"), score=0.2),))
    for sign in ("&", "|"):
        with pytest.raises(TypeError, match="SearchHit and GrepHit"):
            _ = ranked & hits if sign == "&" else ranked | hits  # ty: ignore[unsupported-operator]
    joined = ranked | plain
    assert (type(joined), joined.paths) == (Rows[SearchHit], (Path("/b.md"), Path("/c.md")))
    assert type(plain & ranked) is Rows[SearchHit] and type(ranked - plain) is Rows[SearchHit]
    assert not hasattr(joined, "legs")


def test_a_payload_round_trips_for_every_row_type() -> None:
    """Breaks if an answer read back from its payload holds another row, or loses a field of its own."""
    answers: list[Rows[Any]] = [
        Rows[EntryRow](ops=("stat",), rows=(_entry("/a.md", kind="file", size_bytes=3),)),
        Rows[Change](ops=("write",), rows=(Change(path=Path("/a.md"), kind="file", status="updated"),)),
        Rows[GrepHit](
            ops=("grep",),
            rows=(
                GrepHit(path=Path("/a.md"), lines=(GrepLine(number=2, start=1, end=3, content="a\nb\nc"),)),
                GrepHit(path=Path("/b.md"), count=4),
            ),
        ),
        Ranking(
            ops=("search",),
            rows=(
                SearchHit(
                    path=Path("/a.md"),
                    score=0.5,
                    regions=(SearchRegion(start=1, end=9, score=0.5, preview="**a**", preview_start=2, preview_end=2),),
                ),
            ),
            legs={"lexical": {"hits": 1}},
            lexical_stats={"n_docs": 1, "avg_dl": 3.0, "terms": {}},
        ),
        Rows[Observation](ops=("traverse",), rows=(Observation(path=Path("/a.md"), depth=1),)),
        Rows[EdgeChange](
            ops=("rmedge",),
            rows=(EdgeChange(source=Path("/a.md"), type="ref", target=Path("/b.md"), status="deleted"),),
        ),
    ]
    for answer in answers:
        back = type(answer).from_payload(answer.to_payload())
        assert back == answer
        assert [type(row) for row in back.rows] == [type(row) for row in answer.rows]
