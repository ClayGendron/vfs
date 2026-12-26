"""Tests for the unified ``/trash`` view and meta-root refusal at every face.

Every assertion goes through ``AsyncVirtualFileSystem`` (and sessions).
Storage-seam tests stay in ``tests/storage/``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from tests.support.base_doubles import NO_TOOLS, CannedStorage
from tests.support.kernel_store import START, SteppedClock
from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, InMemoryStorage, Principal, Step, policy
from vfs.cursor import Cursor, _past_mount
from vfs.models import EntryRow, VersionRow
from vfs.paths import Path, is_face_trash_path
from vfs.results import ErrorKind, Grant, Grants, Rows, Versions, classified, refused
from vfs.results.kinds import TARGET_KEY

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANON = Authority.anonymous()


async def _make_three_mount_trash_fs() -> tuple[
    AsyncVirtualFileSystem, InMemoryStorage, InMemoryStorage, InMemoryStorage
]:
    """Return a root with mounts at ``/data`` and ``/top/inner``, and one deleted tree in each."""
    root_storage = InMemoryStorage()
    data_storage = InMemoryStorage()
    inner_storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root_storage)
    await fs.add_mount(data_storage, "/data", authority=SYSTEM)
    await fs.add_mount(inner_storage, "/top/inner", parents=True, authority=SYSTEM)

    assert (await fs.write(path="/docs/a.md", content="alpha needle", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/data/c.md", content="charlie needle", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/data/deep/d.md", content="delta needle", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/top/inner/x.md", content="xray needle", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/live.md", content="live only", authority=SYSTEM)).success

    assert (await fs.delete("/docs/a.md", authority=SYSTEM)).success
    assert (await fs.delete("/data/c.md", authority=SYSTEM)).success
    assert (await fs.delete("/data/deep/d.md", authority=SYSTEM)).success
    assert (await fs.delete("/top/inner/x.md", authority=SYSTEM)).success
    return fs, root_storage, data_storage, inner_storage


async def test_trash_ls_stat_read_tree_and_statement_count() -> None:
    """Mutant: ask other mounts on ls /trash or leak seam addresses in paths/keys/errors."""
    fs, root_storage, data_storage, inner_storage = await _make_three_mount_trash_fs()

    root_stmts = recorded(root_storage)
    data_stmts = recorded(data_storage)
    inner_stmts = recorded(inner_storage)

    # Warm storage-side reference count for direct ls /.vfs/trash on root_storage.
    root_stmts.clear()
    direct = await root_storage.ls(path=Path("/.vfs/trash"), authority=SYSTEM)
    assert direct.success
    direct_count = len(root_stmts.verbs())

    root_stmts.clear()
    data_stmts.clear()
    inner_stmts.clear()
    head = await fs.ls("/trash", authority=SYSTEM)
    assert head.success
    assert head.paths == ("/trash/data", "/trash/docs/a.md", "/trash/top")
    assert len(root_stmts.verbs()) == direct_count
    assert data_stmts == []
    assert inner_stmts == []

    # Listing a mount's head asks that mount alone.
    root_stmts.clear()
    data_stmts.clear()
    inner_stmts.clear()
    data_ls = await fs.ls("/trash/data", authority=SYSTEM)
    assert data_ls.success
    assert data_ls.paths == ("/trash/data/c.md", "/trash/data/deep/d.md")
    assert root_stmts == []
    assert inner_stmts == []

    # Listing a road directory above a deeper mount shows the deeper mount's head.
    top_ls = await fs.ls("/trash/top", authority=SYSTEM)
    assert top_ls.success
    assert top_ls.paths == ("/trash/top/inner",)

    # stat and read at face trash addresses.
    st = await fs.stat("/trash/data/c.md", authority=SYSTEM)
    assert st.success and st.one().path == Path("/trash/data/c.md") and st.one().kind == "file"
    rd = await fs.read("/trash/data/c.md", authority=SYSTEM)
    assert rd.success and rd.one().path == Path("/trash/data/c.md") and rd.one().content == "charlie needle"

    # Missing trash entry reports the face address.
    miss = await fs.stat("/trash/data/missing.md", authority=SYSTEM)
    assert miss.success is False
    assert [(e.kind, e.path) for e in miss.errors] == [(ErrorKind.not_found, Path("/trash/data/missing.md"))]

    # tree /trash drained at limit=1 equals the whole listing in path order, every path and key naming /trash.
    whole = await fs.tree("/trash", authority=SYSTEM)
    assert whole.success
    assert "/trash/docs/a.md" in whole.paths
    assert "/trash/data/c.md" in whole.paths
    assert "/trash/data/deep/d.md" in whole.paths
    assert "/trash/top/inner/x.md" in whole.paths
    assert all(str(p).startswith("/trash/") for p in whole.paths)

    drained: list[Path] = []
    after: str | None = None
    while True:
        page = await fs.tree("/trash", after=after, limit=1, authority=SYSTEM)
        assert page.success
        drained.extend(page.paths)
        if page.next_after is None:
            break
        assert str(page.next_after).startswith("/trash/")
        after = str(page.next_after)
    assert tuple(drained) == tuple(sorted(whole.paths))
    await fs.close()


async def test_trash_scoped_and_unscoped_glob_grep_and_search() -> None:
    """Mutant: omit trash fanout across mounts or leak deleted rows to unscoped pattern verbs."""
    fs, _root, _data, _inner = await _make_three_mount_trash_fs()

    all_md = await fs.glob("**/*.md", paths=("/trash",), authority=SYSTEM)
    assert all_md.success
    assert set(all_md.paths) == {
        "/trash/data/c.md",
        "/trash/data/deep/d.md",
        "/trash/docs/a.md",
        "/trash/top/inner/x.md",
    }

    data_md = await fs.glob("**/*.md", paths=("/trash/data",), authority=SYSTEM)
    assert data_md.success
    assert data_md.paths == ("/trash/data/c.md", "/trash/data/deep/d.md")

    grepped = await fs.grep("needle", paths=("/trash",), authority=SYSTEM)
    assert grepped.success
    assert set(grepped.paths) == {
        "/trash/data/c.md",
        "/trash/data/deep/d.md",
        "/trash/docs/a.md",
        "/trash/top/inner/x.md",
    }

    searched = await fs.search("needle", paths=("/trash",), authority=SYSTEM)
    assert searched.success
    assert all(str(p).startswith("/trash/") for p in searched.paths)
    assert "/trash/data/c.md" in searched.paths
    assert "/trash/docs/a.md" in searched.paths

    # Unscoped pattern verbs answer no deleted row.
    assert (await fs.glob("**/*.md", authority=SYSTEM)).paths == ("/live.md",)
    assert (await fs.grep("needle", globs_not=NO_TOOLS, authority=SYSTEM)).paths == ()
    assert (await fs.search("needle", globs_not=NO_TOOLS, authority=SYSTEM)).paths == ()
    await fs.close()


async def test_trash_restore_and_destroy_single_mount_and_root_default() -> None:
    """Mutant: cross mounts on restore or let /trash/data destroy reap kernel records."""
    root_storage = InMemoryStorage(trash_days=0)
    data_storage = InMemoryStorage(trash_days=0)
    fs = AsyncVirtualFileSystem(
        storage=root_storage,
        log=False,
        session_lifetime=timedelta(days=1),
    )
    clock = SteppedClock(START)
    fs._kernel_store.clock = clock
    await fs.add_mount(data_storage, "/data", authority=SYSTEM)
    assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/data/c.md", content="c", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/data/old.md", content="old", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/docs/a.md", authority=SYSTEM)).success
    assert (await fs.delete("/data/c.md", authority=SYSTEM)).success
    assert (await fs.delete("/data/old.md", authority=SYSTEM)).success

    # Open a session at START so only the root's destroy() reaps expired kernel records.
    await fs.session("aged", authority=ANN)
    assert [s.id for s in (await fs.sessions(authority=SYSTEM)).rows] == ["aged"]

    # Cross-mount restore to= is refused with cross_mount.
    cross = await fs.restore("/trash/data/c.md", to="/restored.md", authority=SYSTEM)
    assert cross.success is False
    assert [e.kind for e in cross.errors] == [ErrorKind.cross_mount]

    # restore brings back /data/c.md.
    restored = await fs.restore("/trash/data/c.md", authority=SYSTEM)
    assert restored.success and restored.paths == ("/data/c.md",)
    assert (await fs.read("/data/c.md", authority=SYSTEM)).one().content == "c"

    # destroy /trash/data/old.md destroys that single row.
    destroyed_one = await fs.destroy("/trash/data/old.md", authority=SYSTEM)
    assert destroyed_one.success and destroyed_one.paths == ("/trash/data/old.md",)
    assert (await fs.stat("/trash/data/old.md", authority=SYSTEM)).success is False

    # Advance kernel store clock past session_lifetime so only root's destroy() reaps the expired session.
    clock.step(5 * 86400)

    # destroy /trash/data runs /data's retention pass alone and leaves kernel records standing.
    assert (await fs.delete("/data/c.md", authority=SYSTEM)).success
    data_pass = await fs.destroy("/trash/data", authority=SYSTEM)
    assert data_pass.success
    assert (await fs.stat("/trash/docs/a.md", authority=SYSTEM)).success
    assert [s.id for s in (await fs.sessions(authority=SYSTEM)).rows] == ["aged"]

    # Default destroy() runs the root's retention pass and removes expired kernel records.
    root_pass = await fs.destroy(authority=SYSTEM)
    assert root_pass.success
    assert (await fs.sessions(authority=SYSTEM)).rows == ()
    await fs.close()


async def test_deleted_outer_row_beneath_mount_is_hidden_until_unmounted() -> None:
    """Mutant: leak outer deleted rows while a mount covers the path, or lose them on unmount."""
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/data/old.md", content="outer", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/data/old.md", authority=SYSTEM)).success

    mounted = InMemoryStorage()
    await fs.add_mount(mounted, "/data", authority=SYSTEM)
    assert (await fs.write(path="/data/inner.md", content="inner", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/data/inner.md", authority=SYSTEM)).success

    assert (await fs.ls("/trash/data", authority=SYSTEM)).paths == ("/trash/data/inner.md",)
    assert (await fs.stat("/trash/data/old.md", authority=SYSTEM)).success is False

    await fs.remove_mount("/data", authority=SYSTEM)
    found = await fs.stat("/trash/data/old.md", authority=SYSTEM)
    assert found.success and found.one().path == Path("/trash/data/old.md")
    await fs.close()


async def test_meta_root_and_old_trash_address_are_refused_at_every_face_with_zero_statements() -> None:
    """Mutant: let /.vfs or /data/.vfs pass any verb, or omit the face trash address in the refusal."""
    root_storage = InMemoryStorage()
    data_storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root_storage)
    await fs.add_mount(data_storage, "/data", authority=SYSTEM)
    assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/data/c.md", content="c", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/docs/a.md", authority=SYSTEM)).success
    assert (await fs.delete("/data/c.md", authority=SYSTEM)).success

    root_stmts = recorded(root_storage)
    data_stmts = recorded(data_storage)

    cases: list[tuple[str, str | None]] = [
        ("/.vfs", None),
        ("/.vfs/trash", "/trash"),
        ("/.vfs/trash/docs/a.md", "/trash/docs/a.md"),
        ("/data/.vfs", None),
        ("/data/.vfs/trash", "/trash/data"),
        ("/data/.vfs/trash/c.md", "/trash/data/c.md"),
    ]
    for target, expected_face in cases:
        verbs: list[Any] = [
            fs.stat(target, authority=SYSTEM),
            fs.ls(target, authority=SYSTEM),
            fs.read(target, authority=SYSTEM),
            fs.glob("*", paths=(target,), authority=SYSTEM),
            fs.write(path=target, content="nope", authority=SYSTEM),
            fs.restore(target, authority=SYSTEM),
            fs.destroy(target, authority=SYSTEM),
            fs.grants(target, authority=SYSTEM),
        ]
        for coro in verbs:
            res = await coro
            assert res.success is False, f"{target} unexpectedly succeeded"
            assert [e.kind for e in res.errors] == [ErrorKind.invalid], f"{target}: {res.errors}"
            if expected_face is not None:
                assert expected_face in (res.error_message or ""), f"{target}: {res.error_message}"
                assert "/trash" in (res.error_message or "")

    assert root_stmts == []
    assert data_stmts == []

    # .vfs inside an ordinary directory (not a mount root) remains lawful.
    ordinary = await fs.write(path="/docs/.vfs/x.md", content="ok", parents=True, authority=SYSTEM)
    assert ordinary.success
    assert (await fs.read("/docs/.vfs/x.md", authority=SYSTEM)).one().content == "ok"
    await fs.close()


async def test_grant_verbs_at_trash_tmp_refuse_with_zero_statements() -> None:
    """Mutant: read face address in beneath_tmp instead of seam address, and grants reach /tmp."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    s = await fs.session("c", authority=ANN)
    # Warm the one-time shadowed probe before counting statements.
    assert (await fs.stat("/", authority=SYSTEM)).success

    stmts = recorded(storage)
    for target in ("/trash/tmp/ann/c", "/trash/tmp"):
        for res in (
            await fs.grant(target, "bob", "read", authority=SYSTEM),
            await fs.revoke(target, "bob", authority=SYSTEM),
            await fs.set_posture(target, "read", authority=SYSTEM),
            await fs.grants(target, authority=SYSTEM),
            await s.grant(target, "bob", "read"),
            await s.revoke(target, "bob"),
            await s.set_posture(target, "read"),
            await s.grants(target),
        ):
            assert res.success is False
            assert [e.kind for e in res.errors] == [ErrorKind.invalid]
            assert "no right is stored at or beneath /tmp" in (res.error_message or "")
    assert stmts == []
    await fs.close()


