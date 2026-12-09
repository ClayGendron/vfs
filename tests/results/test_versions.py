"""Tests for ``VersionRow`` and ``Versions`` — history identity, algebra, wire round-trip and rendering."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vfs.models import EntryRow, VersionRow
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import Rows, Versions


def _row(
    path: str,
    version: int,
    vid: str,
    *,
    actor: str = "alice",
    lines_added: int | None = 3,
    lines_removed: int | None = 1,
    size_bytes: int = 128,
    content_hash: str | None = None,
) -> VersionRow:
    return VersionRow(
        path=Path(path),
        kind="file",
        version=version,
        vid=vid,
        content_hash=content_hash or (f"{version:064x}"),
        size_bytes=size_bytes,
        source="text" if lines_added is not None else "bytes",
        created_at=datetime(2026, 12, 9, 12, version, 0, tzinfo=UTC),
        actor=actor,
        provenance="constructed",
        source_identity=None,
        subjects=(actor,),
        grant_revision=1,
        lines_added=lines_added,
        lines_removed=lines_removed,
    )


def test_versions_algebra_keys_by_path_and_vid_and_rejects_mixed_row_types() -> None:
    v2 = _row("/a.md", 2, "2" * 20, actor="bob")
    v1 = _row("/a.md", 1, "1" * 20, actor="alice")
    page1 = Versions(ops=("versions",), rows=(v2,), next_versions={Path("/a.md"): f"2.{'2' * 20}"})
    page2 = Versions(ops=("versions",), rows=(v1,))

    combined = page1 | page2
    assert [(r.path, r.version) for r in combined.rows] == [(Path("/a.md"), 2), (Path("/a.md"), 1)]
    assert combined.next_versions == {}

    overlap = page1 & combined
    assert [(r.path, r.version) for r in overlap.rows] == [(Path("/a.md"), 2)]

    diff = combined - page1
    assert [(r.path, r.version) for r in diff.rows] == [(Path("/a.md"), 1)]

    entries = Rows[EntryRow](ops=("stat",), rows=(EntryRow(path=Path("/a.md"), kind="file"),))
    with pytest.raises(TypeError, match="two row types"):
        _ = page1 | entries  # ty: ignore[unsupported-operator]
    with pytest.raises(TypeError, match="two row types"):
        _ = page1 & entries  # ty: ignore[unsupported-operator]


def test_versions_mount_rebase_overflow_and_wire_round_trip() -> None:
    v1 = _row("/notes.md", 1, "a" * 20)
    ans = Versions(ops=("versions",), rows=(v1,), next_versions={Path("/notes.md"): f"1.{'a' * 20}"})

    mounted = ans.with_mount("/docs")
    assert mounted.rows[0].path == Path("/docs/notes.md")
    assert mounted.next_versions == {Path("/docs/notes.md"): f"1.{'a' * 20}"}

    unmounted = mounted.without_mount("/docs")
    assert unmounted.rows[0].path == Path("/notes.md")
    assert unmounted.next_versions == {Path("/notes.md"): f"1.{'a' * 20}"}

    payload = mounted.to_payload()
    restored = Versions.from_payload(payload)
    assert restored == mounted

    # Overflow drops the row and its continuation key with an unaddressable warning.
    segs = ["x" * 200] * (MAX_PATH_LENGTH // 201)
    long_path = "/" + "/".join(segs)
    long_path += "/" + "y" * (MAX_PATH_LENGTH - len(long_path) - 3)
    edge = Versions(
        ops=("versions",),
        rows=(_row(long_path, 1, "b" * 20),),
        next_versions={Path(long_path): f"1.{'b' * 20}"},
    )
    overflowed = edge.with_mount("/mount")
    assert overflowed.rows == ()
    assert overflowed.next_versions == {}
    assert overflowed.warnings


def test_versions_default_render_omits_hash_and_budget_cut_advances_only_to_last_shown() -> None:
    rows = (
        _row("/notes.md", 3, "3" * 20, actor="carol", lines_added=2, lines_removed=0, size_bytes=64),
        _row("/notes.md", 2, "2" * 20, actor="bob", lines_added=None, lines_removed=None, size_bytes=128),
        _row("/notes.md", 1, "1" * 20, actor="alice", lines_added=5, lines_removed=0, size_bytes=32),
    )
    ans = Versions(ops=("versions",), rows=rows, next_versions={Path("/notes.md"): f"1.{'1' * 20}"})
    rendered = ans.to_str()
    assert "carol" in rendered and "+2 -0" in rendered and "2026-12-09T12:03:00Z" in rendered
    assert "bob" in rendered and "128" in rendered
    assert f"{3:064x}" not in rendered  # no 64-char hash noise in default output
    assert f"more: /notes.md after=1.{'1' * 20}" in rendered

    # Explicit projection can still include content_hash.
    with_hash = ans.to_str(projection=("path", "version", "content_hash"))
    assert f"{3:064x}" in with_hash

    # Budget cut that leaves out row 1 must point more: at the last shown row (v2 or v3), never v1.
    cut = ans.to_str(budget=len(rendered) - 40)
    assert "[output truncated:" in cut
    assert f"after=1.{'1' * 20}" not in cut
    assert (f"after=2.{'2' * 20}" in cut) or (f"after=3.{'3' * 20}" in cut)
