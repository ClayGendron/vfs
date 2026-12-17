"""Integration tests for kernel policies, rights proofs, mount narrowing, and re-entry rules."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.base_doubles import BindableStorage, ReadFamilyStorage, RecorderStorage, RunnerStorage, answer_of
from tests.support.database_helpers import _url
from tests.support.statements import Recorded, recorded
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    CopyStep,
    Decision,
    DeleteStep,
    Edge,
    EditOperation,
    EditStep,
    Entry,
    ErrorKind,
    ExecStep,
    MkedgeStep,
    MoveStep,
    Mutation,
    Path,
    PermissionMap,
    Principal,
    ReadStep,
    RestoreStep,
    RmedgeStep,
    Run,
    StatStep,
    Step,
    TwoPathOperation,
    VersionsStep,
    WriteStep,
    policy,
)
from vfs import decisions as decisions_module
from vfs import steps as steps_module
from vfs.ops import ALL_OPS
from vfs.results import Outcome, Rows, classified, refused
from vfs.storage import ChangingCall, KeyedStorageCall, TransportError
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path as FsPath

    from vfs.ops import Op

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
SERVICE = Authority.of(Principal("etl", kind="service"))
ANON = Authority.anonymous()


async def _seed_two_mounts() -> tuple[AsyncVirtualFileSystem, InMemoryStorage, InMemoryStorage]:
    """Create a router with /a (read_write posture) and /b (read posture) seeded for ALICE."""
    root = InMemoryStorage()
    sa = InMemoryStorage()
    sb = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(sa, "/a", authority=SYSTEM)
    await fs.add_mount(sb, "/b", authority=SYSTEM)
    await fs.set_posture("/b", "read", authority=SYSTEM)
    for mp in ("/a", "/b"):
        assert (await fs.write(path=f"{mp}/f1.txt", content="hello world", authority=SYSTEM)).success
        assert (await fs.write(path=f"{mp}/f2.txt", content="hello world", authority=SYSTEM)).success
        assert (await fs.write(path=f"{mp}/src.txt", content="src body", authority=SYSTEM)).success
        assert (await fs.write(path=f"{mp}/e1.txt", content="e1", authority=SYSTEM)).success
        assert (await fs.write(path=f"{mp}/e2.txt", content="e2", authority=SYSTEM)).success
        assert (await fs.write(path=f"{mp}/del.txt", content="bye", authority=SYSTEM)).success
        assert (await fs.delete(path=f"{mp}/del.txt", authority=SYSTEM)).success
    return fs, sa, sb


async def _run_two_mount_parity(
    fn: Callable[[AsyncVirtualFileSystem], Any],
) -> tuple[Outcome, Outcome, list[Step], int]:
    """Run *fn* on plain and policied two-mount routers and capture policy steps and /b dispatches."""
    seen_steps: list[Step] = []

    @policy
    async def allow_and_record(step: Mutation) -> Decision:
        seen_steps.append(step)
        return Decision.allow()

    fs_plain, _, _ = await _seed_two_mounts()
    fs_guarded, _, sb = await _seed_two_mounts()
    try:
        fs_guarded.add_policy(allow_and_record)
        b_dispatches = 0
        real_call = fs_guarded._dispatch_entry
        real_read = fs_guarded._dispatch_read

        async def spy_entry(mount: Any, *args: Any, **kwargs: Any) -> Any:
            nonlocal b_dispatches
            if mount.storage is sb:
                b_dispatches += 1
            return await real_call(mount, *args, **kwargs)

        async def spy_read(mount: Any, *args: Any, **kwargs: Any) -> Any:
            nonlocal b_dispatches
            if mount.storage is sb:
                b_dispatches += 1
            return await real_read(mount, *args, **kwargs)

        fs_any: Any = fs_guarded
        fs_any._dispatch_entry = spy_entry
        fs_any._dispatch_read = spy_read
        r_plain = await fn(fs_plain)
        r_guarded = await fn(fs_guarded)
        return r_plain, r_guarded, list(seen_steps), b_dispatches
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def _seed_partial_two_mount_commit(
    tmp_path: FsPath,
) -> tuple[AsyncVirtualFileSystem, DatabaseStorage, DatabaseStorage, list[Entry]]:
    """Create a two-mount DB router where /a commits and /b refuses on key ``k-partial``."""
    dir_a, dir_b = tmp_path / "mount_a", tmp_path / "mount_b"
    dir_a.mkdir()
    dir_b.mkdir()
    sa = DatabaseStorage(url=_url(dir_a))
    sb = DatabaseStorage(url=_url(dir_b))
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(sa, "/a", authority=SYSTEM)
    await fs.add_mount(sb, "/b", authority=SYSTEM)
    assert (await fs.set_posture("/b", "read", authority=SYSTEM)).success
    entries = [Entry(path=Path("/a/1.txt"), content="one"), Entry(path=Path("/b/1.txt"), content="two")]
    partial = await fs.write(entries=entries, request_key="k-partial", authority=ALICE)
    assert partial.success is False
    assert [r.path for r in partial.rows] == [Path("/a/1.txt")]
    assert [e.kind for e in partial.errors] == [ErrorKind.permission_denied]
    return fs, sa, sb, entries


def _shape(outcome: Outcome) -> tuple[bool, list[tuple[Any, ...]], list[tuple[Any, Any, Any]]]:
    rows = [
        (
            r.path,
            getattr(r, "kind", None),
            getattr(r, "status", None),
            getattr(r, "executable", None),
            getattr(r, "version", None),
            getattr(r, "content_hash", None),
            getattr(r, "source", None),
            getattr(r, "target", None),
            getattr(r, "edge_type", None),
        )
        for r in getattr(outcome, "rows", ())
    ]
    errs = [(e.kind, e.path, e.severity) for e in outcome.errors]
    return (outcome.success, rows, errs)


async def test_reads_skip_step_build_under_mutation_policies(monkeypatch: pytest.MonkeyPatch) -> None:
    policy_calls = 0

    @policy
    async def mut_only(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    build_calls = 0
    real_build = steps_module.build

    def spy_build(*args: Any, **kwargs: Any) -> Step:
        nonlocal build_calls
        build_calls += 1
        return real_build(*args, **kwargs)

    monkeypatch.setattr(steps_module, "build", spy_build)

    storage = BindableStorage()
    runner = RunnerStorage()
    fs = AsyncVirtualFileSystem(storage=storage, policies=[mut_only])
    await fs.add_mount(runner, "/bin", authority=SYSTEM)
    storage.calls.clear()

    await fs.read("/a.md", authority=ALICE)
    await fs.stat("/a.md", authority=ALICE)
    await fs.ls("/", authority=ALICE)
    await fs.tree("/", authority=ALICE)
    await fs.glob("*.md", authority=ALICE)
    await fs.grep("x", authority=ALICE)
    await fs.search("x", authority=ALICE)
    await fs.traverse("outbound", "/a.md", authority=ALICE)
    await fs.grants("/", authority=ALICE)
    await fs.exec("/bin/tool", authority=ALICE)

    assert policy_calls == 0
    assert build_calls == 0
    assert all(op != "admits" for op, _ in storage.calls)


async def test_sqlite_read_statement_count_matches_under_mutation_policies(tmp_path: FsPath) -> None:
    @policy
    async def mut_only(step: Mutation) -> Decision:
        return Decision.allow()

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    sql_a = DatabaseStorage(url=_url(tmp_path / "a"))
    sql_b = DatabaseStorage(url=_url(tmp_path / "b"))
    fs_plain = AsyncVirtualFileSystem(storage=sql_a)
    fs_guarded = AsyncVirtualFileSystem(storage=sql_b, policies=[mut_only])
    try:
        assert (await fs_plain.write(path="/f.txt", content="hi", authority=SYSTEM)).success
        assert (await fs_guarded.write(path="/f.txt", content="hi", authority=SYSTEM)).success
        await fs_plain.read("/f.txt", authority=ALICE)
        await fs_guarded.read("/f.txt", authority=ALICE)
        log_plain = recorded(sql_a)
        await fs_plain.read("/f.txt", authority=ALICE)
        await fs_plain.ls("/", authority=ALICE)
        log_guarded = recorded(sql_b)
        await fs_guarded.read("/f.txt", authority=ALICE)
        await fs_guarded.ls("/", authority=ALICE)
        assert len(log_plain.verbs()) == len(log_guarded.verbs())
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def test_a_policy_that_is_not_typed_for_the_step_is_not_called() -> None:
    counts = {"delete": 0, "move": 0, "mutation": 0}

    @policy
    async def on_delete(step: DeleteStep) -> Decision:
        counts["delete"] += 1
        return Decision.allow()

    @policy
    async def on_move(step: MoveStep) -> Decision:
        counts["move"] += 1
        return Decision.allow()

    @policy
    async def on_mutation(step: Mutation) -> Decision:
        counts["mutation"] += 1
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[on_delete, on_move, on_mutation])
    assert (await fs.write(path="/a.txt", content="old", authority=SYSTEM)).success
    res = await fs.edit(path="/a.txt", old="old", new="new", authority=ALICE)
    assert res.success is True
    assert counts == {"delete": 0, "move": 0, "mutation": 1}


async def test_a_step_the_gate_refuses_reaches_no_policy() -> None:
    policy_calls = 0

    @policy
    async def see_all(step: Step) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    root = BindableStorage()
    ro = RecorderStorage()
    masked = RecorderStorage()
    no_replay = RecorderStorage()
    no_chmod = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=root, policies=[see_all])
    await fs.add_mount(ro, "/ro", permissions=PermissionMap(default="read"), authority=SYSTEM)
    await fs.add_mount(masked, "/masked", deny_ops=("delete",), authority=SYSTEM)
    await fs.add_mount(no_replay, "/noreplay", authority=SYSTEM)
    await fs.add_mount(no_chmod, "/nochmod", deny_ops=("chmod",), authority=SYSTEM)
    for st in (root, ro, masked, no_replay, no_chmod):
        st.calls.clear()

    assert (await fs.read(path="/a", paths=["/b"], authority=ALICE)).errors[0].kind is ErrorKind.invalid
    assert (await fs.write(path="/bad\x00p", content="x", authority=ALICE)).errors[0].kind is ErrorKind.invalid
    assert (await fs.write(path="/.vfs/x", content="x", authority=ALICE)).errors[0].kind is ErrorKind.invalid
    assert (await fs.write(path="/ro/a", content="x", authority=ALICE)).errors[0].kind is ErrorKind.read_only
    assert (await fs.delete(path="/masked/a", authority=ALICE)).errors[0].kind is ErrorKind.unsupported
    assert (await fs.delete(path="/ro", authority=ALICE)).errors[0].kind is ErrorKind.busy
    assert (await fs.move(src="/a", dest="/ro/a", authority=ALICE)).errors[0].kind is ErrorKind.cross_mount
    res = await fs.edit(paths=["/a"], old="x", new="y", if_vids={"/other": "v1"}, authority=ALICE)
    assert res.errors[0].kind is ErrorKind.invalid
    assert (await fs.write(path="/noreplay/a", content="x", request_key="k1", authority=ALICE)).errors[
        0
    ].kind is ErrorKind.unsupported
    assert (await fs.write(path="/nochmod/a", content="x", executable=True, authority=ALICE)).errors[
        0
    ].kind is ErrorKind.unsupported
    await fs.close()
    assert (await fs.write(path="/a", content="x", authority=ALICE)).errors[0].kind is ErrorKind.backend_unavailable

    assert policy_calls == 0
    for st in (root, ro, masked, no_replay, no_chmod):
        assert all(op != "admits" for op, _ in st.calls)


async def test_a_change_the_caller_may_not_make_reaches_no_policy() -> None:
    policy_calls = 0

    @policy
    async def guard(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, policies=[guard])
    assert (await fs.write(path="/a.txt", content="hi", authority=SYSTEM)).success
    assert (await fs.write(path="/b.txt", content="hi", authority=SYSTEM)).success
    assert (await fs.write(path="/del.txt", content="bye", authority=SYSTEM)).success
    assert (await fs.delete(path="/del.txt", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/a.txt", target="/b.txt", edge_type="ref", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success

    calls = [
        await fs.write(path="/x.txt", content="x", authority=ALICE),
        await fs.edit(path="/a.txt", old="hi", new="yo", authority=ALICE),
        await fs.chmod(path="/a.txt", executable=True, authority=ALICE),
        await fs.mkdir(path="/d", authority=ALICE),
        await fs.delete(path="/a.txt", authority=ALICE),
        await fs.restore(path="/.vfs/trash/del.txt", authority=ALICE),
        await fs.destroy(path="/.vfs/trash/del.txt", authority=ALICE),
        await fs.destroy(path="/.vfs/trash", authority=ALICE),
        await fs.move(src="/a.txt", dest="/m.txt", authority=ALICE),
        await fs.copy(src="/a.txt", dest="/c.txt", authority=ALICE),
        await fs.mkedge(source="/a.txt", target="/b.txt", edge_type="k", authority=ALICE),
        await fs.rmedge(source="/a.txt", target="/b.txt", edge_type="ref", authority=ALICE),
        await fs.grant("/a.txt", "bob", "read", authority=ALICE),
        await fs.revoke("/a.txt", "bob", authority=ALICE),
        await fs.set_posture("/", "read", authority=ALICE),
        await fs.add_member("group:g", "bob", authority=ALICE),
        await fs.remove_member("group:g", "bob", authority=ALICE),
    ]
    assert all(not r.success for r in calls)
    assert all(all(e.kind is not ErrorKind.policy_denied for e in r.errors) for r in calls)
    assert policy_calls == 0


async def _seed_cross_copy(policies: list[Any], storages: tuple[Any, Any] | None = None) -> AsyncVirtualFileSystem:
    """A router with mounts ``/`` and ``/m2`` closed to everyone; BOB reads ``/`` whole and writes ``/m2`` whole."""
    root, second = storages or (InMemoryStorage(), InMemoryStorage())
    fs = AsyncVirtualFileSystem(storage=root, policies=policies)
    await fs.add_mount(second, "/m2", authority=SYSTEM)
    for mount in ("/", "/m2"):
        assert (await fs.set_posture(mount, "none", authority=SYSTEM)).success
    for name in ("a", "b"):
        assert (await fs.write(path=f"/d/{name}.txt", content=name, parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/m2/d/z.txt", content="z", parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "bob", "read", authority=SYSTEM)).success
    assert (await fs.grant("/m2", "bob", "read_write", authority=SYSTEM)).success
    return fs


async def _cross_copy_parity(
    call: Callable[[AsyncVirtualFileSystem], Any],
) -> tuple[Outcome, Outcome, list[Step]]:
    """Run *call* on a plain router and on one whose policy records each step and denies it."""
    seen: list[Step] = []

    @policy
    async def deny_and_record(step: Mutation) -> Decision:
        seen.append(step)
        return Decision.deny("closed to everyone")

    fs_plain = await _seed_cross_copy([])
    fs_guarded = await _seed_cross_copy([deny_and_record])
    try:
        return await call(fs_plain), await call(fs_guarded), seen
    finally:
        await fs_plain.close()
        await fs_guarded.close()


_CROSS_COPIES: dict[str, Callable[[AsyncVirtualFileSystem, Authority], Any]] = {
    "single": lambda fs, who: fs.copy("/d/a.txt", "/m2/d/new.txt", authority=who),
    "replace": lambda fs, who: fs.copy("/d/a.txt", "/m2/d/z.txt", replace=True, authority=who),
    "onto_taken": lambda fs, who: fs.copy("/d/a.txt", "/m2/d/z.txt", authority=who),
    "batch_both_ways_with_one_in_mount": lambda fs, who: fs.copy(
        copies=[("/d/a.txt", "/d/new.txt"), ("/d/b.txt", "/m2/d/new.txt"), ("/m2/d/z.txt", "/d/back.txt")],
        authority=who,
    ),
}


@pytest.mark.parametrize("form", list(_CROSS_COPIES))
@pytest.mark.parametrize(
    ("who", "kind"),
    [(ANON, ErrorKind.unauthenticated), (ALICE, ErrorKind.not_found)],
    ids=["anonymous", "named_with_no_right"],
)
async def test_a_cross_mount_copy_by_a_caller_with_no_right_reaches_no_policy(
    form: str, who: Authority, kind: ErrorKind
) -> None:
    plain, guarded, seen = await _cross_copy_parity(lambda fs: _CROSS_COPIES[form](fs, who))
    assert plain.success is False and {e.kind for e in plain.errors} == {kind}
    assert _shape(guarded) == _shape(plain)
    assert seen == []


async def test_a_cross_mount_copy_the_destination_refuses_reaches_no_policy() -> None:
    plain, guarded, seen = await _cross_copy_parity(lambda fs: fs.copy("/m2/d/z.txt", "/d/new.txt", authority=BOB))
    assert plain.success is False and [e.path for e in plain.errors] == [Path("/d/new.txt")]
    assert _shape(guarded) == _shape(plain)
    assert seen == []


async def test_a_cross_mount_copy_onto_a_path_no_file_takes_reaches_no_policy() -> None:
    plain, guarded, seen = await _cross_copy_parity(lambda fs: fs.copy("/d/a.txt", "/m2/.agents", authority=BOB))
    assert plain.success is False and [(e.kind, e.path) for e in plain.errors] == [
        (ErrorKind.invalid, Path("/m2/.agents"))
    ]
    assert guarded.errors == plain.errors
    assert seen == []


_STALE = "0" * 20
_REFUSED_WITH_A_STALE_SOURCE: dict[str, tuple[Callable[[AsyncVirtualFileSystem], Any], Path]] = {
    "the_destination_refuses": (
        lambda fs: fs.copy("/m2/d/z.txt", "/d/new.txt", if_vid=_STALE, authority=BOB),
        Path("/m2/d/z.txt"),
    ),
    "the_destination_takes_no_file": (
        lambda fs: fs.copy("/d/a.txt", "/m2/.agents", if_vid=_STALE, authority=BOB),
        Path("/d/a.txt"),
    ),
    "a_batch_the_destination_refuses": (
        lambda fs: fs.copy(
            copies=[("/m2/d/z.txt", "/d/n1.txt"), ("/m2/d/z.txt", "/d/n2.txt")],
            if_vids={"/m2/d/z.txt": _STALE},
            authority=BOB,
        ),
        Path("/m2/d/z.txt"),
    ),
}


@pytest.mark.parametrize("form", list(_REFUSED_WITH_A_STALE_SOURCE))
async def test_a_refused_cross_mount_copy_of_a_stale_source_answers_the_conflict_and_reaches_no_policy(
    form: str,
) -> None:
    call, source = _REFUSED_WITH_A_STALE_SOURCE[form]
    plain, guarded, seen = await _cross_copy_parity(call)
    assert [(e.kind, e.path) for e in plain.errors] == [(ErrorKind.conflict, source)]
    assert _shape(guarded) == _shape(plain)
    assert seen == []


async def test_a_cross_mount_copy_of_a_stale_source_the_caller_may_make_is_shown_to_the_policy() -> None:
    plain, guarded, seen = await _cross_copy_parity(
        lambda fs: fs.copy("/d/a.txt", "/m2/d/new.txt", if_vid=_STALE, authority=BOB)
    )
    assert [(e.kind, e.path) for e in plain.errors] == [(ErrorKind.conflict, Path("/d/a.txt"))]
    assert [e.kind for e in guarded.errors] == [ErrorKind.policy_denied]
    assert [step.reach for step in seen] == [(Path("/d/a.txt"), Path("/m2/d/new.txt"))]


async def test_a_cross_mount_copy_the_caller_may_make_is_shown_to_the_policy_once() -> None:
    plain, guarded, seen = await _cross_copy_parity(lambda fs: fs.copy("/d/a.txt", "/m2/d/new.txt", authority=BOB))
    assert plain.success is True
    assert guarded.success is False and [e.kind for e in guarded.errors] == [ErrorKind.policy_denied]
    assert [step.reach for step in seen] == [(Path("/d/a.txt"), Path("/m2/d/new.txt"))]


async def test_a_refused_cross_mount_group_keeps_its_place_beside_one_that_lands() -> None:
    @policy
    async def allow_all(step: Mutation) -> Decision:
        return Decision.allow()

    def both_ways(fs: AsyncVirtualFileSystem) -> Any:
        return fs.copy(copies=[("/m2/d/z.txt", "/d/back.txt"), ("/d/a.txt", "/m2/d/new.txt")], authority=BOB)

    fs_plain = await _seed_cross_copy([])
    fs_guarded = await _seed_cross_copy([allow_all])
    try:
        plain, guarded = await both_ways(fs_plain), await both_ways(fs_guarded)
        assert [row.path for row in plain.rows] == [Path("/m2/d/new.txt")]
        assert [e.kind for e in plain.errors if e.is_fatal] == [ErrorKind.permission_denied]
        assert _shape(guarded) == _shape(plain)
        assert [(e.kind, e.path, e.severity) for e in guarded.errors] == [
            (e.kind, e.path, e.severity) for e in plain.errors
        ]
    finally:
        await fs_plain.close()
        await fs_guarded.close()


_KEPT_IN_MOUNT = ("/m2/d/z.txt", "/m2/d/kept.txt")
_REFUSED_IN_MOUNT = ("/d/a.txt", "/d/refused.txt")
_PROVEN_ACROSS = ("/d/b.txt", "/m2/d/proven.txt")
_REFUSED_ACROSS = ("/m2/d/y.txt", "/d/back.txt")


async def _seed_four_part_copy(policies: list[Any]) -> AsyncVirtualFileSystem:
    """The router of ``_seed_cross_copy`` with a second file on ``/m2``, so no two parts of a batch share a path."""
    fs = await _seed_cross_copy(policies)
    assert (await fs.write(path="/m2/d/y.txt", content="y", authority=SYSTEM)).success
    return fs


def _paths_in(*pairs: tuple[str, str]) -> tuple[Path, ...]:
    return tuple(Path(end) for pair in pairs for end in pair)


async def test_a_batch_with_a_cross_mount_group_shows_a_policy_only_what_passed_the_rights_proof() -> None:
    seen: list[Step] = []
    batch = [_KEPT_IN_MOUNT, _REFUSED_IN_MOUNT, _PROVEN_ACROSS, _REFUSED_ACROSS]
    fs_plain = await _seed_four_part_copy([])
    fs_guarded = await _seed_four_part_copy([_recording(seen, Decision.allow())])
    try:
        plain = await fs_plain.copy(copies=batch, authority=BOB)
        guarded = await fs_guarded.copy(copies=batch, authority=BOB)
        assert sorted(row.path for row in plain.rows) == [Path("/m2/d/kept.txt"), Path("/m2/d/proven.txt")]
        fatal = sorted((e.path for e in plain.errors if e.is_fatal), key=str)
        assert fatal == [Path("/d/back.txt"), Path("/d/refused.txt")]
        assert _shape(guarded) == _shape(plain)
        [step] = seen
        assert isinstance(step, CopyStep)
        assert step.reach == _paths_in(_KEPT_IN_MOUNT, _PROVEN_ACROSS)
        assert step.copies is not None
        assert [(pair.src, pair.dest) for pair in step.copies] == [_KEPT_IN_MOUNT, _PROVEN_ACROSS]
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def test_a_refused_cross_mount_group_is_not_shown_beside_a_proven_one() -> None:
    seen: list[Step] = []
    fs = await _seed_four_part_copy([_recording(seen, Decision.allow())])
    try:
        copied = await fs.copy(copies=[_REFUSED_ACROSS, _PROVEN_ACROSS], authority=BOB)
        assert [row.path for row in copied.rows] == [Path("/m2/d/proven.txt")]
        assert [step.reach for step in seen] == [_paths_in(_PROVEN_ACROSS)]
    finally:
        await fs.close()


async def test_a_batch_with_a_cross_mount_group_nothing_refuses_is_shown_whole() -> None:
    seen: list[Step] = []
    fs = await _seed_four_part_copy([_recording(seen, Decision.allow())])
    try:
        copied = await fs.copy(copies=[_PROVEN_ACROSS, _KEPT_IN_MOUNT], authority=BOB)
        assert copied.success is True
        assert [step.reach for step in seen] == [_paths_in(_PROVEN_ACROSS, _KEPT_IN_MOUNT)]
    finally:
        await fs.close()


async def test_a_required_vid_of_a_refused_cross_mount_pair_is_not_shown_to_a_policy() -> None:
    seen: list[Step] = []
    fs = await _seed_four_part_copy([_recording(seen, Decision.allow())])
    try:
        named = ["/d/a.txt", "/d/b.txt", "/m2/d/y.txt", "/m2/d/z.txt"]
        stat = await fs.stat(paths=named, authority=SYSTEM)
        vids = {str(row.path): row.vid for row in stat.rows if row.vid is not None}
        copied = await fs.copy(
            copies=[("/d/b.txt", "/m2/d/z.txt"), ("/m2/d/y.txt", "/d/a.txt")],
            replace=True,
            if_vids={"/d/b.txt": vids["/d/b.txt"], "/m2/d/y.txt": vids["/m2/d/y.txt"]},
            if_dest_vids={"/m2/d/z.txt": vids["/m2/d/z.txt"], "/d/a.txt": vids["/d/a.txt"]},
            authority=BOB,
        )
        assert [row.path for row in copied.rows] == [Path("/m2/d/z.txt")]
        [step] = seen
        assert isinstance(step, CopyStep)
        assert step.reach == (Path("/d/b.txt"), Path("/m2/d/z.txt"))
        assert step.if_vids == {"/d/b.txt": vids["/d/b.txt"]}
        assert step.if_dest_vids == {"/m2/d/z.txt": vids["/m2/d/z.txt"]}
    finally:
        await fs.close()


@pytest.mark.slow
async def test_a_cross_mount_copy_proof_issues_the_same_statements_at_ten_and_ten_thousand_pairs(
    tmp_path: FsPath,
) -> None:
    @policy
    async def allow_all(step: Mutation) -> Decision:
        return Decision.allow()

    async def statements(count: int, policies: list[Any]) -> int:
        home = tmp_path / f"{count}-{len(policies)}"
        (home / "root").mkdir(parents=True)
        (home / "second").mkdir()
        storages = DatabaseStorage(url=_url(home / "root")), DatabaseStorage(url=_url(home / "second"))
        fs = await _seed_cross_copy(policies, storages)
        try:
            entries = [Entry(path=Path(f"/d/f{i}.txt"), content="x") for i in range(count)]
            assert (await fs.write(entries, authority=SYSTEM)).success
            logs = [recorded(storage) for storage in storages]
            copies = [(f"/d/f{i}.txt", f"/m2/d/f{i}.txt") for i in range(count)]
            copied = await fs.copy(copies=copies, authority=BOB)
            assert copied.success is True and len(copied.rows) == count
            return sum(len(log.verbs()) for log in logs)
        finally:
            await fs.close()

    added_at_ten = await statements(10, [allow_all]) - await statements(10, [])
    added_at_ten_thousand = await statements(10_000, [allow_all]) - await statements(10_000, [])
    assert 0 < added_at_ten == added_at_ten_thousand


class _MeetingStorage(DatabaseStorage):
    """A storage whose ``read`` waits, once armed, until another call has entered it.

    Two calls in flight at once then meet here before either has read the caller's rights: the
    judgement of a copy into this mount and the sizing read of a copy out of it. Calls that come
    one after another pass straight through, so the wait holds nothing unless two are in flight.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.entered = asyncio.Event()
        self.entered.set()

    async def read(self, *args: Any, **kwargs: Any) -> Any:
        await self.entered.wait()
        return await super().read(*args, **kwargs)

    async def admits(self, *args: Any, **kwargs: Any) -> Any:
        self.entered.set()
        return await super().admits(*args, **kwargs)

    async def write(self, *args: Any, **kwargs: Any) -> Any:
        self.entered.set()
        return await super().write(*args, **kwargs)