async def test_session_refusal_beneath_trash_tmp_carries_folder_hint_at_face_address() -> None:
    """Mutant: map seam trash to face before with_folder_hint, and the session folder hint vanishes."""
    fs = AsyncVirtualFileSystem()
    other = await fs.session("other", authority=ANN)
    assert (await other.write(path="/tmp/ann/other/a.txt", content="secret", parents=True)).success
    assert (await other.delete("/tmp/ann/other/a.txt")).success

    current = await fs.session("c", authority=ANN)
    refused_read = await current.read("/trash/tmp/ann/other/a.txt")
    assert refused_read.success is False
    [err] = refused_read.errors
    assert err.kind is ErrorKind.not_found
    assert err.path == Path("/trash/tmp")
    assert (err.data or {}).get(TARGET_KEY) == "/trash/tmp/ann/other/a.txt"
    assert err.message.endswith("the temporary directory of this session is /tmp/ann/c")
    assert (err.data or {}).get("temp_path") == "/tmp/ann/c"
    await fs.close()


async def test_overlong_face_trash_paths_and_cursor_keys_are_refused_without_seam_leaks() -> None:
    """Mutant: omit seam-length guard on /trash/<1014-byte> or after=, and Path() raises ValueError."""
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    # 1,015-byte stored path: /trash/<stored> is 1,021 bytes (<=1,024), while /.vfs/trash/<stored> is 1,026 (>1,024).
    overlong_stored = "/" + "/".join(["a" * 200] * 5) + "/" + "b" * 9
    assert len(overlong_stored.encode()) == 1015
    overlong_face = f"/trash{overlong_stored}"

    for res in (
        await fs.stat(overlong_face, authority=SYSTEM),
        await fs.restore(overlong_face, authority=SYSTEM),
        await fs.ls("/trash", after=overlong_face, authority=SYSTEM),
        await fs.ls("/trash", after="/.vfs/trash/a", authority=SYSTEM),
        await fs.glob("*", paths=("/trash",), after=overlong_face, authority=SYSTEM),
        await fs.glob("*", paths=("/trash",), after="/.vfs/trash/a", authority=SYSTEM),
    ):
        assert res.success is False
        assert [e.kind for e in res.errors] == [ErrorKind.invalid], res

    # A gate refusal at a mount's trash head says the view refusal at the face address, never /.vfs/trash.
    head_refusal = await fs.restore("/trash/data", authority=SYSTEM)
    assert head_refusal.errors[0].kind is ErrorKind.invalid
    assert head_refusal.errors[0].path == "/trash/data"
    assert "Cannot write beneath '/trash': vfs serves what is there" in head_refusal.errors[0].message
    assert "/.vfs/trash" not in head_refusal.errors[0].message

    edge_refusal = await fs.mkedge(
        source="/trash/data/c.md", target="/data/live.md", edge_type="cites", authority=SYSTEM
    )
    assert edge_refusal.errors[0].kind is ErrorKind.invalid
    assert "/trash" in edge_refusal.errors[0].message
    assert "/.vfs/trash" not in edge_refusal.errors[0].message
    await fs.close()

    # Closed kernel with an after key still refuses as closed without crashing in _meta_root_refusal.
    closed_glob = await fs.glob("*", after="/a", authority=SYSTEM)
    assert closed_glob.success is False
    assert [e.kind for e in closed_glob.errors] == [ErrorKind.backend_unavailable]


