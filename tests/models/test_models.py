"""Tests for the pure-Pydantic domain models: Entry, Chunk, Version, Edge, and the rows an answer holds."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from types import UnionType
from typing import TYPE_CHECKING, Union, get_args, get_origin

import pytest
from pydantic import BaseModel, ValidationError

from vfs.authority import Authority, Principal
from vfs.models import (
    EDGE_ROW_MIRROR_OWNERS,
    ENTRY_OWNED_MIRRORS,
    ENTRY_ROW_MIRROR_FIELDS,
    ENTRY_ROW_MIRROR_OWNERS,
    ENTRY_ROW_QUERY_FIELDS,
    MEASURED_BODY,
    VERSION_ROW_MIRROR_OWNERS,
    BodyMetrics,
    Chunk,
    Edge,
    EdgeRow,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Node,
    SearchHit,
    SearchRegion,
    Version,
    VersionRow,
    content_digest,
    measure_bytes,
    measure_text,
)
from vfs.models.version import line_count
from vfs.paths import Path

if TYPE_CHECKING:
    from vfs.grammar import GrammarPool

# ---------------------------------------------------------------------------
# model_fields_set — the repo-wide explicitness contract
# ---------------------------------------------------------------------------


class TestModelFieldsSet:
    """Validator assignments count as "set" — pin the documented contract."""

    def test_records_caller_keys_and_validator_assignments(self) -> None:
        entry = Entry(path=Path("/docs/a.md"), content="hello")
        assert entry.model_fields_set == {
            # caller keys
            "path",
            "content",
            # before-validator identity injections
            "kind",
            "name",
            # after-validator derivations
            "ext",
            "content_hash",
            "size_bytes",
            "lines",
            "created_at",
            "updated_at",
        }

    def test_untouched_fields_distinguish_explicit_none_from_unset(self) -> None:
        unset = Entry(path=Path("/docs/a.md"))
        explicit = Entry(path=Path("/docs/a.md"), mime_type=None)
        assert "mime_type" not in unset.model_fields_set
        assert "mime_type" in explicit.model_fields_set

    def test_validator_assignment_of_none_counts_as_set(self) -> None:
        directory = Entry(path=Path("/docs"))
        assert directory.content is None
        assert "content" in directory.model_fields_set


# ---------------------------------------------------------------------------
# Construction validation
# ---------------------------------------------------------------------------


class TestConstructionValidation:
    def test_null_bytes_in_content_rejected(self) -> None:
        with pytest.raises(ValidationError, match="null bytes"):
            Entry(path=Path("/a.md"), content="a\x00b")

    def test_empty_name_rejected_for_non_root(self) -> None:
        with pytest.raises(ValidationError, match="name must not be empty"):
            Entry(path=Path("/src/auth.py"), name="")

    def test_name_default_does_not_leak_empty(self) -> None:
        assert Entry(path=Path("/src/auth.py")).name == "auth.py"
        assert Entry(path=Path("/")).name == ""

    def test_a_measured_body_in_the_validation_context_is_taken_as_given(self) -> None:
        # The door for a caller that hashed a large body off the event loop:
        # the metrics it vouches for replace the validator's own measurement.
        vouched = BodyMetrics("f" * 64, 999, 7)
        entry = Entry.model_validate({"path": "/a.md", "content": "abc"}, context={MEASURED_BODY: vouched})
        assert (entry.content_hash, entry.size_bytes, entry.lines) == ("f" * 64, 999, 7)
        blob = Entry.model_validate({"path": "/a.bin", "data": b"\x00\x01"}, context={MEASURED_BODY: vouched})
        assert (blob.content_hash, blob.size_bytes, blob.lines, blob.source) == ("f" * 64, 999, 7, "bytes")

    def test_without_the_context_the_validator_measures_the_body(self) -> None:
        measured = Entry(path=Path("/a.md"), content="abc")
        assert measured.content_hash == hashlib.sha256(b"abc").hexdigest()
        assert (measured.size_bytes, measured.lines) == (3, 1)
        # A context carrying something that is not a BodyMetrics is ignored.
        ignored = Entry.model_validate({"path": "/a.md", "content": "abc"}, context={MEASURED_BODY: ("x", 1, 1)})
        assert ignored.content_hash == measured.content_hash

    def test_non_mapping_input_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Entry.model_validate("not a mapping")

    def test_path_is_required(self) -> None:
        with pytest.raises(ValidationError):
            Entry(content="x")  # ty: ignore[missing-argument]

    def test_kind_vocabulary_is_file_or_directory_only(self) -> None:
        for retired in ("chunk", "version", "edge", "tool", "skill"):
            with pytest.raises(ValidationError, match="kind"):
                Entry(path=Path("/x"), kind=retired)  # ty: ignore[invalid-argument-type]

    def test_metadata_fields_left_the_model(self) -> None:
        dropped = {
            "version_diff",
            "version_number",
            "is_snapshot",
            "created_by",
            "line_start",
            "line_end",
            "edge_type",
            "edge_weight",
            "edge_distance",
            "embedding",
        }
        assert not dropped & set(Entry.model_fields)
        assert set(Entry.model_computed_fields) == {"parent_dir"}

    def test_parent_dir_is_the_containing_directory(self) -> None:
        assert Entry(path=Path("/a/b.txt"), content="x").parent_dir == Path("/a")
        assert Entry(path=Path("/top.txt"), content="x").parent_dir == Path("/")

    def test_directory_with_dotted_name_carries_its_ext(self) -> None:
        entry = Entry(path=Path("/a/foo.bar"), kind="directory")
        assert entry.kind == "directory"
        assert entry.ext == "bar"
        assert entry.content is None

    def test_ext_always_derives_from_the_path(self) -> None:
        # The stored column must agree with extract_extension on every
        # row — the glob ext pushdowns are sound only under that law.
        assert Entry(path=Path("/a/b.txt"), content="x", ext="png").ext == "txt"
        assert Entry(path=Path("/notes/journal"), ext="md").ext is None


# ---------------------------------------------------------------------------
# Authoring intent — explicit content is never silently dropped
# ---------------------------------------------------------------------------


class TestAuthoringIntent:
    """Content is a statement of kind; the path heuristic only decides absence."""

    def test_content_forces_file_over_extensionless_guess(self) -> None:
        entry = Entry(path=Path("/notes/journal"), content="hello world")
        assert entry.kind == "file"
        assert entry.content == "hello world"
        assert entry.size_bytes == len(b"hello world")
        assert entry.lines == 1

    def test_heuristic_still_owns_absence(self) -> None:
        inferred_dir = Entry(path=Path("/notes/journal"))
        assert inferred_dir.kind == "directory"
        assert inferred_dir.content is None
        assert Entry(path=Path("/notes/todo")).kind == "file"

    def test_content_reclassifies_meta_scope_paths_like_ordinary_ones(self) -> None:
        # Trash-side paths are ordinary paths in the meta scope: the name
        # lottery reclassifies under content exactly as it would anywhere.
        entry = Entry(path=Path("/.vfs/trash/bucket"), content="x")
        assert entry.kind == "file"
        assert entry.content == "x"

    def test_explicit_directory_with_content_raises(self) -> None:
        with pytest.raises(ValidationError, match="carries no content"):
            Entry(path=Path("/notes/journal"), kind="directory", content="x")

    def test_empty_string_content_is_content(self) -> None:
        entry = Entry(path=Path("/notes/journal"), content="")
        assert entry.kind == "file"
        assert entry.content == ""
        with pytest.raises(ValidationError, match="carries no content"):
            Entry(path=Path("/notes/journal"), kind="directory", content="")

    def test_root_never_carries_content(self) -> None:
        with pytest.raises(ValidationError, match="'/' carries no content"):
            Entry(path=Path("/"), content="hello")
        with pytest.raises(ValidationError, match="'/' carries no content"):
            Entry(path=Path("/"), kind="file", content="hello")
        with pytest.raises(ValidationError, match="'/' carries no content"):
            Entry(path=Path("/"), content="")

    def test_root_is_always_a_directory(self) -> None:
        with pytest.raises(ValidationError, match="always a directory"):
            Entry(path=Path("/"), kind="file")
        root = Entry(path=Path("/"))
        assert root.kind == "directory"
        assert root.content is None

    def test_reserved_directories_refuse_content(self) -> None:
        # Structural spots are never the name lottery: content aimed at them
        # is a caller error, not a file in disguise.
        with pytest.raises(ValidationError, match="structurally a directory"):
            Entry(path=Path("/.vfs"), content="x")

    def test_unhashable_kind_is_a_clean_validation_error(self) -> None:
        for bad_kind in (["directory"], {"directory": 1}):
            with pytest.raises(ValidationError, match="kind"):
                Entry.model_validate({"path": "/x", "kind": bad_kind, "content": "x"})
            with pytest.raises(ValidationError, match="kind"):
                Entry.model_validate({"path": "/x", "kind": bad_kind})

    def test_explicit_none_content_is_not_a_conflict(self) -> None:
        entry = Entry(path=Path("/notes/journal"), kind="directory", content=None)
        assert entry.kind == "directory"
        assert entry.content is None

    def test_explicit_kind_still_wins_over_the_path(self) -> None:
        assert Entry(path=Path("/a/b.md"), kind="directory").kind == "directory"

    def test_model_validate_leaves_caller_mapping_untouched(self) -> None:
        data = {"path": "/a/b.md"}
        Entry.model_validate(data)
        assert data == {"path": "/a/b.md"}

    def test_write_shape_round_trips_through_to_row(self) -> None:
        entry = Entry(path=Path("/notes/journal"), content="hello world")
        observed = entry.to_row()
        assert observed.kind == "file"
        assert observed.content == "hello world"
        assert "status" not in type(observed).model_fields


# ---------------------------------------------------------------------------
# The executable bit
# ---------------------------------------------------------------------------


def test_an_entry_states_no_bit_by_default() -> None:
    assert Entry(path=Path("/s.sh"), content="echo hi\n").executable is None
    assert Entry(path=Path("/s.sh"), content="#!/bin/sh\n").executable is None
    assert Entry(path=Path("/s.sh"), content="x", executable=True).executable is True
    assert Entry(path=Path("/s.sh"), content="x", executable=False).executable is False


def test_a_directory_entry_refuses_a_set_bit_and_drops_a_cleared_one() -> None:
    with pytest.raises(ValidationError, match="a directory carries no executable bit"):
        Entry(path=Path("/d"), kind="directory", executable=True)
    assert Entry(path=Path("/d"), kind="directory", executable=False).executable is None


def test_to_row_projects_the_bit() -> None:
    observed = Entry(path=Path("/s.sh"), content="x", executable=True).to_row()
    assert observed.executable is True
    assert "executable" in observed.populated


def test_a_row_of_a_directory_carries_no_bit() -> None:
    stamped = EntryRow(
        path=Path("/d"), kind="directory", executable=False, populated=frozenset({"path", "kind", "executable"})
    )
    assert stamped.executable is None
    assert "executable" in stamped.populated
    assert EntryRow(path=Path("/f"), kind="file", executable=False).executable is False


# ---------------------------------------------------------------------------
# A relative spelling kept for a tool's context
# ---------------------------------------------------------------------------


def test_an_entry_keeps_a_relative_spelling_and_equals_no_absolute_one() -> None:
    """Mutant: keep no spelling, keep it as a field, or leave it out of ``==``."""
    at = datetime(2026, 12, 17, tzinfo=UTC)
    relative = Entry(path="x.md", created_at=at, updated_at=at)
    absolute = Entry(path="/x.md", created_at=at, updated_at=at)
    assert relative.path == "/x.md"
    assert relative != absolute
    assert relative == Entry(path="x.md", created_at=at, updated_at=at)
    exclude = {"created_at", "updated_at"}
    assert relative.model_dump(exclude=exclude) == absolute.model_dump(exclude=exclude)
    assert relative.model_dump_json() == absolute.model_dump_json()
    assert Edge(source="a.md", target="/b.md", edge_type="t") != Edge(source="/a.md", target="/b.md", edge_type="t")
    assert Edge(source="a.md", target="/b.md", edge_type="t") == Edge(source="a.md", target="/b.md", edge_type="t")
    assert Edge(source="/a.md", target="b.md", edge_type="t") != Edge(source="/a.md", target="/b.md", edge_type="t")


def test_a_path_value_keeps_no_spelling() -> None:
    """Mutant: keep the spelling of a ``Path`` value or of an absolute string."""
    at = datetime(2026, 12, 17, tzinfo=UTC)
    assert Entry(path=Path("x.md"), created_at=at, updated_at=at) == Entry(path="/x.md", created_at=at, updated_at=at)
    assert Edge(source=Path("a.md"), target=Path("b.md"), edge_type="t") == Edge(
        source="/a.md", target="/b.md", edge_type="t"
    )


def test_a_relative_spelling_refused_at_construction_stays_refused() -> None:
    """Mutant: admit a relative spelling whose place from ``/`` is refused, deferring to a tool's directory."""
    with pytest.raises(ValueError, match="root path"):
        Entry(path="..", content="x")
    with pytest.raises(ValueError, match="reserved path"):
        Entry(path=".vfs", content="x")
    with pytest.raises(ValueError, match="source must not be the root"):
        Edge(source="..", target="/b.md", edge_type="t")
    with pytest.raises(ValueError, match="reserved metadata path"):
        Edge(source=".vfs/trash/a.md", target="/b.md", edge_type="t")


