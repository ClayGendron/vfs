"""The terminal gate and error taxonomy: capability (declared, not inferred),
permission composition, pinned gate order, and kind-based exception dispatch."""

from __future__ import annotations

from typing import Any

import pytest

from tests.base.test_authority import ALICE
from tests.support.base_doubles import (
    BindableStorage,
    ReadFamilyStorage,
    RecorderFS,
    RecorderStorage,
    RunnerStorage,
    _mutate,
    _mutate_at_root,
)
from tests.support.integrity_contract import plant_rewrite
from tests.support.statements import Recorded, recorded
from vfs import InMemoryStorage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import (
    NotFoundError,
    UnauthenticatedError,
    ValidationError,
    VFSError,
    WriteConflictError,
    exception_for_kind,
    raise_if_failed,
)
from vfs.models import Change, Edge, Entry, EntryRow
from vfs.ops import ALL_OPS, MUTATING_OPS, TwoPathOperation
from vfs.paths import Path
from vfs.permissions import read_only, read_write
from vfs.results import ErrorKind, ResultError, Rows, Run, Severity, classified, refused
from vfs.storage import TransportError
from vfs.sync import VirtualFileSystem
from vfs.vid import ABSENT

# ----------------------------------------------------------------------
# _error and kind-based exception dispatch
# ----------------------------------------------------------------------


def test_exception_for_kind_maps_known_kinds() -> None:
    assert exception_for_kind(ErrorKind.not_found) is NotFoundError
    assert exception_for_kind(ErrorKind.read_only) is WriteConflictError
    assert exception_for_kind(ErrorKind.invalid) is ValidationError
    assert exception_for_kind(ErrorKind.unauthenticated) is UnauthenticatedError


def test_exception_for_kind_unmapped_and_unknown_fall_back_to_base() -> None:
    # internal is a real kind with no explicit mapping; the str is a newer peer's kind.
    assert exception_for_kind(ErrorKind.internal) is VFSError
    assert exception_for_kind("vfs.quota_exceeded") is VFSError


@pytest.mark.parametrize("kind", [ErrorKind.busy, ErrorKind.backend_unavailable, ErrorKind.budget_exhausted])
def test_exception_for_kind_new_kinds_fall_back_to_base(kind: ErrorKind) -> None:
    # The three kinds this story adds have no dedicated exception class yet —
    # they still raise loud, just as the generic VFSError.
    assert exception_for_kind(kind) is VFSError


def test_error_returns_failed_result_by_default() -> None:
    r = refused("read", classified(ErrorKind.not_found, Path("/x")))
    assert r.success is False
    assert r.errors[0].kind is ErrorKind.not_found
    assert r.errors[0].path == "/x"
    assert r.errors[0].message == "Not found"


def test_error_attaches_structured_data() -> None:
    r = refused("edit", classified(ErrorKind.conflict, detail="stale", data={"expected": 1}))
    assert r.errors[0].data == {"expected": 1}
    assert r.errors[0].message == "Conflict: stale"


def test_error_never_raises_and_carries_the_op() -> None:
    # The router has one failure channel: a returned answer. The op rides
    # the envelope so a wire consumer can tell which verb failed.
    r = refused("read", classified(ErrorKind.not_found))
    assert r.success is False
    assert r.op == "read"


def test_error_severity_defaults_to_error_and_accepts_tiers() -> None:
    fatal = refused("read", classified(ErrorKind.not_found))
    advisory = refused("grep", classified(ErrorKind.unsupported, severity=Severity.info))
    assert fatal.errors[0].severity is Severity.error
    assert advisory.success is True
    assert advisory.errors[0].severity is Severity.info


def test_raise_if_failed_passes_success_through() -> None:
    ok = Rows[EntryRow](ops=("read",), rows=[])
    assert raise_if_failed(ok) is ok


def test_raise_if_failed_maps_single_error_to_kind_exception() -> None:
    failed = refused("read", classified(ErrorKind.not_found))
    with pytest.raises(NotFoundError) as exc:
        raise_if_failed(failed)
    # the raised exception still carries the full failed result
    assert exc.value.result is failed
    assert exc.value.result.success is False


def test_raise_if_failed_groups_multiple_errors() -> None:
    # A fan-out failure reports every downed terminal, not just the first.
    failed = Rows[EntryRow](
        errors=[
            ResultError(kind=ErrorKind.not_found, message="gone"),
            ResultError(kind=ErrorKind.read_only, message="frozen"),
        ],
    )
    with pytest.raises(ExceptionGroup) as exc:
        raise_if_failed(failed)
    matched = {type(e) for e in exc.value.exceptions}
    assert matched == {NotFoundError, WriteConflictError}


def test_raise_if_failed_passes_warnings_and_info_through() -> None:
    # Warnings and info are loss on record, not failure — the boundary
    # adapter never turns them into exceptions.
    result = Rows[EntryRow](
        ops=("glob",),
        errors=[
            ResultError(kind=ErrorKind.unaddressable, message="deep row", severity=Severity.warning),
            ResultError(kind=ErrorKind.unsupported, message="skipped", severity=Severity.info),
        ],
    )
    assert raise_if_failed(result) is result


# ----------------------------------------------------------------------
# capabilities — declared per entry, never inferred
# ----------------------------------------------------------------------


async def test_default_capabilities_derive_from_the_backend() -> None:
    # The default set is computed from what the backend implements — it
    # cannot drift from reality. Serving read also enables kernel exec of stored scripts.
    read_only = AsyncVirtualFileSystem(storage=ReadFamilyStorage())
    assert read_only.capabilities() == frozenset({"read", "stat", "ls", "tree", "exec"})
    full = AsyncVirtualFileSystem(storage=RecorderStorage())
    assert full.capabilities() == ALL_OPS


async def test_capabilities_union_across_mounts() -> None:
    # The router's capabilities() is the union of every entry's declared
    # snapshot, self included, plus exec whenever any mount serves read without masking exec.
    # The root declares mkdir: a mount is a write at its mount point.
    root = AsyncVirtualFileSystem(storage=BindableStorage(caps=frozenset({"read", "stat", "ls", "tree", "mkdir"})))
    assert root.capabilities() == frozenset({"read", "stat", "ls", "tree", "mkdir", "exec"})
    await root.add_mount(BindableStorage(caps=frozenset({"search"})), "/m")
    assert root.capabilities() == frozenset({"read", "stat", "ls", "tree", "mkdir", "search", "exec"})


async def test_capability_snapshot_is_pinned_at_mount_time_not_live() -> None:
    # Decision 2: the gate consults the mount-time snapshot. An in-process
    # backend that later "declares" more never widens what the table sees.
    backend = BindableStorage(caps=frozenset({"read"}))
    root = AsyncVirtualFileSystem(storage=backend)
    assert root.capabilities() == frozenset({"read", "exec"})
    backend._caps = frozenset({"read", "write"})  # the live backend's own set changes
    assert root.capabilities() == frozenset({"read", "exec"})  # the router's snapshot does not