async def test_trash_listing_edge_cases_and_failure_recovery() -> None:
    """Mutant: break foreign cursor keys, root not_found recovery, fatal fallback path, or max_depth pruning."""
    # Cursor refusal contract: glob takes any key; ls under /trash rejects non-/trash cursor keys.
    assert Cursor("glob", Path("/a"), 1).refusal(Path("/"), Path("/")) is None

    fs = AsyncVirtualFileSystem()
    data = InMemoryStorage()
    await fs.add_mount(data, "/data", authority=SYSTEM)
    foreign = await fs.ls("/trash", after="/plain.txt", authority=SYSTEM)
    assert foreign.success is False
    assert [e.kind for e in foreign.errors] == [ErrorKind.invalid]
    await fs.close()

    data_dir = Rows[EntryRow](ops=("stat",), rows=(EntryRow(path=Path("/data"), kind="directory"),))

    # Root missing its own /.vfs/trash still recovers so deeper mounts appear under tree("/trash").
    missing_root = CannedStorage(
        answers={"stat": data_dir, "tree": refused("tree", classified(ErrorKind.not_found, Path("/.vfs/trash")))}
    )
    fs_miss = AsyncVirtualFileSystem(storage=missing_root)
    sub = InMemoryStorage()
    await fs_miss.add_mount(sub, "/data", authority=SYSTEM)
    assert (await fs_miss.write(path="/data/x.md", content="x", authority=SYSTEM)).success
    assert (await fs_miss.delete("/data/x.md", authority=SYSTEM)).success
    recovered = await fs_miss.tree("/trash", authority=SYSTEM)
    assert recovered.success is True
    assert [str(r.path) for r in recovered.rows] == ["/trash/data", "/trash/data/x.md"]
    await fs_miss.close()

    # Fatal root failure propagates for both ls("/trash") and tree("/trash").
    bad_ls = refused("ls", classified(ErrorKind.backend_unavailable))
    bad_tree = refused("tree", classified(ErrorKind.backend_unavailable))
    broken_root = CannedStorage(answers={"stat": data_dir, "tree": bad_tree})
    fs_broken = AsyncVirtualFileSystem(storage=broken_root)
    await fs_broken.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    broken_root.answers["ls"] = bad_ls
    assert (await fs_broken.ls("/trash", authority=SYSTEM)).errors[0].kind is ErrorKind.backend_unavailable
    assert (await fs_broken.tree("/trash", authority=SYSTEM)).errors[0].kind is ErrorKind.backend_unavailable
    await fs_broken.close()

    # Roads beyond max_depth are pruned; descending into a failing mount with path=None falls back to /trash/<mount>.
    fs_deep = AsyncVirtualFileSystem()
    failing_mount = CannedStorage(answers={"tree": refused("tree", classified(ErrorKind.backend_unavailable))})
    await fs_deep.add_mount(failing_mount, "/data", authority=SYSTEM)
    await fs_deep.add_mount(InMemoryStorage(), "/a/b/c", parents=True, authority=SYSTEM)
    shallow = await fs_deep.tree("/trash", max_depth=1, authority=SYSTEM)
    assert shallow.success is True
    assert [str(r.path) for r in shallow.rows] == ["/trash/a", "/trash/data"]
    deeper = await fs_deep.tree("/trash", max_depth=2, authority=SYSTEM)
    assert any(e.kind is ErrorKind.backend_unavailable and e.path == Path("/trash/data") for e in deeper.errors)

    # locate(exists=True) on /trash/<mount> probes seam trash; move/copy refuse /.vfs on either endpoint.
    loc = await fs_deep.locate("/trash/a/b/c", exists=True, authority=SYSTEM)
    assert loc.path == "/trash/a/b/c" and loc.mount == "/a/b/c" and loc.storage_path == "/.vfs/trash"
    assert (await fs_deep.copy("/.vfs/trash/a", "/b", authority=SYSTEM)).errors[0].kind is ErrorKind.invalid
    assert (await fs_deep.copy("/a", "/.vfs/trash/b", authority=SYSTEM)).errors[0].kind is ErrorKind.invalid
    await fs_deep.close()