@pytest.mark.slow
async def test_the_proofs_of_three_cross_mount_groups_read_the_callers_rights_once_a_mount_at_any_size(
    tmp_path: FsPath,
) -> None:
    """The statements a policy adds to a copy round three mounts are the same on every run and at any size.

    Mutant: run the proofs of the groups at once. The proof of the copy into ``/m2`` and the proof of
    the copy out of it then both find the caller's rights unread there, and each reads them from the rows.
    """

    @policy
    async def allow_all(step: Mutation) -> Decision:
        return Decision.allow()

    mounts = ("/", "/m2", "/m3")

    async def statements(count: int, policies: list[Any]) -> list[Recorded]:
        home = tmp_path / f"{count}-{len(policies)}"
        for name in ("root", "second", "third"):
            (home / name).mkdir(parents=True)
        root = DatabaseStorage(url=_url(home / "root"))
        second = _MeetingStorage(url=_url(home / "second"))
        third = DatabaseStorage(url=_url(home / "third"))
        fs = AsyncVirtualFileSystem(storage=root, policies=policies)
        try:
            await fs.add_mount(second, "/m2", authority=SYSTEM)
            await fs.add_mount(third, "/m3", authority=SYSTEM)
            for mount in mounts:
                here = mount.rstrip("/")
                assert (await fs.set_posture(mount, "none", authority=SYSTEM)).success
                entries = [Entry(path=Path(f"{here}/s/f{i}.txt"), content="x") for i in range(count)]
                assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
                assert (await fs.mkdir(f"{here}/t", authority=SYSTEM)).success
                assert (await fs.grant(mount, "bob", "read_write", authority=SYSTEM)).success
            logs = [recorded(storage) for storage in (root, second, third)]
            second.entered.clear()
            copies = [
                (f"{src.rstrip('/')}/s/f{i}.txt", f"{dest.rstrip('/')}/t/f{i}.txt")
                for src, dest in zip(mounts, (*mounts[1:], mounts[0]), strict=True)
                for i in range(count)
            ]
            copied = await fs.copy(copies=copies, authority=BOB)
            assert copied.success is True and len(copied.rows) == 3 * count
            return logs
        finally:
            await fs.close()

    def rights_reads(log: Recorded) -> int:
        # The read of the caller's own grants, by principal; a posture read names one principal and a chain.
        return sum("vfs_grants.principal_id IN" in sql for sql in log)

    added: dict[int, int] = {}
    for count in (10, 1_000):
        plain, guarded = await statements(count, []), await statements(count, [allow_all])
        # A proof judges with the rights the mount already resolved for the caller, or resolves them once.
        assert [rights_reads(log) for log in guarded] == [rights_reads(log) for log in plain]
        added[count] = sum(len(log.verbs()) for log in guarded) - sum(len(log.verbs()) for log in plain)
    assert 0 < added[10] == added[1_000]


