"""Errors are facts: the contract table owns the words, the renderer attaches every locus last.

Pins the construction law — one constructor, no message argument, a
phrase per kind, a path-free detail — and the two seams' handling of the
second entry, through to the rendered line an agent reads.
"""

from __future__ import annotations

import re
from pathlib import Path as FsPath

import pytest

from vfs import AsyncVirtualFileSystem
from vfs import results as results_package
from vfs.models import EdgeRow, EntryRow, Node, VersionRow
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import (
    KIND_CONTRACTS,
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Rows,
    Severity,
    Versions,
    classified,
    refused,
    wrong_kind,
)
from vfs.results.kinds import DELETED_AT_KEY, TRASH_PATH_KEY, TRASH_ROOT_KEY, TRASHED_KEY
from vfs.storage.backends import InMemoryStorage

SRC = FsPath(__file__).resolve().parents[2] / "src" / "vfs"
_PATH_TOKEN = re.compile(r"(?:^|\s)/\S")
_DETAILED = frozenset({ErrorKind.invalid, ErrorKind.internal})


def _detail_for(kind: ErrorKind) -> str | None:
    return "the cause, in words" if kind in _DETAILED else None


# ---------------------------------------------------------------------------
# The table and the constructor
# ---------------------------------------------------------------------------


def test_every_kind_has_a_phrase_that_names_no_locus_and_no_language() -> None:
    for kind in ErrorKind:
        contract = KIND_CONTRACTS[kind]
        assert contract.phrase and not _PATH_TOKEN.search(contract.phrase), kind
        for words in (contract.phrase, contract.hint):
            assert "=True" not in words and "kwarg" not in words, kind


@pytest.mark.parametrize("kind", list(ErrorKind))
def test_a_message_never_carries_a_path_however_the_fact_is_rebased(kind: ErrorKind) -> None:
    fact = classified(kind, Path("/inner/a.md"), target=Path("/inner/b.md"), detail=_detail_for(kind))
    hop = fact.with_mount("/mine").with_mount("/outer")
    for error in (fact, hop):
        assert not _PATH_TOKEN.search(error.message), error.message
        assert error.message.startswith(KIND_CONTRACTS[kind].phrase)
    line = str(refused("read", hop))
    assert line.startswith(f"ERROR /outer/mine/inner/a.md: {hop.message} (target /outer/mine/inner/b.md)")


def test_the_message_is_the_phrase_then_the_detail() -> None:
    assert classified(ErrorKind.not_found).message == "Not found"
    assert classified(ErrorKind.conflict, detail="version 3 is current").message == "Conflict: version 3 is current"


@pytest.mark.parametrize("kind", sorted(_DETAILED))
def test_invalid_and_internal_require_a_detail(kind: ErrorKind) -> None:
    with pytest.raises(ValueError, match="needs a detail"):
        classified(kind)


def test_fields_ride_in_data_beside_the_second_entry() -> None:
    fact = classified(
        ErrorKind.unavailable,
        Path("/a"),
        target=Path("/b"),
        severity=Severity.warning,
        retryable=True,
        data={"retry_after_ms": 50},
    )
    assert fact.data == {"retry_after_ms": 50, "vfs.target": "/b"}
    assert (fact.severity, fact.retryable, fact.path) == (Severity.warning, True, "/a")


def test_a_target_equal_to_the_locus_is_not_recorded() -> None:
    assert classified(ErrorKind.not_found, Path("/a"), target=Path("/a")).data is None


def test_wrong_kind_carries_the_occupant_kind_as_detail_and_field() -> None:
    fact = wrong_kind("directory", Path("/d"), target=Path("/d/kid"))
    assert fact.message == "Wrong kind: directory"
    assert fact.data == {"kind": "directory", "vfs.target": "/d/kid"}


# ---------------------------------------------------------------------------
# The seams and the second entry
# ---------------------------------------------------------------------------


def test_the_second_entry_rebases_with_the_locus_and_round_trips() -> None:
    fact = classified(ErrorKind.exists, Path("/a"), target=Path("/b"))
    hop = fact.with_mount("/m")
    assert (hop.path, hop.data) == ("/m/a", {"vfs.target": "/m/b"})
    assert hop.without_mount("/m") == fact


# Five 200-byte segments: lawful on its own, past the cap once rebased under a long mount.
_DEEP = Path("/s/" + "/".join(["t" * 200] * 5))
_LONG_MOUNT = "/" + "m" * (MAX_PATH_LENGTH - len(_DEEP))