# ---------------------------------------------------------------------------
# Row mirror drift — each mirror pinned to its owning model
# ---------------------------------------------------------------------------


def _inner_types(annotation: object) -> set[object]:
    """The annotation's non-None union members; the annotation itself when not a union."""
    if get_origin(annotation) in {Union, UnionType}:
        return {arg for arg in get_args(annotation) if arg is not type(None)}
    return {annotation}


class TestRowMirrors:
    def test_partition_is_total_and_disjoint(self) -> None:
        assert set(EntryRow.model_fields) == ENTRY_ROW_MIRROR_FIELDS | ENTRY_ROW_QUERY_FIELDS
        assert not (ENTRY_ROW_MIRROR_FIELDS & ENTRY_ROW_QUERY_FIELDS)
        # An edge row's fields are all mirrors but its path, which is its source again.
        assert set(EdgeRow.model_fields) == set(EDGE_ROW_MIRROR_OWNERS) | {"path"}

    def test_owner_map_covers_exactly_the_mirror_set(self) -> None:
        assert set(ENTRY_ROW_MIRROR_OWNERS) == ENTRY_ROW_MIRROR_FIELDS
        assert {f for f, (owner, _) in ENTRY_ROW_MIRROR_OWNERS.items() if owner is Entry} == ENTRY_OWNED_MIRRORS

    def test_every_mirror_matches_its_owning_model_field_type(self) -> None:
        for name in sorted(ENTRY_ROW_MIRROR_FIELDS):
            owner, owner_field = ENTRY_ROW_MIRROR_OWNERS[name]
            assert owner_field in owner.model_fields, f"EntryRow.{name} mirrors no {owner.__name__} field"
            row = _inner_types(EntryRow.model_fields[name].annotation)
            owned = _inner_types(owner.model_fields[owner_field].annotation)
            assert row == owned, f"type drift on {name!r}: EntryRow {row} != {owner.__name__}.{owner_field} {owned}"
        for name, owner_field in sorted(EDGE_ROW_MIRROR_OWNERS.items()):
            assert owner_field in Edge.model_fields, f"EdgeRow.{name} mirrors no Edge field"
            row = _inner_types(EdgeRow.model_fields[name].annotation)
            owned = _inner_types(Edge.model_fields[owner_field].annotation)
            assert row == owned, f"type drift on {name!r}: EdgeRow {row} != Edge.{owner_field} {owned}"
        version_extra = set(VersionRow.model_fields) - set(EntryRow.model_fields)
        assert version_extra == set(VERSION_ROW_MIRROR_OWNERS)
        for name, owner_field in sorted(VERSION_ROW_MIRROR_OWNERS.items()):
            assert owner_field in Version.model_fields, f"VersionRow.{name} mirrors no Version field"
            row = _inner_types(VersionRow.model_fields[name].annotation)
            owned = _inner_types(Version.model_fields[owner_field].annotation)
            assert row == owned, f"type drift on {name!r}: VersionRow {row} != Version.{owner_field} {owned}"

    def test_non_entry_mirrors_resolve_to_version_and_edge(self) -> None:
        assert ENTRY_ROW_MIRROR_OWNERS["version"] == (Version, "number")
        assert EDGE_ROW_MIRROR_OWNERS["type"] == "edge_type"
        assert EDGE_ROW_MIRROR_OWNERS["target"] == "target"
        assert EDGE_ROW_MIRROR_OWNERS["weight"] == "weight"
        assert EDGE_ROW_MIRROR_OWNERS["distance"] == "distance"

    def test_query_fields_never_exist_on_any_model(self) -> None:
        models: tuple[type[BaseModel], ...] = (Entry, Chunk, Version, Edge)
        # A node's depth is a fact of the walk, as an entry row's query fields are facts of the call.
        walk_fields = set(Node.model_fields) - set(EntryRow.model_fields)
        assert walk_fields == {"depth"}
        for name in sorted(ENTRY_ROW_QUERY_FIELDS | walk_fields):
            for model in models:
                assert name not in model.model_fields, f"query field {name!r} leaked onto {model.__name__}"


