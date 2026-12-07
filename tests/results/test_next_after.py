"""``Rows.next_after``: the listing key, what each operation on an answer does to it, its wire shape and its text."""

from __future__ import annotations

import json

import pytest

from vfs.models import EntryRow
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, ResultError, Rows, Severity


def page(*paths: str, key: str | None) -> Rows[EntryRow]:
    rows = [EntryRow(path=Path(path), kind="file") for path in paths]
    return Rows[EntryRow](ops=("ls",), rows=rows, next_after=None if key is None else Path(key))


_BIG = [f"/big/f{i:04d}.md" for i in range(2_000)]
"""A page of two thousand rows, each path drawn on a line of its own."""
_LS_HINT = "set limit, or list a subdirectory"


class TestTheField:
    def test_a_result_has_no_key_by_default(self) -> None:
        assert Rows[EntryRow]().next_after is None

    def test_the_key_is_a_path(self) -> None:
        assert isinstance(page("/a", key="/a").next_after, Path)


class TestOperations:
    @pytest.mark.parametrize(
        "operation",
        [
            lambda r: r.filter(lambda o: True),
            lambda r: r.filter(lambda o: o.kind == "file"),
            lambda r: r.model_copy(),
            lambda r: r.model_copy(update={"rows": tuple(sorted(r.rows, key=lambda o: o.path))}),
            lambda r: r._demoted(),
        ],
    )
    def test_enrichment_keeps_the_key(self, operation) -> None:
        assert operation(page("/a", "/b", key="/b")).next_after == "/b"

    @pytest.mark.parametrize(
        "operation",
        [
            lambda a, b: a | b,
            lambda a, b: a & b,
            lambda a, b: a - b,
            lambda a, b: Rows[EntryRow].merge([a, b]),
            lambda a, b: Rows[EntryRow].merge_branches([a, b]),
        ],
    )
    def test_combining_two_listings_clears_the_key(self, operation) -> None:
        assert operation(page("/a", key="/a"), page("/b", key="/b")).next_after is None

    def test_with_mount_rebases_the_key_and_without_mount_strips_it(self) -> None:
        mounted = page("/a/b", key="/a/b").with_mount("/m")
        assert mounted.next_after == "/m/a/b"
        assert mounted.without_mount("/m").next_after == "/a/b"

    def test_the_root_mount_keeps_the_key(self) -> None:
        assert page("/a", key="/a").with_mount("/").next_after == "/a"

    def test_a_key_that_overflows_its_rebase_ends_the_listing_loudly(self) -> None:
        long = "/" + "/".join(["k" * 200] * 5) + "/" + "k" * (MAX_PATH_LENGTH - 1006)
        mounted = page(long, key=long).with_mount("/m")
        assert mounted.next_after is None
        overflow = [error for error in mounted.errors if error.kind == ErrorKind.unaddressable]
        assert len(overflow) == 1
        assert overflow[0].severity == Severity.warning
        assert overflow[0].data == {"vfs.overflow": {"local_path": long, "next_after": long}}

    def test_a_key_that_names_no_row_on_the_page_overflows_with_its_own_warning(self) -> None:
        long = "/" + "/".join(["k" * 200] * 5) + "/" + "k" * (MAX_PATH_LENGTH - 1006)
        mounted = page("/a", key=long).with_mount("/m")
        assert mounted.next_after is None
        assert [error.data for error in mounted.errors] == [{"vfs.overflow": {"next_after": long}}]


