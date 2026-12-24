"""Tests for vfs.paths — the path gate, Path, and the pure helpers it composes.

Self-contained: imports only from ``vfs.paths``, the op table of ``vfs.ops`` and the
authorities ``home_of`` reads (no backends, models, or fixtures).
"""

from __future__ import annotations

import posixpath
import sys
from typing import TYPE_CHECKING, cast

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

import vfs.paths as paths_module
from vfs.authority import Authority, Principal, home_of
from vfs.ops import MUTATING_OPS
from vfs.paths import (
    HOME_ROOT,
    MAX_PATH_LENGTH,
    MAX_SEGMENT_LENGTH,
    METADATA_ROOT,
    RESERVED_ROOT_NAMES,
    TRASH_ROOT,
    LocalAfter,
    Path,
    RelativePath,
    ResolvedPath,
    ResolvedRelativePath,
    address_of,
    byte_length,
    check_mount_target_path,
    check_mutable_path,
    check_reserved_path,
    check_target_path,
    compute_parent_dir,
    extract_extension,
    face_address,
    home_path,
    is_meta_path,
    is_reserved_directory,
    local_after,
    local_after_trash,
    normalize_ext_channel,
    normalize_path,
    normalize_relative_path,
    parse_kind,
    rebase_overflows,
    resolve_path,
    resolve_relative_path,
    seam_address,
    seam_trash_address,
    split_path,
    trash_address,
    validate_path,
    validate_relative_path,
    validate_segment,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def profiled_calls(function: Callable[[str], str], argument: str) -> tuple[int, str]:
    """Python and C calls made while ``function(argument)`` runs — work counted without a clock."""
    calls = 0

    def tally(frame: object, event: str, arg: object) -> None:
        nonlocal calls
        if event in ("call", "c_call"):
            calls += 1

    sys.setprofile(tally)
    try:
        result = function(argument)
    finally:
        sys.setprofile(None)
    return calls, result


# =========================================================================
# normalize_path
# =========================================================================


class TestNormalizePath:
    def test_empty_string(self):
        assert normalize_path("") == "/"

    def test_adds_leading_slash(self):
        assert normalize_path("foo.txt") == "/foo.txt"

    def test_resolves_double_slashes(self):
        assert normalize_path("/foo//bar.txt") == "/foo/bar.txt"

    def test_resolves_dot_dot(self):
        assert normalize_path("/foo/../bar.txt") == "/bar.txt"

    def test_resolves_single_dot(self):
        assert normalize_path("/foo/./bar.txt") == "/foo/bar.txt"

    def test_removes_trailing_slash(self):
        assert normalize_path("/foo/") == "/foo"

    def test_root_preserved(self):
        assert normalize_path("/") == "/"

    def test_idempotent(self):
        once = normalize_path("/foo/../bar//baz/")
        assert normalize_path(once) == once

    def test_dot_dot_at_root_clamps(self):
        assert normalize_path("/../../../etc/passwd") == "/etc/passwd"

    def test_metadata_traversal(self):
        assert normalize_path("/.vfs/../../../etc/passwd") == "/etc/passwd"

    def test_nfc_normalization(self):
        # NFD é (e + combining acute) should collapse to NFC é
        nfd = "/café"
        nfc = "/café"
        assert normalize_path(nfd) == normalize_path(nfc)

    def test_whitespace_stripped(self):
        assert normalize_path("  /foo  ") == "/foo"

    def test_only_slashes(self):
        assert normalize_path("///") == "/"

    def test_double_leading_slash_collapses_to_single_rooted_path(self):
        assert normalize_path("//src/auth.py") == "/src/auth.py"

    def test_trailing_whitespace_segment_after_collapse(self):
        # normpath can expose a trailing-space segment; the result must still be canonical.
        assert normalize_path("/a //") == "/a"

    def test_whitespace_padded_navigational_segments_collapse(self):
        # ". " is not navigational to normpath, but stripping it reveals "." — the
        # canonical form must fully collapse it, not stop one step short.
        assert normalize_path(". /") == "/"
        assert normalize_path("/foo/" + chr(0x2009) + "/") == "/foo"
        assert normalize_path(".." + chr(0x3000) + "//") == "/"

    @pytest.mark.parametrize(
        "raw",
        [
            "/a //",
            "/x/leaf //",
            "/ /",
            "/a /.",
            ". /",
            "/foo/" + chr(0x2009) + "/",
            ".." + chr(0x3000) + "//",
            "/a/./ /../b",
        ],
    )
    def test_idempotent_after_whitespace_collapse(self, raw):
        once = normalize_path(raw)
        assert normalize_path(once) == once

    def test_interior_whitespace_only_segment_collapses(self):
        # A whitespace-only segment is dropped uniformly, interior or trailing.
        assert normalize_path("/a/ /b") == "/a/b"
        assert normalize_path("/a/" + chr(0x00A0) + "/b") == "/a/b"
        assert normalize_path("/a/b/ ") == "/a/b"

    def test_normalize_is_linear(self):
        # Regression guard: a pathological "/. " repetition must not be O(n^2) in
        # Python-level work. Counted in calls, not seconds: doubling the input may at most double them.
        small, result = profiled_calls(normalize_path, "/a" + "/. " * 20_000)
        big, _ = profiled_calls(normalize_path, "/a" + "/. " * 40_000)
        assert result == "/a"
        assert big <= 2 * small + 16, (small, big)


# =========================================================================
# split_path
# =========================================================================


class TestSplitPath:
    def test_root(self):
        assert split_path(Path("/")) == ("/", "")

    def test_single_segment(self):
        assert split_path(Path("/foo")) == ("/", "foo")

    def test_nested(self):
        assert split_path(Path("/src/auth.py")) == ("/src", "auth.py")

    def test_meta_scope_path_is_literal_split(self):
        # split_path is a pure string operation, scope-unaware.
        assert split_path(Path("/.vfs/trash/2026-07-18-10/x.txt")) == (
            "/.vfs/trash/2026-07-18-10",
            "x.txt",
        )


# =========================================================================
# validate_path
# =========================================================================


class TestValidatePath:
    def test_valid_paths(self):
        valid = [
            "/src/auth.py",
            "/",
            "/a",
            "/.vfs/trash/2026-07-18-10/x.txt",
            "/documents/quarterly-report.pdf",
        ]
        for p in valid:
            ok, msg = validate_path(p)
            assert ok, f"{p!r} should be valid: {msg}"

    def test_null_byte(self):
        ok, _ = validate_path("/foo\x00bar")
        assert not ok

    @pytest.mark.parametrize(
        "ch",
        ["\x01", "\x0b", "\x1f", "\t", "\n", "\r"],
        ids=["SOH", "VT", "US", "tab", "newline", "CR"],
    )
    def test_ascii_control_chars_rejected(self, ch):
        ok, _ = validate_path(f"/foo{ch}bar")
        assert not ok

    def test_del_rejected(self):
        ok, _ = validate_path("/foo\x7fbar")
        assert not ok

    def test_c1_control_rejected(self):
        ok, _ = validate_path("/foo\x9fbar")
        assert not ok

    def test_path_too_long(self):
        ok, _ = validate_path("/" + "a" * 1024)
        assert not ok

    def test_path_at_limit(self):
        # 1024 total: "/" + 4 segments of "a" * 255 joined by "/"
        # = 1 + 1020 + 3 = 1024
        path = "/" + "/".join(["a" * 255] * 4)
        assert len(path) <= 1024
        ok, _ = validate_path(path)
        assert ok

    def test_segment_too_long(self):
        ok, _ = validate_path("/" + "a" * 256)
        assert not ok

    def test_segment_at_limit(self):
        ok, _ = validate_path("/" + "a" * 255)
        assert ok

    def test_root_accepted(self):
        ok, _ = validate_path("/")
        assert ok

    def test_meta_scope_paths_take_the_ordinary_grammar(self):
        # No per-file metadata grammar remains: any structurally-sound shape
        # under /.vfs is a lawful path, __meta__ included as a plain name.
        for p in ("/.vfs/anything/at/all", "/.vfs/__meta__", "/a/__meta__/b/__meta__/c"):
            ok, msg = validate_path(p)
            assert ok, f"{p!r} should be valid: {msg}"


# =========================================================================
# validate_segment
# =========================================================================


class TestValidateSegment:
    def test_valid_segment_returns_itself(self):
        assert validate_segment("imports", "edge_type") == "imports"

    @pytest.mark.parametrize("bad", ["", "   ", "a/b", ".", ".."])
    def test_empty_slash_and_traversal_rejected(self, bad):
        with pytest.raises(ValueError, match="label"):
            validate_segment(bad, "label")

    @pytest.mark.parametrize("bad", ["a\x00b", "a\nb", "a\x7fb", "bad‮", "a﻿b", "a" + chr(0xD800) + "b"])
    def test_gate_rejected_characters_rejected(self, bad):
        with pytest.raises(ValueError, match="label"):
            validate_segment(bad, "label")


# =========================================================================
# check_mutable_path
# =========================================================================


class TestCheckMutablePath:
    def test_root_is_not_mutable(self):
        assert check_mutable_path(Path("/")) == (False, "Cannot mutate root path")

    def test_reserved_metadata_root_is_not_mutable(self):
        assert check_mutable_path(Path(METADATA_ROOT)) == (False, "Cannot mutate reserved metadata root '/.vfs'")

    def test_non_metadata_paths_are_mutable(self):
        assert check_mutable_path(Path("/src/auth.py")) == (True, "")

    def test_nothing_beneath_the_meta_root_is_mutable_outside_the_trash_view(self):
        # vfs keeps /.vfs for what it serves; the trash region keeps the verbs it serves.
        refusal = (False, "Cannot mutate beneath the reserved tree '/.vfs'")
        for path in ("/.vfs/docs/x.txt", "/.vfs/bin", "/.vfs/trashy/x"):
            for op in (None, *sorted(MUTATING_OPS)):
                assert check_mutable_path(Path(path), verb=op) == refusal, (path, op)
        assert check_mutable_path(Path("/.vfs/trash")) == (True, "")
        trash = (False, "Cannot mutate the trash view beneath '/.vfs/trash'")
        assert check_mutable_path(Path("/.vfs/trash/x.txt")) == trash
        for path in ("/.vfsx/a", "/d/.vfs/x"):
            assert check_mutable_path(Path(path)) == (True, ""), path

    def test_restore_names_a_path_beneath_the_trash_head(self):
        # Of the mutating verbs, restore and destroy alone name a deleted row by its trash path.
        beneath = Path("/.vfs/trash/x.txt")
        refusal = (False, "Cannot mutate the trash view beneath '/.vfs/trash'")
        for check in (check_reserved_path, check_mutable_path):
            passed = [op for op in sorted(MUTATING_OPS) if check(beneath, verb=op) == (True, "")]
            assert passed == ["destroy", "restore"], check
            assert check(beneath) == refusal
        resolved = [
            op for op in sorted(MUTATING_OPS) if resolve_path(str(beneath), mutation=True, verb=op).path == beneath
        ]
        assert resolved == ["destroy", "restore"]
        assert resolve_path(beneath, mutation=True, verb="restore").path == beneath
        assert resolve_path(beneath, mutation=True, verb="destroy").path == beneath
        assert resolve_path(str(beneath), mutation=True) == ResolvedPath(None, refusal[1])

    def test_restore_names_no_deleted_row_beneath_the_meta_root(self):
        # A restore writes a live row at the stored path, so the path it names is judged there too.
        refusal = (False, "Cannot mutate beneath the reserved tree '/.vfs'")
        for path in ("/.vfs/trash/.vfs", "/.vfs/trash/.vfs/bin/x", "/.vfs/trash/.vfs/trash/x"):
            for check in (check_reserved_path, check_mutable_path):
                assert check(Path(path), verb="restore") == refusal, (path, check)
            assert check_target_path(Path(path), verb="restore") == refusal, path
            assert check_target_path(Path(path), verb="destroy") == (True, ""), path
        for path in ("/.vfs/trash/.vfsx/a", "/.vfs/trash/d/.vfs/x"):
            assert check_mutable_path(Path(path), verb="restore") == (True, ""), path

    def test_destroy_names_the_trash_and_nothing_else(self):
        # In a mount's own coordinates destroy takes the head or a trash path, and no live address.
        message = "destroy acts on the trash: delete the entry, then destroy `/trash/<path>`"
        for path in ("/", "/a.txt", "/.vfs", "/.vfs/docs/x.txt", "/.vfs/trashy"):
            assert check_target_path(Path(path), verb="destroy") == (False, message), path
        for path in ("/.vfs/trash", "/.vfs/trash/a.txt"):
            assert check_target_path(Path(path), verb="destroy") == (True, ""), path
        heads = [op for op in sorted(MUTATING_OPS) if check_target_path(Path("/.vfs/trash"), verb=op)[0]]
        assert heads == ["destroy"]
        assert check_target_path(Path("/a.txt"), verb="write") == (True, "")

    def test_the_reserved_half_holds_in_any_mounts_coordinates(self):
        # The router runs it on the mount-local path: the root passes
        # (a mount's root is a lawful target there), the reserved space never does.
        assert check_reserved_path(Path("/")) == (True, "")
        assert check_reserved_path(Path("/.vfs/docs/x.txt")) == (
            False,
            "Cannot mutate beneath the reserved tree '/.vfs'",
        )
        assert check_reserved_path(Path("/.vfs/trash")) == (True, "")
        assert check_reserved_path(Path(METADATA_ROOT)) == check_mutable_path(Path(METADATA_ROOT))
        assert check_reserved_path(Path("/.vfs/trash/x.txt")) == check_mutable_path(Path("/.vfs/trash/x.txt"))

    def test_address_of_names_the_row_and_its_side(self):
        assert address_of("/d/f.md") == ("/d/f.md", False)
        assert address_of("/.vfs/trash/d/f.md") == ("/d/f.md", True)
        assert address_of("/.vfs/trash") == ("/", True)
        assert address_of("/.vfs/trashy/x") == ("/.vfs/trashy/x", False)
        assert address_of("/.vfs/docs/x").meta is True and address_of("/.vfs/trash/.vfs/docs/x").meta is True
        assert address_of("/.vfs/trash/d").meta is False

    def test_an_address_holds_the_trash_head_only_at_or_above_it(self):
        """Guards: the root, the head or the live meta root read as a plain subtree,
        or a tombstoned path, which lies beneath the head, read as holding it."""
        for value in ("/", "/.vfs", "/.vfs/trash"):
            assert address_of(value).holds_trash_head is True, value
        beneath = ("/.vfs/trash/d", "/.vfs/trash/.vfs", "/.vfs/trash/.vfs/trash")
        beside = ("/.vfs/state", "/.vfs/trashy", "/.vfsx", "/.v", "/d", "/d/.vfs")
        for value in (*beneath, *beside):
            assert address_of(value).holds_trash_head is False, value


# =========================================================================
# resolve_path  (the gate)
# =========================================================================


class TestResolvePath:
    def test_valid_returns_canonical_vfspath(self):
        result = resolve_path("/src/auth.py")
        assert result == ResolvedPath(Path("/src/auth.py"), None)
        assert result.error is None
        assert isinstance(result.path, Path)

    def test_canonicalizes_rather_than_rejecting(self):
        # The gate normalizes; it does not reject non-canonical input.
        assert resolve_path("/a/../b").path == "/b"
        assert resolve_path("rel").path == "/rel"

    def test_invalid_returns_reason_and_no_path(self):
        result = resolve_path("/a\x00b")
        assert result.path is None
        assert result.error

    def test_mutation_applies_check_mutable_path(self):
        assert resolve_path("/", mutation=True).path is None
        # error mirrors check_mutable_path's reason
        assert resolve_path("/", mutation=True).error == "Cannot mutate root path"

    def test_mutation_allows_ordinary_path(self):
        assert resolve_path("/src/auth.py", mutation=True).path == "/src/auth.py"

    def test_never_raises(self):
        # A hostile / structurally invalid path returns a reason, never raises.
        for bad in ["/a\x00b", "/" + "a" * 2000, "/x\x01y"]:
            result = resolve_path(bad)
            assert result.path is None
            assert result.error

    def test_branded_input_passes_through_unchanged(self):
        # Idempotent gate: a Path carries its proof, so it returns as-is.
        p = Path("/src/auth.py")
        result = resolve_path(p)
        assert result.path is p
        assert result.error is None

    def test_branded_input_still_runs_mutation_check(self):
        # The one thing construction does not prove: mutation authorization.
        assert resolve_path(Path("/"), mutation=True).path is None
        assert resolve_path(Path("/"), mutation=True).error == "Cannot mutate root path"
        assert resolve_path(Path("/src/auth.py"), mutation=True).path == "/src/auth.py"

    def test_path_constructor_is_identity_on_branded_input(self):
        p = Path("/src/auth.py")
        assert Path(p) is p


# =========================================================================
# Path
# =========================================================================


class TestPath:
    def test_is_a_str(self):
        p = Path("/a/b")
        assert p == "/a/b"
        assert isinstance(p, str)

    def test_canonicalizes_without_raising(self):
        assert Path("/a/../b") == "/b"
        assert Path("rel") == "/rel"

    def test_raises_on_null_byte(self):
        with pytest.raises(ValueError):
            Path("/a\x00b")

    def test_raises_on_control_char(self):
        with pytest.raises(ValueError):
            Path("/a\x01b")

    def test_raises_on_overlong_segment(self):
        with pytest.raises(ValueError):
            Path("/" + "a" * 256)

    def test_raises_on_overlong_path(self):
        with pytest.raises(ValueError):
            Path("/" + "a" * 1025)

    def test_derived_strings_drop_the_badge(self):
        p = Path("/a/b")
        assert type(p[1:]) is str
        assert type(p + "x") is str
        assert type(p.lstrip("/")) is str

    def test_no_infinite_recursion_on_construction(self):
        # __new__ delegates to resolve_path, which brands via str.__new__ — not Path(...).
        assert Path(Path("/a/b")) == "/a/b"

    # --- properties mirror the paths.py helpers on the same input ---

    @pytest.mark.parametrize(
        "path",
        [
            "/src/auth.py",
            "/src",
            "/.vfs/trash/2026-07-18-10/x.txt",
            "/.agents/tools/clone-repo",
        ],
    )
    def test_parent_dir_matches_helper(self, path):
        assert Path(path).parent_dir == compute_parent_dir(path)

    @pytest.mark.parametrize(
        "path,name",
        [("/src/auth.py", "auth.py"), ("/", ""), ("/a", "a")],
    )
    def test_name_matches_helper(self, path, name):
        assert Path(path).name == split_path(path)[1] == name

    @pytest.mark.parametrize(
        "path",
        [
            "/src/auth.py",
            "/src",
            "/.vfs/trash/2026-07-18-10/x.txt",
            "/.agents/skills/pdf-processing",
        ],
    )
    def test_kind_matches_helper(self, path):
        assert Path(path).kind == parse_kind(path)

    @pytest.mark.parametrize(
        "path,ext",
        [
            ("/src/auth.py", "py"),
            ("/src/Foo.PY", "py"),  # lowercased
            ("/Makefile", None),  # extensionless file
            ("/.env", None),  # dotfile
            ("/src", None),  # no dotted leaf
            ("/a/foo.bar", "bar"),  # dotted leaf carries ext for any kind
            ("/.vfs/trash/2026-07-18-10/x.txt", "txt"),  # meta scope, ordinary rules
        ],
    )
    def test_ext_derives_from_the_path_never_the_kind(self, path, ext):
        assert Path(path).ext == ext

    @pytest.mark.parametrize(
        "path,expected",
        [("/src/auth.py", False), ("/.vfs/src/auth.py", True), ("/.vfs", True)],
    )
    def test_is_meta_matches_helper(self, path, expected):
        assert Path(path).is_meta is is_meta_path(path) is expected

    @pytest.mark.parametrize(
        "path",
        [
            "/src/auth.py",
            "/",
            "/.vfs",
            "/.vfs/trash/2026-07-18-10/x.txt",
        ],
    )
    def test_is_mutable_target_matches_helper(self, path):
        assert Path(path).is_mutable_target == check_mutable_path(Path(path))[0]

    def test_joinpath_canonicalizes(self):
        assert Path("/a").joinpath("b", "c") == "/a/b/c"

    def test_joinpath_collapses_dotdot(self):
        assert Path("/a/b").joinpath("..", "c") == "/a/c"

    def test_joinpath_absolute_segment_resets(self):
        assert Path("/a/b").joinpath("/c") == "/c"

    def test_joinpath_returns_vfspath(self):
        assert isinstance(Path("/a").joinpath("b"), Path)

    def test_truediv_joins_single_segment(self):
        result = Path("/a") / "b"
        assert result == "/a/b"
        assert isinstance(result, Path)

    def test_str_join_is_not_shadowed(self):
        # ``join`` keeps separator semantics: Path is the separator here.
        assert Path("/").join(["a", "b"]) == "a/b"

    def test_pydantic_field_validates_coerces_and_serializes(self):
        class M(BaseModel):
            p: Path

        # A plain str is coerced through the gate (canonicalized) into a Path.
        m = M(p="/a/../b")
        assert isinstance(m.p, Path)
        assert m.p == "/b"
        # Serializes back to a plain str.
        assert m.model_dump() == {"p": "/b"}

    def test_pydantic_field_rejects_invalid_path(self):
        class M(BaseModel):
            p: Path

        with pytest.raises(ValidationError):
            M(p="/a\x00b")


class TestBrandedPassthrough:
    """The model-boundary fast path: a branded instance skips the re-gate.

    Pins that the passthrough is observationally identical to the gate on
    a battery of shapes — same value, same type, same dumps, same fields
    set — and that raw strings (python and json) still gate in full.
    """

    BATTERY = (
        "/",
        "/a",
        "/a/b.txt",
        "/a/../b",
        "/a//b/",
        "docs/x.md",
        "/.vfs/trash/2026-07-18/x.txt",
        "/café/naïve.txt",
    )

    def test_branded_path_passes_through_identically(self):
        adapter = TypeAdapter(Path)
        for raw in self.BATTERY:
            branded = Path(raw)
            assert adapter.validate_python(branded) is branded

    def test_passthrough_equals_gate_output(self):
        class M(BaseModel):
            p: Path

        for raw in self.BATTERY:
            from_str = M(p=raw)
            from_branded = M(p=Path(raw))
            assert from_str.p == from_branded.p
            assert type(from_str.p) is Path
            assert type(from_branded.p) is Path
            assert from_str.model_dump() == from_branded.model_dump()
            assert from_str.model_dump_json() == from_branded.model_dump_json()
            assert from_str.model_fields_set == from_branded.model_fields_set

    def test_raw_strings_still_gate(self):
        adapter = TypeAdapter(Path)
        assert adapter.validate_python("/a/../b") == "/b"
        assert adapter.validate_json('"/a/../b"') == "/b"
        with pytest.raises(ValidationError):
            adapter.validate_python("/a\x00b")
        with pytest.raises(ValidationError):
            adapter.validate_python(123)

    def test_branded_relative_path_passes_through_identically(self):
        adapter = TypeAdapter(RelativePath)
        branded = RelativePath("scripts/x.py")
        assert adapter.validate_python(branded) is branded
        assert adapter.validate_python("scripts//x.py") == "scripts/x.py"
        with pytest.raises(ValidationError):
            adapter.validate_python("/absolute")


# =========================================================================
# Path.with_mount / without_mount  (routing rebase)
# =========================================================================


class TestPathMount:
    # --- with_mount: local -> global ---

    def test_with_mount_simple(self):
        assert Path("/bar.py").with_mount("/mnt/foo") == "/mnt/foo/bar.py"

    def test_with_mount_nested(self):
        assert Path("/a/b/c").with_mount("/mnt") == "/mnt/a/b/c"

    def test_with_mount_root_local_maps_to_mount(self):
        assert Path("/").with_mount("/mnt/foo") == "/mnt/foo"

    def test_with_mount_root_mount_is_identity(self):
        assert Path("/bar.py").with_mount("/") == "/bar.py"

    def test_with_mount_empty_mount_is_identity(self):
        # "" canonicalizes to "/", so an empty mount is the root identity.
        assert Path("/bar.py").with_mount("") == "/bar.py"

    def test_with_mount_returns_vfspath(self):
        assert isinstance(Path("/bar.py").with_mount("/mnt"), Path)

    # --- without_mount: global -> local ---

    def test_without_mount_simple(self):
        assert Path("/mnt/foo/bar.py").without_mount("/mnt/foo") == "/bar.py"

    def test_without_mount_nested(self):
        assert Path("/mnt/a/b/c").without_mount("/mnt") == "/a/b/c"

    def test_without_mount_exact_match_collapses_to_root(self):
        assert Path("/mnt/foo").without_mount("/mnt/foo") == "/"

    def test_without_mount_root_mount_is_identity(self):
        assert Path("/mnt/foo/bar.py").without_mount("/") == "/mnt/foo/bar.py"

    def test_without_mount_returns_vfspath(self):
        assert isinstance(Path("/mnt/foo/bar.py").without_mount("/mnt"), Path)

    @pytest.mark.parametrize(
        ("path", "mount"),
        [
            ("/mnt/foobar/x", "/mnt/foo"),  # sibling sharing a name prefix
            ("/ab", "/a"),  # one-level non-boundary prefix
            ("/a/bc/d", "/a/b"),  # deeper non-boundary prefix
            ("/other/x", "/mnt/foo"),  # unrelated subtree
            ("/mnt/fo", "/mnt/foo"),  # mount longer than path
        ],
    )
    def test_without_mount_rejects_non_boundary_prefix(self, path, mount):
        with pytest.raises(ValueError, match="is not within mount"):
            Path(path).without_mount(mount)

    # --- mount canonicalization: all forms behave identically ---

    @pytest.mark.parametrize(
        "mount",
        ["/mnt/foo", "/mnt/foo/", "mnt/foo", "//mnt//foo", "/mnt/x/../foo", "/mnt/./foo"],
    )
    def test_with_mount_canonicalizes_mount(self, mount):
        assert Path("/bar.py").with_mount(mount) == "/mnt/foo/bar.py"

    @pytest.mark.parametrize(
        "mount",
        ["/mnt/foo", "/mnt/foo/", "mnt/foo", "//mnt//foo", "/mnt/x/../foo", "/mnt/./foo"],
    )
    def test_without_mount_canonicalizes_mount(self, mount):
        assert Path("/mnt/foo/bar.py").without_mount(mount) == "/bar.py"

    @pytest.mark.parametrize(
        "mount",
        ["/", "/x/..", "/../..", ""],
    )
    def test_mounts_that_canonicalize_to_root_are_identity(self, mount):
        p = Path("/mnt/foo/bar.py")
        assert p.with_mount(mount) == p
        assert p.without_mount(mount) == p

    # --- round-trip invariant: with_mount then without_mount is identity ---

    @pytest.mark.parametrize(
        "path",
        [
            "/bar.py",
            "/",
            "/a/b/c",
            "/.vfs/trash/2026-07-18-10/x.txt",
            "/Makefile",
        ],
    )
    @pytest.mark.parametrize("mount", ["/mnt", "/mnt/foo", "/deep/mount/point"])
    def test_roundtrip_with_then_without(self, path, mount):
        p = Path(path)
        assert p.with_mount(mount).without_mount(mount) == p

    def test_roundtrip_without_then_with(self):
        # Exact-match path collapses to "/" then re-expands to the mount.
        p = Path("/mnt/foo")
        assert p.without_mount("/mnt/foo").with_mount("/mnt/foo") == p

    # --- invalid mount argument raises a clean ValueError ---

    @pytest.mark.parametrize("mount", [123, None, b"/mnt", ["/mnt"], "/m\x00nt"])
    def test_with_mount_invalid_mount_raises_valueerror(self, mount):
        with pytest.raises(ValueError):
            Path("/bar.py").with_mount(mount)

    @pytest.mark.parametrize("mount", [123, None, b"/mnt", ["/mnt"], "/m\x00nt"])
    def test_without_mount_invalid_mount_raises_valueerror(self, mount):
        with pytest.raises(ValueError):
            Path("/mnt/foo/bar.py").without_mount(mount)


# =========================================================================
# Rebase length policy — 1024 is a hard, namespace-wide invariant
# =========================================================================

# A valid 1004-char local path: "/" + four 250-char segments joined by "/".
DEEP_LOCAL = "/" + "/".join(["a" * 250] * 4)


class TestRebaseLengthPolicy:
    def test_named_limits(self):
        assert MAX_PATH_LENGTH == 1024
        assert MAX_SEGMENT_LENGTH == 255

    def test_validators_name_the_limits(self):
        ok, reason = validate_path("/" + "a" * MAX_PATH_LENGTH)
        assert not ok and str(MAX_PATH_LENGTH) in reason
        ok, reason = validate_path("/" + "a" * (MAX_SEGMENT_LENGTH + 1))
        assert not ok and str(MAX_SEGMENT_LENGTH) in reason

    def test_limits_denominate_utf8_bytes_not_characters(self):
        # "é" is 2 UTF-8 bytes: 128 of them fit a 255-byte segment where
        # 128 ASCII pairs would; the same name at 512 chars is 1,024 bytes
        # and overflows the whole-path limit despite being under it in chars.
        ok, _ = validate_path("/" + "é" * 127)
        assert ok
        ok, reason = validate_path("/" + "é" * 128)
        assert not ok and "bytes" in reason
        long_multibyte = "/" + "/".join(["é" * 120] * 5)  # 1,205 bytes, 605 chars
        ok, reason = validate_path(long_multibyte)
        assert not ok and "bytes" in reason

    def test_relative_path_limits_denominate_utf8_bytes_not_characters(self):
        # The same denomination binds the relative-path validator: 128 "é"
        # segments and a five-segment multibyte path overflow in bytes only.
        ok, _ = validate_relative_path("é" * 127)
        assert ok
        ok, reason = validate_relative_path("é" * 128)
        assert not ok and "bytes" in reason
        ok, reason = validate_relative_path("/".join(["é" * 120] * 5))  # 1,204 bytes, 604 chars
        assert not ok and "bytes" in reason

    def test_with_mount_measures_bytes(self):
        # A 22-byte mount + a 1,004-byte multibyte local path > 1,024 bytes,
        # though the char count (504 + 22) is far under the limit.
        local = "/" + "/".join(["é" * 125] * 4)  # 504 chars, 1,004 bytes
        with pytest.raises(ValueError, match="Rebased path too long"):
            Path(local).with_mount("/" + "m" * 21)

    def test_with_mount_at_exactly_the_limit_passes(self):
        mount = "/" + "m" * 19  # 20 + 1004 == 1024
        rebased = Path(DEEP_LOCAL).with_mount(mount)
        assert len(rebased) == MAX_PATH_LENGTH
        assert isinstance(rebased, Path)

    def test_with_mount_one_past_the_limit_raises_naming_lengths(self):
        mount = "/" + "m" * 20  # 21 + 1004 == 1025
        with pytest.raises(ValueError, match="Rebased path too long") as exc:
            Path(DEEP_LOCAL).with_mount(mount)
        assert str(MAX_PATH_LENGTH) in str(exc.value)
        assert str(len(DEEP_LOCAL)) in str(exc.value)

    def test_without_mount_strips_a_max_length_path(self):
        # Stripping only shortens, so the inbound half has no length guard.
        mount = "/" + "m" * 19
        global_path = Path(DEEP_LOCAL).with_mount(mount)
        local = global_path.without_mount(mount)
        assert local == DEEP_LOCAL
        assert isinstance(local, Path)

    def test_rebase_overflows_catches_already_overlong_identity_paths(self):
        overlong = "/" + "a" * MAX_PATH_LENGTH
        assert byte_length(overlong) == MAX_PATH_LENGTH + 1
        assert rebase_overflows("/", overlong) is True
        assert rebase_overflows(overlong, "/") is True
        assert rebase_overflows("/", DEEP_LOCAL) is False
        assert rebase_overflows(DEEP_LOCAL, "/") is False
        with pytest.raises(ValueError, match="Rebased path too long"):
            Path._brand(overlong).with_mount("/")

    def test_creating_mutations_reserve_room_for_trash_root(self):
        # 1,013 bytes fits with /.vfs/trash (1,024); 1,014 overflows trash addressing.
        max_stored = MAX_PATH_LENGTH - len(TRASH_ROOT)
        stored_ok = Path("/" + "/".join(["a" * 200] * 5) + "/" + "b" * (max_stored - 1006))
        stored_over = Path("/" + "/".join(["a" * 200] * 5) + "/" + "b" * (max_stored - 1005))
        assert byte_length(stored_ok) == max_stored
        assert byte_length(stored_over) == max_stored + 1

        # Multibyte UTF-8 paths measure bytes, not characters: len < 1,013 but byte_length in {1013, 1014}.
        mb_ok = Path("/" + "/".join(["é" * 100] * 5) + "/" + "a" * (max_stored - 1006))
        mb_over = Path("/" + "/".join(["é" * 100] * 5) + "/" + "a" * (max_stored - 1005))
        assert len(mb_over) < max_stored and byte_length(mb_ok) == max_stored and byte_length(mb_over) == max_stored + 1

        # 1,013 bytes passes every creating and non-creating verb.
        assert stored_ok.is_mutable_target is True
        assert mb_ok.is_mutable_target is True
        for op in (None, "write", "mkdir", "move", "edit", "delete"):
            assert check_mutable_path(stored_ok, verb=op) == (True, ""), op
            assert check_mutable_path(mb_ok, verb=op) == (True, ""), op
        assert check_target_path(stored_ok, verb="write") == (True, "")
        assert check_target_path(mb_ok, verb="write") == (True, "")

        # 1,014 bytes is refused for creating verbs, but existing-path verbs still address it.
        assert stored_over.is_mutable_target is False
        assert mb_over.is_mutable_target is False
        for op in (None, "write", "mkdir"):
            for over in (stored_over, mb_over):
                ok, reason = check_mutable_path(over, verb=op)
                assert not ok and str(max_stored) in reason and "reserving room for its trash address" in reason, (
                    op,
                    reason,
                )
                assert resolve_path(str(over), mutation=True, verb=op).path is None
        for over in (stored_over, mb_over):
            ok, reason = check_target_path(over, verb="write")
            assert not ok and str(max_stored) in reason
        for op in ("move", "edit", "delete", "chmod"):
            assert check_mutable_path(stored_over, verb=op) == (True, ""), op
            assert resolve_path(str(stored_over), mutation=True, verb=op).path == stored_over

        # Trash-addressing verbs (restore, destroy) accept full 1,024-byte root and submount trash paths.
        root_trash_1024 = Path(TRASH_ROOT + str(stored_ok))
        sub_stored = "/" + "/".join(["a" * 200] * 5) + "/" + "b" * (max_stored - 1008)
        sub_trash_1024 = Path("/m" + TRASH_ROOT + sub_stored)
        assert byte_length(root_trash_1024) == MAX_PATH_LENGTH
        assert byte_length(sub_trash_1024) == MAX_PATH_LENGTH
        for trash_addr in (root_trash_1024, sub_trash_1024):
            for op in ("restore", "destroy"):
                assert resolve_path(str(trash_addr), mutation=True, verb=op).path == trash_addr

    # --- brand-equivalence: the fast path agrees with the full gate ---

    @pytest.mark.parametrize(
        "path",
        ["/", "/bar.py", "/a/b/c", "/Makefile", "/.vfs/trash/2026-07-18-10/x.txt"],
    )
    @pytest.mark.parametrize("mount", ["/", "/mnt", "/mnt/foo", "/deep/mount/point"])
    def test_with_mount_matches_gate_construction(self, path, mount):
        got = Path(path).with_mount(mount)
        assert got == Path(posixpath.join(mount, path[1:]))
        assert isinstance(got, Path)
        # branded output passes the gate unchanged (re-addressable)
        assert resolve_path(got).path is got

    @pytest.mark.parametrize(
        "path",
        ["/", "/bar.py", "/a/b/c", "/Makefile", "/.vfs/trash/2026-07-18-10/x.txt"],
    )
    @pytest.mark.parametrize("mount", ["/", "/mnt", "/mnt/foo", "/deep/mount/point"])
    def test_rebase_inverse_law(self, path, mount):
        p = Path(path)
        assert p.with_mount(mount).without_mount(mount) == p
        q = p.with_mount(mount)
        assert q.without_mount(mount).with_mount(mount) == q


# =========================================================================
# parse_kind
# =========================================================================


class TestParseKind:
    # --- Files with extensions ---

    @pytest.mark.parametrize("path", ["/src/auth.py", "/docs/readme.md", "/data/report.pdf"])
    def test_file_with_extension(self, path):
        assert parse_kind(path) == "file"

    def test_multiple_extensions(self):
        assert parse_kind(Path("/archive.tar.gz")) == "file"

    def test_trailing_dot(self):
        # file. has a dot at position > 0
        assert parse_kind(Path("/file.")) == "file"

    def test_root_is_a_directory(self):
        assert parse_kind(Path("/")) == "directory"

    def test_degenerate_empty_name_fails_safe_to_directory(self):
        # Out-of-contract input: not reserved, splits to an empty leaf —
        # the guard classifies directory instead of joining the lottery.
        assert parse_kind(cast("Path", "")) == "directory"

    # --- Dotfiles ---

    @pytest.mark.parametrize("name", [".bashrc", ".gitconfig", ".hidden", ".vimrc"])
    def test_unlisted_dotfiles_are_files(self, name):
        assert parse_kind(Path(f"/home/{name}")) == "file"

    def test_listed_dotfile(self):
        assert parse_kind(Path("/.gitignore")) == "file"

    def test_dotfile_with_extension(self):
        assert parse_kind(Path("/.env.local")) == "file"

    @pytest.mark.parametrize("name", [".chunks", ".versions", ".connections"])
    def test_dot_prefixed_metadata_like_names_are_files(self, name):
        assert parse_kind(Path(f"/foo/{name}")) == "file"

    # --- Extensionless files (case-insensitive) ---

    @pytest.mark.parametrize("name", ["Makefile", "makefile", "MAKEFILE"])
    def test_makefile_case_insensitive(self, name):
        assert parse_kind(Path(f"/{name}")) == "file"

    @pytest.mark.parametrize("name", ["LICENSE", "license", "License"])
    def test_license_case_insensitive(self, name):
        assert parse_kind(Path(f"/{name}")) == "file"

    def test_dockerfile(self):
        assert parse_kind(Path("/Dockerfile")) == "file"

    # --- Directories ---

    @pytest.mark.parametrize("path", ["/src", "/documents", "/", "/people/teams"])
    def test_directories(self, path):
        assert parse_kind(path) == "directory"

    def test_similar_name_not_misclassified(self):
        assert parse_kind(Path("/my-connections/file.sql")) == "file"

    # --- The meta scope takes the ordinary rules; only its root is structural ---

    def test_metadata_root_is_classified_as_directory(self):
        # ".vfs" is a dotted leaf — without the structural pin it would read
        # as a file through the name lottery.
        assert parse_kind(Path(METADATA_ROOT)) == "directory"

    @pytest.mark.parametrize(
        "path,kind",
        [
            ("/.vfs/trash", "directory"),
            ("/.vfs/trash/2026-07-18-10", "directory"),
            ("/.vfs/trash/2026-07-18-10/x.txt", "file"),
            ("/.vfs/src/auth.py", "file"),
        ],
    )
    def test_meta_scope_paths_take_the_ordinary_rules(self, path, kind):
        assert parse_kind(Path(path)) == kind

    def test_meta_marker_names_are_ordinary_segments(self):
        # The retired grammar's marker is just a name now, anywhere.
        assert parse_kind(Path("/foo/__meta__")) == "directory"
        assert parse_kind(Path("/foo/__meta__/login.txt")) == "file"


# =========================================================================
# is_reserved_directory — the structural-spot predicate
# =========================================================================


class TestIsReservedDirectory:
    @pytest.mark.parametrize("path", ["/", "/.vfs"])
    def test_structural_spots(self, path):
        assert is_reserved_directory(Path(path)) is True

    @pytest.mark.parametrize(
        "path",
        [
            "/src",
            "/.vfs/trash",
            "/.agents",
            "/.agents/skills",
            "/.agents/skills/pdf-processing",
            "/.agents/memories",
            "/.agents-archive/tools/x",
        ],
    )
    def test_ordinary_spots(self, path):
        assert is_reserved_directory(Path(path)) is False


# =========================================================================
# Root reserved names, seam/face addresses, and retired /.agents helpers
# =========================================================================


class TestRootLayoutAndAddresses:
    def test_reserved_root_names_are_the_seven_unix_names(self):
        expected = frozenset({"bin", "dev", "home", "mcp", "proc", "tmp", "trash"})
        assert expected == RESERVED_ROOT_NAMES

    def test_agents_is_an_ordinary_name(self):
        assert parse_kind(Path("/.agents")) == "file"

    def test_retired_agents_helpers_are_absent_from_paths(self):
        for gone in (
            "AGENTS_ROOT",
            "AGENT_FAMILIES",
            "TOOL_MANIFEST",
            "SKILL_MANIFEST",
            "tool_path",
            "skill_path",
            "tool_manifest_path",
            "skill_manifest_path",
        ):
            assert not hasattr(paths_module, gone), f"vfs.paths still exposes {gone}"

    @pytest.mark.parametrize("path", ["/mcp", "/mcp/x", "/dev/x", "/proc/x", "/trash/x"])
    @pytest.mark.parametrize("verb", ["write", "mkdir"])
    def test_check_reserved_path_refuses_views_for_writes(self, path, verb):
        ok, reason = check_reserved_path(Path(path), verb=verb)
        assert ok is False
        first = path.split("/")[1]
        assert reason == f"Cannot write beneath '/{first}': vfs serves what is there"

    @pytest.mark.parametrize("verb", ["restore", "destroy"])
    def test_check_reserved_path_admits_trash_for_restore_and_destroy(self, verb):
        assert check_reserved_path(Path("/trash/x"), verb=verb) == (True, "")

    def test_check_reserved_path_trash_head_and_forbidden_restore_targets(self):
        assert check_reserved_path(Path("/trash"), verb="destroy", head_ok=True) == (True, "")
        assert check_reserved_path(Path("/trash"), verb="destroy", head_ok=False)[0] is False
        assert check_reserved_path(Path("/trash"), verb="restore", head_ok=True)[0] is False
        ok_meta, reason_meta = check_reserved_path(Path("/trash/.vfs/a"), verb="restore")
        assert ok_meta is False and "/.vfs" in reason_meta
        ok_view, reason_view = check_reserved_path(Path("/trash/mcp/a"), verb="restore")
        assert ok_view is False and "'/mcp'" in reason_view
        ok_seam_view, reason_seam_view = check_reserved_path(Path("/.vfs/trash/mcp/a"), verb="restore", at_root=True)
        assert ok_seam_view is False and "'/mcp'" in reason_seam_view
        assert check_reserved_path(Path("/.vfs/trash/mcp/a"), verb="restore", at_root=False) == (True, "")
        assert check_reserved_path(Path("/trash/mcp/a"), verb="destroy") == (True, "")
        assert check_reserved_path(Path("/trash/bin/a"), verb="restore") == (True, "")
        assert check_reserved_path(Path("/bin/a"), verb="write") == (True, "")

    def test_check_mount_target_path_says_the_view_refusal_at_every_trash_head_and_beneath(self):
        # Every mount's trash, head or beneath, is refused in the face's words; other refusals keep theirs.
        view = (False, "Cannot write beneath '/trash': vfs serves what is there")
        for mount in (Path("/"), Path("/data")):
            assert check_mount_target_path(Path(TRASH_ROOT), mount, verb="restore") == view
            assert check_mount_target_path(Path(TRASH_ROOT), mount, verb="copy") == view
            assert check_mount_target_path(Path(TRASH_ROOT + "/a.md"), mount, verb="copy") == view
            assert check_mount_target_path(Path(TRASH_ROOT + "/a.md"), mount, verb="restore") == (True, "")
        into_mcp = check_mount_target_path(Path(TRASH_ROOT + "/mcp/a"), Path("/"), verb="restore")
        assert into_mcp == (False, "Cannot write beneath '/mcp': vfs serves what is there")
        live = check_mount_target_path(Path("/.vfs/x"), Path("/data"), verb="write")
        assert live == (False, "Cannot mutate beneath the reserved tree '/.vfs'")

    def test_reserved_root_name_handles_root_and_ordinary_paths(self):
        assert paths_module.reserved_root_name(Path("/")) is None
        assert paths_module.reserved_root_name(Path("/bin/x")) == "bin"
        assert paths_module.reserved_root_name(Path("/data/bin/x")) is None
        assert paths_module._first_segment("") is None
        assert paths_module._first_segment("bin") is None

    @pytest.mark.parametrize("path", ["/data/bin/x", "/docs/trash", "/binx"])
    def test_check_reserved_path_admits_non_root_or_lookalike_names(self, path):
        assert check_reserved_path(Path(path), verb="write") == (True, "")
        assert check_reserved_path(Path(path), verb="mkdir") == (True, "")

    def test_seam_and_face_address_are_inverses_on_views_and_identity_elsewhere(self):
        assert seam_address("/bin") == Path("/bin")
        assert seam_address("/bin/publish") == Path("/bin/publish")
        assert seam_address("/mcp") == Path("/.vfs/mcp")
        assert seam_address("/mcp/gh/tools/search") == Path("/.vfs/mcp/gh/tools/search")
        assert face_address("/.vfs/mcp") == Path("/mcp")
        assert face_address("/.vfs/mcp/gh/tools/search") == Path("/mcp/gh/tools/search")
        for ordinary in ("/", "/docs/a.md", "/binx", "/data/bin/x", "/.vfs", "/.vfs/trash/a.md", "/.vfs/binx"):
            assert seam_address(ordinary) == Path(ordinary)
            assert face_address(ordinary) == Path(ordinary)

    def test_trash_and_seam_trash_address_are_inverses_over_mounts_and_at_length_limit(self):
        cases = [
            (Path("/"), Path("/trash"), Path("/.vfs/trash")),
            (Path("/"), Path("/trash/docs/a.md"), Path("/.vfs/trash/docs/a.md")),
            (Path("/data"), Path("/trash/data"), Path("/.vfs/trash")),
            (Path("/data"), Path("/trash/data/c.md"), Path("/.vfs/trash/c.md")),
            (Path("/top/inner"), Path("/trash/top/inner"), Path("/.vfs/trash")),
            (Path("/top/inner"), Path("/trash/top/inner/x.md"), Path("/.vfs/trash/x.md")),
        ]
        for mount, face, seam in cases:
            assert paths_module.seam_trash_address(face, mount) == seam
            assert paths_module.trash_address(seam, mount) == face

        # A 1,013-byte stored path maps both ways inside MAX_PATH_LENGTH on every mount.
        # Build a canonical 1,013-byte path under /data (len('/data') = 5, 1,008 bytes beneath).
        long_under_data = "/data/" + "/".join(["a" * 200] * 4) + "/" + "b" * 203
        assert byte_length(long_under_data) == paths_module.MAX_STORED_PATH_LENGTH
        face_long = Path("/trash" + long_under_data)
        seam_long = paths_module.seam_trash_address(face_long, Path("/data"))
        assert byte_length(face_long) <= MAX_PATH_LENGTH
        assert byte_length(seam_long) <= MAX_PATH_LENGTH
        assert paths_module.trash_address(seam_long, Path("/data")) == face_long

        long_at_root = "/" + "/".join(["a" * 200] * 5) + "/" + "b" * 7
        assert byte_length(long_at_root) == paths_module.MAX_STORED_PATH_LENGTH
        face_root_long = Path("/trash" + long_at_root)
        seam_root_long = paths_module.seam_trash_address(face_root_long, Path("/"))
        assert byte_length(face_root_long) <= MAX_PATH_LENGTH
        assert byte_length(seam_root_long) <= MAX_PATH_LENGTH
        assert paths_module.trash_address(seam_root_long, Path("/")) == face_root_long

        assert "`/trash/<path>`" in paths_module.DESTROY_ADDRESS
        too_long = Path("/" + "/".join(["a" * 200] * 5) + "/" + "b" * 8)
        ok, reason = check_mutable_path(too_long, verb="write")
        assert ok is False and "reserving room for its trash address" in reason


# =========================================================================
# is_meta_path
# =========================================================================


class TestIsMetaPath:
    def test_requires_exact_reserved_prefix(self):
        assert is_meta_path(Path("/.vfs/src/auth.py")) is True
        assert is_meta_path(Path("/.vfs")) is True
        assert is_meta_path(Path("/.vfssrc/auth.py")) is False
        assert is_meta_path(Path("/src/auth.py")) is False


# =========================================================================
# compute_parent_dir
# =========================================================================


class TestParentDir:
    def test_file(self):
        assert compute_parent_dir(Path("/src/auth.py")) == "/src"

    def test_root_child(self):
        assert compute_parent_dir(Path("/src")) == "/"

    def test_root_is_own_parent(self):
        assert compute_parent_dir(Path("/")) == "/"

    def test_meta_scope_path(self):
        assert compute_parent_dir(Path("/.vfs/trash/2026-07-18-10/x.txt")) == "/.vfs/trash/2026-07-18-10"

    def test_returns_vfspath(self):
        result = compute_parent_dir(Path("/src/auth.py"))
        assert isinstance(result, Path)
        assert result == "/src"


# =========================================================================
# extract_extension
# =========================================================================


class TestExtractExtension:
    def test_simple_extension(self):
        assert extract_extension(Path("/src/auth.py")) == "py"

    def test_multi_dot_returns_last(self):
        assert extract_extension(Path("/src/foo.test.py")) == "py"

    def test_lowercased(self):
        assert extract_extension(Path("/src/Foo.PY")) == "py"

    def test_no_extension_returns_none(self):
        assert extract_extension(Path("/Makefile")) is None

    def test_dotfile_returns_none(self):
        assert extract_extension(Path("/.env")) is None

    def test_dotfile_with_extension(self):
        assert extract_extension(Path("/.eslintrc.json")) == "json"

    def test_empty_path(self):
        assert extract_extension("") is None  # ty: ignore[invalid-argument-type]

    def test_root(self):
        assert extract_extension(Path("/")) is None

    def test_directory(self):
        assert extract_extension(Path("/src")) is None

    def test_dotted_directory_name_carries_its_ext(self):
        # POSIX parity: derivation is path-only, kind never gates it.
        assert extract_extension(Path("/a/foo.bar")) == "bar"

    def test_trailing_dot(self):
        assert extract_extension(Path("/src/foo.")) is None

    def test_over_long_extension_rejected(self):
        # Extensions longer than 32 chars return None to keep the index clean.
        long_ext = "x" * 33
        assert extract_extension(Path(f"/src/foo.{long_ext}")) is None

    def test_max_length_extension_accepted(self):
        ext = "x" * 32
        assert extract_extension(Path(f"/src/foo.{ext}")) == ext

    def test_numeric_extension(self):
        assert extract_extension(Path("/archive/old.123")) == "123"

    def test_path_normalized_first(self):
        assert extract_extension("/src//auth.py") == "py"  # ty: ignore[invalid-argument-type]


class TestNormalizeExtChannel:
    def test_members_strip_dots_and_fold_case(self):
        assert normalize_ext_channel((".PY", "Txt", "md")) == {"py", "txt", "md"}

    def test_empty_member_survives_as_the_extensionless_arm(self):
        # Unlike normalize_extension, the channel law keeps the empty member.
        assert normalize_ext_channel(("", ".")) == {""}

    def test_duplicates_collapse(self):
        assert normalize_ext_channel(("py", ".py", ".PY")) == {"py"}


# =========================================================================
# check_mutable_path relies on its Path arg being canonical
# =========================================================================


class TestCheckMutablePathContract:
    """``check_mutable_path`` takes a Path; non-canonical input cannot reach it.

    The pathological ``/.vfs/..`` cannot exist as a Path (it canonicalizes to
    ``/``), and the gate normalizes before calling, so the write check never sees
    an un-normalized ``..`` that would slip past the root guard.
    """

    def test_gate_rejects_dotdot_into_root(self):
        result = resolve_path("/.vfs/..", mutation=True)
        assert result.path is None
        assert result.error == "Cannot mutate root path"

    def test_gate_rejects_dotdot_into_metadata_root(self):
        # /.vfs/foo/.. canonicalizes to /.vfs
        result = resolve_path("/.vfs/foo/..", mutation=True)
        assert result.path is None
        assert result.error is not None
        assert "metadata root" in result.error

    def test_vfspath_cannot_hold_noncanonical_value(self):
        assert Path("/.vfs/..") == "/"
        assert Path("/.vfs/foo/..") == "/.vfs"

    def test_canonical_vfspath_verdicts(self):
        assert check_mutable_path(Path("/")) == (False, "Cannot mutate root path")
        assert check_mutable_path(Path("/.vfs")) == (
            False,
            "Cannot mutate reserved metadata root '/.vfs'",
        )
        assert check_mutable_path(Path("/src/auth.py")) == (True, "")


# =========================================================================
# resolve_path never raises; Path(non-str) raises ValueError
# =========================================================================


class TestNonStrInput:
    @pytest.mark.parametrize("value", [123, 12.5, b"/a/b", None, ["/a"], {"a": 1}, object()])
    def test_resolve_path_never_raises_on_non_str(self, value):
        result = resolve_path(value)
        assert result.path is None
        assert result.error

    @pytest.mark.parametrize("value", [123, b"/a/b", None, object()])
    def test_vfspath_raises_value_error_not_type_error(self, value):
        with pytest.raises(ValueError):
            Path(value)


# =========================================================================
# validate_path rejects surrogates and bidi/zero-width/format chars
# =========================================================================


class TestDangerousUnicode:
    @pytest.mark.parametrize(
        "code",
        [0x202E, 0x202A, 0x202D, 0x2066, 0x2069, 0x200B, 0x200E, 0x200F, 0x2060, 0xFEFF, 0x2028, 0x2029, 0x00AD],
        ids=lambda c: f"U+{c:04X}",
    )
    def test_format_and_bidi_chars_rejected(self, code):
        ok, _ = validate_path(f"/a{chr(code)}b")
        assert ok is False

    @pytest.mark.parametrize("code", [0xD800, 0xDBFF, 0xDFFF])
    def test_lone_surrogates_rejected(self, code):
        ok, _ = validate_path("/a" + chr(code) + "b")
        assert ok is False

    def test_resolve_path_never_raises_on_surrogate(self):
        result = resolve_path("/a" + chr(0xD800) + "b")
        assert result.path is None
        assert result.error

    def test_vfspath_raises_on_bidi_override(self):
        with pytest.raises(ValueError):
            Path("/a‮b")

    @pytest.mark.parametrize("code", [0x200C, 0x200D])
    def test_zwj_zwnj_are_allowed(self, code):
        # ZWNJ / ZWJ are legitimate in scripts and emoji sequences.
        ok, _ = validate_path(f"/a{chr(code)}b")
        assert ok is True


# =========================================================================
# RelativePath — the relative, contained path gate
# =========================================================================


class TestRelativePath:
    def test_plain_relative_path_is_kept(self):
        rel = RelativePath("scripts/extract.py")
        assert rel == "scripts/extract.py"
        assert isinstance(rel, RelativePath)
        assert isinstance(rel, str)

    def test_canonicalizes_dots_slashes_and_whitespace(self):
        assert RelativePath("scripts//extract.py") == "scripts/extract.py"
        assert RelativePath("scripts/./extract.py") == "scripts/extract.py"
        assert RelativePath(" scripts / extract.py ") == "scripts/extract.py"
        assert RelativePath("scripts/extract.py/") == "scripts/extract.py"

    def test_name_is_the_leaf(self):
        assert RelativePath("references/api/REFERENCE.md").name == "REFERENCE.md"
        assert RelativePath("TOP").name == "TOP"

    def test_absolute_input_is_rejected(self):
        with pytest.raises(ValueError, match="must not be absolute"):
            RelativePath("/scripts/extract.py")

    def test_parent_traversal_is_rejected(self):
        with pytest.raises(ValueError, match=r"must not contain '\.\.'"):
            RelativePath("../escape")
        with pytest.raises(ValueError, match=r"must not contain '\.\.'"):
            RelativePath("scripts/../../escape")

    def test_empty_after_normalization_is_rejected(self):
        # "//" starts with a slash, so it is rejected as absolute, not empty.
        for bad in ("", "   ", ".", "./."):
            with pytest.raises(ValueError, match="must not be empty"):
                RelativePath(bad)

    def test_control_chars_and_overlong_segments_rejected(self):
        with pytest.raises(ValueError, match="control character"):
            RelativePath("scripts/ex\x01tract.py")
        with pytest.raises(ValueError, match="segment too long"):
            RelativePath("a" * 256)

    def test_total_path_over_limit_is_rejected(self):
        # Segments each within the 255 cap, but the whole path exceeds 1024.
        with pytest.raises(ValueError, match="Path too long"):
            RelativePath("/".join(["a" * 250] * 5))

    def test_joining_onto_a_root_stays_contained(self):
        root = Path("/.agents/skills/pdf-processing")
        joined = root.joinpath(RelativePath("scripts/extract.py"))
        assert joined == "/.agents/skills/pdf-processing/scripts/extract.py"
        assert joined.startswith(root + "/")

    def test_resolve_is_non_raising(self):
        ok = resolve_relative_path("scripts/x.py")
        assert isinstance(ok, ResolvedRelativePath)
        assert ok.path == "scripts/x.py"
        assert ok.error is None
        bad = resolve_relative_path("/abs")
        assert bad.path is None
        assert bad.error is not None
        assert "absolute" in bad.error

    def test_resolve_rejects_non_string(self):
        result = resolve_relative_path(123)  # ty: ignore[invalid-argument-type]
        assert result.path is None
        assert result.error is not None
        assert "must be a string" in result.error

    def test_primitives_match_the_gate(self):
        assert normalize_relative_path(" a/./b// ") == "a/b"
        ok, _ = validate_relative_path("a/b")
        assert ok
        bad, reason = validate_relative_path("a/../b")
        assert not bad
        assert ".." in reason

    def test_coerces_at_model_boundary(self):
        class M(BaseModel):
            path: RelativePath

        assert M(path="scripts//x.py").path == "scripts/x.py"
        assert isinstance(M(path="scripts/x.py").path, RelativePath)
        with pytest.raises(ValidationError):
            M(path="/absolute")


# ---------------------------------------------------------------------------
# local_after — a listing key in one mount's coordinates
# ---------------------------------------------------------------------------


class TestLocalAfter:
    def test_no_key_starts_every_mount(self) -> None:
        assert local_after(None, Path("/m")) == LocalAfter("start", None)

    def test_the_root_mount_is_the_identity(self) -> None:
        assert local_after(Path("/a/b"), Path("/")) == LocalAfter("key", Path("/a/b"))

    @pytest.mark.parametrize(
        ("after", "expected"),
        [
            ("/m", LocalAfter("start", None)),
            ("/m-x", LocalAfter("start", None)),
            ("/m.txt", LocalAfter("start", None)),
            ("/a/z", LocalAfter("start", None)),
            ("/m/x", LocalAfter("key", Path("/x"))),
            ("/m/x/y", LocalAfter("key", Path("/x/y"))),
            ("/m0", LocalAfter("past", None)),
            ("/ma", LocalAfter("past", None)),
            ("/n", LocalAfter("past", None)),
        ],
    )
    def test_each_side_of_a_bind_path(self, after: str, expected: LocalAfter) -> None:
        assert local_after(Path(after), Path("/m")) == expected

    def test_against_a_brute_force_oracle(self) -> None:
        segments = ("m", "m-x", "m.txt", "m0", "ma", "a", "z", "x")
        paths = sorted({"/" + "/".join(parts) for parts in _products(segments, 3)})
        for mount in ("/m", "/m/x", "/a"):
            under = [path for path in paths if path.startswith(mount + "/")]
            for after in paths:
                found = local_after(Path(after), Path(mount))
                beyond = [path for path in under if path > after]
                if found.state == "past":
                    assert beyond == []
                elif found.state == "start":
                    assert beyond == under
                else:
                    assert found.key is not None
                    assert [p for p in under if Path(p).without_mount(mount) > found.key] == beyond

    def test_local_after_trash_and_address_identity_branches(self) -> None:
        assert local_after_trash(Path("/trash"), "/") == LocalAfter("start", None)
        assert trash_address("/plain.txt") == Path("/plain.txt")
        assert seam_trash_address("/plain.txt") == Path("/plain.txt")
        # Overlong face trash key (>1,013 stored bytes) safely walks up to parent_dir instead of raising.
        overlong_face = Path("/trash/" + "/".join(["a" * 200] * 5) + "/tail.txt")
        fallback = local_after_trash(overlong_face, "/")
        assert fallback.state == "key" and fallback.key == Path("/.vfs/trash/" + "/".join(["a" * 200] * 5))


def _products(segments: tuple[str, ...], depth: int) -> list[tuple[str, ...]]:
    """Every tuple of one to ``depth`` of ``segments``."""
    out: list[tuple[str, ...]] = [(segment,) for segment in segments]
    frontier = list(out)
    for _ in range(depth - 1):
        frontier = [(*parts, segment) for parts in frontier for segment in segments]
        out += frontier
    return out


# ---------------------------------------------------------------------------
# A caller's home
# ---------------------------------------------------------------------------


def test_home_of_one_subject_is_its_owner_segment_beneath_home() -> None:
    assert HOME_ROOT == "/home"
    assert home_of(Authority.of(Principal("ann"))) == "/home/ann"
    assert home_of(Authority.of(Principal("auth0/ada"))) == "/home/auth0%2Fada"
    assert home_path("ada@example.com") == "/home/ada@example.com"


def test_home_of_a_set_the_system_and_a_caller_with_no_name_is_none() -> None:
    pair = Authority.on_behalf_of({Principal("ann"), Principal("ben")}, actor=Principal("ann"))
    assert home_of(pair) is None
    assert home_of(Authority.system()) is None
    assert home_of(Authority.anonymous()) is None