# ---------------------------------------------------------------------------
# Entry.to_row — the projection seam
# ---------------------------------------------------------------------------


class TestEntryToRow:
    def test_projection_covers_every_entry_owned_mirror(self) -> None:
        text = Entry(path=Path("/docs/a.md"), content="hello", mime_type="text/markdown", executable=True)
        binary = Entry(path=Path("/docs/b.pdf"), data=b"%PDF-1.4 hello", deleted_at=datetime.now(UTC))
        for name in ENTRY_OWNED_MIRRORS:
            # A text entry carries no bytes, no render state and no tombstone; the bytes entry does.
            entry = binary if getattr(text, name) is None else text
            obs = entry.to_row()
            assert getattr(obs, name) == getattr(entry, name), f"mirror {name!r} not projected"
            assert getattr(obs, name) is not None, f"mirror {name!r} unexercised by this entry"

    def test_non_entry_mirrors_stay_unpopulated(self) -> None:
        obs = Entry(path=Path("/a.md"), content="x").to_row()
        owned_elsewhere = ENTRY_ROW_MIRROR_FIELDS - ENTRY_OWNED_MIRRORS
        assert owned_elsewhere == {"version"}
        for name in owned_elsewhere:
            assert getattr(obs, name) is None
            assert name not in obs.populated

    def test_vid_is_a_field_no_model_owns(self) -> None:
        """The vid is worked out when a row is produced, so no model mirrors it and a projection leaves it out."""
        assert "vid" in ENTRY_ROW_QUERY_FIELDS
        obs = Entry(path=Path("/a.md"), content="x").to_row()
        assert obs.vid is None
        assert "vid" not in obs.populated

    def test_query_fields_come_from_the_operation(self) -> None:
        # The projection takes no query fact: an operation builds the hit that holds one.
        entry = Entry(path=Path("/a.md"), content="x")
        with pytest.raises(TypeError):
            entry.to_row(score=0.5)  # ty: ignore[unknown-argument]
        region = SearchRegion(start=1, end=1, score=0.5)
        ranked = SearchHit(path=entry.path, score=0.5, regions=(region,))
        assert ranked.score == 0.5
        assert ranked.regions == (region,)
        line = GrepLine(number=1, start=1, end=1, content="x")
        assert GrepHit(path=entry.path, lines=(line,)).lines == (line,)

    def test_no_query_facts_unless_supplied(self) -> None:
        obs = Entry(path=Path("/a.md"), content="x").to_row()
        assert not {"score", "matches"} & (set(EntryRow.model_fields) | ENTRY_ROW_QUERY_FIELDS)
        # The projection is an entry row and no node, so it has no depth; no row has a degree.
        assert type(obs) is EntryRow
        assert not {"depth", "in_degree", "out_degree"} & set(EntryRow.model_fields)
        assert not {"in_degree", "out_degree"} & (set(Node.model_fields) | set(EdgeRow.model_fields))
        bare = GrepHit(path=Path("/a.md"))
        assert (bare.lines, bare.count) == (None, None)
        assert SearchHit(path=Path("/a.md"), score=0.5).regions == ()