async def test_meta_patterns_and_wildcard_residuals_cannot_bypass_refusal_or_trash_policy() -> None:
    """Mutant: skip meta-pattern check or live residual strip, and /.vfs or /trash policy is bypassed."""
    fs, root_storage, data_storage, _inner = await _make_three_mount_trash_fs()
    # Store internal seam rows under /.vfs/state and a lawful ordinary directory /docs/.vfs/ok.txt.
    assert (
        await root_storage.write(
            entries=[Entry(path=Path("/.vfs/state/secret.txt"), content="root_internal_secret")],
            parents=True,
            authority=SYSTEM,
        )
    ).success
    assert (
        await data_storage.write(
            entries=[Entry(path=Path("/.vfs/state/secret.txt"), content="data_internal_secret")],
            parents=True,
            authority=SYSTEM,
        )
    ).success
    assert (await fs.write(path="/docs/.vfs/ok.txt", content="lawful_dot_vfs", parents=True, authority=SYSTEM)).success

    @policy
    async def block_trash(step: Step) -> Decision:
        return Decision.deny("no trash") if step.touches("/trash") else Decision.allow()

    fs.add_policy(block_trash)
    assert (await fs.stat("/bin", authority=SYSTEM)).success

    root_stmts = recorded(root_storage)
    data_stmts = recorded(data_storage)

    # Explicit /.vfs or /data/.vfs patterns (including braces, relative under mount, and globs_not) refuse with 0 SQL.
    for call in (
        fs.glob("/.vfs/trash/**", authority=ANN),
        fs.glob(".vfs/trash/**", authority=ANN),
        fs.glob("/data/.vfs/trash/**", authority=ANN),
        fs.glob("/{.vfs,x}/trash/**", authority=ANN),
        fs.glob(".vfs/trash/**", paths=("/data",), authority=ANN),
        fs.glob("/.vfs/state/**", authority=ANN),
        fs.glob("/data/.vfs/state/**", authority=ANN),
        fs.glob(".vfs/state/**", paths=("/data",), authority=ANN),
        fs.glob("*.md", globs_not=("/.vfs/trash/**",), authority=ANN),
        fs.grep("needle", globs=("/.vfs/trash/**",), authority=ANN),
        fs.grep("needle", paths=("/data",), globs=(".vfs/trash/**",), authority=ANN),
        fs.grep("internal_secret", globs=("/.vfs/state/**",), authority=ANN),
        fs.grep("internal_secret", paths=("/data",), globs=(".vfs/state/**",), authority=ANN),
        fs.search("needle", globs=("/data/.vfs/trash/**",), authority=ANN),
        fs.search("internal_secret", paths=("/data",), globs=(".vfs/state/**",), authority=ANN),
    ):
        root_stmts.clear()
        data_stmts.clear()
        res = await call
        assert res.success is False and [e.kind for e in res.errors] == [ErrorKind.invalid], res
        assert len(root_stmts.verbs()) == 0 and len(data_stmts.verbs()) == 0

    # Wildcard residuals like /*/.vfs/** match lawful /docs/.vfs/ok.txt but never open /data/.vfs or /data/.vfs/trash.
    assert (await fs.glob("/*/.vfs/**", authority=SYSTEM)).paths == ("/docs/.vfs/ok.txt",)
    assert (await fs.glob("/*/.vfs/trash/**", authority=ANN)).paths == ()
    assert (await fs.grep("internal_secret", globs=("/*/.vfs/**",), authority=SYSTEM)).paths == ()
    assert (await fs.grep("lawful_dot_vfs", globs=("/*/.vfs/**",), authority=SYSTEM)).paths == ("/docs/.vfs/ok.txt",)
    await fs.close()


