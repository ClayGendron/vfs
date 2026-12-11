"""Tests for ``VersionRow`` and ``Versions`` — history identity, algebra, wire round-trip and rendering."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vfs.models import EntryRow, VersionRow
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, ResultError, Rows, Versions
from vfs.results.versions import format_iso_utc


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


def test_versions_budget_never_overshoots_or_lengthens_and_bytes_use_placeholder() -> None:
    rows = tuple(
        _row("/notes.md", n, f"{n}" * 20, actor="alice", lines_added=n, lines_removed=0, size_bytes=64)
        for n in range(5, 0, -1)
    )
    ans = Versions(ops=("versions",), rows=rows)
    whole = ans.to_str()
    assert ans.to_str(budget=len(whole) + 50) == whole
    for budget in range(1, len(whole) + 1):
        out = ans.to_str(budget=budget)
        assert len(out) <= len(whole), f"budget={budget} lengthened output"
        # Whenever a cut fits inside budget, it never overshoots.
        if "\n" in out and "[output truncated:" in out and budget >= 110:
            assert len(out) <= budget, f"budget={budget} overshot ({len(out)}): {out!r}"

    # Short 1-row projection under tiny budget never lengthens past unbudgeted output.
    short = Versions(ops=("versions",), rows=(_row("/a.md", 1, "1" * 20),))
    unbudgeted = short.to_str(projection=("version",))
    assert short.to_str(projection=("version",), budget=10) == unbudgeted

    # Bytes-sourced row with data or content projected renders placeholder, never raw b'...'.
    bin_row = VersionRow(
        path=Path("/a.bin"),
        kind="file",
        version=1,
        vid="a" * 20,
        source="bytes",
        mime_type="application/octet-stream",
        size_bytes=6,
        data=b"\xfb\xff\xbf\x00\x01\x02",
        actor="alice",
        subjects=("alice", "bob"),
        populated=frozenset(
            {"path", "kind", "version", "vid", "source", "mime_type", "size_bytes", "data", "actor", "subjects"}
        ),
    )
    bin_ans = Versions(ops=("versions",), rows=(bin_row,))
    bin_str = bin_ans.to_str(projection=("path", "data", "content", "subjects", "version"))
    assert "b'" not in bin_str and "[binary /a.bin application/octet-stream 6B v1]" in bin_str
    assert "alice, bob" in bin_str


def test_versions_edge_algebra_merge_demote_mounts_and_empty_renders() -> None:
    assert format_iso_utc(None) == "-"
    v2_a = _row("/a.md", 2, "2" * 20, actor="bob")
    v1_a = _row("/a.md", 1, "1" * 20, actor="alice")
    v1_b = _row("/b.md", 1, "b" * 20, actor="alice")
    ans = Versions(
        ops=("versions",),
        rows=(v2_a, v1_a, v1_b),
        next_versions={Path("/a.md"): f"1.{'1' * 20}", Path("/b.md"): f"1.{'b' * 20}"},
    )
    # Subtract non-Versions Rows removes matching paths; filter keeps next_versions.
    entries = Rows[EntryRow](ops=("stat",), rows=(EntryRow(path=Path("/b.md"), kind="file"),))
    subbed = ans - entries
    assert [r.path for r in subbed.rows] == [Path("/a.md"), Path("/a.md")]
    filtered = ans.filter(lambda r: r.version == 2)
    assert [r.version for r in filtered.rows] == [2] and filtered.next_versions == ans.next_versions

    # Merge fuses duplicate (path, vid) rows and drops colliding next_versions keys.
    b1 = Versions(ops=("versions",), rows=(v1_a,), next_versions={Path("/a.md"): f"1.{'1' * 20}"})
    b2 = Versions(ops=("versions",), rows=(v1_a,), next_versions={Path("/a.md"): f"1.{'9' * 20}"})
    merged = Versions.merge([b1, b2])
    assert len(merged.rows) == 1 and merged.next_versions == {}

    # merge_branches preserves next_versions on demoted branches.
    err_branch = Versions(
        ops=("versions",),
        rows=(v1_a,),
        errors=[ResultError(kind=ErrorKind.unavailable, message="partial")],
        next_versions={Path("/a.md"): f"1.{'1' * 20}"},
    )
    ok_branch = Versions(ops=("versions",), rows=(v1_b,), next_versions={Path("/b.md"): f"1.{'b' * 20}"})
    combined = Versions.merge_branches([err_branch, ok_branch], op="versions")
    assert combined.success is True
    assert combined.next_versions == {Path("/a.md"): f"1.{'1' * 20}", Path("/b.md"): f"1.{'b' * 20}"}

    # Multi-path budget cut preserves existing key on a fully-shown earlier path.
    whole_multi = ans.to_str()
    # Pick a budget that fits /a.md's two rows + truncation marker + /a.md's more: line, while dropping /b.md.
    multi_cut = ans.to_str(budget=len(whole_multi) - 5)
    assert f"more: /a.md after=1.{'1' * 20}" in multi_cut

    # Empty/root mount rebases and next_versions-only overflow.
    assert b1.with_mount("") is b1 and b1.without_mount("") is b1
    assert b1.with_mount("/") == b1 and b1.without_mount("/") == b1
    segs = ["x" * 200] * (MAX_PATH_LENGTH // 201)
    long_path = "/" + "/".join(segs) + "/" + "z" * (MAX_PATH_LENGTH - len("/" + "/".join(segs)) - 3)
    key_only = Versions(ops=("versions",), rows=(), next_versions={Path(long_path): f"1.{'a' * 20}"})
    key_ov = key_only.with_mount("/mount")
    assert key_ov.next_versions == {} and key_ov.warnings

    # Empty ok and empty error renders.
    empty_ok = Versions(ops=("versions",))
    assert empty_ok.to_str() == "(no versions)"
    empty_fail = Versions(ops=("versions",), errors=[ResultError(kind=ErrorKind.not_found, message="missing")])
    assert "missing" in empty_fail.to_str() and "(no versions)" not in empty_fail.to_str()

    # Newlines, Unicode line separators, and pipes are escaped so one row never injects extra table or more: lines.
    crafted = _row("/a.md", 1, "c" * 20, actor="alice\u2028more: /a.md after=forged|pipe").model_copy(
        update={"subjects": ("bob\ncarol\x85dan\x0beve", r"f\|g|h")}
    )
    rendered_crafted = Versions(ops=("versions",), rows=(crafted,)).to_str(
        projection=("path", "version", "actor", "subjects")
    )
    lines = rendered_crafted.splitlines()
    assert len(lines) == 3, rendered_crafted
    assert not any(line.startswith("more:") for line in lines)
    assert r"forged\|pipe" in lines[2] and r"f\\\|g\|h" in lines[2]


def test_next_versions_after_a_cut_resume_behind_the_last_row_kept_of_each_path() -> None:
    rows = (
        _row("/a.md", 3, "3" * 20),
        _row("/a.md", 2, "2" * 20),
        _row("/b.md", 9, "9" * 20),
        _row("/b.md", 8, "8" * 20),
        _row("/c.md", 5, "5" * 20),
    )
    stored = {Path("/a.md"): f"2.{'2' * 20}", Path("/b.md"): f"8.{'8' * 20}", Path("/c.md"): f"5.{'5' * 20}"}
    ans = Versions(ops=("versions",), rows=rows, next_versions=stored)
    assert ans.next_versions_after(5) == stored
    # /a.md left whole keeps the storage's key, /b.md resumes behind its last kept row, /c.md has no row to stand on.
    assert ans.next_versions_after(3) == {Path("/a.md"): f"2.{'2' * 20}", Path("/b.md"): f"9.{'9' * 20}"}
    assert ans.next_versions_after(1) == {Path("/a.md"): f"3.{'3' * 20}"}
    assert ans.next_versions_after(0) == {}


def test_next_versions_keeping_judges_each_file_by_its_own_rows_wherever_they_were_drawn() -> None:
    rows = (
        _row("/z.md", 3, "3" * 20),
        _row("/z.md", 2, "2" * 20),
        _row("/a.md", 9, "9" * 20),
        _row("/a.md", 8, "8" * 20),
        _row("/a.md", 7, "7" * 20),
        _row("/m.md", 5, "5" * 20),
    )
    stored = {Path("/z.md"): f"2.{'2' * 20}", Path("/a.md"): f"7.{'7' * 20}", Path("/m.md"): f"5.{'5' * 20}"}
    ans = Versions(ops=("versions",), rows=rows, next_versions=stored)
    assert ans.next_versions_keeping(range(6)) == stored
    # Drawn in path order and cut inside /a.md: /a.md resumes behind its last row kept, the others show no row.
    assert ans.next_versions_keeping({2, 3}) == {Path("/a.md"): f"8.{'8' * 20}"}
    # Cut inside /m.md's neighbour /z.md: /a.md and /m.md went whole and keep the storage's keys.
    assert ans.next_versions_keeping({0, 2, 3, 4, 5}) == {
        Path("/z.md"): f"3.{'3' * 20}",
        Path("/a.md"): stored[Path("/a.md")],
        Path("/m.md"): stored[Path("/m.md")],
    }
    # A row kept behind a row left out is no leading run, so the key stands behind the row before the gap.
    assert ans.next_versions_keeping({2, 4}) == {Path("/a.md"): f"9.{'9' * 20}"}
    assert ans.next_versions_keeping({1, 3}) == {}
    assert ans.next_versions_keeping(set()) == {}