# ---------------------------------------------------------------------------
# The entry row's populated-field mask
# ---------------------------------------------------------------------------


class TestEntryRowPopulatedMask:
    def test_defaults_to_non_none_supplied_fields(self) -> None:
        obs = EntryRow(path=Path("/a.md"), kind="file", content=None)
        assert obs.populated == frozenset({"path", "kind"})

    def test_non_content_kinds_never_carry_content_metrics(self) -> None:
        # The model owns the rule: a storage NOT NULL default (or a wire
        # peer) claiming a directory size is nulled at construction, and a
        # stamped mask still reports the metric as fetched-and-null.
        stamped = EntryRow(
            path=Path("/d"), kind="directory", size_bytes=5, populated=frozenset({"path", "kind", "size_bytes"})
        )
        assert stamped.size_bytes is None
        assert "size_bytes" in stamped.populated
        wire = EntryRow.model_validate({"path": "/d", "kind": "directory", "size_bytes": 5})
        assert wire.size_bytes is None
        assert EntryRow(path=Path("/f"), kind="file", size_bytes=5).size_bytes == 5
        # An unfetched kind cannot be judged, so the metric is left alone.
        assert EntryRow(path=Path("/x"), size_bytes=5).size_bytes == 5

    def test_explicit_mask_wins_over_derivation(self) -> None:
        # A fetched-but-null column stays in the mask: the mask records what
        # the call fetched, not which values happen to be non-null.
        obs = EntryRow(path=Path("/a.md"), populated=frozenset({"path", "content"}))
        assert obs.content is None
        assert obs.populated == frozenset({"path", "content"})

    def test_to_row_populates_every_entry_owned_mirror(self) -> None:
        obs = Entry(path=Path("/a.md"), content="x").to_row()
        assert obs.populated == ENTRY_OWNED_MIRRORS

    def test_a_hit_masks_the_query_facts_it_is_built_with(self) -> None:
        assert SearchHit(path=Path("/a.md"), score=0.5).populated == {"path", "score"}
        assert GrepHit(path=Path("/a.md"), count=2).populated == {"path", "count"}
        line = GrepLine(number=1, start=1, end=1, content="x")
        assert GrepHit(path=Path("/a.md"), lines=(line,)).populated == {"path", "lines"}

    def test_rebasing_preserves_the_mask(self) -> None:
        obs = EntryRow(path=Path("/docs/a.md"), populated=frozenset({"path", "content"}))
        assert obs.with_mount("/data").populated == frozenset({"path", "content"})

    def test_the_mask_crosses_as_json_in_sorted_order_and_is_the_same_after_a_hop(self) -> None:
        # A set has no order of its own, so an answer and its replay must print one mask the same way.
        obs = Entry(path=Path("/a.md"), content="x").to_row()
        wire = obs.model_dump_json()
        assert json.loads(wire)["populated"] == sorted(obs.populated)
        assert EntryRow.model_validate_json(wire).model_dump_json() == wire
        assert obs.model_dump(mode="json")["populated"] == sorted(obs.populated)
        # In process the mask stays a set.
        assert obs.model_dump()["populated"] == obs.populated


# ---------------------------------------------------------------------------
# Mount rebasing — copy-returning, never in place
# ---------------------------------------------------------------------------


class TestMountRebasing:
    def test_entry_with_mount_returns_rebased_copy(self) -> None:
        entry = Entry(path=Path("/docs/a.md"), content="x")
        rebased = entry.with_mount("/data")
        assert rebased.path == "/data/docs/a.md"
        assert isinstance(rebased.path, Path)
        assert rebased.name == "a.md"
        assert rebased.content_hash == entry.content_hash
        assert entry.path == "/docs/a.md"  # original untouched

    def test_entry_without_mount_inverts_with_mount(self) -> None:
        entry = Entry(path=Path("/data/docs/a.md"), content="x")
        local = entry.without_mount("/data")
        assert local.path == "/docs/a.md"
        assert local.with_mount("/data").path == entry.path

    def test_root_entry_takes_the_mount_leaf_name(self) -> None:
        root = Entry(path=Path("/"))
        mounted = root.with_mount("/data")
        assert mounted.path == "/data"
        assert mounted.name == "data"
        assert mounted.without_mount("/data").name == root.name

    def test_non_boundary_prefix_is_rejected(self) -> None:
        entry = Entry(path=Path("/mnt/foobar/x.md"), content="x")
        with pytest.raises(ValueError, match="not within mount"):
            entry.without_mount("/mnt/foo")

    def test_a_node_rebases_as_frozen_copy(self) -> None:
        obs = Node(path=Path("/docs/a.md"), depth=2)
        rebased = obs.with_mount("/data")
        assert rebased.path == "/data/docs/a.md"
        assert rebased.depth == 2
        assert obs.path == "/docs/a.md"
        assert rebased.without_mount("/data") == obs
        # A score lives on a search hit, and it crosses a mount the same way.
        hit = SearchHit(path=Path("/docs/a.md"), score=0.5)
        moved = hit.with_mount("/data")
        assert (moved.path, moved.score, hit.path) == ("/data/docs/a.md", 0.5, "/docs/a.md")
        assert moved.without_mount("/data") == hit

    def test_an_edge_row_rebase_carries_its_target(self) -> None:
        edge = EdgeRow(source=Path("/a.md"), target=Path("/b.md"), type="links")
        rebased = edge.with_mount("/data")
        assert rebased.target == "/data/b.md"
        assert (rebased.path, rebased.source) == ("/data/a.md", "/data/a.md")
        assert rebased.without_mount("/data") == edge