# ----------------------------------------------------------------------
# capabilities gate + exec verb
# ----------------------------------------------------------------------


async def test_exec_on_default_root_is_unsupported() -> None:
    # A root that serves read runs stored scripts (so a missing path answers not_found, 127),
    # while masking exec answers unsupported (126) at the gate.
    root = AsyncVirtualFileSystem()
    r = await root.exec("/nope/tool")
    assert r.success is False
    assert r.errors[0].kind is ErrorKind.not_found
    assert r.exit_code == 127

    masked = AsyncVirtualFileSystem(deny_ops={"exec"})
    rm = await masked.exec("/nope/tool")
    assert rm.success is False
    assert rm.errors[0].kind is ErrorKind.unsupported
    assert rm.exit_code == 126


async def test_exec_routes_to_child_and_rebases() -> None:
    root = AsyncVirtualFileSystem()
    slow = ResultError(kind=ErrorKind.unavailable, message="slow", path=Path("/clone-repo"), severity=Severity.warning)
    catalog = RunnerStorage(answer=Run(ops=("exec",), stdout="cloned\n", errors=[slow]))
    await root.add_mount(catalog, "/nonvfs")
    r = await root.exec("/nonvfs/clone-repo", arguments={"repo": "org/proj"})
    handed = {"args": (), "arguments": {"repo": "org/proj"}, "stdin": None, "cwd": "/", "env": None}
    assert catalog.calls == [("exec", {"path": "/clone-repo", **handed})]
    assert (r.success, r.stdout) == (True, "cloned\n")
    # A Run holds no rows, so the rebase is seen on the path of its fact.
    assert [error.path for error in r.errors] == ["/nonvfs/clone-repo"]


async def test_capabilities_gate_blocks_unsupported_op() -> None:
    root = AsyncVirtualFileSystem()
    catalog = RunnerStorage(caps=frozenset({"stat"}))
    await root.add_mount(catalog, "/nonvfs")
    blocked = await root.exec("/nonvfs/clone-repo")
    assert blocked.success is False
    assert blocked.errors[0].kind is ErrorKind.unsupported
    assert catalog.calls == []  # never dispatched


async def test_capabilities_gate_allows_supported_op() -> None:
    root = AsyncVirtualFileSystem()
    catalog = RunnerStorage(caps=frozenset({"read"}))
    await root.add_mount(catalog, "/nonvfs")
    ok = await root.read("/nonvfs/clone-repo")
    assert ok.success is True
    assert ok.paths == ("/nonvfs/clone-repo",)
    assert catalog.calls == [("read", {"path": "/clone-repo", "columns": None})]


# ----------------------------------------------------------------------
# mutation gates across the full verb surface
# ----------------------------------------------------------------------


@pytest.mark.parametrize("op", sorted(MUTATING_OPS))
async def test_read_only_mount_rejects_every_mutation(op: str) -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m", permissions="read")
    result = await _mutate(root, op, "/m")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.read_only
    assert child.calls == []  # gated before any dispatch


@pytest.mark.parametrize("op", sorted(MUTATING_OPS))
async def test_writable_mount_dispatches_every_mutation_once(op: str) -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    result = await _mutate(root, op, "/m")
    assert result.success is True
    assert len(child.calls) == 1
    assert child.calls[0][0] == op


# ----------------------------------------------------------------------
# a path through `..` meets the gate of the mount it lies in
# ----------------------------------------------------------------------


async def _mine_and_read_only_course() -> tuple[AsyncVirtualFileSystem, RecorderStorage, RecorderStorage]:
    fs = AsyncVirtualFileSystem()
    mine, course = RecorderStorage(name="mine"), RecorderStorage(name="course")
    await fs.add_mount(mine, "/mine")
    await fs.add_mount(course, "/course", permissions="read")
    return fs, mine, course


@pytest.mark.parametrize("op", sorted(MUTATING_OPS))
async def test_a_dot_dot_mutation_into_a_read_only_sibling_is_refused_at_the_siblings_path(op: str) -> None:
    """Kills: ``resolved.pop()`` deleted from normalize_path, which routes the path to the writable mount."""
    fs, mine, course = await _mine_and_read_only_course()
    result = await _mutate(fs, op, "/mine/../course")
    assert result.success is False
    sibling = "/trash/course/" if op == "destroy" else "/course/"
    assert [(e.kind, e.path.startswith(sibling)) for e in result.errors] == [(ErrorKind.read_only, True)]
    assert (mine.calls, course.calls) == ([], [])


async def test_a_dot_dot_batch_write_into_a_read_only_sibling_is_refused_at_the_siblings_path() -> None:
    fs, mine, course = await _mine_and_read_only_course()
    result = await fs.write(entries=[Entry(path="/mine/../course/y.md", content="y")])
    assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.read_only, "/course/y.md")]
    assert (mine.calls, course.calls) == ([], [])


@pytest.mark.parametrize("op", sorted(MUTATING_OPS))
async def test_a_dot_dot_mutation_out_of_a_read_only_mount_lands_in_the_writable_sibling(op: str) -> None:
    """Kills: a gate that judges the path as typed, which refuses what the canonical path allows."""
    fs, mine, course = await _mine_and_read_only_course()
    result = await _mutate(fs, op, "/course/../mine")
    assert result.success is True
    assert [call[0] for call in mine.calls] == [op]
    assert course.calls == []


async def test_a_dot_dot_write_lands_at_the_writable_siblings_local_path() -> None:
    fs, mine, _ = await _mine_and_read_only_course()
    assert (await fs.write(path="/course/../mine/x.md", content="x")).success is True
    [(op, kwargs)] = mine.calls
    assert (op, [entry.path for entry in kwargs["entries"]]) == ("write", ["/x.md"])


@pytest.mark.parametrize(
    "call",
    [
        lambda fs: fs.grant("/mine/../course/x", "ada", "read", authority=Authority.system()),
        lambda fs: fs.revoke("/mine/../course/x", "ada", authority=Authority.system()),
        lambda fs: fs.set_posture("/mine/../course/x", "none", authority=Authority.system()),
        lambda fs: fs.add_member("group:g", "ada", path="/mine/../course/x", authority=Authority.system()),
        lambda fs: fs.remove_member("group:g", "ada", path="/mine/../course/x", authority=Authority.system()),
    ],
    ids=["grant", "revoke", "set_posture", "add_member", "remove_member"],
)
async def test_a_dot_dot_grant_write_into_a_read_only_sibling_is_refused(call: Any) -> None:
    fs, mine, course = await _mine_and_read_only_course()
    result = await call(fs)
    assert [(e.kind, e.path.startswith("/course")) for e in result.errors] == [(ErrorKind.read_only, True)]
    assert (mine.calls, course.calls) == ([], [])