@pytest.mark.parametrize(
    "scenario",
    [
        lambda fs: fs.chmod(path="/work/a.md", executable=True, authority=ALICE),
        lambda fs: fs.chmod(path="/closed/c.md", executable=True, authority=ALICE),
        lambda fs: fs.restore(paths=["/work/t1.md", "/closed/t2.md"], authority=ALICE),
        lambda fs: fs.restore(paths=["/closed/t2.md", "/work/t1.md"], authority=ALICE),
        lambda fs: fs.destroy(path="/work/a.md", authority=ALICE),
        lambda fs: fs.write(entries=[Entry(path=Path("/work/empty.md"))], authority=ALICE),
        lambda fs: fs.move(
            moves=[("/work/a.md", "/work/mid.md"), ("/work/mid.md", "/closed/final.md")],
            authority=ALICE,
        ),
        lambda fs: fs.copy(
            copies=[("/work/a.md", "/work/mid.md"), ("/work/mid.md", "/closed/final.md")],
            authority=ALICE,
        ),
    ],
    ids=[
        "chmod_allowed",
        "chmod_closed",
        "restore_work_then_closed",
        "restore_closed_then_work",
        "destroy_live",
        "write_bodiless_entry",
        "chained_move_into_closed",
        "chained_copy_into_closed",
    ],
)
async def test_allowing_policy_preserves_unpolicied_outcome(
    scenario: Callable[[AsyncVirtualFileSystem], Any],
) -> None:
    @policy
    async def allow_all(step: Mutation) -> Decision:
        return Decision.allow()

    fs_plain = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs_guarded = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[allow_all])
    try:
        for fs in (fs_plain, fs_guarded):
            assert (await fs.write(path="/work/a.md", content="alpha", parents=True, authority=SYSTEM)).success
            assert (await fs.write(path="/work/b.md", content="beta", authority=SYSTEM)).success
            assert (await fs.write(path="/closed/c.md", content="gamma", parents=True, authority=SYSTEM)).success
            assert (await fs.write(path="/work/t1.md", content="t1", authority=SYSTEM)).success
            assert (await fs.write(path="/closed/t2.md", content="t2", authority=SYSTEM)).success
            assert (await fs.delete(path="/work/t1.md", authority=SYSTEM)).success
            assert (await fs.delete(path="/closed/t2.md", authority=SYSTEM)).success
            assert (await fs.set_posture("/closed", "none", authority=SYSTEM)).success
        assert _shape(await scenario(fs_plain)) == _shape(await scenario(fs_guarded))
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def test_two_mount_interleaved_write_narrows_step_to_admitted_mount() -> None:
    r_p, r_g, steps_seen, b_calls = await _run_two_mount_parity(
        lambda fs: fs.write(
            entries=[
                Entry(path=Path("/a/n1.txt"), content="1"),
                Entry(path=Path("/b/n1.txt"), content="2"),
                Entry(path=Path("/a/n2.txt"), content="3"),
            ],
            authority=ALICE,
        )
    )
    assert _shape(r_p) == _shape(r_g)
    assert b_calls == 0
    assert len(steps_seen) == 1 and steps_seen[0].reach == (Path("/a/n1.txt"), Path("/a/n2.txt"))


async def test_two_mount_reverse_write_narrows_step_to_admitted_mount() -> None:
    r_p, r_g, steps_seen, b_calls = await _run_two_mount_parity(
        lambda fs: fs.write(
            entries=[Entry(path=Path("/b/rev.txt"), content="1"), Entry(path=Path("/a/rev.txt"), content="2")],
            authority=ALICE,
        )
    )
    assert _shape(r_p) == _shape(r_g) and b_calls == 0
    assert steps_seen[0].reach == (Path("/a/rev.txt"),)


async def test_two_mount_edit_narrows_paths_with_if_vids() -> None:
    async def edit_with_vids(fs: AsyncVirtualFileSystem) -> Outcome:
        va = (await fs.stat("/a/f1.txt", authority=ALICE)).rows[0].vid
        vb = (await fs.stat("/b/f1.txt", authority=ALICE)).rows[0].vid
        assert va is not None and vb is not None
        return await fs.edit(
            paths=["/b/f1.txt", "/a/f1.txt"],
            old="hello",
            new="hi",
            if_vids={"/b/f1.txt": vb, "/a/f1.txt": va},
            authority=ALICE,
        )

    r_p, r_g, steps_seen, _ = await _run_two_mount_parity(edit_with_vids)
    assert _shape(r_p) == _shape(r_g)
    assert isinstance(steps_seen[0], EditStep)
    assert steps_seen[0].reach == (Path("/a/f1.txt"),)
    assert steps_seen[0].if_vids is not None and set(steps_seen[0].if_vids) == {"/a/f1.txt"}


@pytest.mark.parametrize(
    "scenario",
    [
        lambda fs: fs.chmod(paths=["/b/f1.txt", "/a/f1.txt"], executable=True, authority=ALICE),
        lambda fs: fs.delete(paths=["/b/f2.txt", "/a/f2.txt"], authority=ALICE),
        lambda fs: fs.restore(paths=["/b/del.txt", "/a/del.txt"], authority=ALICE),
        lambda fs: fs.move(moves=[("/b/src.txt", "/b/dst.txt"), ("/a/src.txt", "/a/dst.txt")], authority=ALICE),
        lambda fs: fs.copy(copies=[("/b/src.txt", "/b/cp.txt"), ("/a/src.txt", "/a/cp.txt")], authority=ALICE),
        lambda fs: fs.mkedge(
            edges=[
                Edge(source=Path("/b/e1.txt"), target=Path("/b/e2.txt"), edge_type="ref"),
                Edge(source=Path("/a/e1.txt"), target=Path("/a/e2.txt"), edge_type="ref"),
            ],
            authority=ALICE,
        ),
        lambda fs: fs.rmedge(
            edges=[
                Edge(source=Path("/b/e1.txt"), target=Path("/b/e2.txt"), edge_type="ref"),
                Edge(source=Path("/a/e1.txt"), target=Path("/a/e2.txt"), edge_type="ref"),
            ],
            authority=ALICE,
        ),
    ],
    ids=["chmod", "delete", "restore", "move", "copy", "mkedge", "rmedge"],
)
async def test_two_mount_batch_mutation_narrows_step_to_admitted_mount(
    scenario: Callable[[AsyncVirtualFileSystem], Any],
) -> None:
    r_p, r_g, steps_seen, b_calls = await _run_two_mount_parity(scenario)
    assert _shape(r_p) == _shape(r_g)
    assert b_calls == 0
    assert all(str(p).startswith("/a/") for p in steps_seen[0].reach)


async def test_two_mount_policy_denial_preserves_other_mount_permission_refusal() -> None:
    @policy(name="deny_mut")
    async def deny_mut(step: Mutation) -> Decision:
        return Decision.deny("stopped")

    fs_deny, _, _ = await _seed_two_mounts()
    try:
        fs_deny.add_policy(deny_mut)
        denied = await fs_deny.write(
            entries=[Entry(path=Path("/a/x.txt"), content="1"), Entry(path=Path("/b/x.txt"), content="2")],
            authority=ALICE,
        )
        assert denied.success is False
        assert [e.kind for e in denied.errors] == [ErrorKind.policy_denied, ErrorKind.permission_denied]
        assert denied.errors[0].path == Path("/a/x.txt")
        assert (await fs_deny.stat("/a/x.txt", authority=SYSTEM)).success is False
    finally:
        await fs_deny.close()


async def test_three_mount_narrowing_preserves_admitted_path_order() -> None:
    seen_steps: list[Step] = []

    @policy
    async def record_allow(step: Mutation) -> Decision:
        seen_steps.append(step)
        return Decision.allow()

    fs3 = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[record_allow])
    try:
        await fs3.add_mount(InMemoryStorage(), "/a", authority=SYSTEM)
        await fs3.add_mount(InMemoryStorage(), "/b", authority=SYSTEM)
        await fs3.add_mount(InMemoryStorage(), "/c", authority=SYSTEM)
        await fs3.set_posture("/b", "read", authority=SYSTEM)
        await fs3.write(
            entries=[
                Entry(path=Path("/a/1"), content="x"),
                Entry(path=Path("/c/1"), content="x"),
                Entry(path=Path("/a/2"), content="x"),
                Entry(path=Path("/b/1"), content="x"),
                Entry(path=Path("/c/2"), content="x"),
            ],
            authority=ALICE,
        )
        assert seen_steps[0].reach == (Path("/a/1"), Path("/c/1"), Path("/a/2"), Path("/c/2"))
    finally:
        await fs3.close()