# ---------------------------------------------------------------------------
# Entry.with_content — content replacement, copy-returning
# ---------------------------------------------------------------------------


class TestWithContent:
    def test_returns_refreshed_copy(self) -> None:
        entry = Entry(path=Path("/docs/a.md"), content="old")
        updated = entry.with_content("new content")
        assert updated.content == "new content"
        assert updated.content_hash != entry.content_hash
        assert updated.size_bytes == len(b"new content")
        assert entry.content == "old"  # original untouched

    def test_metrics_match_fresh_construction(self) -> None:
        updated = Entry(path=Path("/a.md"), content="seed").with_content("hello\nworld")
        fresh = Entry(path=Path("/a.md"), content="hello\nworld")
        for field in ("content_hash", "size_bytes", "lines"):
            assert getattr(updated, field) == getattr(fresh, field), field

    def test_directory_rejected(self) -> None:
        with pytest.raises(ValueError, match="Cannot set content on a directory"):
            Entry(path=Path("/docs")).with_content("x")

    def test_null_bytes_rejected(self) -> None:
        entry = Entry(path=Path("/a.md"), content="ok")
        with pytest.raises(ValueError, match="null bytes"):
            entry.with_content("bad\x00byte")


# ---------------------------------------------------------------------------
# Version — creation, payloads, reconstruction
# ---------------------------------------------------------------------------


def _full_metrics(content: str) -> tuple[str, int, int]:
    encoded = content.encode()
    return hashlib.sha256(encoded).hexdigest(), len(encoded), content.count("\n") + 1 if content else 0


def _version(number: int, content: str, prev: str | None, **kwargs: object) -> Version:
    return Version.create(
        file=Path("/a.md"),
        number=number,
        version_content=content,
        prev_content=prev,
        authority=Authority.of(Principal("auto")),
        **kwargs,  # ty: ignore[invalid-argument-type]
    )


class TestVersion:
    def test_v1_row_is_a_snapshot(self) -> None:
        row = _version(1, "hello", None, force_snapshot=True)
        assert row.file == "/a.md"
        assert row.payload_kind == "snapshot"
        assert row.content == "hello"
        assert row.version_diff is None

    def test_diff_row_keeps_full_content_metrics(self) -> None:
        row = _version(2, "hello\nworld", "hello")
        assert row.payload_kind == "diff"
        assert row.content is None  # diff rows store no snapshot text
        assert row.version_diff
        assert row.stored_payload() == row.version_diff
        # metrics describe the full version content, not the stored diff
        full_hash, full_size, full_lines = _full_metrics("hello\nworld")
        assert row.content_hash == full_hash
        assert row.size_bytes == full_size
        assert row.lines == full_lines

    def test_hydrated_diff_row_is_never_re_measured(self) -> None:
        # A stored diff row round-trips: construction must keep the explicit
        # full-content metrics rather than measuring the diff payload.
        row = _version(2, "hello\nworld", "hello")
        hydrated = Version(**row.model_dump())
        assert hydrated.content_hash == row.content_hash
        assert hydrated.size_bytes == row.size_bytes
        assert hydrated.lines == row.lines
        assert not hasattr(Version, "reconstruct")

    def test_stored_payload_must_exist(self) -> None:
        hollow = Version(file=Path("/a.md"), number=1, payload_kind="snapshot", content_hash="0" * 64)
        with pytest.raises(ValueError, match="missing stored payload"):
            hollow.stored_payload()

    def test_both_payloads_rejected(self) -> None:
        with pytest.raises(ValidationError, match="must not set both"):
            Version(
                file=Path("/a.md"),
                number=1,
                payload_kind="snapshot",
                content="x",
                version_diff="y",
                content_hash="0" * 64,
            )

    def test_null_bytes_in_payloads_rejected(self) -> None:
        with pytest.raises(ValidationError, match="null bytes"):
            Version(file=Path("/a.md"), number=1, payload_kind="diff", version_diff="a\x00b", content_hash="0" * 64)

    def test_number_and_file_are_validated(self) -> None:
        with pytest.raises(ValidationError, match="number must be >= 1"):
            Version(file=Path("/a.md"), number=0, payload_kind="snapshot", content="x", content_hash="0" * 64)
        with pytest.raises(ValidationError, match="file must reference a file"):
            Version(file=Path("/"), number=1, payload_kind="snapshot", content="x", content_hash="0" * 64)

    def test_version_payload_kind_shape_validation(self) -> None:
        live = Version(
            file=Path("/a.md"),
            number=1,
            payload_kind="live",
            source="text",
            lines_added=3,
            lines_removed=0,
            content_hash="0" * 64,
        )
        assert live.payload_kind == "live" and live.source == "text"
        assert (live.lines_added, live.lines_removed) == (3, 0)
        with pytest.raises(ValueError, match="live-body"):
            live.stored_payload()
        with pytest.raises(ValidationError, match="live-body"):
            Version(file=Path("/a.md"), number=1, payload_kind="live", content="x", content_hash="0" * 64)
        with pytest.raises(ValidationError, match="live-body"):
            Version(file=Path("/a.md"), number=1, payload_kind="live", data=b"x", content_hash="0" * 64)
        with pytest.raises(ValidationError, match="diff version row"):
            Version(file=Path("/a.md"), number=1, payload_kind="diff", content="x", content_hash="0" * 64)
        with pytest.raises(ValidationError, match="diff version row"):
            Version(file=Path("/a.md"), number=1, payload_kind="diff", data=b"x", content_hash="0" * 64)
        with pytest.raises(ValidationError, match="snapshot version row"):
            Version(file=Path("/a.md"), number=1, payload_kind="snapshot", version_diff="d", content_hash="0" * 64)
        with pytest.raises(ValidationError, match="tail version row"):
            Version(file=Path("/a.md"), number=2, payload_kind="tail", version_diff="d", content_hash="0" * 64)


