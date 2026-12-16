"""Tests for the unified ``/trash`` view and meta-root refusal at every face.

Every assertion goes through ``AsyncVirtualFileSystem`` (and sessions).
Storage-seam tests stay in ``tests/storage/``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tests.support.base_doubles import CannedStorage
from tests.support.kernel_store import START, SteppedClock
from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.cursor import Cursor
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, classified, refused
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
    assert (await fs.grep("needle", authority=SYSTEM)).paths == ()
    assert (await fs.search("needle", authority=SYSTEM)).paths == ()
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

    # Gate refusals on a mount's trash head or beneath /trash name the face address, never /.vfs/trash.
    head_refusal = await fs.restore("/trash/data", authority=SYSTEM)
    assert head_refusal.errors[0].kind is ErrorKind.invalid
    assert "/trash/data" in head_refusal.errors[0].message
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