async def test_submount_overlong_deleted_rows_never_raise_and_lawful_1013_works() -> None:
    """Mutant: rebase /.vfs/trash onto mount or exceed 1,013 global bytes, and verbs crash with ValueError."""
    # Pre-populate a storage with a lawful 1,008-byte local deleted file (global /data/<1008> = 1,013 <= 1,013)
    # and a 1,012-byte local deleted file (global /data/<1012> = 1,017 > 1,013) sorting after it.
    sub = InMemoryStorage()
    ok_local = Path("/" + "/".join(["a" * 200] * 5) + "/ok")
    over_local = Path("/" + "/".join(["z" * 200] * 5) + "/x12345")
    assert len(over_local.encode()) == 1012 and len(ok_local.encode()) == 1008
    assert (
        await sub.write(
            entries=[Entry(path=ok_local, content="ok"), Entry(path=over_local, content="over")],
            parents=True,
            authority=SYSTEM,
        )
    ).success
    assert (await sub.delete(paths=[ok_local, over_local], authority=SYSTEM)).success

    fs = AsyncVirtualFileSystem()
    await fs.add_mount(sub, "/data", authority=SYSTEM)

    # Lawful 1,013-byte global stored path (/trash/data/<1008> = 1,019 bytes) works end-to-end.
    ok_face = f"/trash/data{ok_local}"
    assert (await fs.stat(ok_face, authority=SYSTEM)).paths == (Path(ok_face),)
    assert (await fs.read(ok_face, authority=SYSTEM)).one().content == "ok"

    # Overlong 1,017-byte global deleted row surfaces as unaddressable warning and never crashes paging drains.
    listed = await fs.ls("/trash/data", authority=SYSTEM)
    assert listed.paths == (Path(ok_face),)
    assert any(e.kind is ErrorKind.unaddressable for e in listed.errors)

    for op in ("tree", "glob"):
        seen: list[Path] = []
        warnings: list[str] = []
        after: str | None = None
        while True:
            page = (
                await fs.tree("/trash", after=after, limit=1, authority=SYSTEM)
                if op == "tree"
                else await fs.glob("**", paths=("/trash",), after=after, limit=1, authority=SYSTEM)
            )
            seen.extend(page.paths)
            warnings.extend(e.kind for e in page.errors)
            if page.next_after is None:
                break
            after = str(page.next_after)
        assert Path(ok_face) in seen and f"/trash/data{over_local}" not in seen
        assert ErrorKind.unaddressable in warnings

    # Direct calls with crafted >1,013-stored-byte submount face trash paths refuse cleanly (never ValueError).
    over_face = f"/trash/data{over_local}"
    for res in (
        await fs.stat(over_face, authority=SYSTEM),
        await fs.read(over_face, authority=SYSTEM),
        await fs.ls("/trash", after=over_face, authority=SYSTEM),
        await fs.tree("/trash", after=over_face, authority=SYSTEM),
        await fs.glob("**", paths=("/trash",), after=over_face, authority=SYSTEM),
    ):
        assert res.success is False and [e.kind for e in res.errors] == [ErrorKind.invalid], res
    await fs.close()


async def test_grants_traverse_copy_locate_cli_and_grep_file_root_contracts() -> None:
    """Mutant: leak /.vfs/trash via grants/open_mounts/copy, accept traverse/locate/cli /.vfs, or mis-filter grep."""
    fs, root_storage, data_storage, _inner = await _make_three_mount_trash_fs()
    root_stmts = recorded(root_storage)
    data_stmts = recorded(data_storage)

    # S-H2 / C-H3: grant verbs beneath /trash refuse with 0 SQL and point to the live path.
    for target, expected_live in (
        ("/trash", "/"),
        ("/trash/docs/a.md", "/docs/a.md"),
        ("/trash/data", "/data"),
        ("/trash/data/c.md", "/data/c.md"),
    ):
        root_stmts.clear()
        data_stmts.clear()
        for res in (
            await fs.grant(target, "ann", "read", authority=SYSTEM),
            await fs.revoke(target, "ann", authority=SYSTEM),
            await fs.set_posture(target, "read", authority=SYSTEM),
            await fs.grants(target, authority=SYSTEM),
        ):
            assert res.success is False and [e.kind for e in res.errors] == [ErrorKind.invalid]
            assert expected_live in res.errors[0].message and "/.vfs" not in res.errors[0].message
        assert len(root_stmts.verbs()) == 0 and len(data_stmts.verbs()) == 0

    # Defense in depth: Grants.with_mount/without_mount and open_mounts() rebase seam /.vfs/trash prefixes cleanly.
    root_seam_grant = Grants(
        ops=("grants",), grants=(Grant(path_prefix="/.vfs/trash/docs/a.md", principal_id="ann", level="read"),)
    )
    assert root_seam_grant.with_mount("/").grants == (
        Grant(path_prefix="/trash/docs/a.md", principal_id="ann", level="read"),
    )
    assert root_seam_grant.with_mount("/").without_mount("/") == root_seam_grant
    assert root_seam_grant.with_mount("/data").grants == (
        Grant(path_prefix="/trash/data/docs/a.md", principal_id="ann", level="read"),
    )
    assert root_seam_grant.with_mount("/data").without_mount("/data") == root_seam_grant
    opened = await data_storage.set_posture(path=Path("/.vfs/trash/c.md"), posture="read_write", authority=SYSTEM)
    assert opened.success
    open_postures = [p for m in await fs.open_mounts() for p, _lvl in m.postures]
    assert "/trash/data/c.md" in open_postures and all("/.vfs" not in p for p in open_postures)

    # S-H3: grep and search on a trashed file root judge globs/globs_not in live coordinates.
    assert (
        await fs.grep(
            "needle", paths=("/trash/data/c.md",), globs=("*.md",), globs_not=("data/*.md",), authority=SYSTEM
        )
    ).paths == ()
    assert (await fs.grep("needle", paths=("/trash/docs/a.md",), globs=("docs/*.md",), authority=SYSTEM)).paths == (
        Path("/trash/docs/a.md"),
    )
    assert (
        await fs.search(
            "needle", paths=("/trash/data/c.md",), globs=("*.md",), globs_not=("data/*.md",), authority=SYSTEM
        )
    ).paths == ()

    # glob judges a trash root's own row at its live path too: in and out by that path, and the head by its name.
    for root, drop, keep in (("/trash/data/c.md", "/data/**", "/trash/**"), ("/trash/docs/a.md", "docs/*", "x/*.md")):
        gone = await fs.glob("*.md", paths=(root,), globs_not=(drop,), authority=SYSTEM)
        assert gone.success and gone.paths == ()
        kept = await fs.glob("*.md", paths=(root,), globs_not=(keep,), authority=SYSTEM)
        assert kept.success and kept.paths == (Path(root),)
    assert "/trash" in (await fs.glob("trash", paths=("/trash",), authority=SYSTEM)).paths

    # S-H4: cross-mount copy from /trash/<mount>/... refuses with '/trash', never '/.vfs/trash'.
    cross_copy = await fs.copy("/trash/data/c.md", "/copied.md", authority=SYSTEM)
    assert cross_copy.success is False and cross_copy.errors[0].kind is ErrorKind.invalid
    assert "/trash" in cross_copy.errors[0].message and "/.vfs/trash" not in cross_copy.errors[0].message

    # S-M2: traverse on /trash (single and batch) refuses invalid with 0 SQL.
    root_stmts.clear()
    data_stmts.clear()
    for trav in (
        await fs.traverse("outbound", "/trash/data/c.md", authority=SYSTEM),
        await fs.traverse("outbound", paths=["/trash/data/c.md", "/live.md"], authority=SYSTEM),
    ):
        assert trav.success is False and [e.kind for e in trav.errors] == [ErrorKind.invalid]
        assert "/trash" in trav.errors[0].message and "/.vfs" not in trav.errors[0].message
    assert len(root_stmts.verbs()) == 0 and len(data_stmts.verbs()) == 0

    # S-M4 / C-M2: locate refuses /.vfs and /data/.vfs/... with ValueError and 0 SQL.
    root_stmts.clear()
    data_stmts.clear()
    for bad_loc in ("/.vfs", "/.vfs/trash", "/.vfs/trash/docs/a.md", "/data/.vfs/trash/c.md"):
        with pytest.raises(ValueError, match=r"trash|meta root"):
            await fs.locate(bad_loc, exists=True, authority=SYSTEM)
    assert len(root_stmts.verbs()) == 0 and len(data_stmts.verbs()) == 0

    # S-L2: cli and session cli refuse /.vfs cwd.
    cli_refused = await fs.cli("pwd", cwd="/.vfs/trash", authority=ANN)
    assert cli_refused.success is False and cli_refused.errors[0].kind is ErrorKind.invalid
    assert "/trash" in cli_refused.errors[0].message
    session = await fs.session("s1", authority=ANN)
    sess_cli_refused = await session.cli("pwd", cwd="/data/.vfs/trash")
    assert sess_cli_refused.success is False and sess_cli_refused.errors[0].kind is ErrorKind.invalid

    # S-M3 / C-M1: Rows and Versions with_mount("/").without_mount("/") round-trip cleanly on root trash.
    row_env = Rows[EntryRow](
        ops=("ls",),
        rows=(EntryRow(path=Path("/.vfs/trash/a.md"), kind="file"),),
        errors=[classified(ErrorKind.not_found, Path("/.vfs/trash/b.md"))],
        next_after=Path("/.vfs/trash/a.md"),
    )
    rebased_rows = row_env.with_mount("/")
    assert rebased_rows.paths == (Path("/trash/a.md"),) and rebased_rows.next_after == Path("/trash/a.md")
    assert rebased_rows.without_mount("/") == row_env
    err_only = Rows[EntryRow](ops=("ls",), errors=[classified(ErrorKind.not_found, Path("/.vfs/trash/b.md"))])
    assert err_only.with_mount("/").without_mount("/") == err_only
    plain_err = Rows[EntryRow](ops=("ls",), errors=[classified(ErrorKind.not_found, Path("/a.md"))])
    assert plain_err.without_mount("/") is plain_err

    ver_env = Versions(
        ops=("versions",),
        rows=(VersionRow(path=Path("/.vfs/trash/a.md"), version=1),),
        next_versions={Path("/.vfs/trash/a.md"): "v1"},
    )
    rebased_vers = ver_env.with_mount("/")
    assert rebased_vers.paths == (Path("/trash/a.md"),) and list(rebased_vers.next_versions) == [Path("/trash/a.md")]
    assert rebased_vers.without_mount("/") == ver_env
    await fs.close()