# ---------------------------------------------------------------------------
# Chunk — split derivation and validation
# ---------------------------------------------------------------------------


class TestChunk:
    def test_small_content_yields_single_whole_chunk(self, grammars: GrammarPool) -> None:
        chunks = Chunk.split(file=Path("/docs/a.md"), content="hello\nworld", ext="md", grammars=grammars)
        assert len(chunks) == 1
        (c,) = chunks
        assert c.file == "/docs/a.md"
        assert c.chunk_index == 0
        assert c.content == "hello\nworld"
        assert (c.line_start, c.line_end) == (1, 2)
        assert c.content_hash == hashlib.sha256(b"hello\nworld").hexdigest()

    def test_sub_gram_content_produces_no_chunks(self, grammars: GrammarPool) -> None:
        assert Chunk.split(file=Path("/a.md"), content="hi", ext="md", grammars=grammars) == []

    def test_indexes_enumerate_the_split_in_order(self, grammars: GrammarPool) -> None:
        chunks = Chunk.split(
            file=Path("/big.txt"), content="x" * 5000, ext="txt", grammars=grammars
        )  # one line, three slices
        assert [c.chunk_index for c in chunks] == [0, 1, 2]
        assert all((c.line_start, c.line_end) == (1, 1) for c in chunks)
        assert sum(len(c.content) for c in chunks) == 5000

    def test_split_batch_matches_per_file_splits_across_routes(self, grammars: GrammarPool) -> None:
        notebook = json.dumps(
            {"cells": [{"cell_type": "code", "source": "value = 42\n"}], "metadata": {}, "nbformat": 4},
        )
        files = [
            (Path("/src/mod.py"), "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(40)), "py"),
            (Path("/nb.ipynb"), notebook, "ipynb"),
            (Path("/notes.txt"), "plain text here\n" * 10, "txt"),
            (Path("/tiny.py"), "hi", "py"),  # sub-trigram: no chunks
            # Junk kernel metadata: degrades to the default grammar, both forms.
            (
                Path("/bad-kernel.ipynb"),
                json.dumps(
                    {
                        "cells": [{"cell_type": "code", "source": "value = 43\n"}],
                        "metadata": {"kernelspec": {"language": 42}},
                    },
                ),
                "ipynb",
            ),
        ]
        batch = Chunk.split_batch(files, grammars=grammars)
        assert batch == [
            Chunk.split(file=file, content=content, ext=ext, grammars=grammars) for file, content, ext in files
        ]
        assert batch[3] == []

    def test_notebooks_split_by_cell_source(self, grammars: GrammarPool) -> None:
        notebook = json.dumps(
            {
                "cells": [
                    {"cell_type": "code", "source": ["print('hello')\n", "print('world')\n"]},
                    {"cell_type": "markdown", "source": ["# Title\n"]},
                ],
                "metadata": {},
                "nbformat": 4,
            },
        )
        chunks = Chunk.split(file=Path("/nb.ipynb"), content=notebook, ext="ipynb", grammars=grammars)
        assert chunks
        joined = "\n".join(c.content for c in chunks)
        assert "print('hello')" in joined
        assert '"cells"' not in joined  # cell sources, never the raw JSON

    def test_shape_validation(self) -> None:
        with pytest.raises(ValidationError, match="null bytes"):
            Chunk(file=Path("/a.md"), chunk_index=0, line_start=1, line_end=1, content="a\x00b")
        with pytest.raises(ValidationError, match="chunk_index must be >= 0"):
            Chunk(file=Path("/a.md"), chunk_index=-1, line_start=1, line_end=1, content="x")
        with pytest.raises(ValidationError, match="invalid line range"):
            Chunk(file=Path("/a.md"), chunk_index=0, line_start=5, line_end=2, content="x")
        with pytest.raises(ValidationError, match="file must reference a file"):
            Chunk(file=Path("/"), chunk_index=0, line_start=1, line_end=1, content="x")


# ---------------------------------------------------------------------------
# Edge — endpoint and type validation
# ---------------------------------------------------------------------------


class TestEdge:
    def test_valid_edge_defaults(self) -> None:
        edge = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="imports")
        assert edge.weight is None
        assert edge.distance is None

    def test_root_endpoint_rejected(self) -> None:
        with pytest.raises(ValidationError, match="source must not be the root"):
            Edge(source=Path("/"), target=Path("/b.md"), edge_type="imports")

    def test_meta_endpoint_rejected(self) -> None:
        with pytest.raises(ValidationError, match="target must not be a reserved metadata path"):
            Edge(source=Path("/a.md"), target=Path("/.vfs/trash/x"), edge_type="imports")

    def test_an_end_beneath_the_meta_root_is_admitted_outside_the_trash(self) -> None:
        for refused in ("/.vfs", "/.vfs/trash", "/.vfs/trash/x"):
            with pytest.raises(ValidationError, match="must not be a reserved metadata path"):
                Edge(source=Path(refused), target=Path("/a.md"), edge_type="uses")
        edge = Edge(source=Path("/a.md"), target=Path("/.vfs/bin/x"), edge_type="uses")
        assert edge.target == "/.vfs/bin/x"

    def test_unlawful_edge_type_rejected(self) -> None:
        for bad in ("im/ports", "", ".."):
            with pytest.raises(ValidationError, match="edge_type"):
                Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type=bad)

    def test_reserved_fs_type_rejected(self) -> None:
        with pytest.raises(ValidationError, match="reserved for the storage-minted hierarchy mirror"):
            Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="fs")

    @pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan")])
    def test_non_finite_weight_and_distance_rejected(self, bad: float) -> None:
        with pytest.raises(ValidationError, match="weight must be finite"):
            Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="imports", weight=bad)
        with pytest.raises(ValidationError, match="distance must be finite"):
            Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="imports", distance=bad)

    def test_both_non_finite_fields_report_independently(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            Edge(
                source=Path("/a.md"),
                target=Path("/b.md"),
                edge_type="imports",
                weight=float("nan"),
                distance=float("inf"),
            )
        locs = {err["loc"] for err in exc_info.value.errors()}
        assert locs == {("weight",), ("distance",)}

    @pytest.mark.parametrize("value", [0.0, -0.0, 0.5, -2.5, 1.7976931348623157e308, None])
    def test_finite_weight_and_distance_accepted(self, value: float | None) -> None:
        edge = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="imports", weight=value, distance=value)
        assert edge.weight == value and edge.distance == value