async def test_revocation_after_proof_refuses_change() -> None:
    policy_calls = 0

    @policy
    async def allow(step: EditStep) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    class RevokedAfterProof(RecorderStorage):
        async def edit(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
            self.calls.append(("edit", kwargs))
            return refused("edit", classified(ErrorKind.permission_denied, Path("/a.txt")))

    fs = AsyncVirtualFileSystem(storage=RevokedAfterProof(), policies=[allow])
    res = await fs.edit(path="/a.txt", old="a", new="b", authority=ALICE)
    assert policy_calls == 1
    assert res.errors[0].kind is ErrorKind.permission_denied


async def test_grant_after_failed_proof_skips_policy_without_dispatch() -> None:
    policy_calls = 0

    @policy
    async def allow(step: EditStep) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    class GrantedAfterProof(RecorderStorage):
        async def admits(self, call: ChangingCall, *, authority: Authority | None = None) -> Outcome:
            self.calls.append(("admits", {"op": call.op, "call": call}))
            return refused("admits", classified(ErrorKind.permission_denied, Path("/a.txt")))

    st = GrantedAfterProof()
    fs = AsyncVirtualFileSystem(storage=st, policies=[allow])
    res = await fs.edit(path="/a.txt", old="a", new="b", authority=ALICE)
    assert policy_calls == 0
    assert all(op != "edit" for op, _ in st.calls)
    assert res.errors[0].kind is ErrorKind.permission_denied


async def test_a_read_is_shown_to_its_policy_before_it_is_filtered() -> None:
    calls = 0

    @policy
    async def on_read(step: ReadStep) -> Decision:
        nonlocal calls
        calls += 1
        return Decision.allow()

    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, policies=[on_read])
    assert (await fs.write(path="/hidden.txt", content="secret", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    res = await fs.read("/hidden.txt", authority=ALICE)
    assert calls == 1
    assert res.errors[0].kind is ErrorKind.not_found


async def test_a_matched_change_adds_only_the_judgement_reads(tmp_path: FsPath) -> None:
    @policy
    async def allow_mut(step: Mutation) -> Decision:
        return Decision.allow()

    (tmp_path / "plain").mkdir()
    (tmp_path / "guarded").mkdir()
    sql_plain = DatabaseStorage(url=_url(tmp_path / "plain"))
    sql_guarded = DatabaseStorage(url=_url(tmp_path / "guarded"))
    fs_plain = AsyncVirtualFileSystem(storage=sql_plain)
    fs_guarded = AsyncVirtualFileSystem(storage=sql_guarded, policies=[allow_mut])
    try:
        assert (await fs_plain.write(path="/warm.txt", content="0", authority=ALICE)).success
        assert (await fs_guarded.write(path="/warm.txt", content="0", authority=ALICE)).success

        log_plain = recorded(sql_plain)
        assert (await fs_plain.write(path="/one.txt", content="1", authority=ALICE)).success
        log_guarded = recorded(sql_guarded)
        assert (await fs_guarded.write(path="/one.txt", content="1", authority=ALICE)).success

        added = len(log_guarded.verbs()) - len(log_plain.verbs())
        assert added == 3
    finally:
        await fs_plain.close()
        await fs_guarded.close()


@pytest.mark.slow
async def test_a_ten_thousand_entry_write_is_one_step(tmp_path: FsPath) -> None:
    policy_calls = 0

    @policy
    async def allow_write(step: WriteStep) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        assert step.entries is not None and len(step.entries) == 10_000
        return Decision.allow()

    (tmp_path / "bulk").mkdir()
    sql = DatabaseStorage(url=_url(tmp_path / "bulk"))
    fs = AsyncVirtualFileSystem(storage=sql)
    try:
        assert (await fs.mkdir("/bulk", authority=SYSTEM)).success
        assert (await fs.write(path="/warm.txt", content="0", authority=ALICE)).success
        fs.add_policy(allow_write)

        admits_calls = 0
        admits_stmts = 0
        real_admits = sql.admits

        async def spy_admits(*args: Any, **kwargs: Any) -> Outcome:
            nonlocal admits_calls, admits_stmts
            admits_calls += 1
            log = recorded(sql)
            res = await real_admits(*args, **kwargs)
            admits_stmts += len(log.verbs())
            return res

        sql_any: Any = sql
        sql_any.admits = spy_admits
        entries = [Entry(path=Path(f"/bulk/f{i}.txt"), content="x") for i in range(10_000)]
        res = await fs.write(entries, authority=ALICE)
        assert res.success is True
        assert policy_calls == 1
        assert admits_calls == 1
        assert admits_stmts == 3
    finally:
        await fs.close()


async def test_a_generator_of_entries_is_read_once() -> None:
    seen_len = 0

    @policy
    async def check(step: WriteStep) -> Decision:
        nonlocal seen_len
        assert step.entries is not None
        seen_len = len(step.entries)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[check])
    gen = (Entry(path=Path(f"/g{i}.txt"), content="x") for i in range(100))
    res = await fs.write(gen, authority=ALICE)
    assert res.success is True
    assert seen_len == 100
    assert len(res.rows) == 100


async def test_a_generator_of_edits_reaches_the_policy_as_the_edits_applied() -> None:
    seen: list[object] = []

    @policy
    async def watch(step: EditStep) -> Decision:
        seen.append(step.edits)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[watch])
    assert (await fs.write(path="/a.md", content="one two", authority=SYSTEM)).success
    ops = [EditOperation(old="one", new="uno"), EditOperation(old="two", new="dos")]
    read_once: Any = (op for op in ops)
    res = await fs.edit("/a.md", edits=read_once, authority=ALICE)
    assert res.success is True
    assert seen == [tuple(ops)]
    assert (await fs.read("/a.md", authority=SYSTEM)).rows[0].content == "uno dos"


@pytest.mark.parametrize("op", ["move", "copy"])
async def test_a_generator_of_pairs_reaches_the_policy_as_the_pairs_routed(op: Op) -> None:
    seen: list[object] = []

    @policy
    async def watch(step: Mutation) -> Decision:
        if isinstance(step, MoveStep):
            seen.append(step.moves)
        if isinstance(step, CopyStep):
            seen.append(step.copies)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[watch])
    assert (await fs.write(path="/a.txt", content="a", authority=SYSTEM)).success
    assert (await fs.write(path="/b.txt", content="b", authority=SYSTEM)).success
    pairs = [("/a.txt", "/a2.txt"), ("/b.txt", "/b2.txt")]
    read_once: Any = (pair for pair in pairs)
    if op == "move":
        res = await fs.move(moves=read_once, authority=ALICE)
    else:
        res = await fs.copy(copies=read_once, authority=ALICE)
    assert res.success is True
    assert seen == [tuple(TwoPathOperation(src=src, dest=dest) for src, dest in pairs)]
    assert [str(row.path) for row in res.rows] == ["/a2.txt", "/b2.txt"]


@pytest.mark.parametrize("op", ["mkedge", "rmedge"])
async def test_a_generator_of_edges_reaches_the_policy_as_the_edges_changed(op: Op) -> None:
    seen: list[object] = []

    @policy
    async def watch(step: Mutation) -> Decision:
        if isinstance(step, (MkedgeStep, RmedgeStep)):
            seen.append((step.verb, step.edges))
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[watch])
    for name in ("a", "b", "c"):
        assert (await fs.write(path=f"/{name}.txt", content=name, authority=SYSTEM)).success
    edges = [
        Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type="ref"),
        Edge(source=Path("/a.txt"), target=Path("/c.txt"), edge_type="ref"),
    ]
    made: Any = (edge for edge in edges)
    assert (await fs.mkedge(edges=made, authority=ALICE)).success
    if op == "rmedge":
        removed: Any = (edge for edge in edges)
        assert (await fs.rmedge(edges=removed, authority=ALICE)).success
    assert seen[-1] == (op, tuple(edges))
    assert len(seen) == (1 if op == "mkedge" else 2)


async def test_the_policy_and_the_storage_are_shown_one_resolved_exec_cwd() -> None:
    seen: list[object] = []

    @policy
    async def watch(step: ExecStep) -> Decision:
        seen.append(step.cwd)
        return Decision.allow()

    runner = RunnerStorage()
    fs = AsyncVirtualFileSystem(storage=runner, policies=[watch])
    ans = await fs.exec("/tool", ["arg"], cwd="x//y/./z", authority=ALICE)
    assert ans.success is True
    assert seen == [Path("/x/y/z")]
    assert [kwargs["cwd"] for _, kwargs in runner.calls] == [Path("/x/y/z")]


class _TwoFaced(str):
    """A string whose ``str()`` says a path other than its own text."""

    says: str

    def __new__(cls, text: str, *, says: str) -> _TwoFaced:
        made = super().__new__(cls, text)
        made.says = says
        return made

    def __str__(self) -> str:
        return self.says


@pytest.mark.parametrize("form", ["read", "read_batch", "copy", "copy_batch"])
async def test_a_policy_judges_the_path_the_storage_is_handed_whatever_str_says(form: str) -> None:
    @policy(name="closed")
    async def closed(step: ReadStep | CopyStep) -> Decision:
        return Decision.deny("closed") if step.touches("/secret.txt") else Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[closed])
    assert (await fs.write(path="/secret.txt", content="S", authority=SYSTEM)).success
    assert (await fs.write(path="/public.txt", content="P", authority=SYSTEM)).success
    secret = _TwoFaced("/secret.txt", says="/public.txt")
    if form == "read":
        res: Rows[Any] = await fs.read(secret, authority=ALICE)
    elif form == "read_batch":
        res = await fs.read(paths=[secret], authority=ALICE)
    elif form == "copy":
        res = await fs.copy(secret, "/out.txt", authority=ALICE)
    else:
        res = await fs.copy(copies=[(secret, "/out.txt")], authority=ALICE)
    assert res.success is False
    assert [error.kind for error in res.errors] == [ErrorKind.policy_denied]
    assert (await fs.stat("/out.txt", authority=SYSTEM)).success is False


@pytest.mark.parametrize("op", ["mkedge", "rmedge"])
@pytest.mark.parametrize("text", ["/secret.txt", "/public.txt"])
async def test_a_policy_judges_the_edge_the_storage_is_handed_whatever_str_says(op: Op, text: str) -> None:
    @policy(name="closed")
    async def closed(step: MkedgeStep | RmedgeStep) -> Decision:
        return Decision.deny("closed") if step.touches("/secret.txt") else Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[closed])
    for name in ("secret", "public", "other"):
        assert (await fs.write(path=f"/{name}.txt", content=name, authority=SYSTEM)).success
    if op == "rmedge":
        for source in ("/secret.txt", "/public.txt"):
            assert (await fs.mkedge(source=source, target="/other.txt", edge_type="ref", authority=SYSTEM)).success
    says = "/public.txt" if text == "/secret.txt" else "/secret.txt"
    # An edge built without validation holds the string as given; a validated one holds a Path.
    edge = Edge.model_construct(source=_TwoFaced(text, says=says), target=Path("/other.txt"), edge_type="ref")
    verb = fs.mkedge if op == "mkedge" else fs.rmedge
    res = await verb(edges=[edge], authority=ALICE)
    if text == "/secret.txt":
        assert [error.kind for error in res.errors] == [ErrorKind.policy_denied]
        assert res.rows == ()
    else:
        assert res.success is True
        assert [(row.source, row.target) for row in res.rows] == [(Path("/public.txt"), Path("/other.txt"))]


async def test_the_policy_and_the_storage_are_shown_one_exec_cwd_whatever_str_says() -> None:
    seen: list[object] = []

    @policy
    async def watch(step: ExecStep) -> Decision:
        seen.append(step.cwd)
        return Decision.allow()

    runner = RunnerStorage()
    fs = AsyncVirtualFileSystem(storage=runner, policies=[watch])
    ans = await fs.exec("/tool", ["arg"], cwd=_TwoFaced("/work", says="/public.txt"), authority=ALICE)
    assert ans.success is True
    assert seen == [Path("/work")]
    assert [kwargs["cwd"] for _, kwargs in runner.calls] == [Path("/work")]


async def test_grant_storage_without_admits_refuses_policied_change() -> None:
    policy_calls = 0

    @policy
    async def allow_mut(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    class GrantsNoAdmits(ReadFamilyStorage):
        def capabilities(self) -> frozenset[Op]:
            return frozenset({"read", "stat", "ls", "write", "grant"})

        async def write(self, **kwargs: Any) -> Rows[Any]:
            return Rows(ops=("write",))

    fs = AsyncVirtualFileSystem(storage=GrantsNoAdmits(), policies=[allow_mut])
    res = await fs.write(path="/a.txt", content="x", authority=ALICE)
    assert res.success is False
    assert res.errors[0].kind is ErrorKind.unsupported
    assert res.errors[0].path == Path("/")
    assert policy_calls == 0


async def test_plain_storage_without_admits_invokes_policy() -> None:
    policy_calls = 0

    @policy
    async def allow_mut(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    class PlainNoAdmits(ReadFamilyStorage):
        def capabilities(self) -> frozenset[Op]:
            return frozenset({"read", "stat", "ls", "write"})

        async def write(self, **kwargs: Any) -> Rows[Any]:
            return Rows(ops=("write",))

    fs = AsyncVirtualFileSystem(storage=PlainNoAdmits(), policies=[allow_mut])
    await fs.write(path="/a.txt", content="x", authority=ALICE)
    assert policy_calls == 1


async def test_the_request_key_never_reaches_the_proof_or_the_policy() -> None:
    seen_steps: list[Step] = []

    @policy
    async def check(step: WriteStep) -> Decision:
        seen_steps.append(step)
        return Decision.allow()

    storage = RecorderStorage(replay=True)
    fs = AsyncVirtualFileSystem(storage=storage, policies=[check])
    res = await fs.write(path="/a.txt", content="x", request_key="req-1", authority=ALICE)
    assert res.success is True
    admits_calls = [kwargs for op, kwargs in storage.calls if op == "admits"]
    assert len(admits_calls) == 1
    assert "request_key" not in admits_calls[0]
    assert not hasattr(seen_steps[0], "request_key")


async def test_a_denial_refuses_the_whole_step() -> None:
    @policy(name="frozen")
    async def freeze(step: WriteStep) -> Decision:
        return Decision.deny("frozen")

    s1 = BindableStorage()
    s2 = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=s1, policies=[freeze])
    await fs.add_mount(s2, "/m", authority=SYSTEM)
    s1.calls.clear()
    s2.calls.clear()

    res = await fs.write(
        entries=[Entry(path=Path("/a.txt"), content="1"), Entry(path=Path("/m/b.txt"), content="2")],
        authority=ALICE,
    )
    assert res.success is False
    assert len(res.errors) == 1
    assert res.errors[0].kind is ErrorKind.policy_denied
    assert res.errors[0].path is None
    assert res.errors[0].data == {"policy": "frozen", "paths": 2}
    assert all(op != "write" for op, _ in s1.calls)
    assert all(op != "write" for op, _ in s2.calls)


async def test_a_denied_exec_is_a_run() -> None:
    @policy(name="no_exec")
    async def no_exec(step: ExecStep) -> Decision:
        return Decision.deny("tools disabled")

    runner = RunnerStorage()
    fs = AsyncVirtualFileSystem(storage=runner, policies=[no_exec])
    ans = await fs.exec("/tool", ["arg"], authority=ALICE)
    assert isinstance(ans, Run)
    assert ans.success is False
    assert ans.exit_code == 126
    assert ans.errors[0].kind is ErrorKind.policy_denied
    assert runner.calls == []


async def test_a_failed_policy_refuses_with_its_words() -> None:
    @policy(name="broken")
    async def broken(step: EditStep) -> Decision:
        raise ValueError("internal boom")

    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage, policies=[broken])
    res = await fs.edit(path="/a.txt", old="a", new="b", authority=ALICE)
    assert res.success is False
    assert res.errors[0].kind is ErrorKind.policy_denied
    assert res.errors[0].path == Path("/a.txt")
    assert res.errors[0].data == {"policy": "broken", "failed": "raised"}
    assert "the policy broken failed, so the step was refused" in res.errors[0].message
    assert "internal boom" not in res.errors[0].message
    assert all(op != "edit" for op, _ in storage.calls)