def test_an_overflowing_second_entry_is_kept_local_under_overflow_once() -> None:
    fact = classified(ErrorKind.exists, Path("/a"), target=_DEEP)
    hop = fact.with_mount(_LONG_MOUNT).with_mount("/outer")
    assert hop.path == f"/outer{_LONG_MOUNT}/a"
    assert hop.data == {"vfs.overflow": {"target": str(_DEEP)}}


def test_a_locus_and_a_second_entry_overflow_independently() -> None:
    fact = classified(ErrorKind.exists, _DEEP, target=Path("/b"))
    hop = fact.with_mount(_LONG_MOUNT)
    assert hop.path is None
    assert hop.data == {"vfs.overflow": {"local_path": str(_DEEP)}, "vfs.target": f"{_LONG_MOUNT}/b"}


# ---------------------------------------------------------------------------
# The rendered line
# ---------------------------------------------------------------------------


def test_a_missing_file_renders_the_acceptance_line() -> None:
    fact = classified(ErrorKind.not_found, Path("/missing.md")).with_mount("/mine")
    expected = (
        "ERROR /mine/missing.md: Not found — Check the path with ls or glob, or create the entry first. (retry: never)"
    )
    assert str(refused("read", fact)) == expected


async def test_a_move_under_a_missing_parent_renders_the_locus_and_the_target() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(InMemoryStorage(), "/mine")
    await root.write(path="/mine/a.md", content="x")
    result = await root.move(src="/mine/a.md", dest="/mine/gone/a.md")
    assert result.success is False
    [error] = result.errors
    assert (error.message, error.path, error.data) == ("Not found", "/mine/gone", {"vfs.target": "/mine/gone/a.md"})
    assert str(result).startswith("ERROR /mine/gone: Not found (target /mine/gone/a.md) — ")
    await root.close()


# ---------------------------------------------------------------------------
# The construction door
# ---------------------------------------------------------------------------


def test_no_producer_outside_the_envelope_builds_a_result_error_directly() -> None:
    offenders = [
        str(file.relative_to(SRC))
        for file in SRC.rglob("*.py")
        if "results" not in file.relative_to(SRC).parts
        and file.relative_to(SRC).as_posix() != "result_errors.py"
        and re.search(r"\bResultError\(", file.read_text())
    ]
    assert offenders == []


def test_no_constructor_call_passes_a_message() -> None:
    offenders = [
        str(file.relative_to(SRC))
        for file in SRC.rglob("*.py")
        if re.search(r"(?:classified|_error)\([^)]*\bmessage=", file.read_text(), re.DOTALL)
    ]
    assert offenders == []


# ---------------------------------------------------------------------------
# The data vocabulary
# ---------------------------------------------------------------------------


def test_the_tombstone_keys_live_with_the_result() -> None:
    """Guards: a tombstone key defined in the database adapter again, or added to the public surface."""
    assert (TRASHED_KEY, DELETED_AT_KEY, TRASH_ROOT_KEY, TRASH_PATH_KEY) == (
        "vfs.trashed",
        "vfs.deleted_at",
        "vfs.trash_root",
        "vfs.trash_path",
    )
    assert not {"TRASHED_KEY", "DELETED_AT_KEY", "TRASH_ROOT_KEY", "TRASH_PATH_KEY"} & set(results_package.__all__)
    descent = (SRC / "storage" / "backends" / "database" / "descent.py").read_text()
    assert not re.search(
        r"^(?:TRASHED_KEY|DELETED_AT_KEY|TRASH_ROOT_KEY|TRASH_PATH_KEY)\b[^\n]*=", descent, re.MULTILINE
    )