# ---------------------------------------------------------------------------
# Row behavior
# ---------------------------------------------------------------------------


class TestRows:
    def test_frozen(self) -> None:
        obs = Node(path=Path("/a.md"), depth=0)
        with pytest.raises(ValidationError):
            obs.depth = 1  # ty: ignore[invalid-assignment]
        hit = SearchHit(path=Path("/a.md"), score=0.5)
        with pytest.raises(ValidationError):
            hit.score = 1.0  # ty: ignore[invalid-assignment]

    def test_path_is_branded_and_canonical(self) -> None:
        # deliberately unwrapped: canonicalization must happen in model validation
        obs = EntryRow(path="docs/../a.md")
        assert isinstance(obs.path, Path)
        assert obs.path == "/a.md"
        assert obs.path.name == "a.md"

    def test_edge_mirrors_surface_on_an_edge_row(self) -> None:
        edge = EdgeRow(source=Path("/a.md"), type="references", target=Path("/b.md"), weight=0.5, distance=1.5)
        assert edge.type == "references"
        assert edge.weight == 0.5
        assert edge.distance == 1.5

    def test_branded_path_row_equals_gated_row(self) -> None:
        # Backend assembly hands model_validate a pre-branded path; every
        # row shape must equal the str-gated form field-for-field.
        lines = (GrepLine(number=2, start=1, end=3, content="x"), GrepLine(number=9, start=9, end=9, content="y"))
        regions = (SearchRegion(start=1, end=3, score=0.5, content="x"),)
        shapes: list[tuple[type[EntryRow], dict[str, object]]] = [
            (EntryRow, {"path": "/src/a.py"}),
            (EntryRow, {"path": "/src/a.py", "kind": "file", "size_bytes": 10, "content": "x\n", "version": 2}),
            (EntryRow, {"path": "/src/a.py", "kind": "directory", "size_bytes": 7}),
            (Node, {"path": "/src/a.py", "kind": "file", "depth": 2}),
            (GrepHit, {"path": "/src/a.py", "lines": lines, "count": None, "mime_type": None}),
            (GrepHit, {"path": "/src/a.py", "lines": lines, "populated": frozenset({"path", "lines"})}),
            (SearchHit, {"path": "/src/a.py", "score": 0.5, "regions": regions}),
        ]
        for row, values in shapes:
            gated = row.model_validate(values)
            branded = row.model_validate({**values, "path": Path("/src/a.py")})
            for field in row.model_fields:
                assert getattr(gated, field) == getattr(branded, field)
            assert gated.model_fields_set == branded.model_fields_set
            assert gated.model_dump() == branded.model_dump()

    def test_lines_and_regions_carry_their_own_text(self) -> None:
        region = SearchRegion(start=10, end=42, content="def login(): ...", score=0.91)
        line = GrepLine(number=5, start=3, end=7, content="retry()")
        ranked = SearchHit(path=Path("/src/auth.py"), regions=(region,), score=0.91)
        found = GrepHit(path=Path("/src/auth.py"), lines=(line,))
        assert ranked.content is None and found.content is None  # the file's own content was never fetched
        assert found.lines is not None
        assert "number" not in SearchRegion.model_fields  # a region is matched whole and names no line
        assert ranked.regions[0].score == 0.91  # per-region relevance
        assert found.lines[0].number == 5  # grep hit line
        assert not {"score"} & (set(GrepLine.model_fields) | set(GrepHit.model_fields))  # grep carries no relevance
        assert [r.content for r in ranked.regions] + [m.content for m in found.lines] == ["def login(): ...", "retry()"]

    def test_a_region_preview_travels_with_its_bounds_inside_the_region(self) -> None:
        hit = SearchRegion(start=10, end=42, score=0.5, preview="**login**", preview_start=12, preview_end=13)
        assert (hit.preview_start, hit.preview_end) == (12, 13)
        assert SearchRegion(start=1, end=1, score=0.5).preview is None
        assert "preview" not in GrepLine.model_fields  # grep never fills the preview
        with pytest.raises(ValidationError, match="set together"):
            SearchRegion(start=10, end=42, score=0.5, preview="text")
        with pytest.raises(ValidationError, match="set together"):
            SearchRegion(start=10, end=42, score=0.5, preview_start=12, preview_end=13)
        with pytest.raises(ValidationError, match="fall outside"):
            SearchRegion(start=10, end=42, score=0.5, preview="text", preview_start=9, preview_end=13)
        with pytest.raises(ValidationError, match="fall outside"):
            SearchRegion(start=10, end=42, score=0.5, preview="text", preview_start=13, preview_end=12)


class TestVersionAttribution:
    """Every version row names the actor and the subjects it was written for."""

    def _row(self, authority: Authority | None) -> Version:
        return Version.create(file=Path("/a.md"), number=1, version_content="x", prev_content=None, authority=authority)

    def test_a_subject_acting_as_itself(self) -> None:
        row = self._row(Authority.of(Principal("alice"), source_identity="idp|alice"))
        assert (row.actor, row.subjects, row.provenance) == ("alice", ("alice",), "constructed")
        assert row.source_identity == "idp|alice"

    def test_an_actor_working_for_a_set_keeps_the_pair_apart(self) -> None:
        bot = Principal("bot", kind="service")
        row = self._row(Authority.on_behalf_of({Principal("bob"), Principal("alice")}, actor=bot))
        assert row.actor == "bot"
        assert row.subjects == ("alice", "bob")

    def test_the_system_actor_has_no_subjects(self) -> None:
        row = self._row(Authority.system())
        assert (row.actor, row.subjects, row.provenance, row.source_identity) == ("system", (), "system", None)

    def test_no_authority_records_nothing(self) -> None:
        row = self._row(None)
        assert (row.actor, row.subjects, row.provenance, row.source_identity) == (None, (), None, None)

    def test_attested_version_survives_model_round_trip(self) -> None:
        row = Version(
            file=Path("/shared.md"),
            number=1,
            content="hello",
            content_hash=content_digest("hello"),
            actor="room-bridge",
            subjects=("a", "b"),
            provenance="attested",
            source_identity="room-bridge",
        )
        restored = Version.model_validate_json(row.model_dump_json())
        assert restored == row
        assert restored.provenance == "attested"
        for prov in ("edge", "constructed", "system", None):
            v = row.model_copy(update={"provenance": prov})
            assert Version.model_validate_json(v.model_dump_json()).provenance == prov
        with pytest.raises(ValidationError):
            Version.model_validate({**row.model_dump(), "provenance": "forged"})