async def test_a_cancelled_call_cancels_its_policy() -> None:
    entered = asyncio.Event()

    @policy
    async def slow(step: WriteStep) -> Decision:
        entered.set()
        await asyncio.sleep(10.0)
        return Decision.allow()

    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage, policies=[slow])
    task = asyncio.create_task(fs.write(path="/a.txt", content="x", authority=ALICE))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert all(op != "write" for op, _ in storage.calls)


async def test_the_system_authority_is_shown_to_no_policy(caplog: pytest.LogCaptureFixture) -> None:
    policy_calls = 0

    @policy
    async def deny_everything(step: Step) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.deny("never")

    storage = BindableStorage()
    runner = RunnerStorage()
    with caplog.at_level(logging.WARNING, logger="vfs.authority"):
        fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYSTEM, policies=[deny_everything])
    assert any("and is shown to no policy" in r.message for r in caplog.records)
    await fs.add_mount(runner, "/bin", authority=SYSTEM)
    storage.calls.clear()

    invocations: dict[Op, Any] = {
        "read": fs.read("/a.txt", authority=SYSTEM),
        "write": fs.write(path="/a.txt", content="x", authority=SYSTEM),
        "edit": fs.edit(path="/a.txt", old="x", new="y", authority=SYSTEM),
        "delete": fs.delete(path="/a.txt", authority=SYSTEM),
        "restore": fs.restore(path="/a.txt", authority=SYSTEM),
        "destroy": fs.destroy(path="/.vfs/trash", authority=SYSTEM),
        "accept_body": fs.accept_body("/a.txt", authority=SYSTEM),
        "stat": fs.stat("/a.txt", authority=SYSTEM),
        "versions": fs.versions("/a.txt", authority=SYSTEM),
        "mkdir": fs.mkdir("/d", authority=SYSTEM),
        "mkedge": fs.mkedge(source="/a", target="/b", edge_type="r", authority=SYSTEM),
        "rmedge": fs.rmedge(source="/a", target="/b", edge_type="r", authority=SYSTEM),
        "move": fs.move(src="/a", dest="/b", authority=SYSTEM),
        "copy": fs.copy(src="/a", dest="/b", authority=SYSTEM),
        "chmod": fs.chmod(path="/a", executable=True, authority=SYSTEM),
        "ls": fs.ls("/", authority=SYSTEM),
        "tree": fs.tree("/", authority=SYSTEM),
        "glob": fs.glob("*", authority=SYSTEM),
        "grep": fs.grep("x", authority=SYSTEM),
        "search": fs.search("x", authority=SYSTEM),
        "traverse": fs.traverse("outbound", "/a", authority=SYSTEM),
        "exec": fs.exec("/bin/tool", authority=SYSTEM),
        "grant": fs.grant("/", "alice", "read", authority=SYSTEM),
        "revoke": fs.revoke("/", "alice", authority=SYSTEM),
        "grants": fs.grants("/", authority=SYSTEM),
        "set_posture": fs.set_posture("/", "read_write", authority=SYSTEM),
        "add_member": fs.add_member("group:g", "alice", authority=SYSTEM),
        "remove_member": fs.remove_member("group:g", "alice", authority=SYSTEM),
    }
    assert set(invocations) == ALL_OPS
    for coro in invocations.values():
        await coro

    assert policy_calls == 0
    assert all(op != "admits" for op, _ in storage.calls)


@pytest.mark.parametrize(
    ("authority", "path"),
    [
        (ANON, "/anon.txt"),
        (SERVICE, "/svc.txt"),
    ],
    ids=["anonymous", "service"],
)
async def test_non_user_authority_is_shown_to_policies(authority: Authority, path: str) -> None:
    seen_authorities: list[Authority] = []

    @policy
    async def record(step: WriteStep) -> Decision:
        seen_authorities.append(step.authority)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[record])
    try:
        await fs.write(path=path, content="a", authority=authority)
        assert seen_authorities == [authority]
    finally:
        await fs.close()


async def test_a_membership_change_is_shown_to_no_policy() -> None:
    calls = 0

    @policy
    async def guard(step: Mutation) -> Decision:
        nonlocal calls
        calls += 1
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[guard])
    for who in (ALICE, ANON, SYSTEM):
        await fs.add_member("group:g", "bob", authority=who)
        await fs.remove_member("group:g", "bob", authority=who)
    assert calls == 0


async def test_a_registry_change_is_seen_by_the_next_step() -> None:
    @policy
    async def block(step: WriteStep) -> Decision:
        return Decision.deny("blocked")

    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/1.txt", content="a", authority=ALICE)).success is True
    fs.add_policy(block)
    assert (await fs.write(path="/2.txt", content="b", authority=ALICE)).errors[0].kind is ErrorKind.policy_denied
    fs.remove_policy(block)
    assert (await fs.write(path="/3.txt", content="c", authority=ALICE)).success is True


async def test_a_policy_reads_its_file_system_as_the_system_authority() -> None:
    fs_holder: list[AsyncVirtualFileSystem] = []
    outcomes: dict[str, Outcome] = {}
    calls = 0

    @policy
    async def inspector(step: WriteStep) -> Decision:
        nonlocal calls
        calls += 1
        fs = fs_holder[0]
        outcomes["system_read"] = await fs.read("/config.txt", authority=SYSTEM)
        outcomes["named_read"] = await fs.read("/config.txt", authority=ALICE)
        outcomes["cli"] = await fs.cli("echo hi", authority=ALICE)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[inspector])
    fs_holder.append(fs)
    assert (await fs.write(path="/config.txt", content="ok", authority=SYSTEM)).success
    assert (await fs.write(path="/target.txt", content="v", authority=ALICE)).success is True
    assert calls == 1
    assert outcomes["system_read"].success is True
    assert outcomes["named_read"].success is False
    assert outcomes["named_read"].errors[0].kind is ErrorKind.invalid
    assert "system authority" in outcomes["named_read"].errors[0].message
    assert outcomes["cli"].success is False
    assert outcomes["cli"].errors[0].kind is ErrorKind.invalid
    assert "system authority" in outcomes["cli"].errors[0].message


async def test_two_kernels_cannot_ask_each_other_as_named_callers() -> None:
    kernels: dict[str, AsyncVirtualFileSystem] = {}
    loopback: list[Outcome] = []

    @policy
    async def a_calls_b(step: WriteStep) -> Decision:
        await kernels["b"].read("/b.txt", authority=ALICE)
        return Decision.allow()

    @policy
    async def b_calls_a(step: ReadStep) -> Decision:
        loopback.append(await kernels["a"].read("/a.txt", authority=ALICE))
        return Decision.allow()

    fs_a = AsyncVirtualFileSystem(policies=[a_calls_b])
    fs_b = AsyncVirtualFileSystem(policies=[b_calls_a])
    kernels["a"] = fs_a
    kernels["b"] = fs_b
    assert (await fs_b.write(path="/b.txt", content="b", authority=SYSTEM)).success
    assert (await fs_a.write(path="/a.txt", content="a", authority=ALICE)).success is True
    assert len(loopback) == 1
    assert loopback[0].success is False
    assert loopback[0].errors[0].kind is ErrorKind.invalid


async def test_decisions_within_skips_policy_reasking() -> None:
    calls = 0

    @policy
    async def deny_all(step: Step) -> Decision:
        nonlocal calls
        calls += 1
        return Decision.deny("nope")

    fs = AsyncVirtualFileSystem(policies=[deny_all])
    assert (await fs.write(path="/a.txt", content="x", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success

    with decisions_module.within(fs):
        r_read = await fs.read("/a.txt", authority=ALICE)
        r_write = await fs.write(path="/b.txt", content="y", authority=ALICE)

    assert calls == 0
    assert r_read.success is True
    assert r_write.success is False
    assert r_write.errors[0].kind is ErrorKind.permission_denied


async def test_transport_error_in_admits_returns_backend_unavailable() -> None:
    @policy
    async def deny_all(step: Step) -> Decision:
        return Decision.deny("denied across route")

    class BrokenTransportStorage(RecorderStorage):
        async def admits(self, call: ChangingCall, *, authority: Authority | None = None) -> Outcome:
            raise TransportError("connection dropped")

    fs_broken = AsyncVirtualFileSystem(storage=BrokenTransportStorage(), policies=[deny_all])
    res_broken = await fs_broken.write(path="/a.txt", content="x", authority=ALICE)
    assert res_broken.success is False
    assert res_broken.errors[0].kind is ErrorKind.backend_unavailable
    assert "connection dropped" in res_broken.errors[0].message


@pytest.mark.parametrize(
    "call_fn",
    [
        lambda fs: fs.glob("*.txt", authority=ALICE),
        lambda fs: fs.edit(paths=["/a.txt"], old="hello", new="hi", authority=ALICE),
        lambda fs: fs.move(src="/a.txt", dest="/c.txt", authority=ALICE),
        lambda fs: fs.mkedge(source="/a.txt", target="/b.txt", edge_type="ref", authority=ALICE),
        lambda fs: fs.grant("/a.txt", "bob", "read", authority=ALICE),
    ],
    ids=["glob", "edit", "move", "mkedge", "grant"],
)
async def test_policy_denial_applies_across_route(call_fn: Callable[[AsyncVirtualFileSystem], Any]) -> None:
    @policy
    async def deny_all(step: Step) -> Decision:
        return Decision.deny("denied across route")

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[deny_all])
    try:
        assert (await fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
        assert (await fs.write(path="/b.txt", content="world", authority=SYSTEM)).success
        res = await call_fn(fs)
        assert res.errors[0].kind is ErrorKind.policy_denied
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# Keyed resend replay lookup before rights proofs and policies
# ---------------------------------------------------------------------------


async def test_keyed_resend_replays_after_policy_tightens(tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch) -> None:
    db_dir = tmp_path / "tighten"
    db_dir.mkdir()
    storage = DatabaseStorage(url=_url(db_dir))
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.mkdir("/contracts", authority=SYSTEM)).success
        assert (await fs.write(path="/contracts/a.md", content="alpha", authority=SYSTEM)).success
        first = await fs.move("/contracts/a.md", "/contracts/b.md", request_key="k1", authority=ALICE)
        assert first.success is True

        policy_calls = 0

        @policy
        async def contracts_are_frozen(step: MoveStep) -> Decision:
            nonlocal policy_calls
            policy_calls += 1
            return Decision.deny("frozen")

        fs.add_policy(contracts_are_frozen)

        admits_calls = 0
        real_admits = storage.admits

        async def spy_admits(*args: Any, **kwargs: Any) -> Outcome:
            nonlocal admits_calls
            admits_calls += 1
            return await real_admits(*args, **kwargs)

        monkeypatch.setattr(storage, "admits", spy_admits)
        statements = recorded(storage)
        again = await fs.move("/contracts/a.md", "/contracts/b.md", request_key="k1", authority=ALICE)
        assert again.success is True
        assert again.rows == first.rows
        assert [e.kind for e in again.errors] == [ErrorKind.replayed]
        assert policy_calls == 0
        assert admits_calls == 0
        sql = [
            s.split(None, 1)[0].upper()
            for s in statements
            if s.strip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE"))
        ]
        assert sql == ["SELECT"]
    finally:
        await fs.close()


async def test_keyed_resend_replays_after_grant_revoked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.mkdir("/team", authority=SYSTEM)).success
        assert (await fs.set_posture("/team", "none", authority=SYSTEM)).success
        assert (await fs.grant("/team", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.write(path="/team/a.md", content="hello", authority=ALICE)).success

        first = await fs.move("/team/a.md", "/team/b.md", request_key="k1", authority=ALICE)
        assert first.success is True

        policy_calls = 0

        @policy
        async def allow_mutations(step: Mutation) -> Decision:
            nonlocal policy_calls
            policy_calls += 1
            return Decision.allow()

        fs.add_policy(allow_mutations)
        assert (await fs.revoke("/team", "alice", authority=SYSTEM)).success

        admits_calls = 0
        real_admits = storage.admits

        async def spy_admits(*args: Any, **kwargs: Any) -> Outcome:
            nonlocal admits_calls
            admits_calls += 1
            return await real_admits(*args, **kwargs)

        monkeypatch.setattr(storage, "admits", spy_admits)
        again = await fs.move("/team/a.md", "/team/b.md", request_key="k1", authority=ALICE)
        assert again.success is True
        assert again.rows == first.rows
        assert [e.kind for e in again.errors] == [ErrorKind.replayed]
        assert policy_calls == 0
        assert admits_calls == 0
    finally:
        await fs.close()


async def test_a_keyed_resend_with_changed_args_refuses_before_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    policy_calls = 0

    @policy
    async def allow_mutations(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, policies=[allow_mutations])
    try:
        first = await fs.write(path="/a.txt", content="alpha", request_key="k1", authority=ALICE)
        assert first.success is True
        assert policy_calls == 1

        admits_calls = 0
        real_admits = storage.admits

        async def spy_admits(*args: Any, **kwargs: Any) -> Outcome:
            nonlocal admits_calls
            admits_calls += 1
            return await real_admits(*args, **kwargs)

        monkeypatch.setattr(storage, "admits", spy_admits)
        changed = await fs.write(path="/a.txt", content="beta", request_key="k1", authority=ALICE)
        assert changed.success is False
        assert [e.kind for e in changed.errors] == [ErrorKind.invalid]
        assert "other arguments" in changed.errors[0].message
        assert policy_calls == 1
        assert admits_calls == 0
    finally:
        await fs.close()


async def test_a_refused_keyed_first_send_is_judged_again_on_resend() -> None:
    @policy
    async def block_write(step: WriteStep) -> Decision:
        return Decision.deny("blocked")

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[block_write])
    try:
        denied = await fs.write(path="/a.txt", content="alpha", request_key="k1", authority=ALICE)
        assert denied.success is False
        assert [e.kind for e in denied.errors] == [ErrorKind.policy_denied]

        fs.remove_policy(block_write)
        retried = await fs.write(path="/a.txt", content="alpha", request_key="k1", authority=ALICE)
        assert retried.success is True
        assert [e for e in retried.errors if e.kind is ErrorKind.replayed] == []
    finally:
        await fs.close()