async def test_paging_trash_over_covered_outer_deleted_rows_uses_constant_statements() -> None:
    """Mutant: disable trash range-jumping in Cursor._skip_covered, and statements grow O(N) with covered rows."""
    # Direct boundary check: _past_mount returns key unchanged when cover fills MAX_PATH_LENGTH.
    full_cover = Path("/" + "/".join(["a" * 200] * 5) + "/" + "b" * 18)
    assert len(full_cover.encode()) == 1024
    assert _past_mount(full_cover, full_cover) == full_cover

    async def count_paged(covered_count: int) -> tuple[int, int, int, list[Path]]:
        root = InMemoryStorage()
        fs = AsyncVirtualFileSystem(storage=root)
        entries = [Entry(path=Path(f"/data/f{i:03d}.md"), content="covered") for i in range(covered_count)] + [
            Entry(path=Path("/data-keep.md"), content="sibling"),
            Entry(path=Path("/z-after.md"), content="after"),
        ]
        assert (await fs.write(entries=entries, parents=True, authority=SYSTEM)).success
        assert (await fs.delete(paths=[str(e.path) for e in entries], authority=SYSTEM)).success
        await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)

        stmts = recorded(root)
        counts: list[int] = []
        ls_paths: list[Path] = []
        for op in ("ls", "tree", "glob"):
            stmts.clear()
            after: str | None = None
            collected: list[Path] = []
            while True:
                if op == "ls":
                    page = await fs.ls("/trash", after=after, limit=1, authority=SYSTEM)
                elif op == "tree":
                    page = await fs.tree("/trash", after=after, limit=1, authority=SYSTEM)
                else:
                    page = await fs.glob("**", paths=("/trash",), after=after, limit=1, authority=SYSTEM)
                assert page.success
                collected.extend(page.paths)
                if page.next_after is None:
                    break
                after = str(page.next_after)
            counts.append(len(stmts.verbs()))
            if op == "ls":
                ls_paths = collected
        await fs.close()
        return counts[0], counts[1], counts[2], ls_paths

    ls_5, tree_5, glob_5, paths_5 = await count_paged(5)
    ls_40, tree_40, glob_40, paths_40 = await count_paged(40)
    # Exact O(1) statement counts regardless of covered deleted rows, and sibling /trash/data-keep.md is preserved.
    assert ls_5 == ls_40
    assert tree_5 == tree_40
    assert glob_5 == glob_40
    assert paths_5 == paths_40 == [Path("/trash/data"), Path("/trash/data-keep.md"), Path("/trash/z-after.md")]


