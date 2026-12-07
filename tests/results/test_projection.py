"""Tests for projection: validation, defaults, and sentinel resolution."""

from __future__ import annotations

from typing import Any

import pytest

from vfs.models import EdgeChange, EdgeRow, EntryRow, Node, SearchHit
from vfs.paths import Path
from vfs.results import ANSWERS, Rows
from vfs.results.projection import (
    FALLBACK_PROJECTION,
    KNOWN_FUNCTIONS,
    RENDER_ONLY_FIELDS,
    ROW_FIELDS,
    ROW_TYPES,
    default_projection,
    is_known_function,
    resolve_projection,
    validate_projection,
)


def hit(path: str, score: float, **kwargs: Any) -> SearchHit:
    return SearchHit(path=Path(path), score=score, **kwargs)


def entry(path: str, **kwargs: Any) -> EntryRow:
    return EntryRow(path=Path(path), **kwargs)


class TestVocabulary:
    def test_the_fields_track_every_row_an_answer_holds(self) -> None:
        """Breaks if a row type's field cannot be named: a row moved to a type of its own takes its fields along."""
        held = {row for answer in ANSWERS.values() if issubclass(answer, Rows) for row in [answer._row_type()]}
        # A walk holds no rows, and its nodes' depth stays a name: an edge's fields are an edge change's.
        assert set(ROW_TYPES) == held | {Node}
        assert set(EdgeRow.model_fields) <= set(EdgeChange.model_fields)
        assert {name for row in ROW_TYPES for name in row.model_fields} - {"populated"} == ROW_FIELDS
        assert {"status", "target", "depth", "size_bytes"} <= ROW_FIELDS
        assert not {"edge_type", "edge_target", "in_degree", "out_degree"} & ROW_FIELDS

    def test_the_mask_is_not_projectable(self) -> None:
        assert "populated" not in ROW_FIELDS
        with pytest.raises(ValueError, match="unknown field 'populated'"):
            validate_projection(("path", "populated"))

    def test_every_default_projection_uses_real_fields(self) -> None:
        for function in KNOWN_FUNCTIONS:
            for field in default_projection(function):
                assert field in ROW_FIELDS | RENDER_ONLY_FIELDS, f"{function}: {field}"

    def test_is_known_function(self) -> None:
        assert is_known_function("grep")
        assert is_known_function("search")
        assert not is_known_function("future_op")


class TestDefaultProjection:
    def test_search_defaults_to_rank(self) -> None:
        assert default_projection("search") == ("path", "rank", "regions")

    def test_grep_default_is_lines_not_content(self) -> None:
        assert default_projection("grep") == ("path", "lines")

    def test_unknown_function_falls_back(self) -> None:
        assert default_projection("future_op") == FALLBACK_PROJECTION


class TestValidateProjection:
    def test_rank_is_admitted_as_a_render_only_name(self) -> None:
        assert validate_projection(("path", "rank")) == ("path", "rank")
        assert "rank" not in ROW_FIELDS

    def test_none_passes_through(self) -> None:
        assert validate_projection(None) is None

    def test_list_becomes_tuple(self) -> None:
        assert validate_projection(["path", "score"]) == ("path", "score")

    def test_sentinels_are_accepted(self) -> None:
        assert validate_projection(("default", "all")) == ("default", "all")

    def test_bare_string_is_rejected(self) -> None:
        with pytest.raises(TypeError, match="bare string"):
            validate_projection("path")  # ty: ignore[invalid-argument-type]

    def test_unknown_field_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown field 'matches'"):
            validate_projection(("path", "matches"))

    def test_empty_projection_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            validate_projection(())
        with pytest.raises(ValueError, match="must not be empty"):
            validate_projection([])

    def test_non_sequence_inputs_are_rejected(self) -> None:
        with pytest.raises(TypeError, match="tuple or list"):
            validate_projection(b"path")  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="tuple or list"):
            validate_projection({"path": 1})  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="tuple or list"):
            validate_projection(name for name in ("path",))  # ty: ignore[invalid-argument-type]

    def test_non_string_items_are_rejected_cleanly(self) -> None:
        with pytest.raises(TypeError, match="field-name strings"):
            validate_projection(("path", 5))  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="field-name strings"):
            validate_projection((["path"],))  # ty: ignore[invalid-argument-type]


class TestResolveProjection:
    def test_none_resolves_to_function_default(self) -> None:
        assert resolve_projection(None, "stat", []) == ("path", "kind", "size_bytes", "executable", "updated_at")

    def test_default_sentinel_expands_in_place(self) -> None:
        assert resolve_projection(("default", "count"), "grep", []) == ("path", "lines", "count")

    def test_all_sentinel_expands_to_populated_fields(self) -> None:
        rows = [hit("/a.md", 0.2, kind="file"), hit("/b.md", 0.5)]
        resolved = resolve_projection(("all",), "search", rows)
        assert set(resolved) == {"path", "kind", "score"}

    def test_all_sentinel_reads_the_mask_not_values(self) -> None:
        # content was fetched but came back null — the mask says so, and
        # `all` trusts the mask over the value.
        rows = [entry("/a.md", kind="file", populated=frozenset({"path", "kind", "content"}))]
        assert set(resolve_projection(("all",), "glob", rows)) == {"path", "kind", "content"}

    def test_all_sentinel_never_emits_the_mask_itself(self) -> None:
        rows = [entry("/a.md", populated=frozenset({"path", "populated"}))]
        assert resolve_projection(("all",), "glob", rows) == ("path",)

    def test_duplicates_drop_first_win(self) -> None:
        assert resolve_projection(("score", "default"), "search", []) == ("score", "path", "rank", "regions")

    def test_all_never_expands_to_rank(self) -> None:
        row = SearchHit(path=Path("/a.md"), score=0.5, populated=frozenset({"path", "score"}))
        assert "rank" not in resolve_projection(("all",), "search", [row])