async def _ada_holds_mine_and_nothing_of_course() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    await fs.add_mount(InMemoryStorage(name="mine"), "/mine", posture="none", authority=system)
    await fs.add_mount(InMemoryStorage(name="course"), "/course", posture="none", authority=system)
    assert (await fs.write(path="/course/secret.md", content="secret", authority=system)).success is True
    assert (await fs.write(path="/mine/note.md", content="note", authority=system)).success is True
    assert (await fs.grant("/mine", "ada", "read_write", authority=system)).success is True
    return fs


ADA = Authority.of(Principal("ada"))


async def _session_write(fs: AsyncVirtualFileSystem) -> Any:
    return await (await fs.session(authority=ADA)).write(path="/mine/../course/x.md", content="x")


@pytest.mark.parametrize(
    ("call", "kind", "path"),
    [
        (lambda fs: fs.read("/mine/../course/secret.md", authority=ADA), ErrorKind.not_found, "/course/secret.md"),
        (lambda fs: fs.stat("/mine/../course/secret.md", authority=ADA), ErrorKind.not_found, "/course/secret.md"),
        (
            lambda fs: fs.write(path="/mine/../course/x.md", content="x", authority=ADA),
            ErrorKind.permission_denied,
            "/course/x.md",
        ),
        (lambda fs: fs.mkdir("/mine/../course/d", authority=ADA), ErrorKind.permission_denied, "/course/d"),
        (
            lambda fs: fs.edit(path="/mine/../course/secret.md", old="secret", new="leak", authority=ADA),
            ErrorKind.not_found,
            "/course/secret.md",
        ),
        (
            lambda fs: fs.delete(path="/mine/../course/secret.md", authority=ADA),
            ErrorKind.not_found,
            "/course/secret.md",
        ),
        (lambda fs: fs.grant("/mine/../course", "ada", "read_write", authority=ADA), ErrorKind.not_found, "/course"),
        (lambda fs: _session_write(fs), ErrorKind.permission_denied, "/course/x.md"),
    ],
    ids=["read", "stat", "write", "mkdir", "edit", "delete", "grant", "session-write"],
)
async def test_a_dot_dot_point_call_into_a_sibling_without_a_grant_is_refused(
    call: Any, kind: ErrorKind, path: str
) -> None:
    """Kills: ``resolved.pop()`` deleted, which judges the call against the caller's grant on /mine."""
    fs = await _ada_holds_mine_and_nothing_of_course()
    result = await call(fs)
    assert [(e.kind, e.path) for e in result.errors] == [(kind, path)]
    system = Authority.system()
    assert (await fs.read("/course/secret.md", authority=system)).rows[0].content == "secret"
    assert (await fs.stat("/course/x.md", authority=system)).success is False


@pytest.mark.parametrize(
    "call",
    [
        lambda fs, who: fs.ls("/mine/../course", authority=who),
        lambda fs, who: fs.tree("/mine/../course", authority=who),
        lambda fs, who: fs.glob("*.md", paths=("/mine/../course",), authority=who),
        lambda fs, who: fs.grep("secret", paths=("/mine/../course",), authority=who),
    ],
    ids=["ls", "tree", "glob", "grep"],
)
async def test_a_dot_dot_listing_of_a_sibling_without_a_grant_shows_nothing(call: Any) -> None:
    """Kills: ``resolved.pop()`` deleted; the system caller's answer shows the path reaches the sibling."""
    fs = await _ada_holds_mine_and_nothing_of_course()
    assert (await call(fs, Authority.system())).paths == ("/course/secret.md",)
    assert (await call(fs, ADA)).paths == ()


async def test_a_dot_dot_shell_line_into_a_sibling_without_a_grant_is_refused() -> None:
    fs = await _ada_holds_mine_and_nothing_of_course()
    result = await fs.cli(
        "cd /mine; cat ../course/secret.md; echo r=$?; echo x > ../course/x.md; echo w=$?", authority=ADA
    )
    assert (result.stdout, "secret" in result.stdout) == ("r=1\nw=1\n", False)
    assert (await fs.stat("/course/x.md", authority=Authority.system())).success is False


@pytest.mark.parametrize("op", sorted(MUTATING_OPS))
@pytest.mark.parametrize("target", ["/", "/.vfs"])
async def test_root_and_reserved_targets_rejected(op: str, target: str) -> None:
    fs = RecorderFS()
    result = await _mutate_at_root(fs, op, target)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


META_TARGETS = ("/.vfs/bin/x", "/.vfs/sessions/x", "/.vfs/other", "/m/.vfs/bin/x")
META_INTERNAL = "the meta root '/.vfs' is internal to each storage and is not addressed at a face"


def _attempts(fs: AsyncVirtualFileSystem, target: str) -> dict[str, Any]:
    """Ten mutations with *target* as their path: the eight verbs, then a transfer each way."""
    partner = "/m/ok/y.txt" if target.startswith("/m/") else "/ok/y.txt"
    return {
        "write": lambda: fs.write(path=target, content="x"),
        "edit": lambda: fs.edit(path=target, old="a", new="b"),
        "delete": lambda: fs.delete(path=target),
        "restore": lambda: fs.restore(path=target),
        "destroy": lambda: fs.destroy(target),
        "mkdir": lambda: fs.mkdir(target),
        "move from": lambda: fs.move(src=target, dest=partner),
        "move to": lambda: fs.move(src=partner, dest=target),
        "copy from": lambda: fs.copy(src=target, dest=partner),
        "copy to": lambda: fs.copy(src=partner, dest=target),
    }


async def _recorded_root() -> tuple[AsyncVirtualFileSystem, Recorded, RecorderStorage]:
    """A root over SQLite whose statements are recorded, and a recording double mounted at ``/m``."""
    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=store)
    assert (await fs.mkdir("/m")).success is True
    child = RecorderStorage()
    await fs.add_mount(child, "/m")
    child.calls.clear()
    return fs, recorded(store), child


@pytest.mark.parametrize("target", META_TARGETS)
async def test_nothing_beneath_the_meta_root_is_a_write_target(target: str) -> None:
    fs, statements, child = await _recorded_root()
    attempts = _attempts(fs, target)
    assert len(attempts) == 10
    for name, attempt in attempts.items():
        result = await attempt()
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.invalid, Path(target))], (name, result)
    assert statements == [] and child.calls == []


@pytest.mark.parametrize("target", ["/.vfs/x.txt", "/m/.vfs/x.txt"])
async def test_every_batch_form_is_refused_beneath_the_meta_root(target: str) -> None:
    fs, statements, child = await _recorded_root()
    plain = "/m/a.txt" if target.startswith("/m/") else "/a.txt"
    pairs = [TwoPathOperation(plain, plain + ".bak"), TwoPathOperation(target, plain + ".2")]
    forms = {
        "paths": lambda: fs.delete(paths=[plain, target]),
        "entries": lambda: fs.write(
            entries=[Entry(path=Path(plain), content="a"), Entry(path=Path(target), content="b")]
        ),
        "move pairs": lambda: fs.move(moves=pairs),
        "copy pairs": lambda: fs.copy(copies=pairs),
    }
    for name, form in forms.items():
        result = await form()
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.invalid, Path(target))], (name, result)
    assert statements == [] and child.calls == []