# Each verb that takes a trash path, as a call on a file system, and the face addresses its refusals name.
_TRASH_REFUSAL_CALLS: dict[str, tuple[Any, tuple[str, ...]]] = {
    "ls head": (lambda fs, who: fs.ls("/trash", authority=who), ("/trash",)),
    "ls mount head": (lambda fs, who: fs.ls("/trash/data", authority=who), ("/trash/data",)),
    "ls directory": (lambda fs, who: fs.ls("/trash/docs", authority=who), ("/trash/docs",)),
    "stat": (lambda fs, who: fs.stat("/trash/docs/a.md", authority=who), ("/trash/docs/a.md",)),
    "stat batch": (
        lambda fs, who: fs.stat(paths=["/trash/docs/a.md", "/trash/data/c.md"], authority=who),
        ("/trash/docs/a.md", "/trash/data/c.md"),
    ),
    "read": (lambda fs, who: fs.read("/trash/data/c.md", authority=who), ("/trash/data/c.md",)),
    "versions": (lambda fs, who: fs.versions("/trash/docs/a.md", authority=who), ("/trash/docs/a.md",)),
    "tree": (lambda fs, who: fs.tree("/trash/docs", authority=who), ("/trash/docs",)),
    "glob": (lambda fs, who: fs.glob("*.md", paths=["/trash/docs"], authority=who), ("/trash/docs",)),
    "glob head": (lambda fs, who: fs.glob("**", paths=["/trash/data"], authority=who), ("/trash/data",)),
    "grep": (lambda fs, who: fs.grep("needle", paths=["/trash/data"], authority=who), ("/trash/data",)),
    # A search scope is also judged at its parent: the face form of that judged path is named too.
    "search": (lambda fs, who: fs.search("needle", paths=["/trash/docs"], authority=who), ("/trash/docs", "/trash")),
    "restore": (lambda fs, who: fs.restore("/trash/docs/a.md", authority=who), ("/trash/docs/a.md",)),
    "restore batch": (
        lambda fs, who: fs.restore(paths=["/trash/docs/a.md", "/trash/data/c.md"], authority=who),
        ("/trash/docs/a.md", "/trash/data/c.md"),
    ),
    "restore to": (
        lambda fs, who: fs.restore("/trash/data/c.md", to="/data/back.md", authority=who),
        ("/trash/data/c.md", "/data/back.md"),
    ),
    "destroy": (lambda fs, who: fs.destroy("/trash/data/c.md", authority=who), ("/trash/data/c.md",)),
}


@pytest.mark.parametrize("who", ["anonymous", "named"])
async def test_a_refusal_of_a_trash_address_names_the_address_the_caller_sent(who: str) -> None:
    """Mutant: name the live path a trash address stands for in a refusal the storage judged at that path.

    A named caller holding nothing is refused at a face address, or answered empty at a head; the
    anonymous caller under a closed posture is refused at exactly the address it sent. One world serves
    every call, since a refused call changes nothing.
    """
    fs, _root, _data, _inner = await _make_three_mount_trash_fs()
    for head in ("/", "/data", "/top/inner"):
        assert (await fs.set_posture(head, "none", authority=SYSTEM)).success
    for call, (issue, expected) in _TRASH_REFUSAL_CALLS.items():
        found = await issue(fs, ANON if who == "anonymous" else ANN)
        named = [err.path for err in found.errors]
        assert all(path is not None and (is_face_trash_path(path) or path in expected) for path in named), (call, named)
        if who == "anonymous":
            assert found.success is False, call
            assert {str(err.path) for err in found.errors} == set(expected), call
    await fs.close()


async def test_a_busy_or_read_only_refusal_of_a_trash_address_names_the_address_the_caller_sent() -> None:
    """Mutant: name the live path in the router's busy guard or in a mount rule's refusal of a trash address."""
    fs, _root, _data, _inner = await _make_three_mount_trash_fs()
    assert (await fs.delete("/top", authority=SYSTEM)).success is False
    assert (await fs.write(path="/top/keep.md", content="k", authority=SYSTEM)).success
    assert (await fs.delete("/top/keep.md", authority=SYSTEM)).success
    busy_calls = {
        "restore": fs.restore("/trash/top", authority=SYSTEM),
        "restore to": fs.restore("/trash/top", to="/top2", authority=SYSTEM),
        "restore batch": fs.restore(paths=["/trash/top", "/trash/docs/a.md"], authority=SYSTEM),
        "destroy": fs.destroy("/trash/top", authority=SYSTEM),
    }
    for label, call in busy_calls.items():
        found = await call
        assert [(err.kind, str(err.path)) for err in found.errors] == [(ErrorKind.busy, "/trash/top")], label

    await fs.update_mount("/data", permissions="read", authority=SYSTEM)
    ruled = {
        "restore": (fs.restore("/trash/data/c.md", authority=SYSTEM), "/trash/data/c.md"),
        "restore batch": (fs.restore(paths=["/trash/data/c.md"], authority=SYSTEM), "/trash/data/c.md"),
        "destroy": (fs.destroy("/trash/data/c.md", authority=SYSTEM), "/trash/data/c.md"),
        "destroy head": (fs.destroy("/trash/data", authority=SYSTEM), "/trash/data"),
    }
    for label, (call, sent) in ruled.items():
        found = await call
        assert [(err.kind, str(err.path)) for err in found.errors] == [(ErrorKind.read_only, sent)], label
    await fs.close()


async def test_a_batch_that_names_a_path_live_and_through_the_trash_is_refused_at_each_address() -> None:
    """Mutant: move a live path's refusal to the trash, or drop the live one where both addresses judge one path."""
    fs, _root, _data, _inner = await _make_three_mount_trash_fs()
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    live = await fs.stat("/live.md", authority=ANON)
    assert [(err.kind, str(err.path)) for err in live.errors] == [(ErrorKind.unauthenticated, "/live.md")]
    apart = await fs.stat(paths=["/trash/docs/a.md", "/live.md"], authority=ANON)
    assert {(err.kind, str(err.path)) for err in apart.errors} == {
        (ErrorKind.unauthenticated, "/trash/docs/a.md"),
        (ErrorKind.unauthenticated, "/live.md"),
    }
    both = await fs.stat(paths=["/trash/docs/a.md", "/docs/a.md"], authority=ANON)
    assert {(err.kind, str(err.path)) for err in both.errors} == {
        (ErrorKind.unauthenticated, "/trash/docs/a.md"),
        (ErrorKind.unauthenticated, "/docs/a.md"),
    }
    await fs.close()


# ---------------------------------------------------------------------------
# A path above a deleted row is a directory of the trash
# ---------------------------------------------------------------------------