async def test_partial_commit_resend_replays_committed_mount_while_other_stays_denied(
    tmp_path: FsPath,
) -> None:
    fs, _, _, entries = await _seed_partial_two_mount_commit(tmp_path)
    try:
        seen_steps: list[Step] = []

        @policy
        async def record_deny(step: Mutation) -> Decision:
            seen_steps.append(step)
            return Decision.deny("frozen b")

        fs.add_policy(record_deny)
        still_denied = await fs.write(entries=entries, request_key="k-partial", authority=ALICE)
        assert still_denied.success is False
        assert [r.path for r in still_denied.rows] == [Path("/a/1.txt")]
        assert [e.kind for e in still_denied.errors] == [ErrorKind.replayed, ErrorKind.permission_denied]
        assert seen_steps == []
    finally:
        await fs.close()


async def test_partial_commit_resend_denies_newly_granted_mount_via_policy(tmp_path: FsPath) -> None:
    fs, _, sb, entries = await _seed_partial_two_mount_commit(tmp_path)
    try:
        seen_steps: list[Step] = []

        @policy
        async def record_deny(step: Mutation) -> Decision:
            seen_steps.append(step)
            return Decision.deny("frozen b")

        fs.add_policy(record_deny)
        assert (await fs.grant("/b", "alice", "read_write", authority=SYSTEM)).success
        stmt_b = recorded(sb)
        denied_b = await fs.write(entries=entries, request_key="k-partial", authority=ALICE)
        assert denied_b.success is False
        assert len(seen_steps) == 1
        assert seen_steps[0].reach == (Path("/b/1.txt"),)
        assert [r.path for r in denied_b.rows] == [Path("/a/1.txt")]
        assert {e.kind for e in denied_b.errors} == {ErrorKind.policy_denied, ErrorKind.replayed}
        assert not [s for s in stmt_b if s.strip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
    finally:
        await fs.close()


async def test_partial_commit_resend_commits_missed_mount_once_allowed(tmp_path: FsPath) -> None:
    fs, sa, _, entries = await _seed_partial_two_mount_commit(tmp_path)
    try:
        seen_steps: list[Step] = []

        @policy
        async def record_allow(step: Mutation) -> Decision:
            seen_steps.append(step)
            return Decision.allow()

        assert (await fs.grant("/b", "alice", "read_write", authority=SYSTEM)).success
        fs.add_policy(record_allow)
        stmt_a = recorded(sa)
        completed = await fs.write(entries=entries, request_key="k-partial", authority=ALICE)
        assert completed.success is True
        assert len(seen_steps) == 1
        assert seen_steps[0].reach == (Path("/b/1.txt"),)
        assert [r.path for r in completed.rows] == [Path("/a/1.txt"), Path("/b/1.txt")]
        assert [e.kind for e in completed.errors] == [ErrorKind.replayed]
        assert not [s for s in stmt_a if s.strip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
    finally:
        await fs.close()


async def test_keyless_call_skips_lookup_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    lookup_calls = 0
    real_lookup = storage.lookup_replay

    async def spy_lookup(*args: Any, **kwargs: Any) -> Outcome | None:
        nonlocal lookup_calls
        lookup_calls += 1
        return await real_lookup(*args, **kwargs)

    monkeypatch.setattr(storage, "lookup_replay", spy_lookup)

    @policy
    async def allow_mutations(step: Mutation) -> Decision:
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, policies=[allow_mutations])
    try:
        assert (await fs.write(path="/keyless.txt", content="x", authority=ALICE)).success
        assert lookup_calls == 0
    finally:
        await fs.close()


async def test_system_keyed_call_skips_lookup_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    lookup_calls = 0
    real_lookup = storage.lookup_replay

    async def spy_lookup(*args: Any, **kwargs: Any) -> Outcome | None:
        nonlocal lookup_calls
        lookup_calls += 1
        return await real_lookup(*args, **kwargs)

    monkeypatch.setattr(storage, "lookup_replay", spy_lookup)

    @policy
    async def allow_mutations(step: Mutation) -> Decision:
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, policies=[allow_mutations])
    try:
        assert (await fs.write(path="/sys.txt", content="y", request_key="k-sys", authority=SYSTEM)).success
        assert lookup_calls == 0
    finally:
        await fs.close()


async def test_unpolicied_keyed_call_skips_lookup_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    lookup_calls = 0
    real_lookup = storage.lookup_replay

    async def spy_lookup(*args: Any, **kwargs: Any) -> Outcome | None:
        nonlocal lookup_calls
        lookup_calls += 1
        return await real_lookup(*args, **kwargs)

    monkeypatch.setattr(storage, "lookup_replay", spy_lookup)
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.write(path="/unguarded.txt", content="z", request_key="k-ung", authority=ALICE)).success
        assert lookup_calls == 0
    finally:
        await fs.close()


async def test_a_read_only_mount_still_refuses_before_replay_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    root = InMemoryStorage()
    sub = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root)
    try:
        await fs.add_mount(sub, "/b", authority=SYSTEM)
        assert (await fs.write(path="/b/f.txt", content="v1", request_key="k-ro", authority=ALICE)).success

        policy_calls = 0

        @policy
        async def allow_mutations(step: Mutation) -> Decision:
            nonlocal policy_calls
            policy_calls += 1
            return Decision.allow()

        fs.add_policy(allow_mutations)
        await fs.update_mount("/b", permissions="read", authority=SYSTEM)

        lookup_calls = 0
        real_lookup = sub.lookup_replay

        async def spy_lookup(*args: Any, **kwargs: Any) -> Outcome | None:
            nonlocal lookup_calls
            lookup_calls += 1
            return await real_lookup(*args, **kwargs)

        monkeypatch.setattr(sub, "lookup_replay", spy_lookup)
        refused_ro = await fs.write(path="/b/f.txt", content="v1", request_key="k-ro", authority=ALICE)
        assert refused_ro.success is False
        assert [e.kind for e in refused_ro.errors] == [ErrorKind.read_only]
        assert lookup_calls == 0
        assert policy_calls == 0
    finally:
        await fs.close()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"entries": [Entry(path=Path("/empty.bin"), source="bytes")], "request_key": "k-pre1"},
        {
            "entries": [Entry(path=Path("/a.txt"), content="a"), Entry(path=Path("/b.txt"), content="b")],
            "append": True,
            "request_key": "k-pre2",
        },
    ],
    ids=["bodiless_bytes", "multi_entry_append"],
)
async def test_a_keyed_write_prelude_refusal_reaches_no_policy(kwargs: dict[str, Any]) -> None:
    storage = InMemoryStorage()
    assert (await storage.first_touch()).success
    policy_calls = 0

    @policy
    async def allow_mutations(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, policies=[allow_mutations])
    try:
        statements = recorded(storage)
        res = await fs.write(**kwargs, authority=ALICE)
        assert res.success is False
        assert [e.kind for e in res.errors] == [ErrorKind.invalid]
        assert policy_calls == 0
        assert statements == []
    finally:
        await fs.close()


async def test_replay_lookup_transport_error_returns_backend_unavailable() -> None:
    @policy
    async def allow_mutations(step: Mutation) -> Decision:
        return Decision.allow()

    class BrokenLookupStorage(RecorderStorage):
        def __init__(self) -> None:
            super().__init__(replay=True)

        async def lookup_replay(
            self, call: KeyedStorageCall, *, request_key: str, authority: Authority | None = None
        ) -> Outcome | None:
            raise TransportError("replay socket dropped")

    fs_broken = AsyncVirtualFileSystem(storage=BrokenLookupStorage(), policies=[allow_mutations])
    broken = await fs_broken.write(path="/a.txt", content="x", request_key="k-err", authority=ALICE)
    assert broken.success is False
    assert [e.kind for e in broken.errors] == [ErrorKind.backend_unavailable]
    assert "replay socket dropped" in broken.errors[0].message