@pytest.mark.parametrize("prefix", ["", "/m"])
async def test_a_trash_path_whose_row_lies_beneath_the_meta_root_is_not_restored(prefix: str) -> None:
    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage() if prefix else store)
    if prefix:
        assert (await fs.mkdir(prefix)).success is True
        await fs.add_mount(store, prefix)
    stored, system = Path("/.vfs/bin/x"), Authority.system()
    seeded = await store.write(entries=[Entry(path=stored, content="legacy")], parents=True, authority=system)
    assert seeded.success is True
    assert (await store.delete(path=stored, authority=system)).success is True
    sent = f"/trash{prefix}/.vfs/bin/x"
    statements = recorded(store)
    for authority in (system, BOB):
        result = await fs.restore(sent, authority=authority)
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.invalid, Path(sent))]
        assert META_INTERNAL in result.errors[0].message
    assert statements == []
    assert [e.kind for e in (await store.stat(path=stored, authority=system)).errors] == [ErrorKind.not_found]


async def test_a_grammar_refusal_names_the_path_it_refused() -> None:
    fs = RecorderFS()
    for sent, reason in (
        ("/", "Cannot mutate root path"),
        ("/trash/x", "Cannot write beneath '/trash': vfs serves what is there"),
    ):
        error = (await fs.write(path=sent, content="x")).errors[0]
        assert (error.kind, error.path, error.data) == (ErrorKind.invalid, Path(sent), {"raw": sent}), sent
        assert reason in error.message
    # /bin is no view: a root that keeps no tool entries refuses a write there by the kernel, at the resolved path.
    for sent in ("/bin/x", "/bin/../bin/x"):
        error = (await fs.write(path=sent, content="x")).errors[0]
        assert (error.kind, error.path) == (ErrorKind.invalid, Path("/bin/x")), sent
        assert "no tool is kept by this file system's root storage" in error.message
    for sent, reason in (
        ("/.vfs", META_INTERNAL),
        ("/.vfs/trash/x", "the trash of every mount is at /trash; `/.vfs/trash/x` is `/trash/x`"),
        ("/.vfs/bin/x", META_INTERNAL),
        ("/.vfs/bin/../bin/x", META_INTERNAL),
    ):
        error = (await fs.write(path=sent, content="x")).errors[0]
        assert (error.kind, error.path) == (ErrorKind.invalid, Path(sent)), sent
        assert reason in error.message
    unresolved = (await fs.write(path="/a\x00b", content="x")).errors[0]
    assert (unresolved.kind, unresolved.path, unresolved.data) == (ErrorKind.invalid, None, {"raw": "/a\x00b"})
    assert fs.calls == []


async def test_the_meta_root_refusal_is_the_same_for_every_caller() -> None:
    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=store)
    assert (await fs.set_posture("/", "none", authority=Authority.system())).success is True
    statements = recorded(store)
    answers = set()
    for authority in (Authority.system(), BOB, Authority.anonymous()):
        error = (await fs.write(path="/.vfs/q.txt", content="x", authority=authority)).errors[0]
        answers.add((error.kind, error.path, error.message))
    assert answers == {(ErrorKind.invalid, Path("/.vfs/q.txt"), f"Invalid: {META_INTERNAL}")}
    assert statements == []


async def test_exec_beneath_the_meta_root_is_refused_at_the_face() -> None:
    root = AsyncVirtualFileSystem()
    for path in ("/.vfs/bin/paint", "/.vfs", "/.vfs/trash/x"):
        result = await root.exec(path)
        assert [e.kind for e in result.errors] == [ErrorKind.invalid], path
    catalog = RunnerStorage()
    await root.add_mount(catalog, "/legacy")
    refused = await root.exec("/legacy/.vfs/bin/paint")
    assert [e.kind for e in refused.errors] == [ErrorKind.invalid]
    assert catalog.calls == []
    assert (await root.exec("/legacy/bin/paint")).success is True
    handed = {"args": (), "arguments": None, "stdin": None, "cwd": "/", "env": None}
    assert catalog.calls == [("exec", {"path": "/bin/paint", **handed})]


# ----------------------------------------------------------------------
# one terminal gate — structured error paths and pinned order
# ----------------------------------------------------------------------


async def _gated_namespace() -> AsyncVirtualFileSystem:
    """Router with a read-only mount and a capability-limited mount."""
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/ro", permissions="read")
    await root.add_mount(RecorderStorage(caps=frozenset({"read"})), "/dim")
    return root


GATE_FAILURES = [
    ("single/read-only", lambda r: r.write(path="/ro/x.txt", content="c"), ErrorKind.read_only, "/ro/x.txt"),
    (
        "grouped/read-only",
        lambda r: r.delete(paths=["/ro/f.txt"]),
        ErrorKind.read_only,
        "/ro/f.txt",
    ),
    ("pair-src/read-only", lambda r: r.move(src="/ro/a.txt", dest="/ro/b.txt"), ErrorKind.read_only, "/ro/a.txt"),
    ("pair-dest/read-only", lambda r: r.copy(src="/ro/a.txt", dest="/ro/b.txt"), ErrorKind.read_only, "/ro/b.txt"),
    (
        "entries/read-only",
        lambda r: r.write(entries=[Entry(path=Path("/ro/y.txt"), content="c")]),
        ErrorKind.read_only,
        "/ro/y.txt",
    ),
    ("single/incapable", lambda r: r.write(path="/dim/x.txt", content="c"), ErrorKind.unsupported, "/dim"),
    (
        "grouped/incapable",
        lambda r: r.stat(paths=["/dim/f.txt"]),
        ErrorKind.unsupported,
        "/dim",
    ),
    ("pair/incapable", lambda r: r.move(src="/dim/a.txt", dest="/dim/b.txt"), ErrorKind.unsupported, "/dim"),
    (
        "entries/incapable",
        lambda r: r.write(entries=[Entry(path=Path("/dim/f.txt"), content="c")]),
        ErrorKind.unsupported,
        "/dim",
    ),
    ("scoped/incapable", lambda r: r.grep("x", paths=("/dim/sub",)), ErrorKind.unsupported, "/dim"),
    (
        "mkedge/incapable",
        lambda r: r.mkedge(source="/dim/a.py", target="/dim/b.py", edge_type="imports"),
        ErrorKind.unsupported,
        "/dim",
    ),
]


@pytest.mark.parametrize(("call", "kind", "path"), [c[1:] for c in GATE_FAILURES], ids=[c[0] for c in GATE_FAILURES])
async def test_gate_failures_carry_the_router_side_path(call: Any, kind: ErrorKind, path: str) -> None:
    # Every chokepoint x every gate failure: a permission denial reports the
    # addressed path; a capability miss reports the entry's mount path.
    root = await _gated_namespace()
    result = await call(root)
    assert result.success is False
    assert result.errors[0].kind is kind
    assert result.errors[0].path == path