# ---------------------------------------------------------------------------
# Bytes bodies — a bytes-sourced entry and its version row
# ---------------------------------------------------------------------------


class TestBytesEntries:
    def test_a_bytes_body_makes_the_entry_bytes_sourced_and_pending(self) -> None:
        entry = Entry(path=Path("/docs/r.pdf"), data=b"%PDF-1.4\x00\xff")
        assert entry.source == "bytes"
        assert entry.render_status == "pending"
        assert entry.content is None
        assert entry.kind == "file"
        assert entry.mime_type == "application/pdf"

    def test_metrics_describe_the_bytes_and_lines_are_the_renderings(self) -> None:
        body = b"\x00\x01" * 500
        entry = Entry(path=Path("/blob.bin"), data=body)
        assert entry.content_hash == hashlib.sha256(body).hexdigest()
        assert entry.size_bytes == 1000
        assert entry.lines == 0

    def test_the_declared_type_only_narrows_what_magic_allows(self) -> None:
        zipped = b"PK\x03\x04" + bytes(12)
        docx = Entry(path=Path("/a.docx"), data=zipped).mime_type
        assert docx is not None
        assert docx.endswith("wordprocessingml.document")
        assert Entry(path=Path("/a.bin"), data=zipped, mime_type="text/plain").mime_type == "application/zip"
        assert Entry(path=Path("/a.bin"), data=b"\x01\x02", mime_type="application/x-custom").mime_type == (
            "application/x-custom"
        )

    def test_text_and_bytes_never_share_a_body(self) -> None:
        with pytest.raises(ValidationError, match="text or bytes, never both"):
            Entry(path=Path("/a.md"), content="x", data=b"y")

    def test_bytes_on_a_directory_or_the_root_are_refused_like_content(self) -> None:
        with pytest.raises(ValidationError, match="directory carries no content"):
            Entry(path=Path("/d"), kind="directory", data=b"y")
        with pytest.raises(ValidationError, match="carries no content"):
            Entry(path=Path("/"), data=b"y")

    def test_a_hydrated_bytes_entry_keeps_its_rows_metrics_and_rendering(self) -> None:
        # Storage hydrates a bytes entry without its body: the rendering is
        # the text, the metrics are the bytes', nothing is recomputed.
        entry = Entry(
            path=Path("/r.pdf"),
            source="bytes",
            content="# Report\n",
            content_hash="a" * 64,
            size_bytes=4096,
            lines=1,
            render_status="ok",
        )
        assert entry.source == "bytes"
        assert entry.content == "# Report\n"
        assert (entry.content_hash, entry.size_bytes, entry.lines) == ("a" * 64, 4096, 1)
        assert entry.render_status == "ok"

    def test_a_caller_supplied_status_on_a_bytes_body_is_kept(self) -> None:
        assert Entry(path=Path("/r.pdf"), data=b"%PDF-", render_status="ok").render_status == "ok"

    def test_with_content_refuses_a_bytes_sourced_entry(self) -> None:
        entry = Entry(path=Path("/r.pdf"), data=b"%PDF-")
        with pytest.raises(ValueError, match="rendering"):
            entry.with_content("x")

    def test_the_row_carries_the_bytes_as_base64_on_the_wire(self) -> None:
        body = b"\x00\xff\x10 binary"
        obs = Entry(path=Path("/b.bin"), data=body).to_row()
        assert obs.data == body
        assert {"data", "source", "render_status"} <= obs.populated
        payload = json.loads(obs.model_dump_json(exclude_none=True))
        assert payload["data"] == "AP8QIGJpbmFyeQ=="
        assert EntryRow.model_validate_json(obs.model_dump_json(exclude_none=True)).data == body


class TestBytesVersions:
    def test_a_bytes_version_is_a_snapshot_with_no_text_payload(self) -> None:
        row = Version(file=Path("/r.pdf"), number=1, payload_kind="snapshot", data=b"%PDF-", content_hash="0" * 64)
        assert row.data == b"%PDF-"

    def test_bytes_beside_a_text_payload_are_refused(self) -> None:
        with pytest.raises(ValidationError, match="data beside content"):
            Version(
                file=Path("/r.pdf"), number=1, payload_kind="snapshot", data=b"x", content="x", content_hash="0" * 64
            )
        with pytest.raises(ValidationError, match="data beside content"):
            Version(
                file=Path("/r.pdf"),
                number=2,
                payload_kind="diff",
                data=b"x",
                version_diff="d",
                content_hash="0" * 64,
            )

    def test_a_bytes_tail_row_is_allowed(self) -> None:
        row = Version(file=Path("/r.pdf"), number=2, payload_kind="tail", data=b"x", content_hash="0" * 64)
        assert (row.payload_kind, row.data, row.version_diff) == ("tail", b"x", None)

    def test_text_tail_row_stored_payload(self) -> None:
        v2 = Version(
            file=Path("/log.txt"),
            number=2,
            payload_kind="tail",
            content="world",
            content_hash=hashlib.sha256(b"hello world").hexdigest(),
            size_bytes=11,
            lines=1,
        )
        assert v2.stored_payload() == "world"


class TestLineCount:
    def test_the_one_line_count_law(self) -> None:
        assert line_count("") == 0
        assert line_count("a") == 1
        assert line_count("a\n") == 2
        assert line_count("a\nb\n") == 3
        assert Entry(path=Path("/a.md"), content="a\nb\n").lines == line_count("a\nb\n")


class TestContentDigest:
    def test_every_measure_agrees_with_the_one_digest(self) -> None:
        for text in ("ascii", "caf\u00e9 \u2603", ""):
            assert measure_text(text).content_hash == content_digest(text)
            assert content_digest(text) == content_digest(text.encode()) == hashlib.sha256(text.encode()).hexdigest()
        data = b"\x00\xffbinary"
        assert measure_bytes(data).content_hash == content_digest(data)