def test_trash_path_key_rebases_and_records_overflow_once() -> None:
    """Guards: vfs.trash_path rebases across with_mount/without_mount and records overflow append-once."""
    err = classified(
        ErrorKind.not_found,
        Path("/d"),
        target=Path("/d/a.txt"),
        data={TRASHED_KEY: True, DELETED_AT_KEY: "2026-01-01T00:00:00+00:00", TRASH_PATH_KEY: "/.vfs/trash/d"},
    )
    mounted = err.with_mount("/m")
    assert mounted.path == Path("/m/d")
    assert (mounted.data or {})[TRASH_PATH_KEY] == "/m/.vfs/trash/d"
    assert mounted.without_mount("/m") == err

    full, rem = divmod(MAX_PATH_LENGTH - len("/.vfs/trash") - 5, 201)
    long_dir = "".join(["/" + "a" * 200] * full) + ("/" + "b" * (rem - 1) if rem > 1 else "")
    assert MAX_PATH_LENGTH - 20 <= len(long_dir) + len("/.vfs/trash") <= MAX_PATH_LENGTH
    near_limit = classified(
        ErrorKind.not_found,
        Path(long_dir),
        data={TRASHED_KEY: True, TRASH_PATH_KEY: "/.vfs/trash" + long_dir},
    )
    overflowed = near_limit.with_mount("/mount_overflow_prefix")
    assert TRASH_PATH_KEY not in (overflowed.data or {})
    assert (overflowed.data or {})["vfs.overflow"]["trash_path"] == "/.vfs/trash" + long_dir
    # Re-rebasing does not overwrite the append-once overflow entry.
    again = overflowed.with_mount("/outer")
    assert (again.data or {})["vfs.overflow"]["trash_path"] == "/.vfs/trash" + long_dir


def test_overlong_trash_path_and_root_mount_rows_classify_without_raising() -> None:
    """Guards: an already-overlong trash_path or branded row never raises or leaks past with_mount."""
    long_stored = "/" + "/".join(["a" * 200] * 5) + "/" + "b" * 14  # 1,020 bytes
    overlong_trash = "/.vfs/trash" + long_stored  # 1,031 bytes > MAX_PATH_LENGTH
    assert len(long_stored) == 1020 and len(overlong_trash) == 1031

    raw = classified(
        ErrorKind.not_found,
        Path(long_stored),
        data={TRASHED_KEY: True, TRASH_PATH_KEY: overlong_trash},
    )
    for mount in ("/", "/m"):
        rebased = raw.with_mount(mount)
        assert TRASH_PATH_KEY not in (rebased.data or {})
        overflow = (rebased.data or {})["vfs.overflow"]
        assert overflow["trash_path"] == overlong_trash
        if mount == "/":
            assert rebased.path == Path(long_stored)
        else:
            assert rebased.path == Path("/m" + long_stored)
        again = rebased.with_mount("/outer")
        assert (again.data or {})["vfs.overflow"]["trash_path"] == overlong_trash

    # When vfs.overflow already carries trash_path and path also overflows, both keys survive.
    pre_overflow = classified(
        ErrorKind.not_found,
        Path(long_stored),
        data={TRASHED_KEY: True, "vfs.overflow": {"trash_path": overlong_trash}},
    )
    both = pre_overflow.with_mount("/mount_overflow_prefix")
    assert both.path is None
    assert (both.data or {})["vfs.overflow"] == {
        "trash_path": overlong_trash,
        "local_path": long_stored,
    }

    # Root-mount Rows.with_mount("/") drops an overlong branded row and continuation key.
    bad_path = Path._brand(overlong_trash)
    good_row = EntryRow(path=Path("/.vfs/trash/ok.txt"), kind="file")
    bad_row = EntryRow(path=bad_path, kind="file")
    result = Rows[EntryRow](ops=("ls",), rows=[bad_row, good_row], next_after=bad_path)
    rebased_rows = result.with_mount("/")
    assert rebased_rows.success is True
    assert rebased_rows.paths == ("/.vfs/trash/ok.txt",)
    assert rebased_rows.next_after is None
    assert len(rebased_rows.errors) == 1
    assert rebased_rows.errors[0].kind is ErrorKind.unaddressable
    assert rebased_rows.errors[0].severity is Severity.warning
    assert rebased_rows.errors[0].data == {"vfs.overflow": {"local_path": overlong_trash, "next_after": overlong_trash}}

    # Overlong TARGET_KEY and already-sourced overlong trash_path classify cleanly with source stripped.
    overlong_target = "/" + "/".join(["t" * 200] * 5) + "/" + "u" * 25  # 1,031 bytes
    sourced = classified(
        ErrorKind.not_found,
        Path("/m/a"),
        source=Path("/m"),
        data={"vfs.target": "/m" + overlong_target, TRASH_PATH_KEY: "/m" + overlong_trash},
    ).with_mount("/outer")
    assert "vfs.target" not in (sourced.data or {})
    assert TRASH_PATH_KEY not in (sourced.data or {})
    assert (sourced.data or {})["vfs.overflow"] == {
        "target": overlong_target,
        "trash_path": overlong_trash,
    }