async def test_mkedge_permission_denial_reports_the_endpoint_path() -> None:
    # mkedge's write targets are the two endpoint paths; the denial reports
    # the endpoint router-side, rebased under the mount prefix.
    root = await _gated_namespace()
    result = await root.mkedge(source="/ro/a.py", target="/ro/b.py", edge_type="imports")
    assert result.errors[0].kind is ErrorKind.read_only
    assert result.errors[0].path == "/ro/a.py"


async def test_gate_order_capability_outranks_permission() -> None:
    # A terminal that is simultaneously incapable and read-only fails
    # unsupported: what the terminal cannot do outranks what policy denies.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage(caps=frozenset({"read"}))
    await root.add_mount(child, "/m", permissions="read")
    result = await root.write(path="/m/f.txt", content="c")
    assert result.errors[0].kind is ErrorKind.unsupported


async def test_gate_order_busy_outranks_capability_and_permission() -> None:
    # The busy guard runs before the entry is even resolved for gating — a
    # live mount point refuses busy no matter what the terminal would say.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage(caps=frozenset({"read"}))
    await root.add_mount(child, "/m", permissions="read")
    result = await root.delete("/m")
    assert result.errors[0].kind is ErrorKind.busy


async def test_read_only_root_makes_writable_child_read_only_end_to_end() -> None:
    # Decision 3's recorded behavior change: ancestor restriction composes —
    # the most restrictive layer from / to the terminal wins. The root is made
    # read-only after the mount is added: a read-only root takes no new mount.
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    child = RecorderStorage()
    await root.add_mount(child, "/scratch", permissions="read_write")
    await root.update_mount("/", permissions="read")
    result = await root.write(path="/scratch/f.txt", content="c")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.read_only
    assert child.calls == []


# ----------------------------------------------------------------------
# partial backends
# ----------------------------------------------------------------------


async def test_partial_backend_gates_unimplemented_family_as_unsupported() -> None:
    # A read-family-only terminal answers a mutation with unsupported at the
    # gate — before dispatch, on the classified channel.
    fs = AsyncVirtualFileSystem(storage=ReadFamilyStorage())
    result = await fs.write(path="/f.txt", content="x")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.unsupported


# ----------------------------------------------------------------------
# A read rule beneath the path a subtree verb acts on
# ----------------------------------------------------------------------

BOB = Authority.of(Principal("bob"))
LOCKED = "/proj/locked/policy.txt"


async def _ruled_faces(*rules: str) -> tuple[AsyncVirtualFileSystem, AsyncVirtualFileSystem]:
    """A face under ``read_write(read=rules)`` and a map-free face over the same storage, seeded through the latter."""
    store = InMemoryStorage()
    plain = AsyncVirtualFileSystem(storage=store)
    for path, content in ((LOCKED, "ORIGINAL"), ("/proj/open.txt", "open"), ("/stage/locked/policy.txt", "staged")):
        assert (await plain.write(path=path, content=content, parents=True)).success is True
    return AsyncVirtualFileSystem(storage=store, permissions=read_write(read=list(rules))), plain


async def _content(face: AsyncVirtualFileSystem, path: str) -> str | None:
    return (await face.read(path)).one().content


async def test_subtree_verbs_honour_a_read_rule_beneath() -> None:
    fs, plain = await _ruled_faces("/proj/locked", "/proj2/locked")
    calls = [
        ("/proj", lambda: fs.delete("/proj", authority=BOB)),
        ("/proj", lambda: fs.move("/proj", "/x", authority=BOB)),
    ]
    for sent, call in calls:
        result = await call()
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.read_only
        assert result.errors[0].path == Path(sent)
        assert await _content(plain, LOCKED) == "ORIGINAL"
    assert (await fs.destroy("/proj", authority=BOB)).errors[0].kind == ErrorKind.invalid
    copied = await fs.copy("/stage", "/proj2", authority=BOB)
    assert copied.errors[0].kind == ErrorKind.read_only
    assert copied.errors[0].data == {"rule_prefix": "/proj2/locked"}
    assert (await plain.stat("/proj2")).success is False


async def test_subtree_verbs_pass_where_no_read_rule_lies_beneath() -> None:
    fs, plain = await _ruled_faces("/proj/locked", "/proj2/locked")
    assert (await plain.mkdir("/proj2")).success is True
    assert (await fs.delete("/proj/open.txt", authority=BOB)).success is True
    assert (await fs.delete("/stage/locked/policy.txt", authority=BOB)).success is True
    assert (await fs.move("/stage", "/elsewhere", authority=BOB)).success is True
    assert (await fs.delete("/proj2", cascade=False, authority=BOB)).success is True
    store = InMemoryStorage()
    seeded = await AsyncVirtualFileSystem(storage=store).write(path="/a/b/x.txt", content="x", parents=True)
    assert seeded.success is True
    carved = AsyncVirtualFileSystem(storage=store, permissions=read_only(write=["/a/b"]))
    assert (await carved.delete("/a/b", authority=BOB)).success is True


async def test_a_child_mounts_read_rule_gates_a_subtree_op() -> None:
    child = InMemoryStorage()
    assert (
        await AsyncVirtualFileSystem(storage=child).write(path="/d/frozen/k.txt", content="k", parents=True)
    ).success
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(child, "/m", permissions=read_write(read=["/d/frozen"]))
    refused = await fs.delete("/m/d", authority=BOB)
    assert refused.errors[0].kind == ErrorKind.read_only
    assert refused.errors[0].data == {"rule_prefix": "/d/frozen"}
    assert refused.errors[0].path == Path("/m/d")


async def test_a_batch_delete_honours_a_read_rule_beneath() -> None:
    fs, plain = await _ruled_faces("/proj/locked")
    refused = await fs.delete(paths=["/proj"], authority=BOB)
    assert refused.errors[0].kind == ErrorKind.read_only
    assert refused.errors[0].data == {"rule_prefix": "/proj/locked"}
    assert refused.errors[0].path == Path("/proj")
    assert await _content(plain, LOCKED) == "ORIGINAL"
    strict = await fs.delete(paths=["/proj/open.txt"], cascade=False, authority=BOB)
    assert strict.success is True


async def test_a_trash_view_destroy_keeps_the_point_gate() -> None:
    for rule in ("/trash", "/trash/x", "/proj/locked"):
        fs, _ = await _ruled_faces(rule)
        destroyed = await fs.destroy("/trash", authority=BOB)
        assert destroyed.success is True, rule
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/m", permissions=read_write(read=["/trash/x"]))
    assert (await fs.destroy("/trash/m", authority=BOB)).success is True