class TestWire:
    @pytest.mark.parametrize("key", ["/big/f00999.txt", '/a dir/it\'s "q".md', "/données/ünï/日本.txt"])
    def test_the_key_round_trips(self, key: str) -> None:
        result = page(key, key=key)
        payload = result.to_payload()
        assert payload["next_after"] == key
        restored = Rows[EntryRow].from_payload(json.loads(json.dumps(payload)))
        assert restored.next_after == key
        assert isinstance(restored.next_after, Path)

    def test_an_exhausted_listing_carries_no_key_on_the_wire(self) -> None:
        assert "next_after" not in page("/a", key=None).to_payload()
        assert page("/a", key=None).to_payload(exclude_none=False)["next_after"] is None

    def test_a_peer_without_the_field_round_trips_with_no_key(self) -> None:
        assert Rows[EntryRow].from_payload({"success": True, "ops": ["ls"], "rows": []}).next_after is None

    def test_a_malformed_key_quarantines_as_an_envelope_warning(self) -> None:
        restored = Rows[EntryRow].from_payload({"ops": ["ls"], "next_after": "/a\x00b"})
        assert restored.next_after is None
        assert restored.success
        assert [error.severity for error in restored.errors] == [Severity.warning]

    def test_rolled_errors_keep_the_key(self) -> None:
        errors = [ResultError(kind=ErrorKind.internal, message="m", source=Path(f"/s{i}")) for i in range(3)]
        result = page("/a", key="/a").model_copy(update={"errors": errors})
        assert result.to_payload(max_errors=1)["next_after"] == "/a"


class TestText:
    def test_a_page_with_a_key_ends_its_body_with_the_more_line(self) -> None:
        text = page("/big/a.txt", key="/big/a.txt").to_str()
        assert text.splitlines()[-1] == "more: after=/big/a.txt"

    def test_the_more_line_comes_before_the_errors(self) -> None:
        warning = ResultError(kind=ErrorKind.internal, message="partial", severity=Severity.warning)
        text = page("/a", key="/a").model_copy(update={"errors": [warning]}).to_str()
        blocks = text.split("\n\n")
        assert blocks[-2] == "more: after=/a"
        assert blocks[-1].startswith("WARNING")

    def test_a_result_with_no_key_has_no_more_line(self) -> None:
        assert "more:" not in page("/a", key=None).to_str()

    def test_a_cut_page_names_the_last_key_the_text_showed_in_full(self) -> None:
        """Breaks if a cut page prints its own key, which skips every row the cut hid."""
        answer = page(*_BIG, key=_BIG[-1])
        text = answer.to_str(budget=1530)
        assert len(text) <= 1530
        assert text.split("\n")[:100] == _BIG[:100]
        assert text.split("\n")[100].startswith("[output truncated: ")
        assert text.split("\n\n")[-1] == "more: after=/big/f0099.md"
        assert answer.next_after == _BIG[-1]

    def test_a_cut_tree_page_resumes_without_losing_a_row(self) -> None:
        """Breaks if the key follows the drawing order: ``b.md`` is drawn before ``a-c00.md`` and keyed after it."""
        rows = [EntryRow(path=Path("/t/a"), kind="directory"), EntryRow(path=Path("/t/a/b.md"), kind="file")]
        rows += [EntryRow(path=Path(f"/t/a-c{i:02d}.md"), kind="file") for i in range(100)]
        answer = Rows[EntryRow](ops=("tree",), rows=rows, next_after=Path("/t/a/b.md"))
        text = answer.to_str(budget=150)
        lines = text.split("\n")
        assert lines[:3] == ["└── t", "    ├── a/", "    │   └── b.md"]
        assert lines[3].startswith("[output truncated: ") and "a-c00.md" not in text
        assert lines[-1] == "more: after=/t/a"

    def test_a_page_whose_first_row_is_cut_prints_no_more_line(self) -> None:
        text = page(*_BIG, key=_BIG[-1]).to_str(budget=120)
        assert text == f"[output truncated: 27999 characters removed, 2000 rows remaining; {_LS_HINT}]"

    def test_a_cut_answer_without_a_key_gains_no_more_line(self) -> None:
        text = page(*_BIG, key=None).to_str(budget=1505)
        lines = text.split("\n")
        assert lines[:100] == _BIG[:100]
        assert lines[100:] == [f"[output truncated: 26600 characters removed, 1900 rows remaining; {_LS_HINT}]"]