def test_versions_graph_and_grants_guard_overlong_paths_on_root_and_drop() -> None:
    """``Versions``, ``Graph``, and ``Grants`` guard overlong paths on root rebase, drop, and mount rebase."""
    long_stored = "/" + "/".join(["a" * 200] * 5) + "/" + "b" * 14  # 1,020 bytes
    overlong_a = "/.vfs/trash" + long_stored  # 1,031 bytes > MAX_PATH_LENGTH
    overlong_b = "/" + "/".join(["t" * 200] * 5) + "/" + "u" * 25  # 1,031 bytes > MAX_PATH_LENGTH
    bad_a = Path._brand(overlong_a)
    bad_b = Path._brand(overlong_b)

    # Versions: clean fast-return and overlong sanitization on both with_mount("/") and _drop_overlong().
    clean_versions = Versions(
        ops=("versions",),
        rows=[VersionRow(path=Path("/ok.txt"), kind="file", version=1)],
        next_versions={Path("/ok.txt"): "tok-ok"},
    )
    assert clean_versions._drop_overlong() is clean_versions
    assert clean_versions.with_mount("/").rows == clean_versions.rows

    dirty_versions = Versions(
        ops=("versions",),
        rows=[
            VersionRow(path=bad_a, kind="file", version=1),
            VersionRow(path=Path("/ok.txt"), kind="file", version=1),
        ],
        next_versions={bad_a: "tok-a", bad_b: "tok-b", Path("/ok.txt"): "tok-ok"},
    )
    for checked, expected_source in (
        (dirty_versions.with_mount("/"), Path("/")),
        (dirty_versions._drop_overlong(), None),
    ):
        assert checked.success is True
        assert checked.paths == ("/ok.txt",)
        assert checked.next_versions == {Path("/ok.txt"): "tok-ok"}
        assert len(checked.errors) == 2
        assert all(err.kind is ErrorKind.unaddressable and err.severity is Severity.warning for err in checked.errors)
        assert all(err.source == expected_source for err in checked.errors)
        overflows = [err.data["vfs.overflow"] for err in checked.errors if err.data]
        assert {"local_path": overlong_a} in overflows
        assert {"next_versions": overlong_b} in overflows

    # Graph: clean fast-return and overlong node/edge sanitization on both with_mount("/") and _drop_overlong().
    clean_graph = Graph(
        ops=("traverse",),
        nodes=[Node(path=Path("/a.md"), kind="file", depth=0)],
        edges=[EdgeRow(source=Path("/a.md"), type="cites", target=Path("/b.md"))],
    )
    assert clean_graph._drop_overlong() is clean_graph
    assert clean_graph.with_mount("/").nodes == clean_graph.nodes

    dirty_graph = Graph(
        ops=("traverse",),
        nodes=[
            Node(path=bad_a, kind="file", depth=0),
            Node(path=Path("/ok.md"), kind="file", depth=1),
        ],
        edges=[
            EdgeRow(source=bad_a, type="cites", target=Path("/ok.md")),
            EdgeRow(source=Path("/ok.md"), type="cites", target=bad_b),
            EdgeRow(source=Path("/ok.md"), type="cites", target=Path("/peer.md")),
        ],
    )
    for checked, expected_source in ((dirty_graph.with_mount("/"), Path("/")), (dirty_graph._drop_overlong(), None)):
        assert checked.success is True
        assert [node.path for node in checked.nodes] == [Path("/ok.md")]
        assert [(edge.source, edge.target) for edge in checked.edges] == [(Path("/ok.md"), Path("/peer.md"))]
        assert len(checked.errors) == 3
        assert all(err.kind is ErrorKind.unaddressable and err.severity is Severity.warning for err in checked.errors)
        assert all(err.source == expected_source for err in checked.errors)

    # Grants: rebasing a near-limit grant prefix onto a mount whose prefix overflows keeps it without raising.
    near_grant = Grants(
        ops=("grants",),
        grants=(Grant(principal_id="alice", path_prefix=long_stored, level="read"),),
    )
    assert near_grant._drop_overlong() is near_grant
    rebased_grants = near_grant.with_mount("/mount_overflow_prefix")
    assert rebased_grants.grants is not None
    assert rebased_grants.grants[0].path_prefix == long_stored