class _CountedRestores(InMemoryStorage):
    """An in-memory storage that counts the restores and the destroys it is asked for."""

    restores = 0

    async def restore(self, *args: Any, **kwargs: Any) -> Rows[Change]:
        type(self).restores += 1
        return await super().restore(*args, **kwargs)

    async def destroy(self, *args: Any, **kwargs: Any) -> Rows[Change]:
        type(self).restores += 1
        return await super().destroy(*args, **kwargs)


async def test_a_trash_path_is_gated_as_the_stored_path() -> None:
    for mount in ("/", "/m"):
        store = _CountedRestores()
        _CountedRestores.restores = 0
        plain = AsyncVirtualFileSystem(storage=store)
        assert (await plain.write(path="/ro/f.txt", content="body", parents=True)).success is True
        assert (await plain.delete("/ro/f.txt")).success is True
        if mount == "/":
            fs = AsyncVirtualFileSystem(storage=store, permissions=read_write(read=["/ro"]))
        else:
            fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
            await fs.add_mount(store, "/m", permissions=read_write(read=["/ro"]))
        prefix = "" if mount == "/" else mount
        for target in (f"{prefix}/ro/f.txt", f"/trash{prefix}/ro/f.txt"):
            refused = await fs.restore(target, authority=BOB)
            assert refused.errors[0].kind == ErrorKind.read_only, (mount, target, refused)
        destroyed = await fs.destroy(f"/trash{prefix}/ro/f.txt", authority=BOB)
        assert destroyed.errors[0].kind == ErrorKind.read_only, (mount, destroyed)
        assert _CountedRestores.restores == 0, mount
        read = await fs.read(f"/trash{prefix}/ro/f.txt", authority=BOB)
        assert read.one().content == "body", mount


# ----------------------------------------------------------------------
# a keyed call: the replay trait is read once per mount, before dispatch
# ----------------------------------------------------------------------

_KEEPS_NO_ANSWERS = "the storage mounted here keeps no answers, so a call there cannot carry a request_key"


async def _replaying_root_and(
    child: RecorderStorage | None = None, **mount: Any
) -> tuple[AsyncVirtualFileSystem, RecorderStorage, RecorderStorage]:
    """A replaying double at ``/`` and, at ``/b``, *child* (by default a double without the trait), both reset."""
    root = BindableStorage(replay=True)
    child = child if child is not None else BindableStorage()
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(child, "/b", **mount)
    for storage in (root, child):
        storage.calls.clear()
        storage.trait_reads = 0
    return fs, root, child


# Each shape with /b's item last, and the mounts it reaches as (/, /b).
_MISSING_TRAIT_SHAPES: list[tuple[str, tuple[int, int], Any]] = [
    (
        "write-batch",
        (1, 1),
        lambda fs, **kw: fs.write(
            [Entry(path=Path("/f.txt"), content="x"), Entry(path=Path("/b/f.txt"), content="y")], **kw
        ),
    ),
    (
        "delete-paths",
        (1, 1),
        lambda fs, **kw: fs.delete(paths=["/f.txt", "/b/f.txt"], **kw),
    ),
    ("move-batch", (1, 1), lambda fs, **kw: fs.move(moves=[("/a", "/c"), ("/b/a", "/b/c")], **kw)),
    (
        "mkedge-batch",
        (1, 1),
        lambda fs, **kw: fs.mkedge(
            [
                Edge(source=Path("/x.py"), target=Path("/y.py"), edge_type="ref"),
                Edge(source=Path("/b/x.py"), target=Path("/b/y.py"), edge_type="ref"),
            ],
            **kw,
        ),
    ),
    ("grant", (0, 1), lambda fs, **kw: fs.grant("/b/d", "bob", "read", **kw)),
    ("mkdir", (0, 1), lambda fs, **kw: fs.mkdir("/b/d", **kw)),
]


@pytest.mark.parametrize(
    ("label", "reached", "call"), _MISSING_TRAIT_SHAPES, ids=[label for label, _, _ in _MISSING_TRAIT_SHAPES]
)
async def test_a_missing_replay_trait_refuses_the_whole_keyed_call(
    label: str, reached: tuple[int, int], call: Any
) -> None:
    """Breaks if the replay check moves into dispatch, after the first mount is called, or reads per entry."""
    fs, root, child = await _replaying_root_and()
    result = await call(fs, request_key="K-1", authority=ALICE)
    [error] = result.errors
    assert (error.kind, error.path, error.data) == (ErrorKind.unsupported, "/b", None), label
    assert error.message.endswith(f": {_KEEPS_NO_ANSWERS}"), label
    assert root.calls == [] and child.calls == [], label
    assert (root.trait_reads, child.trait_reads) == reached, label
    keyless = await call(fs, authority=ALICE)
    assert keyless.success is True, label
    assert (len(root.calls), len(child.calls)) == reached, label
    assert (root.trait_reads, child.trait_reads) == reached, label


async def test_a_keyed_call_meets_its_new_refusals_where_decision_7_places_them() -> None:
    """Breaks if the key's checks move behind a route's own, or the replay check moves ahead of an item's checks."""
    fs, root, child = await _replaying_root_and()
    bad_key = await fs.delete("/b", request_key="", authority=ALICE)
    assert bad_key.errors[0].kind is ErrorKind.invalid and "request_key" in bad_key.errors[0].message
    await fs.close()
    closed_bad = await fs.write(path="/f.txt", content="x", request_key=7, authority=ALICE)  # ty: ignore[invalid-argument-type]
    assert closed_bad.errors[0].kind is ErrorKind.invalid and "request_key must be" in closed_bad.errors[0].message
    closed_anonymous = await fs.write(path="/f.txt", content="x", request_key="k")
    assert closed_anonymous.errors[0].kind is ErrorKind.invalid
    assert "needs a named caller" in closed_anonymous.errors[0].message
    assert root.calls == [] and child.calls == []

    keyed = {"request_key": "K-1", "authority": ALICE}
    plain = await _replaying_root_and()
    cases: list[tuple[str, tuple[AsyncVirtualFileSystem, RecorderStorage, RecorderStorage], Any, ErrorKind, int]] = [
        ("busy", plain, lambda fs: fs.delete("/b", **keyed), ErrorKind.busy, 0),
        ("move-across", plain, lambda fs: fs.move("/a", "/b/a", **keyed), ErrorKind.cross_mount, 0),
        ("copy-across", plain, lambda fs: fs.copy("/a", "/b/a", **keyed), ErrorKind.cross_mount, 0),
        (
            "masked",
            await _replaying_root_and(deny_ops=("write",)),
            lambda fs: fs.write(path="/b/f.txt", content="x", **keyed),
            ErrorKind.unsupported,
            0,
        ),
        (
            "read-only",
            await _replaying_root_and(permissions="read"),
            lambda fs: fs.write(path="/b/f.txt", content="x", **keyed),
            ErrorKind.read_only,
            0,
        ),
        (
            "if-vid",
            await _replaying_root_and(BindableStorage(vid=False)),
            lambda fs: fs.write(path="/b/f.txt", content="x", if_vid=ABSENT, **keyed),
            ErrorKind.unsupported,
            1,
        ),
        (
            "bad-last-path",
            plain,
            lambda fs: fs.write(
                [Entry(path=Path("/f.txt"), content="x"), Entry(path=Path("/b/.vfs/f.txt"), content="y")], **keyed
            ),
            ErrorKind.invalid,
            0,
        ),
    ]
    for label, (fs, root, child), call, kind, vid_reads in cases:
        result = await call(fs)
        [error] = result.errors
        assert error.kind is kind, (label, error)
        assert _KEEPS_NO_ANSWERS not in error.message, label
        assert root.calls == [] and child.calls == [], label
        assert (root.trait_reads, child.trait_reads) == (0, vid_reads), label