async def test_keyed_storage_without_lookup_protocol_falls_through() -> None:
    @policy
    async def allow_mutations(step: Mutation) -> Decision:
        return Decision.allow()

    # A custom replay:keyed storage that does not implement SupportsReplayLookup falls through cleanly.
    class CustomKeyedNoLookup(ReadFamilyStorage):
        def capabilities(self) -> frozenset[Op]:
            return frozenset(
                {
                    "read",
                    "stat",
                    "ls",
                    "tree",
                    "write",
                    "edit",
                    "delete",
                    "restore",
                    "destroy",
                    "mkdir",
                    "move",
                    "copy",
                    "mkedge",
                    "rmedge",
                }
            )

        def traits(self) -> dict[str, str]:
            return {"replay": "keyed"}

        async def write(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("write")

        async def edit(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("edit")

        async def delete(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("delete")

        async def restore(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("restore")

        async def destroy(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("destroy")

        async def mkdir(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("mkdir")

        async def move(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("move")

        async def copy(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("copy")

        async def mkedge(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("mkedge")

        async def rmedge(self, **kwargs: Any) -> Rows[Any]:
            return answer_of("rmedge")

    fs_custom = AsyncVirtualFileSystem(storage=CustomKeyedNoLookup(), policies=[allow_mutations])
    ok = await fs_custom.write(path="/a.txt", content="x", request_key="k-cust", authority=ALICE)
    assert ok.success is True


async def test_routed_keyed_grant_resend_replays_before_policy() -> None:
    policy_calls = 0

    @policy
    async def deny_mutations(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.deny("denied")

    fs_grant = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs_grant.mkdir("/g", authority=SYSTEM)).success
        first = await fs_grant.grant("/g", "bob", "read", request_key="k-g1", authority=ALICE)
        assert first.success is True
        fs_grant.add_policy(deny_mutations)
        replayed = await fs_grant.grant("/g", "bob", "read", request_key="k-g1", authority=ALICE)
        assert replayed.success is True
        assert replayed.grants == first.grants
        assert [e.kind for e in replayed.errors] == [ErrorKind.replayed]
        assert policy_calls == 0
    finally:
        await fs_grant.close()


async def test_routed_keyed_grant_resend_with_changed_args_refuses_before_policy() -> None:
    policy_calls = 0

    @policy
    async def deny_mutations(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.deny("denied")

    fs_grant = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs_grant.mkdir("/g", authority=SYSTEM)).success
        first = await fs_grant.grant("/g", "bob", "read", request_key="k-g1", authority=ALICE)
        assert first.success is True
        fs_grant.add_policy(deny_mutations)
        changed = await fs_grant.grant("/g", "bob", "read_write", request_key="k-g1", authority=ALICE)
        assert changed.success is False
        assert [e.kind for e in changed.errors] == [ErrorKind.invalid]
        assert policy_calls == 0
    finally:
        await fs_grant.close()


async def test_reverse_order_partial_commit_resend_preserves_error_order(tmp_path: FsPath) -> None:
    policy_calls = 0

    @policy
    async def deny_mutations(step: Mutation) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.deny("denied")

    dir_a, dir_b = tmp_path / "rev_a", tmp_path / "rev_b"
    dir_a.mkdir()
    dir_b.mkdir()
    sa, sb = DatabaseStorage(url=_url(dir_a)), DatabaseStorage(url=_url(dir_b))
    fs_rev = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        await fs_rev.add_mount(sa, "/a", authority=SYSTEM)
        await fs_rev.add_mount(sb, "/b", authority=SYSTEM)
        assert (await fs_rev.set_posture("/a", "read", authority=SYSTEM)).success
        entries = [Entry(path=Path("/a/1.txt"), content="one"), Entry(path=Path("/b/1.txt"), content="two")]
        first_batch = await fs_rev.write(entries=entries, request_key="k-rev", authority=ALICE)
        assert first_batch.success is False
        assert [r.path for r in first_batch.rows] == [Path("/b/1.txt")]

        fs_rev.add_policy(deny_mutations)
        # Slot 0 (/a) fails admits, slot 1 (/b) hits replay -> plan order [permission_denied, replayed].
        second_batch = await fs_rev.write(entries=entries, request_key="k-rev", authority=ALICE)
        assert second_batch.success is False
        assert [r.path for r in second_batch.rows] == [Path("/b/1.txt")]
        assert [e.kind for e in second_batch.errors] == [ErrorKind.permission_denied, ErrorKind.replayed]
        assert policy_calls == 0
    finally:
        await fs_rev.close()


# ---------------------------------------------------------------------------
# Trash addresses expose original paths to policies
# ---------------------------------------------------------------------------


async def _seed_deleted_contract(policies: list[Any]) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    assert (await fs.write(path="/contracts/old.md", content="old terms", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/contracts/old.md", authority=SYSTEM)).success
    return fs


async def test_trash_restore_shows_policy_the_original_path() -> None:
    @policy
    async def freeze_mutations(step: Mutation) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts frozen")
        return Decision.allow()

    fs = await _seed_deleted_contract([freeze_mutations])
    try:
        restored = await fs.restore("/.vfs/trash/contracts/old.md", authority=ALICE)
        assert restored.success is False
        assert [e.kind for e in restored.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


async def test_trash_read_shows_policy_the_original_path() -> None:
    @policy
    async def block_reads(step: ReadStep) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts read blocked")
        return Decision.allow()

    fs = await _seed_deleted_contract([block_reads])
    try:
        r_read = await fs.read("/.vfs/trash/contracts/old.md", authority=ALICE)
        assert r_read.success is False and [e.kind for e in r_read.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


async def test_trash_stat_shows_policy_the_original_path() -> None:
    @policy
    async def block_stats(step: StatStep) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts stat blocked")
        return Decision.allow()

    fs = await _seed_deleted_contract([block_stats])
    try:
        r_stat = await fs.stat("/.vfs/trash/contracts/old.md", authority=ALICE)
        assert r_stat.success is False and [e.kind for e in r_stat.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


async def test_trash_destroy_shows_policy_the_original_path() -> None:
    @policy
    async def guard_folder(step: Step) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = await _seed_deleted_contract([guard_folder])
    try:
        destroyed = await fs.destroy("/.vfs/trash/contracts/old.md", authority=ALICE)
        assert destroyed.success is False and [e.kind for e in destroyed.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


@pytest.mark.parametrize("verb", ["read", "stat", "versions", "restore"])
async def test_a_batch_naming_a_trash_address_reaches_the_original_path_which_its_paths_argument_does_not_hold(
    verb: str,
) -> None:
    """A policy guards a folder by ``touches`` or ``reach``: ``paths`` is the caller's argument and nothing more."""
    shown: list[ReadStep | StatStep | VersionsStep | RestoreStep] = []

    @policy
    async def guard_folder(step: ReadStep | StatStep | VersionsStep | RestoreStep) -> Decision:
        shown.append(step)
        return Decision.deny("contracts guarded") if step.touches("/contracts") else Decision.allow()

    trash, original = Path("/.vfs/trash/contracts/old.md"), Path("/contracts/old.md")
    fs = await _seed_deleted_contract([guard_folder])
    try:
        answer = await getattr(fs, verb)(paths=[str(trash)], authority=ALICE)
        assert [e.kind for e in answer.errors] == [ErrorKind.policy_denied]
        (step,) = shown
        assert step.verb == verb
        assert step.touches("/contracts") is True
        assert step.reach == (trash, original)
        assert step.paths == (trash,)
        assert original not in step.paths
    finally:
        await fs.close()


async def _listing(fs: AsyncVirtualFileSystem, verb: str, root: str) -> Rows[Any]:
    """What ``alice`` is answered by the listing verb *verb* scoped to *root*."""
    if verb == "glob":
        return await fs.glob("**/*.md", paths=[root], authority=ALICE)
    return await getattr(fs, verb)(root, authority=ALICE)


_LISTING_VERBS = pytest.mark.parametrize("verb", ["ls", "tree", "glob"])


@_LISTING_VERBS
async def test_bare_trash_root_listing_is_judged_as_the_same_listing_of_the_root(verb: str) -> None:
    @policy
    async def guard_folder(step: Step) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = await _seed_deleted_contract([guard_folder])
    try:
        at_root = await _listing(fs, verb, "/")
        at_trash = await _listing(fs, verb, "/.vfs/trash")
        assert [e.kind for e in at_root.errors] == [ErrorKind.policy_denied]
        assert [e.kind for e in at_trash.errors] == [ErrorKind.policy_denied]
        assert at_trash.rows == ()
    finally:
        await fs.close()


async def test_bare_trash_root_stat_is_judged_as_a_stat_of_the_root() -> None:
    @policy
    async def guard_folder(step: Step) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = await _seed_deleted_contract([guard_folder])
    try:
        assert (await fs.stat("/", authority=ALICE)).success is True
        assert (await fs.stat("/.vfs/trash", authority=ALICE)).success is True
    finally:
        await fs.close()


async def test_retention_destroy_sweep_does_not_match_original_folder_policy() -> None:
    @policy
    async def guard_folder(step: Step) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = await _seed_deleted_contract([guard_folder])
    try:
        sweep = await fs.destroy(authority=ALICE)
        assert sweep.success is True
    finally:
        await fs.close()


@policy
async def _contracts_closed_on_each_mount(step: Step) -> Decision:
    if step.touches("/work/contracts") or step.touches("/work/deep/contracts"):
        return Decision.deny("contracts closed")
    return Decision.allow()


async def _seed_deleted_contracts_on_mounts(*, closed: bool = True) -> AsyncVirtualFileSystem:
    """A router with mounts at ``/work`` and ``/work/deep``, each holding a deleted ``contracts/old.md``.

    While *closed* holds, a policy refuses every step that touches either folder.
    """
    policies = [_contracts_closed_on_each_mount] if closed else []
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    for mount in ("/work", "/work/deep"):
        await fs.add_mount(InMemoryStorage(), mount, authority=SYSTEM)
        assert (await fs.set_posture(mount, "read_write", authority=SYSTEM)).success
        assert (await fs.mkdir(f"{mount}/open", authority=SYSTEM)).success
        written = await fs.write(path=f"{mount}/contracts/old.md", content="SECRET", parents=True, authority=SYSTEM)
        assert written.success
        assert (await fs.delete(f"{mount}/contracts/old.md", authority=SYSTEM)).success
    return fs


_MOUNTS_WITH_TRASH = pytest.mark.parametrize("mount", ["/work", "/work/deep"])


@_MOUNTS_WITH_TRASH
@pytest.mark.parametrize("verb", ["read", "stat", "restore", "destroy"])
async def test_trash_address_on_a_mount_shows_policy_the_original_path(mount: str, verb: str) -> None:
    fs = await _seed_deleted_contracts_on_mounts()
    try:
        answer = await getattr(fs, verb)(f"{mount}/.vfs/trash/contracts/old.md", authority=ALICE)
        assert answer.success is False and [e.kind for e in answer.errors] == [ErrorKind.policy_denied]
        assert answer.rows == ()
    finally:
        await fs.close()


@_MOUNTS_WITH_TRASH
async def test_restore_to_from_a_mounts_trash_shows_policy_the_original_path(mount: str) -> None:
    fs = await _seed_deleted_contracts_on_mounts()
    try:
        source = f"{mount}/.vfs/trash/contracts/old.md"
        moved = await fs.restore(source, to=f"{mount}/open/out.md", authority=ALICE)
        assert moved.success is False and [e.kind for e in moved.errors] == [ErrorKind.policy_denied]
        assert (await fs.stat(f"{mount}/open/out.md", authority=SYSTEM)).success is False
        assert (await fs.read(source, authority=SYSTEM)).success is True
    finally:
        await fs.close()


@_MOUNTS_WITH_TRASH
@_LISTING_VERBS
async def test_bare_trash_root_of_a_mount_is_judged_as_the_mounts_root(verb: str, mount: str) -> None:
    fs = await _seed_deleted_contracts_on_mounts()
    try:
        at_root = await _listing(fs, verb, mount)
        at_trash = await _listing(fs, verb, f"{mount}/.vfs/trash")
        assert [e.kind for e in at_root.errors] == [ErrorKind.policy_denied]
        assert [e.kind for e in at_trash.errors] == [ErrorKind.policy_denied]
        assert at_trash.rows == ()
    finally:
        await fs.close()


@_MOUNTS_WITH_TRASH
async def test_bare_trash_root_stat_on_a_mount_is_judged_as_a_stat_of_the_mounts_root(mount: str) -> None:
    fs = await _seed_deleted_contracts_on_mounts()
    try:
        assert (await fs.stat(mount, authority=ALICE)).success is True
        assert (await fs.stat(f"{mount}/.vfs/trash", authority=ALICE)).success is True
    finally:
        await fs.close()


@_MOUNTS_WITH_TRASH
@_LISTING_VERBS
async def test_bare_trash_root_listing_with_no_policy_lists_the_deleted_file(verb: str, mount: str) -> None:
    fs = await _seed_deleted_contracts_on_mounts(closed=False)
    try:
        listed = await _listing(fs, verb, f"{mount}/.vfs/trash")
        assert listed.success is True
        assert f"{mount}/.vfs/trash/contracts/old.md" in [row.path for row in listed.rows]
    finally:
        await fs.close()


async def test_trash_text_in_a_live_path_no_mount_heads_is_not_a_trash_address() -> None:
    @policy
    async def guard_folder(step: Step) -> Decision:
        if step.touches("/a/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[guard_folder])
    try:
        assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
        live = "/a/.vfs/trash/contracts/x.md"
        assert (await fs.write(path=live, content="plain", parents=True, authority=SYSTEM)).success
        got = await fs.read(live, authority=ALICE)
        assert got.success is True and got.rows[0].content == "plain"
    finally:
        await fs.close()


async def test_a_step_built_after_a_close_reads_trash_addresses_in_the_root_mount() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/work", authority=SYSTEM)
    assert fs._mount_path_of(Path("/work/.vfs/trash/a.md")) == "/work"
    await fs.close()
    assert fs._mount_path_of(Path("/work/.vfs/trash/a.md")) == "/"


async def test_restore_to_is_judged_and_refused_by_policy() -> None:
    @policy
    async def guard_dest(step: Step) -> Decision:
        if step.touches("/archive"):
            return Decision.deny("archive destination guarded")
        return Decision.allow()

    fs = await _seed_deleted_contract([guard_dest])
    try:
        denied = await fs.restore("/.vfs/trash/contracts/old.md", to="/archive/old.md", parents=True, authority=ALICE)
        assert denied.success is False and [e.kind for e in denied.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# The later forms of a verb reach a policy as the caller's own step
# ---------------------------------------------------------------------------


def _recording(seen: list[Step], decision: Decision) -> Any:
    """A policy that records every step it is shown and answers each with *decision*."""

    @policy
    async def record(step: Step) -> Decision:
        seen.append(step)
        return decision

    return record


async def test_a_denied_restore_to_shows_the_callers_step_and_lands_nothing() -> None:
    seen: list[Step] = []
    fs = await _seed_deleted_contract([_recording(seen, Decision.deny("closed"))])
    try:
        denied = await fs.restore("/.vfs/trash/contracts/old.md", to="/archive/old.md", parents=True, authority=ALICE)
        assert denied.success is False and [e.kind for e in denied.errors] == [ErrorKind.policy_denied]
        assert list(denied.rows) == []
        assert [(type(step), step.authority) for step in seen] == [(RestoreStep, ALICE)]
        assert [(step.to, step.parents) for step in seen if isinstance(step, RestoreStep)] == [
            (Path("/archive/old.md"), True)
        ]
        assert set(seen[0].reach) == {
            Path("/.vfs/trash/contracts/old.md"),
            Path("/contracts/old.md"),
            Path("/archive/old.md"),
        }
        assert (await fs.stat("/archive/old.md", authority=SYSTEM)).success is False
        assert (await fs.stat("/archive", authority=SYSTEM)).success is False
        assert (await fs.stat("/.vfs/trash/contracts/old.md", authority=SYSTEM)).success is True
    finally:
        await fs.close()


async def test_an_allowed_restore_to_lands_as_it_does_with_no_policy() -> None:
    seen: list[Step] = []
    fs_plain = await _seed_deleted_contract([])
    fs_guarded = await _seed_deleted_contract([_recording(seen, Decision.allow())])
    try:
        plain, guarded = [
            await fs.restore("/.vfs/trash/contracts/old.md", to="/archive/old.md", parents=True, authority=ALICE)
            for fs in (fs_plain, fs_guarded)
        ]
        assert plain.success is True and [row.path for row in plain.rows] == [Path("/archive/old.md")]
        assert _shape(guarded) == _shape(plain)
        assert [type(step) for step in seen] == [RestoreStep]
        assert [row.content for row in (await fs_guarded.read("/archive/old.md", authority=SYSTEM)).rows] == [
            "old terms"
        ]
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def _seed_occupied_destination(policies: list[Any]) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    assert (await fs.write(path="/d/a.txt", content="a", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/d/z.txt", content="z", authority=SYSTEM)).success
    return fs


_REPLACING: dict[str, tuple[type[MoveStep | CopyStep], Callable[[AsyncVirtualFileSystem], Any]]] = {
    "move_single": (MoveStep, lambda fs: fs.move("/d/a.txt", "/d/z.txt", replace=True, authority=ALICE)),
    "move_batch": (MoveStep, lambda fs: fs.move(moves=[("/d/a.txt", "/d/z.txt")], replace=True, authority=ALICE)),
    "copy_single": (CopyStep, lambda fs: fs.copy("/d/a.txt", "/d/z.txt", replace=True, authority=ALICE)),
    "copy_batch": (CopyStep, lambda fs: fs.copy(copies=[("/d/a.txt", "/d/z.txt")], replace=True, authority=ALICE)),
}


@pytest.mark.parametrize("form", list(_REPLACING))
async def test_a_denied_replace_shows_the_callers_step_and_leaves_both_files(form: str) -> None:
    step_type, call = _REPLACING[form]
    seen: list[Step] = []
    fs = await _seed_occupied_destination([_recording(seen, Decision.deny("closed"))])
    try:
        denied = await call(fs)
        assert denied.success is False and [e.kind for e in denied.errors] == [ErrorKind.policy_denied]
        assert [(type(step), step.authority, step.reach) for step in seen] == [
            (step_type, ALICE, (Path("/d/a.txt"), Path("/d/z.txt")))
        ]
        assert [step.replace for step in seen if isinstance(step, MoveStep | CopyStep)] == [True]
        kept = await fs.read(paths=["/d/a.txt", "/d/z.txt"], authority=SYSTEM)
        assert [row.content for row in kept.rows] == ["a", "z"]
    finally:
        await fs.close()


@pytest.mark.parametrize("form", list(_REPLACING))
async def test_an_allowed_replace_lands_as_it_does_with_no_policy(form: str) -> None:
    step_type, call = _REPLACING[form]
    seen: list[Step] = []
    fs_plain = await _seed_occupied_destination([])
    fs_guarded = await _seed_occupied_destination([_recording(seen, Decision.allow())])
    try:
        plain, guarded = await call(fs_plain), await call(fs_guarded)
        assert plain.success is True
        assert _shape(guarded) == _shape(plain)
        assert [type(step) for step in seen] == [step_type]
        assert [row.content for row in (await fs_guarded.read("/d/z.txt", authority=SYSTEM)).rows] == ["a"]
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def _seed_history(home: FsPath, policies: list[Any]) -> AsyncVirtualFileSystem:
    """A router on one SQLite storage holding ``/d/a.txt`` at three versions and ``/d/b.txt`` at one."""
    home.mkdir()
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=_url(home)), policies=policies)
    for body in ("one", "two", "three"):
        assert (await fs.write(path="/d/a.txt", content=body, parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/d/b.txt", content="b", authority=SYSTEM)).success
    return fs


async def test_a_denied_read_of_a_version_shows_the_callers_step_and_serves_no_body(tmp_path: FsPath) -> None:
    seen: list[Step] = []
    fs = await _seed_history(tmp_path / "guarded", [_recording(seen, Decision.deny("closed"))])
    try:
        denied = await fs.read("/d/a.txt", version=1, authority=ALICE)
        assert denied.success is False and [e.kind for e in denied.errors] == [ErrorKind.policy_denied]
        assert list(denied.rows) == []
        assert [(type(step), step.authority, step.reach) for step in seen] == [(ReadStep, ALICE, (Path("/d/a.txt"),))]
        assert [step.version for step in seen if isinstance(step, ReadStep)] == [1]
    finally:
        await fs.close()


async def test_an_allowed_read_of_a_version_serves_that_version(tmp_path: FsPath) -> None:
    seen: list[Step] = []
    fs = await _seed_history(tmp_path / "guarded", [_recording(seen, Decision.allow())])
    try:
        served = await fs.read("/d/a.txt", version=1, authority=ALICE)
        assert served.success is True and [row.content for row in served.rows] == ["one"]
        assert [step.version for step in seen if isinstance(step, ReadStep)] == [1]
    finally:
        await fs.close()


async def test_a_policy_can_close_old_versions_and_leave_the_newest_open(tmp_path: FsPath) -> None:
    @policy
    async def newest_only(step: ReadStep) -> Decision:
        if step.version is not None:
            return Decision.deny("old versions are closed")
        return Decision.allow()

    fs = await _seed_history(tmp_path / "guarded", [newest_only])
    try:
        newest = await fs.read("/d/a.txt", authority=ALICE)
        old = await fs.read("/d/a.txt", version=2, authority=ALICE)
        assert [row.content for row in newest.rows] == ["three"]
        assert list(old.rows) == [] and [e.kind for e in old.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


_VERSION_LISTINGS: dict[str, tuple[Callable[[AsyncVirtualFileSystem], Any], tuple[Any, ...]]] = {
    "single": (
        lambda fs: fs.versions("/d/a.txt", limit=2, authority=ALICE),
        (Path("/d/a.txt"), None, 2, (Path("/d/a.txt"),)),
    ),
    "batch": (
        lambda fs: fs.versions(paths=["/d/a.txt", "/d/b.txt"], authority=ALICE),
        (None, (Path("/d/a.txt"), Path("/d/b.txt")), None, (Path("/d/a.txt"), Path("/d/b.txt"))),
    ),
}


@pytest.mark.parametrize("form", list(_VERSION_LISTINGS))
async def test_a_denied_versions_shows_the_callers_step_and_lists_nothing(form: str, tmp_path: FsPath) -> None:
    call, shown = _VERSION_LISTINGS[form]
    seen: list[Step] = []
    fs = await _seed_history(tmp_path / "guarded", [_recording(seen, Decision.deny("closed"))])
    try:
        denied = await call(fs)
        assert denied.success is False and [e.kind for e in denied.errors] == [ErrorKind.policy_denied]
        assert list(denied.rows) == [] and denied.next_versions == {}
        assert [(type(step), step.authority) for step in seen] == [(VersionsStep, ALICE)]
        assert [(step.path, step.paths, step.limit, step.reach) for step in seen if isinstance(step, VersionsStep)] == [
            shown
        ]
    finally:
        await fs.close()


@pytest.mark.parametrize("form", list(_VERSION_LISTINGS))
async def test_an_allowed_versions_lists_as_it_does_with_no_policy(form: str, tmp_path: FsPath) -> None:
    call, _ = _VERSION_LISTINGS[form]
    seen: list[Step] = []
    fs_plain = await _seed_history(tmp_path / "plain", [])
    fs_guarded = await _seed_history(tmp_path / "guarded", [_recording(seen, Decision.allow())])
    try:
        plain, guarded = await call(fs_plain), await call(fs_guarded)
        assert plain.success is True and plain.rows
        assert [(row.path, row.version) for row in guarded.rows] == [(row.path, row.version) for row in plain.rows]
        assert set(guarded.next_versions) == set(plain.next_versions)
        assert [(type(step), step.authority) for step in seen] == [(VersionsStep, ALICE)]
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def test_a_versions_page_resumed_by_its_key_shows_the_policy_the_key(tmp_path: FsPath) -> None:
    seen: list[Step] = []
    fs = await _seed_history(tmp_path / "guarded", [_recording(seen, Decision.allow())])
    try:
        first = await fs.versions("/d/a.txt", limit=2, authority=ALICE)
        key = first.next_versions[Path("/d/a.txt")]
        rest = await fs.versions("/d/a.txt", after=key, authority=ALICE)
        assert [row.version for row in first.rows] == [3, 2] and [row.version for row in rest.rows] == [1]
        assert [step.after for step in seen if isinstance(step, VersionsStep)] == [None, key]
    finally:
        await fs.close()


async def test_a_policy_typed_for_versions_is_asked_by_a_listing_and_by_no_read(tmp_path: FsPath) -> None:
    asked: list[Authority] = []

    @policy
    async def history_closed(step: VersionsStep) -> Decision:
        asked.append(step.authority)
        return Decision.deny("history is closed")

    fs = await _seed_history(tmp_path / "guarded", [history_closed])
    try:
        read = await fs.read("/d/a.txt", authority=ALICE)
        by_caller = await fs.versions("/d/a.txt", authority=ALICE)
        by_system = await fs.versions("/d/a.txt", authority=SYSTEM)
        assert read.success is True
        assert [e.kind for e in by_caller.errors] == [ErrorKind.policy_denied]
        assert [row.version for row in by_system.rows] == [3, 2, 1]
        assert asked == [ALICE]
    finally:
        await fs.close()


def _in_mount_refused_beside_cross_mount(fs: AsyncVirtualFileSystem) -> Any:
    return fs.copy(copies=[("/d/a.txt", "/d/new.txt"), ("/d/b.txt", "/m2/d/new.txt")], authority=BOB)


async def test_a_cross_mount_copy_lands_when_the_in_mount_part_of_its_batch_is_refused() -> None:
    seen: list[Step] = []
    fs_plain = await _seed_cross_copy([])
    fs_guarded = await _seed_cross_copy([_recording(seen, Decision.allow())])
    try:
        plain = await _in_mount_refused_beside_cross_mount(fs_plain)
        guarded = await _in_mount_refused_beside_cross_mount(fs_guarded)
        assert [row.path for row in plain.rows] == [Path("/m2/d/new.txt")]
        assert [e.path for e in plain.errors if e.is_fatal] == [Path("/d/new.txt")]
        assert _shape(guarded) == _shape(plain)
        assert [(type(step), step.authority) for step in seen] == [(CopyStep, BOB)]
        assert {Path("/d/b.txt"), Path("/m2/d/new.txt")} <= set(seen[0].reach)
        assert [row.content for row in (await fs_guarded.read("/m2/d/new.txt", authority=SYSTEM)).rows] == ["b"]
    finally:
        await fs_plain.close()
        await fs_guarded.close()


async def test_a_denied_cross_mount_copy_lands_nothing_and_keeps_the_in_mount_refusal() -> None:
    seen: list[Step] = []
    fs = await _seed_cross_copy([_recording(seen, Decision.deny("closed"))])
    try:
        denied = await _in_mount_refused_beside_cross_mount(fs)
        assert denied.success is False and list(denied.rows) == []
        assert sorted(e.kind for e in denied.errors if e.is_fatal) == sorted(
            [ErrorKind.policy_denied, ErrorKind.permission_denied]
        )
        assert [type(step) for step in seen] == [CopyStep]
        assert (await fs.stat("/m2/d/new.txt", authority=SYSTEM)).success is False
    finally:
        await fs.close()


@pytest.mark.parametrize("mount_prefix", ["", "/work"])
async def test_meta_root_path_cannot_bypass_folder_policy_for_trashed_files(mount_prefix: str) -> None:
    @policy
    async def guard_contracts(step: Step) -> Decision:
        if step.touches(f"{mount_prefix}/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[guard_contracts])
    try:
        if mount_prefix:
            await fs.add_mount(InMemoryStorage(), mount_prefix, authority=SYSTEM)
        target = f"{mount_prefix}/contracts/secret.md"
        assert (await fs.write(path=target, content="SECRET_TOKEN", parents=True, authority=SYSTEM)).success
        assert (await fs.delete(path=target, authority=SYSTEM)).success
        meta = f"{mount_prefix}/.vfs"
        r_grep = await fs.grep("SECRET_TOKEN", paths=[meta], globs=("trash/contracts/**",), authority=ALICE)
        r_glob = await fs.glob("trash/contracts/**", paths=[meta], authority=ALICE)
        r_search = await fs.search("SECRET_TOKEN", paths=[meta], authority=ALICE)
        for res in (r_grep, r_glob, r_search):
            assert res.success is False
            assert [e.kind for e in res.errors] == [ErrorKind.policy_denied]
            assert list(res.rows) == []
    finally:
        await fs.close()


async def test_traverse_cannot_bypass_folder_policy_via_fs_or_authored_edges() -> None:
    @policy
    async def guard_contracts(step: Step) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("contracts guarded")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[guard_contracts])
    try:
        assert (await fs.write(path="/public/index.md", content="pub", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/contracts/secret.md", content="sec", parents=True, authority=SYSTEM)).success
        assert (
            await fs.mkedge(
                source="/public/index.md", target="/contracts/secret.md", edge_type="cites", authority=SYSTEM
            )
        ).success
        r_fs_root = await fs.traverse("outbound", "/", edge_types=("fs",), depth=None, authority=ALICE)
        r_authored = await fs.traverse("outbound", "/public/index.md", depth=None, authority=ALICE)
        for res in (r_fs_root, r_authored):
            assert res.success is False
            assert [e.kind for e in res.errors] == [ErrorKind.policy_denied]
            assert list(res.nodes) == []
        r_public_fs = await fs.traverse("outbound", "/public", edge_types=("fs",), depth=None, authority=ALICE)
        assert r_public_fs.success is True
        assert {node.path for node in r_public_fs.nodes} == {Path("/public"), Path("/public/index.md")}
    finally:
        await fs.close()
