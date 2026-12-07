"""The rows of an answer: an entry row, a change, an edge change, and which verb answers with which."""

from __future__ import annotations

from typing import Any

import pytest

from vfs import AsyncVirtualFileSystem, Change, EdgeChange, EntryRow, InMemoryStorage, Observation, Path, Rows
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
_FOUND = frozenset(
    {"score", "matches", "depth", "in_degree", "out_degree", "edge_type", "edge_target", "edge_weight", "edge_distance"}
)

# The row each verb of rows answers with.
_ROW_OF: dict[str, type] = {
    **dict.fromkeys(("read", "stat", "ls", "tree", "glob"), EntryRow),
    **dict.fromkeys(("grep", "search", "traverse"), Observation),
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
    assert set(Observation.model_fields) == _ENTRY_FACTS | _FOUND
    assert set(EdgeChange.model_fields) == {"path", "source", "type", "target", "weight", "distance", "status"}
    assert issubclass(Change, EntryRow) and issubclass(Observation, EntryRow)
    assert not issubclass(EdgeChange, EntryRow)


def test_the_table_names_the_row_of_every_verb_of_rows() -> None:
    """Breaks if a verb's answer names another verb's row."""
    answer_of: dict[type, type] = {
        EntryRow: Rows[EntryRow],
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
    hits = Rows[Observation](ops=("grep",), rows=(Observation(path=Path("/b.md"), score=1.0),))
    for other in (deleted, hits):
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


def test_a_payload_round_trips_for_every_row_type() -> None:
    """Breaks if an answer read back from its payload holds another row, or loses a field of its own."""
    answers: list[Rows[Any]] = [
        Rows[EntryRow](ops=("stat",), rows=(_entry("/a.md", kind="file", size_bytes=3),)),
        Rows[Change](ops=("write",), rows=(Change(path=Path("/a.md"), kind="file", status="updated"),)),
        Rows[Observation](ops=("grep",), rows=(Observation(path=Path("/a.md"), score=0.5),)),
        Rows[EdgeChange](
            ops=("rmedge",),
            rows=(EdgeChange(source=Path("/a.md"), type="ref", target=Path("/b.md"), status="deleted"),),
        ),
    ]
    for answer in answers:
        back = type(answer).from_payload(answer.to_payload())
        assert back == answer
        assert [type(row) for row in back.rows] == [type(row) for row in answer.rows]