async def test_accept_body_gates_and_mount_rebasing_across_faces() -> None:
    """Mount capability mask, read-only, reserved/trash paths, and mount path rebasing on rows and warnings."""
    system = Authority.system()
    fs = AsyncVirtualFileSystem(default_authority=system)
    sub = InMemoryStorage()
    masked = InMemoryStorage()
    ro = InMemoryStorage()
    try:
        await fs.add_mount(sub, "/sub")
        await fs.add_mount(masked, "/masked", deny_ops=frozenset({"accept_body"}))
        await fs.add_mount(ro, "/ro", permissions="read")

        # Masked capability -> unsupported.
        m_res = await fs.accept_body("/masked/f.txt", authority=system)
        assert m_res.success is False and m_res.errors[0].kind is ErrorKind.unsupported

        # Read-only mount -> read_only.
        r_res = await fs.accept_body("/ro/f.txt", authority=system)
        assert r_res.success is False and r_res.errors[0].kind is ErrorKind.read_only

        # Root, reserved, and trash paths -> invalid.
        for bad_path in ("/", "/.vfs", "/trash", "/trash/f.txt", "/.vfs/trash", "/.vfs/trash/f.txt"):
            b_res = await fs.accept_body(bad_path, authority=system)
            assert b_res.success is False and b_res.errors[0].kind is ErrorKind.invalid, bad_path

        # Mounted file acceptance rebases both row.path and warning.path.
        assert (await fs.write(path="/sub/feed.csv", content="a,b\n", authority=system)).success is True
        await plant_rewrite(sub, "/feed.csv", "a,b\n1,2\n")
        acc = await fs.accept_body("/sub/feed.csv", authority=system)
        assert acc.success is True and acc.one().path == Path("/sub/feed.csv") and acc.one().status == "updated"
        assert acc.errors[0].kind is ErrorKind.integrity and acc.errors[0].path == Path("/sub/feed.csv")
    finally:
        await fs.close()


def test_accept_body_mount_rebasing_on_sync_face() -> None:
    system = Authority.system()
    sync_sub = InMemoryStorage()
    with VirtualFileSystem(default_authority=system) as sfs:
        sfs.add_mount(sync_sub, "/sub")
        assert sfs.write(path="/sub/doc.txt", content="v1").success is True
        assert sfs.accept_body("/sub/doc.txt").one().path == Path("/sub/doc.txt")
        assert sfs.session(authority=system).accept_body("/sub/doc.txt").one().status == "unchanged"


# ----------------------------------------------------------------------
# Grant/posture subtree read-rules and cross-verb deny_ops masks
# ----------------------------------------------------------------------


async def test_grant_revoke_and_set_posture_refuse_read_rules_beneath() -> None:
    """Guards: omitting ``subtree=True`` in ``_route_grant`` or omitting rights ops from ``reaches_beneath``."""
    system = Authority.system()
    store = InMemoryStorage()
    plain = AsyncVirtualFileSystem(storage=store, default_authority=system)
    assert (await plain.write(path="/proj/locked/secret.txt", content="top", parents=True)).success is True
    assert (await plain.write(path="/stage/open.txt", content="ok", parents=True)).success is True
    assert (await plain.set_posture("/proj", "none")).success is True
    assert (await plain.grant("/proj", "bob", "read_write")).success is True

    fs = AsyncVirtualFileSystem(storage=store, permissions=read_write(read=["/proj/locked"]))
    for target in ("/", "/proj"):
        for call in (
            lambda t=target: fs.grant(t, "eve", "read", authority=BOB if t == "/proj" else system),
            lambda t=target: fs.revoke(t, "bob", authority=BOB if t == "/proj" else system),
            lambda t=target: fs.set_posture(t, "read", authority=system),
        ):
            res = await call()
            assert res.success is False, target
            assert res.errors[0].kind == ErrorKind.read_only
            assert res.errors[0].data == {"rule_prefix": "/proj/locked"}

    # Unrelated writable branch with no read rule beneath still passes.
    assert (await fs.grant("/stage", "eve", "read", authority=system)).success is True
    assert (await fs.revoke("/stage", "eve", authority=system)).success is True
    assert (await fs.set_posture("/stage", "read", authority=system)).success is True

    # Nested mounts: both parent read override beneath /m and child mount's own read override block rights ops at /m.
    nested_parent = AsyncVirtualFileSystem(
        storage=InMemoryStorage(), permissions=read_write(read=["/m/locked"]), default_authority=system
    )
    await nested_parent.add_mount(InMemoryStorage(), "/m")
    for call in (
        lambda: nested_parent.grant("/m", "eve", "read", authority=system),
        lambda: nested_parent.revoke("/m", "eve", authority=system),
        lambda: nested_parent.set_posture("/m", "read", authority=system),
    ):
        res = await call()
        assert res.success is False and res.errors[0].kind == ErrorKind.read_only
        assert res.errors[0].data == {"rule_prefix": "/m/locked"}
    await nested_parent.close()

    nested_child = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=system)
    await nested_child.add_mount(InMemoryStorage(), "/m", permissions=read_write(read=["/locked"]))
    for call in (
        lambda: nested_child.grant("/m", "eve", "read", authority=system),
        lambda: nested_child.revoke("/m", "eve", authority=system),
        lambda: nested_child.set_posture("/m", "read", authority=system),
    ):
        res = await call()
        assert res.success is False and res.errors[0].kind == ErrorKind.read_only
        assert res.errors[0].data == {"rule_prefix": "/locked"}
    await nested_child.close()


async def test_membership_verbs_gate_at_mount_root_not_carveout_path() -> None:
    """Guards: gating ``add_member``/``remove_member`` on ``terminal.rel`` instead of ``ROOT``."""
    system = Authority.system()
    # On a read_write mount with a read carve-out, mount-wide membership still passes.
    rw_fs = AsyncVirtualFileSystem(
        storage=InMemoryStorage(), permissions=read_write(read=["/proj/locked"]), default_authority=system
    )
    assert (await rw_fs.add_member("group:eng", "eve", authority=system)).success is True
    assert (await rw_fs.remove_member("group:eng", "eve", authority=system)).success is True
    await rw_fs.close()

    # On a read_only mount with a writable carve-out, passing path="/open" cannot bypass the read-only mount default.
    ro_fs = AsyncVirtualFileSystem(
        storage=InMemoryStorage(), permissions=read_only(write=["/open"]), default_authority=system
    )
    add_res = await ro_fs.add_member("group:admins", "eve", path="/open", authority=system)
    rem_res = await ro_fs.remove_member("group:admins", "eve", path="/open", authority=system)
    assert add_res.success is False and add_res.errors[0].kind == ErrorKind.read_only
    assert rem_res.success is False and rem_res.errors[0].kind == ErrorKind.read_only
    await ro_fs.close()


