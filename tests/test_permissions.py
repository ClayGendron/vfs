"""Tests for ``vfs.permissions`` — the map, coercion, and the write gate.

Router-side enforcement (gate order, layering, deny reporting) lives in
``test_base_gates.py``; this file pins the unit surface: the permission
vocabulary, override normalization and rejection, longest-prefix
resolution, coercion, and the metadata-alias candidates of
``check_writable``.
"""

from __future__ import annotations

import pytest

from vfs.paths import Path
from vfs.permissions import (
    PermissionMap,
    check_writable,
    coerce_permissions,
    read_only,
    read_write,
    validate_permission,
)
from vfs.results import ErrorKind

# ---------------------------------------------------------------------------
# Vocabulary and coercion
# ---------------------------------------------------------------------------


def test_validate_permission_accepts_the_two_values() -> None:
    assert validate_permission("read") == "read"
    assert validate_permission("read_write") == "read_write"


def test_validate_permission_rejects_anything_else() -> None:
    with pytest.raises(ValueError, match="must be 'read' or 'read_write'"):
        validate_permission("admin")


def test_coerce_passes_a_map_through_and_wraps_a_string() -> None:
    pmap = read_only()
    assert coerce_permissions(pmap) is pmap
    assert coerce_permissions("read").default == "read"


def test_coerce_rejects_other_types() -> None:
    with pytest.raises(TypeError, match="got int"):
        coerce_permissions(123)  # ty: ignore[invalid-argument-type]


# ---------------------------------------------------------------------------
# PermissionMap — construction and resolution
# ---------------------------------------------------------------------------


def test_override_at_root_is_rejected() -> None:
    with pytest.raises(ValueError, match="use 'default' instead"):
        PermissionMap(overrides=(("/", "read"),))


def test_duplicate_override_paths_are_rejected_after_normalization() -> None:
    with pytest.raises(ValueError, match="Duplicate override path"):
        PermissionMap(overrides=(("/a", "read"), ("/a/", "read_write")))


def test_resolve_uses_longest_prefix_then_default() -> None:
    pmap = PermissionMap(default="read", overrides=(("/inbox", "read_write"),))
    assert pmap.resolve("/inbox/new.txt") == "read_write"
    assert pmap.resolve("/elsewhere") == "read"


# ---------------------------------------------------------------------------
# check_writable — a rule reaches its own path alone
# ---------------------------------------------------------------------------


def test_a_rule_on_a_path_does_not_reach_the_same_name_beneath_the_meta_root() -> None:
    # A writable hole at /synthesis opens nothing under /.vfs, and a read rule elsewhere refuses nothing there.
    denied = check_writable(read_only(write=["/synthesis"]), "set_posture", Path("/.vfs/synthesis"))
    assert denied is not None
    assert (denied.errors[0].kind, denied.errors[0].message) == (ErrorKind.read_only, "Read-only: by the mount default")
    assert check_writable(read_write(read=["/p/locked"]), "destroy", Path("/.vfs/p"), subtree=True) is None
    assert check_writable(read_write(read=["/trash"]), "destroy", Path("/.vfs/trash")) is None


# ---------------------------------------------------------------------------
# Read rules beneath a subtree verb's path
# ---------------------------------------------------------------------------


def test_a_read_rule_beneath_refuses_a_subtree_op() -> None:
    rules = read_write(read=["/p/locked"])
    for op in ("delete", "move", "copy"):
        refused = check_writable(rules, op, Path("/p"), subtree=True)
        assert refused is not None, op
        error = refused.errors[0]
        assert error.kind == ErrorKind.read_only
        assert error.path == Path("/p")
        assert error.data == {"rule_prefix": "/p/locked"}
        assert "by a mount rule beneath" in error.message
        assert check_writable(rules, op, Path("/p"), subtree=False) is None
        assert check_writable(rules, op, Path("/q"), subtree=True) is None
        assert check_writable(rules, op, Path("/p/open"), subtree=True) is None


def test_the_subtree_check_covers_the_root() -> None:
    rules = read_write(read=["/p/locked"])
    at_root = check_writable(rules, "delete", Path("/"), subtree=True)
    assert at_root is not None and at_root.errors[0].kind == ErrorKind.read_only


def test_the_scan_takes_neither_a_name_prefix_nor_a_carve_out_for_a_rule_beneath() -> None:
    assert check_writable(read_write(read=["/p2/locked"]), "delete", Path("/p"), subtree=True) is None
    assert check_writable(read_only(write=["/a", "/a/b"]), "delete", Path("/a"), subtree=True) is None