async def _drained(ask: Any, path: str, limit: int, **kwargs: Any) -> list[str]:
    """Every path of a listing read ``limit`` rows a page, each page a success with no error."""
    seen: list[str] = []
    after: Path | None = None
    while True:
        page = await ask(path, after=after, limit=limit, **kwargs)
        assert page.success and page.errors == [], page.errors
        seen += [str(row.path) for row in page.rows]
        if page.next_after is None:
            return seen
        after = page.next_after


async def _make_roads_fs() -> AsyncVirtualFileSystem:
    """``/a/top`` deleted whole beside a mount at ``/a/b``, and one file deleted alone far beneath a live ``/p``."""
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/a/b", parents=True, authority=SYSTEM)
    for path in ("/a/top/data/x.md", "/p/q/r.md", "/p/q.txt", "/p/q/kept.md", "/a/b/in/deep/y.md"):
        assert (await fs.write(path=path, content="needle", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/a/top", cascade=True, authority=SYSTEM)).success
    for path in ("/p/q/r.md", "/p/q.txt", "/a/b/in/deep/y.md"):
        assert (await fs.delete(path, authority=SYSTEM)).success
    return fs


@pytest.mark.parametrize("who", [SYSTEM, ANN, ANON], ids=["system", "ann", "anonymous"])
async def test_a_trash_path_above_a_deleted_row_is_a_bare_directory_to_every_reader(who: Authority) -> None:
    """Mutant: answer it not_found, so ls and tree above a mount drop the outer rows and a scoped glob cannot page."""
    fs = await _make_roads_fs()
    whole = await fs.tree("/trash", authority=who)
    assert whole.success and whole.errors == []
    every = sorted(str(path) for path in whole.paths)
    assert every == [
        "/trash/a",
        "/trash/a/b",
        "/trash/a/b/in",
        "/trash/a/b/in/deep",
        "/trash/a/b/in/deep/y.md",
        "/trash/a/top",
        "/trash/a/top/data",
        "/trash/a/top/data/x.md",
        "/trash/p",
        "/trash/p/q",
        "/trash/p/q.txt",
        "/trash/p/q/r.md",
    ]
    children = {
        "/trash/a": ["/trash/a/b", "/trash/a/top"],
        "/trash/a/b/in": ["/trash/a/b/in/deep"],
        "/trash/a/top": ["/trash/a/top/data"],
        "/trash/p": ["/trash/p/q", "/trash/p/q.txt"],
        "/trash/p/q": ["/trash/p/q/r.md"],
    }
    for root, listed in children.items():
        assert [row.kind for row in (await fs.stat(root, authority=who)).rows] == ["directory"]
        assert [e.kind for e in (await fs.read(root, authority=who)).errors] == [ErrorKind.wrong_kind]
        beneath = [path for path in every if path.startswith(root + "/")]
        assert sorted(str(path) for path in (await fs.tree(root, authority=who)).paths) == beneath
        assert [str(path) for path in (await fs.ls(root, authority=who)).paths] == listed
        for limit in (1, 2):
            assert await _drained(fs.tree, root, limit, authority=who) == beneath
            assert await _drained(fs.ls, root, limit, authority=who) == listed
        files = [path for path in beneath if path.endswith((".md", ".txt"))]
        for found in (
            await fs.glob("*.*", paths=(root,), authority=who),
            await fs.grep("needle", paths=(root,), allow_scan=True, authority=who),
        ):
            assert found.errors == [] and sorted(str(path) for path in found.paths) == files
    for limit in (1, 2, 5):
        assert await _drained(fs.tree, "/trash", limit, authority=who) == every
    batch = await fs.ls(paths=["/trash/p", "/p", "/trash/a/top"], authority=who)
    assert batch.paths == ("/trash/p/q", "/trash/p/q.txt", "/p/q", "/trash/a/top/data")
    # A path above nothing deleted is absent, blamed at the first part that is no directory of the trash.
    for path, blamed in (("/trash/p/nope", "/trash/p/nope"), ("/trash/no/such", "/trash/no")):
        assert [(e.kind, e.path) for e in (await fs.stat(path, authority=who)).errors] == [
            (ErrorKind.not_found, blamed)
        ]
    await fs.close()


@pytest.mark.parametrize("who", [ANN, ANON], ids=["ann", "anonymous"])
async def test_a_road_of_the_trash_never_tells_of_a_deleted_row_the_caller_may_not_see(who: Authority) -> None:
    """Mutant: probe the deleted rows without the caller's rights, and an absent path and a hidden one differ."""
    fs = AsyncVirtualFileSystem()
    for path in ("/s/open/x.md", "/s/shut/deep/y.md", "/t/shut/z.md"):
        assert (await fs.write(path=path, content="needle", parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    for path in ("/s/shut", "/t"):
        assert (await fs.set_posture(path, "none", authority=SYSTEM)).success
    for path in ("/s/open/x.md", "/s/shut/deep/y.md", "/t/shut"):
        assert (await fs.delete(path, cascade=True, authority=SYSTEM)).success
    assert (await fs.ls("/trash/s", authority=who)).paths == ("/trash/s/open",)
    assert (await fs.tree("/trash/s", authority=who)).paths == ("/trash/s/open", "/trash/s/open/x.md")
    assert (await fs.ls("/trash/s", authority=SYSTEM)).paths == ("/trash/s/open", "/trash/s/shut")
    for hidden, absent in (("/trash/s/shut/deep", "/trash/s/shut/none"), ("/trash/t/shut", "/trash/t/none")):
        for verb in (fs.stat, fs.ls, fs.tree, fs.read):
            one, other = await verb(hidden, authority=who), await verb(absent, authority=who)
            assert not one.success and one.model_dump_json().replace(hidden, absent) == other.model_dump_json()
    await fs.close()


async def test_the_roads_of_a_batch_are_one_question() -> None:
    """Mutant: ask the deleted side once a path, and fifty misses cost fifty statements."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    for index in range(50):
        assert (await fs.write(path=f"/d{index}/x.md", content="x", parents=True, authority=SYSTEM)).success
        assert (await fs.delete(f"/d{index}/x.md", authority=SYSTEM)).success
    # The caller's rights are read by the first call and kept.
    assert (await fs.stat("/trash/d0", authority=ANN)).success
    statements = recorded(storage)
    counts: list[int] = []
    for size in (1, 50):
        statements.clear()
        found = await fs.stat(paths=[f"/trash/d{index}" for index in range(size)], authority=ANN)
        assert found.success and len(found.rows) == size
        counts.append(len(statements.verbs()))
    assert counts[0] == counts[1]
    await fs.close()