async def test_deny_ops_delete_blocks_replacing_move_without_blocking_copy_or_plain_move() -> None:
    """Guards: omitting ``extra_caps=('delete',)`` for ``move(..., replace=True)`` in ``plan_two_path``."""
    system = Authority.system()
    store = InMemoryStorage()
    seed = AsyncVirtualFileSystem(storage=store, default_authority=system)
    assert (await seed.write(path="/a.txt", content="alpha")).success is True
    assert (await seed.write(path="/b.txt", content="beta")).success is True

    fs = AsyncVirtualFileSystem(storage=store, deny_ops={"delete"}, default_authority=system)
    assert (await fs.move("/a.txt", "/b.txt", replace=True)).errors[0].kind == ErrorKind.unsupported
    mv_batch = await fs.move(moves=[TwoPathOperation(src="/a.txt", dest="/b.txt")], replace=True)
    assert mv_batch.success is False and mv_batch.errors[0].kind == ErrorKind.unsupported
    assert (await fs.cli("mv /a.txt /b.txt", authority=system)).exit_code != 0
    assert (await seed.read("/b.txt")).one().content == "beta"
    assert (await fs.copy("/a.txt", "/b.txt", replace=True)).success is True
    assert (await fs.move("/a.txt", "/c.txt", replace=False)).success is True

    # Gate order: capability denial (unsupported) precedes PermissionMap (read_only).
    ro = AsyncVirtualFileSystem(storage=store, permissions="read", deny_ops={"delete"}, default_authority=system)
    assert (await ro.move("/c.txt", "/b.txt", replace=True)).errors[0].kind == ErrorKind.unsupported


async def test_deny_ops_mkdir_blocks_write_restore_and_directory_copy() -> None:
    """Guards: omitting ``mkdir`` capability checks on ``write``, ``restore``, and directory ``copy``."""
    system = Authority.system()
    store = InMemoryStorage()
    seed = AsyncVirtualFileSystem(storage=store, default_authority=system)
    assert (await seed.write(path="/existing.txt", content="v1")).success is True
    assert (await seed.delete("/existing.txt")).success is True
    assert (await seed.write(path="/gone/f.txt", content="v2", parents=True)).success is True
    assert (await seed.delete("/gone", cascade=True)).success is True
    assert (await seed.write(path="/dir/item.txt", content="d", parents=True)).success is True

    fs = AsyncVirtualFileSystem(storage=store, deny_ops={"mkdir"}, default_authority=system)
    blocked = [
        await fs.write(path="/newdir/f.txt", content="x", parents=True),
        await fs.write(entries=[Entry(path=Path("/newdir"), kind="directory")]),
        await fs.write(entries=[Entry(path=Path("/newdir/f.txt"), content="x")], parents=True),
        await fs.restore("/trash/gone/f.txt", parents=True),
        await fs.restore(paths=["/trash/gone/f.txt"], parents=True),
        await fs.restore("/trash/existing.txt", to="/newdir/restored.txt", parents=True),
        await fs.copy("/dir", "/dir_copy"),
        await fs.copy(copies=[TwoPathOperation(src="/dir/item.txt", dest="/item_copy.txt"), ("/dir", "/dir_copy")]),
    ]
    for res in blocked:
        assert res.success is False and res.errors[0].kind == ErrorKind.unsupported, res
    assert (await seed.stat("/newdir")).success is False
    assert (await seed.stat("/dir_copy")).success is False
    assert (await seed.stat("/item_copy.txt")).success is False
    # Plain file writes, file copies, and non-parent restores remain allowed without mkdir.
    assert (await fs.write(path="/plain.txt", content="ok", parents=False)).success is True
    assert (await fs.copy("/plain.txt", "/plain_copy.txt")).success is True
    assert (await fs.restore("/trash/existing.txt", parents=False)).success is True

    # Fail closed on copy when mkdir is absent and stat either fails or is undeclared: copy is never dispatched.
    class _BrokenStatCopy(RecorderStorage):
        async def stat(self, **kwargs: Any) -> Rows[EntryRow]:
            raise TransportError("stat unreachable")

    broken = _BrokenStatCopy()
    fs_broken = AsyncVirtualFileSystem(storage=broken, deny_ops={"mkdir"}, default_authority=system)
    err_stat = await fs_broken.copy("/dir", "/dir_copy")
    assert err_stat.success is False and err_stat.errors[0].kind == ErrorKind.backend_unavailable
    assert broken.calls == []

    no_stat = BindableStorage(caps=frozenset({"copy"}))
    fs_nostat = AsyncVirtualFileSystem(storage=no_stat, default_authority=system)
    err_nostat = await fs_nostat.copy("/dir", "/dir_copy")
    assert err_nostat.success is False and err_nostat.errors[0].kind == ErrorKind.unsupported
    assert no_stat.calls == []


async def test_write_capability_denials_precede_read_only_and_refuse_multi_mount_batches_whole() -> None:
    """Guards: checking ``chmod`` or ``mkdir`` after ``PermissionMap`` or after dispatching an earlier mount."""
    system = Authority.system()
    ro_nomk = AsyncVirtualFileSystem(
        storage=InMemoryStorage(), permissions="read", deny_ops={"mkdir"}, default_authority=system
    )
    assert (await ro_nomk.write(path="/d/a.txt", content="x", parents=True)).errors[0].kind == ErrorKind.unsupported
    ro_nochmod = AsyncVirtualFileSystem(
        storage=InMemoryStorage(), permissions="read", deny_ops={"chmod"}, default_authority=system
    )
    chmod_res = await ro_nochmod.write(path="/s.sh", content="x", executable=True)
    assert chmod_res.errors[0].kind == ErrorKind.unsupported
    assert "keeps no executable bit" in chmod_res.errors[0].message

    # Multi-mount batch: an earlier writable mount is never written when a later mount masks mkdir.
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=system)
    await fs.add_mount(InMemoryStorage(), "/nomk", deny_ops={"mkdir"})
    batch = await fs.write(
        entries=[Entry(path=Path("/root_ok.txt"), content="a"), Entry(path=Path("/nomk/sub/b.txt"), content="b")],
        parents=True,
    )
    assert batch.success is False and batch.errors[0].kind == ErrorKind.unsupported
    assert (await fs.stat("/root_ok.txt")).success is False
    await fs.close()
