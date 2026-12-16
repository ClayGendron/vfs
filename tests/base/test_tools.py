"""Tests for the router-served ``/bin`` head: rights, non-leakage, admission, pattern verbs, and scale counts."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.base_doubles import BindableStorage, RecorderStorage
from tests.support.server_schemas import server_storage
from tests.support.statements import recorded
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    InMemoryStorage,
    Principal,
    SQLiteStorage,
    policy,
    tool,
)
from vfs import catalogue as catalogue_module
from vfs.catalogue import CATALOGUE_SLICE
from vfs.deadline import row_ceiling, verb_ceilings
from vfs.kernel_store.stamps import Stamp, stamps_in_turn
from vfs.kernel_store.turns import NO_TURN
from vfs.offload import MEASURE_OFFLOAD_ITEMS
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, Outcome, Rows, Rungs, Severity, classified
from vfs.steps import LsStep, ReadStep, StatStep
from vfs.storage import TransportError
from vfs.storage.protocol import RUNGS_AT

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path as FsPath

    from vfs.ops import Op
    from vfs.session import AsyncSession
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANON = Authority.anonymous()
BARE = frozenset({"path", "kind"})

ENGINES = [pytest.param("sqlite", id="sqlite"), pytest.param("postgres", marks=pytest.mark.postgres, id="postgres")]


@asynccontextmanager
async def _engine_storage(
    name: str, tmp_path: FsPath
) -> AsyncGenerator[tuple[AsyncVirtualFileSystem, DatabaseStorage]]:
    if name == "sqlite":
        storage: DatabaseStorage = SQLiteStorage(path=tmp_path / "tools.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            yield fs, storage
        finally:
            await fs.close()
        return
    async with server_storage("VFS_TEST_POSTGRES_URL") as server:
        fs = AsyncVirtualFileSystem(storage=server)
        try:
            yield fs, server
        finally:
            await fs.close()


def _make_tool(name: str, doc: str, spy: list[str] | None = None) -> Any:
    @tool(name=name)
    def _fn(text: str) -> str:
        if spy is not None:
            spy.append(name)
        return text

    _fn.function.__doc__ = doc
    return _fn


async def _drain_ls(
    fs: AsyncVirtualFileSystem,
    path: str,
    *,
    limit: int,
    authority: Authority,
    columns: frozenset[str] | None = None,
) -> tuple[list[Any], int]:
    rows: list[Any] = []
    after: str | None = None
    pages = 0
    while True:
        page = await fs.ls(path, after=after, limit=limit, columns=columns, authority=authority)
        assert page.success, page.error_message
        assert len(page.rows) <= limit
        rows.extend(page.rows)
        pages += 1
        if page.next_after is None:
            break
        after = str(page.next_after)
    return rows, pages


async def _drain_tree(fs: AsyncVirtualFileSystem, path: str, *, limit: int, authority: Authority) -> list[Any]:
    rows: list[Any] = []
    after: str | None = None
    while True:
        page = await fs.tree(path, after=after, limit=limit, authority=authority)
        assert page.success, page.error_message
        assert len(page.rows) <= limit
        rows.extend(page.rows)
        if page.next_after is None:
            break
        after = str(page.next_after)
    return rows


async def _drain_glob(
    fs: AsyncVirtualFileSystem, pattern: str, *, paths: list[str], limit: int, authority: Authority
) -> list[Any]:
    rows: list[Any] = []
    after: str | None = None
    while True:
        page = await fs.glob(pattern, paths=paths, after=after, limit=limit, authority=authority)
        assert page.success, page.error_message
        assert len(page.rows) <= limit
        rows.extend(page.rows)
        if page.next_after is None:
            break
        after = str(page.next_after)
    return rows


# ---------------------------------------------------------------------------
# Empty head and mount-local /data/bin
# ---------------------------------------------------------------------------


async def test_empty_bin_head_and_mount_local_bin_directory() -> None:
    """Mutant: refuse empty /bin or hijack /data/bin inside a mounted storage."""
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    assert (await fs.write(path="/data/bin/helper", content="mount-file", parents=True, authority=SYSTEM)).success

    root_ls = await fs.ls("/", authority=ANN)
    assert root_ls.success
    assert "/bin" in root_ls.paths

    bin_ls = await fs.ls("/bin", authority=ANN)
    assert bin_ls.success and bin_ls.rows == () and bin_ls.errors == []

    data_bin = await fs.ls("/data/bin", authority=SYSTEM)
    assert data_bin.success and data_bin.paths == ("/data/bin/helper",)
    await fs.close()


# ---------------------------------------------------------------------------
# Rung visibility table (none / list / read)
# ---------------------------------------------------------------------------


async def test_rung_table_across_verbs_whole_paged_own_path_and_read_head() -> None:
    """Mutant: leak hidden tool, show manual fields at list, or allow read /bin."""
    spy: list[str] = []
    fs = AsyncVirtualFileSystem()
    fs.add_tool(_make_tool("t_none", "Secret none tool.", spy))
    fs.add_tool(_make_tool("t_list", "Listable only tool.", spy))
    fs.add_tool(_make_tool("t_read", "Readable tool alpha.", spy))

    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/t_list", "ann", "list", authority=SYSTEM)).success
    assert (await fs.grant("/bin/t_read", "ann", "read", authority=SYSTEM)).success

    # read /bin is wrong_kind.
    read_head = await fs.read("/bin", authority=ANN)
    assert not read_head.success and [(e.kind, e.path) for e in read_head.errors] == [
        (ErrorKind.wrong_kind, Path("/bin"))
    ]

    # stat at each rung.
    st_none = await fs.stat("/bin/t_none", authority=ANN)
    assert not st_none.success and [(e.kind, e.path) for e in st_none.errors] == [
        (ErrorKind.not_found, Path("/bin/t_none"))
    ]
    st_list = await fs.stat("/bin/t_list", authority=ANN)
    assert st_list.success
    row_list = st_list.one()
    assert (row_list.path, row_list.kind, row_list.populated) == (Path("/bin/t_list"), "file", BARE)
    assert row_list.size_bytes is None and row_list.content is None and row_list.executable is None

    st_list_rights = await fs.stat("/bin/t_list", columns=frozenset({"can_read", "can_write"}), authority=ANN)
    assert st_list_rights.success
    assert (st_list_rights.one().can_read, st_list_rights.one().can_write) == (False, False)

    st_read = await fs.stat("/bin/t_read", authority=ANN)
    assert st_read.success
    row_read = st_read.one()
    assert (row_read.path, row_read.kind, row_read.source, row_read.mime_type) == (
        Path("/bin/t_read"),
        "file",
        "text",
        "text/plain",
    )
    assert row_read.size_bytes is not None and row_read.size_bytes > 0
    assert row_read.executable is False
    assert row_read.content is None
    for forbidden in ("version", "vid", "created_at", "updated_at", "content_hash", "render_status", "data"):
        assert getattr(row_read, forbidden) is None
        assert forbidden not in row_read.populated

    # read at each rung.
    rd_none = await fs.read("/bin/t_none", authority=ANN)
    assert not rd_none.success and [(e.kind, e.path) for e in rd_none.errors] == [
        (ErrorKind.not_found, Path("/bin/t_none"))
    ]
    rd_list = await fs.read("/bin/t_list", authority=ANN)
    assert not rd_list.success and [(e.kind, e.path) for e in rd_list.errors] == [
        (ErrorKind.permission_denied, Path("/bin/t_list"))
    ]
    rd_read = await fs.read("/bin/t_read", authority=ANN)
    assert rd_read.success and "Readable tool alpha." in (rd_read.one().content or "")
    for col_call in (
        fs.stat("/bin/t_read", columns=frozenset({"content"}), authority=ANN),
        fs.ls("/bin/t_read", columns=frozenset({"content"}), authority=ANN),
        fs.tree("/bin/t_read", columns=frozenset({"content"}), authority=ANN),
        fs.glob("*", paths=["/bin/t_read"], columns=frozenset({"content"}), authority=ANN),
    ):
        col_res = await col_call
        assert col_res.success and col_res.one().content == rd_read.one().content

    # ls /bin whole and limit=1.
    ls_whole = await fs.ls("/bin", authority=ANN)
    assert ls_whole.success and ls_whole.paths == ("/bin/t_list", "/bin/t_read")
    assert ls_whole.rows[0].populated == BARE
    assert ls_whole.rows[1].source == "text"
    ls_paged, _ = await _drain_ls(fs, "/bin", limit=1, authority=ANN)
    assert tuple(ls_paged) == ls_whole.rows

    # tree /bin whole and limit=1.
    tree_whole = await fs.tree("/bin", authority=ANN)
    assert tree_whole.success and tree_whole.paths == ("/bin/t_list", "/bin/t_read")
    tree_paged = await _drain_tree(fs, "/bin", limit=1, authority=ANN)
    assert tuple(tree_paged) == tree_whole.rows

    # scoped glob /bin whole and limit=1.
    glob_whole = await fs.glob("*", paths=["/bin"], kind="file", authority=ANN)
    assert glob_whole.success and glob_whole.paths == ("/bin/t_list", "/bin/t_read")
    glob_paged = await _drain_glob(fs, "*", paths=["/bin"], limit=1, authority=ANN)
    assert [r.path for r in glob_paged] == [Path("/bin"), Path("/bin/t_list"), Path("/bin/t_read")]

    # scoped grep /bin matches only t_read (never t_list or t_none).
    grep_all = await fs.grep("tool", paths=["/bin"], authority=ANN)
    assert grep_all.success and grep_all.paths == ("/bin/t_read",)
    assert grep_all.one().lines is not None

    # Own-path ls, tree, scoped glob, scoped grep for each tool.
    assert [e.kind for e in (await fs.ls("/bin/t_none", authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.tree("/bin/t_none", authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.glob("*", paths=["/bin/t_none"], authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.grep("Secret", paths=["/bin/t_none"], authority=ANN)).errors] == [
        ErrorKind.not_found
    ]

    for op_call in (
        fs.ls("/bin/t_list", authority=ANN),
        fs.tree("/bin/t_list", authority=ANN),
        fs.glob("*", paths=["/bin/t_list"], authority=ANN),
    ):
        ans = await op_call
        assert ans.success and ans.paths == ("/bin/t_list",) and ans.one().populated == BARE
    grep_list_own = await fs.grep("Listable", paths=["/bin/t_list"], authority=ANN)
    assert grep_list_own.success and grep_list_own.rows == ()

    for op_call in (
        fs.ls("/bin/t_read", authority=ANN),
        fs.tree("/bin/t_read", authority=ANN),
        fs.glob("*", paths=["/bin/t_read"], authority=ANN),
    ):
        ans = await op_call
        assert ans.success and ans.paths == ("/bin/t_read",) and ans.one().source == "text"
    grep_read_own = await fs.grep("Readable", paths=["/bin/t_read"], authority=ANN)
    assert grep_read_own.success and grep_read_own.paths == ("/bin/t_read",)

    assert spy == []
    await fs.close()


# ---------------------------------------------------------------------------
# Non-leakage (direct, deeper paths, trailing hidden tool, failed rungs_at, session stamps)
# ---------------------------------------------------------------------------


async def test_hidden_tool_is_indistinguishable_from_absent_including_counts_failures_and_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: diverge error kind/path/message, SQL count, or session stamp when a hidden tool exists."""
    spy: list[str] = []
    store_with = InMemoryStorage()
    store_without = InMemoryStorage()
    fs_with = AsyncVirtualFileSystem(storage=store_with)
    fs_without = AsyncVirtualFileSystem(storage=store_without)

    for fs in (fs_with, fs_without):
        fs.add_tool(_make_tool("alpha", "Visible tool.", spy))
        fs.add_tool(_make_tool("zeta", "Visible tool two.", spy))
        assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
        assert (await fs.grant("/bin/alpha", "ann", "read", authority=SYSTEM)).success
        assert (await fs.grant("/bin/zeta", "ann", "list", authority=SYSTEM)).success
        # Warm the one-time shadowed view probe on both.
        assert (await fs.ls("/bin", authority=ANN)).success

    fs_with.add_tool(_make_tool("secret", "Top secret manual.", spy))
    fs_with.add_tool(_make_tool("zzz_secret", "Trailing hidden manual.", spy))

    def _signature(res: Any) -> tuple[Any, ...]:
        return (
            res.success,
            tuple(res.rows),
            tuple((e.kind, e.path, e.message) for e in res.errors),
            getattr(res, "next_after", None),
        )

    probes = [
        lambda f: f.stat("/bin/secret", authority=ANN),
        lambda f: f.read("/bin/secret", authority=ANN),
        lambda f: f.ls("/bin/secret", authority=ANN),
        lambda f: f.tree("/bin/secret", authority=ANN),
        lambda f: f.glob("*", paths=["/bin/secret"], authority=ANN),
        lambda f: f.grep("secret", paths=["/bin/secret"], authority=ANN),
        lambda f: f.search("secret", paths=["/bin/secret"], authority=ANN),
        lambda f: f.stat("/bin/secret/x", authority=ANN),
        lambda f: f.read("/bin/secret/x", authority=ANN),
        lambda f: f.ls("/bin/secret/x", authority=ANN),
        lambda f: f.tree("/bin/secret/x", authority=ANN),
        lambda f: f.glob("*", paths=["/bin/secret/x"], authority=ANN),
        lambda f: f.grep("secret", paths=["/bin/secret/x"], authority=ANN),
        lambda f: f.stat("/bin/secret/x/y", authority=ANN),
        lambda f: f.read("/bin/secret/x/y", authority=ANN),
        lambda f: f.ls("/bin", authority=ANN),
        lambda f: f.ls("/bin", limit=1, authority=ANN),
        lambda f: f.ls("/bin", after="/bin/alpha", limit=1, authority=ANN),
        lambda f: f.ls("/bin", after="/bin/zeta", limit=1, authority=ANN),
        lambda f: f.tree("/bin", authority=ANN),
        lambda f: f.tree("/bin", limit=1, authority=ANN),
        lambda f: f.tree("/bin", after="/bin/zeta", limit=1, authority=ANN),
        lambda f: f.glob("*", paths=["/bin"], authority=ANN),
        lambda f: f.glob("*", paths=["/bin"], limit=1, authority=ANN),
        lambda f: f.glob("*", paths=["/bin"], after="/bin/zeta", limit=1, authority=ANN),
        lambda f: f.grep("Top", paths=["/bin"], authority=ANN),
    ]
    for probe in probes:
        rec_with = recorded(store_with)
        rec_without = recorded(store_without)
        res_with = await probe(fs_with)
        res_without = await probe(fs_without)
        assert _signature(res_with) == _signature(res_without)
        assert len(rec_with.verbs()) == len(rec_without.verbs())

    # Deeper path beneath a tool the caller holds list on answers wrong_kind at /bin/<name> for every read verb.
    for deeper_call in (
        fs_with.stat("/bin/zeta/x", authority=ANN),
        fs_with.read("/bin/zeta/x", authority=ANN),
        fs_with.ls("/bin/zeta/x", authority=ANN),
        fs_with.tree("/bin/zeta/x", authority=ANN),
        fs_with.glob("*", paths=["/bin/zeta/x"], authority=ANN),
        fs_with.grep("Visible", paths=["/bin/zeta/x"], authority=ANN),
    ):
        ans = await deeper_call
        assert not ans.success
        assert [(e.kind, e.path) for e in ans.errors] == [(ErrorKind.wrong_kind, Path("/bin/zeta"))]

    # Through a session handle: equal answers, equal stamps, and visible manual leaves no stamp.
    async def _stamps(fs_obj: AsyncVirtualFileSystem, sess: AsyncSession, *paths: str) -> dict[str, Stamp]:
        await fs_obj._kernel_store.drain()
        return (await stamps_in_turn(fs_obj._kernel_store, sess._ref, list(paths), NO_TURN)).stamps

    sess_with = await fs_with.session("s-leak", principal="ann")
    sess_without = await fs_without.session("s-leak", principal="ann")
    for path in ("/bin/secret", "/bin/secret/x"):
        assert _signature(await sess_with.read(path)) == _signature(await sess_without.read(path))
        assert _signature(await sess_with.stat(path)) == _signature(await sess_without.stat(path))
    stamps_with = await _stamps(fs_with, sess_with, "/bin/secret", "/bin/secret/x")
    stamps_without = await _stamps(fs_without, sess_without, "/bin/secret", "/bin/secret/x")
    assert stamps_with == stamps_without

    visible_read = await sess_with.read("/bin/alpha")
    assert visible_read.success and "Visible tool." in (visible_read.one().content or "")
    assert await _stamps(fs_with, sess_with, "/bin/alpha") == {}

    # Failed rungs_at answers identically on both file systems with no rows.
    async def _fail_rungs(*_args: Any, **_kwargs: Any) -> Rungs:
        return Rungs(ops=(RUNGS_AT,), errors=[classified(ErrorKind.unavailable, Path("/"), detail="db down")])

    monkeypatch.setattr(store_with, "rungs_at", _fail_rungs)
    monkeypatch.setattr(store_without, "rungs_at", _fail_rungs)
    for probe in (
        lambda f: f.stat("/bin/secret", authority=ANN),
        lambda f: f.read("/bin/secret", authority=ANN),
        lambda f: f.ls("/bin", authority=ANN),
        lambda f: f.grep("Top", paths=["/bin"], authority=ANN),
    ):
        res_with = await probe(fs_with)
        res_without = await probe(fs_without)
        assert not res_with.success and res_with.rows == ()
        assert _signature(res_with) == _signature(res_without)

    assert spy == []
    await fs_with.close()
    await fs_without.close()


# ---------------------------------------------------------------------------
# Admission: policy, deny_ops mask, and foreign cursor key
# ---------------------------------------------------------------------------


async def test_outer_admission_policy_mask_and_foreign_cursor_key() -> None:
    """Mutant: bypass policy, root deny_ops mask, or cursor key validation on /bin."""
    seen: list[tuple[str, object]] = []

    @policy
    async def deny_reads(step: ReadStep | StatStep | LsStep) -> Decision:
        seen.append((step.verb, step.path))
        return Decision.deny("blocked by policy")

    fs = AsyncVirtualFileSystem()
    fs.add_tool(_make_tool("alpha", "Alpha manual."))
    fs.add_policy(deny_reads)

    for call_coro, expected_path in (
        (fs.read("/bin/alpha", authority=ANN), Path("/bin/alpha")),
        (fs.read("/bin/absent", authority=ANN), Path("/bin/absent")),
        (fs.stat("/bin/alpha", authority=ANN), Path("/bin/alpha")),
        (fs.stat("/bin/absent", authority=ANN), Path("/bin/absent")),
        (fs.ls("/bin", authority=ANN), Path("/bin")),
    ):
        res = await call_coro
        assert not res.success
        assert [e.kind for e in res.errors] == [ErrorKind.policy_denied]
        assert seen[-1][1] == expected_path

    fs.remove_policy(deny_reads)

    # Foreign cursor key is refused at /bin as at a stored directory.
    foreign_bin = await fs.ls("/bin", after="/docs/a.md", limit=5, authority=SYSTEM)
    foreign_tree = await fs.tree("/bin", after="/docs/a.md", limit=5, authority=SYSTEM)
    assert [e.kind for e in foreign_bin.errors] == [ErrorKind.invalid]
    assert [e.kind for e in foreign_tree.errors] == [ErrorKind.invalid]
    await fs.close()

    # Root storage that does not serve grep answers scoped grep of /bin as it answers /docs.
    no_grep = BindableStorage(caps=frozenset({"read", "stat", "ls", "tree", "glob", "mkdir"}))
    masked = AsyncVirtualFileSystem(storage=no_grep)
    masked.add_tool(_make_tool("alpha", "Alpha manual."))
    grep_bin = await masked.grep("Alpha", paths=["/bin"], authority=SYSTEM)
    grep_docs = await masked.grep("Alpha", paths=["/docs"], authority=SYSTEM)
    assert not grep_bin.success and not grep_docs.success
    assert [e.kind for e in grep_bin.errors] == [e.kind for e in grep_docs.errors] == [ErrorKind.unsupported]
    await masked.close()


# ---------------------------------------------------------------------------
# Anonymous caller beneath posture none and posture list
# ---------------------------------------------------------------------------


async def test_anonymous_caller_at_none_and_list_postures() -> None:
    """Mutant: leak registration to anonymous caller or check / instead of /bin."""
    fs = AsyncVirtualFileSystem()
    fs.add_tool(_make_tool("alpha", "Alpha manual."))

    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    for coro, expected_path in (
        (fs.stat("/bin/alpha", authority=ANON), Path("/bin/alpha")),
        (fs.stat("/bin/absent", authority=ANON), Path("/bin/absent")),
        (fs.read("/bin/alpha", authority=ANON), Path("/bin/alpha")),
        (fs.read("/bin/absent", authority=ANON), Path("/bin/absent")),
        (fs.ls("/bin", authority=ANON), Path("/bin")),
        (fs.stat("/bin", authority=ANON), Path("/bin")),
        (fs.tree("/bin", authority=ANON), Path("/bin")),
        (fs.glob("*", paths=["/bin"], authority=ANON), Path("/bin")),
        (fs.grep("Alpha", paths=["/bin"], authority=ANON), Path("/bin")),
    ):
        res = await coro
        assert not res.success
        assert [(e.kind, e.path) for e in res.errors] == [(ErrorKind.unauthenticated, expected_path)]

    assert (await fs.set_posture("/bin", "list", authority=SYSTEM)).success
    assert (await fs.stat("/bin/alpha", authority=ANON)).one().populated == BARE
    assert (await fs.ls("/bin", authority=ANON)).paths == ("/bin/alpha",)
    assert [(e.kind, e.path) for e in (await fs.stat("/bin/absent", authority=ANON)).errors] == [
        (ErrorKind.not_found, Path("/bin/absent"))
    ]
    for read_coro, expected_path in (
        (fs.read("/bin/alpha", authority=ANON), Path("/bin/alpha")),
        (fs.read("/bin/absent", authority=ANON), Path("/bin/absent")),
        (fs.grep("Alpha", paths=["/bin"], authority=ANON), Path("/bin")),
    ):
        res = await read_coro
        assert not res.success
        assert [(e.kind, e.path) for e in res.errors] == [(ErrorKind.unauthenticated, expected_path)]
    await fs.close()


# ---------------------------------------------------------------------------
# Batches, unscoped verbs, versions, range, version=, locate, grep offload, modes
# ---------------------------------------------------------------------------


async def test_mixed_batch_stat_and_read_group_catalogue_paths() -> None:
    """Mutant: drop catalogue paths from batches or call rungs_at per target."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/docs/a.md", content="stored", parents=True, authority=SYSTEM)).success
    fs.add_tool(_make_tool("vis", "Visible tool."))
    fs.add_tool(_make_tool("hid", "Hidden tool."))
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/vis", "ann", "read", authority=SYSTEM)).success

    calls = 0
    real_rungs_at = storage.rungs_at

    async def _counted_rungs_at(*args: Any, **kwargs: Any) -> Rungs:
        nonlocal calls
        calls += 1
        return await real_rungs_at(*args, **kwargs)

    storage.rungs_at = _counted_rungs_at  # type: ignore[method-assign]

    targets = ["/docs/a.md", "/bin/vis", "/bin/hid", "/bin/absent"]
    st = await fs.stat(paths=targets, authority=ANN)
    assert calls == 1
    assert st.paths == ("/docs/a.md", "/bin/vis")
    assert [(e.kind, e.path) for e in st.errors] == [
        (ErrorKind.not_found, Path("/bin/hid")),
        (ErrorKind.not_found, Path("/bin/absent")),
    ]

    calls = 0
    rd = await fs.read(paths=targets, authority=ANN)
    assert calls == 1
    assert {str(r.path): r.content for r in rd.rows}["/docs/a.md"] == "stored"
    assert "Visible tool." in ({str(r.path): r.content for r in rd.rows}["/bin/vis"] or "")
    assert [(e.kind, e.path) for e in rd.errors] == [
        (ErrorKind.not_found, Path("/bin/hid")),
        (ErrorKind.not_found, Path("/bin/absent")),
    ]
    await fs.close()


async def test_unscoped_verbs_mounts_versions_range_version_and_locate() -> None:
    """Mutant: leak tools into unscoped walks, mounts(), versions, or locate(exists=True)."""
    fs = AsyncVirtualFileSystem()
    fs.add_tool(_make_tool("word_count", "Count words in text."))
    assert (await fs.write(path="/docs/note.md", content="Count words here.", parents=True, authority=SYSTEM)).success

    assert all(not str(p).startswith("/bin") for p in (await fs.glob("**", authority=SYSTEM)).paths)
    assert all(not str(p).startswith("/bin") for p in (await fs.grep("Count", authority=SYSTEM)).paths)

    ls_root = await fs.ls("/", authority=SYSTEM)
    assert "/bin" in ls_root.paths and "/bin/word_count" not in ls_root.paths
    tree_root = await fs.tree("/", authority=SYSTEM)
    assert "/bin" in tree_root.paths and "/bin/word_count" not in tree_root.paths

    assert all(m.path != Path("/bin") for m in fs.mounts())

    vers = await fs.versions("/bin/word_count", authority=SYSTEM)
    assert not vers.success and [(e.kind, e.path) for e in vers.errors] == [
        (ErrorKind.not_found, Path("/bin/word_count"))
    ]

    full_manual = (await fs.read("/bin/word_count", authority=SYSTEM)).one().content
    assert full_manual is not None
    sliced = await fs.read("/bin/word_count", range=(0, 11), authority=SYSTEM)
    assert sliced.success
    srow = sliced.one()
    assert (srow.content, srow.range_start, srow.range_length, srow.range_verified) == (
        full_manual[:11],
        0,
        11,
        False,
    )

    # verify=False ignored; columns naming data delivers nothing.
    assert (await fs.read("/bin/word_count", verify=False, authority=SYSTEM)).one().content == full_manual
    data_only = (await fs.read("/bin/word_count", columns=frozenset({"data"}), authority=SYSTEM)).one()
    assert data_only.data is None and "data" not in data_only.populated

    # version= answers not_found at the tool's path.
    ver_read = await fs.read("/bin/word_count", version=1, authority=SYSTEM)
    assert not ver_read.success and [(e.kind, e.path) for e in ver_read.errors] == [
        (ErrorKind.not_found, Path("/bin/word_count"))
    ]

    # locate names the root mount; exists=True answers absent as the storage does.
    loc = await fs.locate("/bin/word_count", exists=True, authority=SYSTEM)
    assert (loc.mount, loc.exists, loc.kind) == ("/", False, None)
    await fs.close()


async def test_scoped_grep_unindexable_pattern_and_offload_hop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: refuse unindexable patterns on /bin or run large grep on the event loop."""
    fs = AsyncVirtualFileSystem()
    for i in range(MEASURE_OFFLOAD_ITEMS):
        fs.add_tool(_make_tool(f"tool_{i:04d}", f"Needle line {i:04d}."))

    # Unindexable regex (short/wildcard pattern) matches and is not refused even with allow_scan=False.
    unindexable = await fs.grep("N.*0001", paths=["/bin"], allow_scan=False, authority=SYSTEM)
    assert unindexable.success and unindexable.paths == ("/bin/tool_0001",)

    hops = 0
    real_offloaded = catalogue_module.call_offloaded

    async def _spied_offloaded(*args: Any, **kwargs: Any) -> Any:
        nonlocal hops
        hops += 1
        return await real_offloaded(*args, **kwargs)

    monkeypatch.setattr(catalogue_module, "call_offloaded", _spied_offloaded)

    matched = await fs.grep("Needle", paths=["/bin"], authority=SYSTEM)
    assert matched.success and len(matched.rows) == MEASURE_OFFLOAD_ITEMS
    assert hops == 1
    await fs.close()


async def test_grant_between_pages_modes_shadowed_rows_mutations_and_storage_capabilities() -> None:
    """Mutant: cache rights across pages, misreport mode, show shadowed rows, or allow mutations."""
    # Grant between page 1 and page 2 shows in page 2.
    fs = AsyncVirtualFileSystem()
    fs.add_tool(_make_tool("a_tool", "First."))
    fs.add_tool(_make_tool("b_tool", "Second."))
    fs.add_tool(_make_tool("c_tool", "Third."))
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/a_tool", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/c_tool", "ann", "read", authority=SYSTEM)).success

    p1 = await fs.ls("/bin", limit=1, authority=ANN)
    assert p1.success and p1.paths == ("/bin/a_tool",) and p1.next_after == Path("/bin/a_tool")
    assert (await fs.grant("/bin/b_tool", "ann", "read", authority=SYSTEM)).success
    p2 = await fs.ls("/bin", after=str(p1.next_after), limit=1, authority=ANN)
    assert p2.success and p2.paths == ("/bin/b_tool",)

    # Mode fields at read vs contribute.
    mode_cols = frozenset({"can_read", "can_write", "executable"})
    at_read = (await fs.stat("/bin/a_tool", columns=mode_cols, authority=ANN)).one()
    assert (at_read.can_read, at_read.can_write, at_read.executable) == (True, False, False)
    assert (await fs.grant("/bin/a_tool", "ann", "contribute", authority=SYSTEM)).success
    at_contrib = (await fs.stat("/bin/a_tool", columns=mode_cols, authority=ANN)).one()
    assert (at_contrib.can_read, at_contrib.can_write, at_contrib.executable) == (True, False, True)

    # Mutations at /bin/x are vfs.invalid; set_posture and grant succeed and report face paths.
    for mut in (
        fs.write(path="/bin/x", content="nope", authority=SYSTEM),
        fs.edit("/bin/x", old="a", new="b", authority=SYSTEM),
        fs.delete("/bin/x", authority=SYSTEM),
        fs.mkdir("/bin/x", authority=SYSTEM),
    ):
        res = await mut
        assert not res.success and [e.kind for e in res.errors] == [ErrorKind.invalid]

    listed_grants = await fs.grants("/bin/a_tool", authority=SYSTEM)
    assert listed_grants.success
    assert any(g.path_prefix == "/bin/a_tool" for g in (listed_grants.grants or ()))
    assert all(not g.path_prefix.startswith("/.vfs/") for g in (listed_grants.grants or ()))
    await fs.close()

    # Shadowed root storage rows at /bin/x are hidden and never appear in tree / drained at limit=1.
    reused = InMemoryStorage()
    seeder = AsyncVirtualFileSystem()
    await seeder.add_mount(reused, "/stage", owned=False, authority=SYSTEM)
    for name in ("a", "b", "c"):
        assert (await seeder.write(path=f"/stage/bin/{name}", content=name, parents=True, authority=SYSTEM)).success
    assert (await seeder.write(path="/stage/docs/keep.md", content="ok", parents=True, authority=SYSTEM)).success
    await seeder.close()

    rooted = AsyncVirtualFileSystem(storage=reused)
    rooted.add_tool(_make_tool("real_tool", "Real tool."))
    assert [e.kind for e in (await rooted.read("/bin/a", authority=SYSTEM)).errors] == [ErrorKind.not_found]
    assert (await rooted.ls("/bin", authority=SYSTEM)).paths == ("/bin/real_tool",)
    whole_tree = await rooted.tree("/", authority=SYSTEM)
    drained_tree = await _drain_tree(rooted, "/", limit=1, authority=SYSTEM)
    assert tuple(drained_tree) == whole_tree.rows
    assert all(not str(r.path).startswith("/bin/") for r in whole_tree.rows)
    await rooted.close()

    # Storage that declares no grant verb shows every tool.
    class _NoGrantStorage:
        name = "no-grants"
        description = "Storage declaring no grant verbs."

        def capabilities(self) -> frozenset[Op]:
            return frozenset({"read", "stat", "ls", "tree", "glob", "grep"})

        async def read(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("read",))

        async def stat(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("stat",))

        async def ls(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("ls",))

        async def tree(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("tree",))

        async def glob(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("glob",))

        async def grep(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("grep",))

    fs_open = AsyncVirtualFileSystem(storage=_NoGrantStorage())
    fs_open.add_tool(_make_tool("open_tool", "Open."))
    assert (await fs_open.ls("/bin", authority=ANN)).paths == ("/bin/open_tool",)
    assert "Open." in ((await fs_open.read("/bin/open_tool", authority=ANN)).one().content or "")
    await fs_open.close()

    # Storage that declares grant without rungs_at answers vfs.unsupported for registered and absent alike.
    class _GrantsNoRungs(_NoGrantStorage):
        name = "grants-no-rungs"

        def capabilities(self) -> frozenset[Op]:
            return frozenset({"read", "stat", "ls", "tree", "glob", "grep", "grant", "grants", "traverse", "search"})

        async def grant(self, *, authority: Authority | None = None, **kwargs: Any) -> Outcome:
            return Outcome(ops=("grant",))

    fs_unsup = AsyncVirtualFileSystem(storage=_GrantsNoRungs())
    fs_unsup.add_tool(_make_tool("present", "Present."))
    for call in (
        lambda: fs_unsup.ls("/bin", authority=ANN),
        lambda: fs_unsup.stat("/bin", authority=ANON),
        lambda: fs_unsup.stat("/bin/present", authority=ANN),
        lambda: fs_unsup.stat("/bin/absent", authority=ANN),
        lambda: fs_unsup.stat(paths=["/bin/present", "/bin/absent"], authority=ANN),
        lambda: fs_unsup.read("/bin/present", authority=ANN),
        lambda: fs_unsup.read("/bin/absent", authority=ANN),
        lambda: fs_unsup.glob("*", paths=["/bin"], authority=ANN),
        lambda: fs_unsup.grep("Present", paths=["/bin"], authority=ANN),
        lambda: fs_unsup.traverse("outbound", "/bin", authority=ANON),
        lambda: fs_unsup.traverse("outbound", "/bin/present", authority=ANN),
        lambda: fs_unsup.search("Present", paths=["/bin"], authority=ANN),
    ):
        res = await call()
        assert not res.success and [e.kind for e in res.errors] == [ErrorKind.unsupported]
    await fs_unsup.close()

    # RecorderStorage answers rungs_at with read_write so kernel double tests see every tool.
    rec_fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    rec_fs.add_tool(_make_tool("rec_tool", "Recorder tool."))
    assert (await rec_fs.ls("/bin", authority=ANN)).paths == ("/bin/rec_tool",)
    await rec_fs.close()


async def test_bin_batches_traverse_search_slices_grep_modes_and_transport_errors() -> None:
    """Mutant: mishandle batched /bin paths, Slice 2 rungs_at, traverse/search, or TransportError."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(_make_tool("alpha", "Alpha needle manual."))
    fs.add_tool(_make_tool("beta", "Beta needle manual."))
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/alpha", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/beta", "ann", "contribute", authority=SYSTEM)).success

    # Single stat on /bin, projected read columns, and paged ls on a single tool file.
    bin_stat = await fs.stat("/bin", authority=ANN)
    assert bin_stat.success and bin_stat.one().kind == "directory"
    content_only = await fs.read("/bin/alpha", columns=frozenset({"content"}), authority=ANN)
    assert content_only.success and "Alpha needle manual." in (content_only.one().content or "")
    single_ls = await fs.ls("/bin/alpha", limit=1, authority=ANN)
    assert single_ls.success and single_ls.paths == ("/bin/alpha",) and single_ls.next_after is None

    # Anonymous read/versions on /bin under list posture refuse with unauthenticated.
    assert (await fs.set_posture("/bin", "list", authority=SYSTEM)).success
    assert [e.kind for e in (await fs.read("/bin", authority=ANON)).errors] == [ErrorKind.unauthenticated]
    assert [e.kind for e in (await fs.versions("/bin", authority=ANON)).errors] == [ErrorKind.unauthenticated]
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success

    # Batched stat, ls, read, and versions including /bin and /bin/<name>.
    b_stat = await fs.stat(paths=["/bin", "/bin/alpha"], authority=ANN)
    assert b_stat.success and b_stat.paths == ("/bin", "/bin/alpha")
    b_stat_anon = await fs.stat(paths=["/bin", "/bin/alpha"], authority=ANON)
    assert [e.kind for e in b_stat_anon.errors] == [ErrorKind.unauthenticated, ErrorKind.unauthenticated]
    b_ls = await fs.ls(paths=["/bin", "/bin/alpha"], authority=ANN)
    assert b_ls.success and b_ls.paths == ("/bin/alpha", "/bin/beta", "/bin/alpha")
    b_read = await fs.read(paths=["/bin", "/bin/alpha"], authority=ANN)
    assert [e.kind for e in b_read.errors] == [ErrorKind.wrong_kind] and b_read.paths == ("/bin/alpha",)
    b_ver = await fs.versions(paths=["/bin", "/bin/alpha"], authority=ANN)
    assert [e.kind for e in b_ver.errors] == [ErrorKind.wrong_kind, ErrorKind.not_found]

    # Mixed view batches in both orders (/bin first and /dev first), plus anonymous refusal on /dev.
    m1 = await fs.stat(paths=["/bin/alpha", "/dev/null"], authority=ANN)
    m2 = await fs.stat(paths=["/dev/null", "/bin/alpha"], authority=ANN)
    assert m1.success and m1.paths == ("/bin/alpha", "/dev/null")
    assert m2.success and m2.paths == ("/dev/null", "/bin/alpha")
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    m_anon = await fs.stat(paths=["/bin/alpha", "/dev/null"], authority=ANON)
    assert [(e.kind, e.path) for e in m_anon.errors] == [
        (ErrorKind.unauthenticated, "/bin/alpha"),
        (ErrorKind.unauthenticated, "/dev/null"),
    ]
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success

    # Mixed view glob (with max_count in both orders) and mixed view grep.
    mg1 = await fs.glob("*", paths=["/bin", "/dev"], max_count=2, authority=ANN)
    mg2 = await fs.glob("*", paths=["/dev", "/bin"], max_count=2, authority=ANN)
    assert mg1.success and len(mg1.rows) == 2 and mg1.paths == mg2.paths
    mixed_grep = await fs.grep("needle", paths=["/bin", "/dev"], authority=ANN)
    assert mixed_grep.success and mixed_grep.paths == ("/bin/alpha", "/bin/beta")

    # Traverse & search on /bin: empty for named caller; anonymous checked against posture.
    tr_named = await fs.traverse("outbound", "/bin", authority=ANN)
    assert tr_named.success and tr_named.edges == ()
    tr_batch = await fs.traverse("outbound", paths=["/bin", "/bin/alpha", "/bin/alpha"], authority=ANN)
    assert tr_batch.success and tr_batch.edges == ()
    tr_anon_none = await fs.traverse("outbound", paths=["/bin", "/bin/alpha", "/bin/alpha/sub"], authority=ANON)
    assert [(e.kind, e.path) for e in tr_anon_none.errors] == [
        (ErrorKind.unauthenticated, "/bin"),
        (ErrorKind.unauthenticated, "/bin/alpha"),
    ]
    sr_named = await fs.search("Alpha", paths=["/bin", "/bin/alpha", "/bin/alpha"], authority=ANN)
    assert sr_named.success and sr_named.rows == ()
    sr_anon = await fs.search("Alpha", paths=["/bin", "/bin/alpha"], authority=ANON)
    assert [e.kind for e in sr_anon.errors] == [ErrorKind.unauthenticated, ErrorKind.unauthenticated]

    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    assert (await fs.traverse("outbound", "/bin", authority=ANON)).success
    assert (await fs.search("Alpha", paths=["/bin", "/bin/alpha"], authority=ANON)).success
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success

    # Grep invalid pattern, globs/globs_not, output_mode="count"/"files", and columns={"content","size_bytes"}.
    bad_grep = await fs.grep("[", paths=["/bin"], authority=ANN)
    assert [e.kind for e in bad_grep.errors] == [ErrorKind.invalid]
    g_count = await fs.grep("needle", paths=["/bin"], globs=("alpha",), output_mode="count", authority=ANN)
    assert g_count.success and g_count.paths == ("/bin/alpha",) and g_count.one().count == 1
    g_files = await fs.grep("needle", paths=["/bin"], globs_not=("beta",), output_mode="files", authority=ANN)
    assert g_files.success and g_files.paths == ("/bin/alpha",)
    g_cols = await fs.grep(
        "needle",
        paths=["/bin/alpha"],
        globs=("alpha",),
        columns=frozenset({"content", "size_bytes"}),
        authority=ANN,
    )
    assert g_cols.success and g_cols.one().content is not None and g_cols.one().size_bytes is not None

    # Grant path whose /.vfs seam translation exceeds MAX_PATH_LENGTH is refused with invalid.
    deep_name = "/" + "/".join(["a" * 200] * (MAX_PATH_LENGTH // 201))
    rem = MAX_PATH_LENGTH - len("/bin") - len(deep_name) - 2
    if rem > 1:
        near_limit = f"/bin{deep_name}/{'b' * rem}"
        overflow_grant = await fs.grant(near_limit, "ann", "read", authority=SYSTEM)
        assert not overflow_grant.success and overflow_grant.errors[0].kind == ErrorKind.invalid

    await fs.close()

    # Fast Slice-2 test (CATALOGUE_SLICE + 4 tools, only last 2 visible) plus Slice-2 failure and TransportError.
    slice_storage = InMemoryStorage()
    sfs = AsyncVirtualFileSystem(storage=slice_storage)
    total = CATALOGUE_SLICE + 4
    for i in range(total):
        sfs.add_tool(_make_tool(f"s{i:04d}", f"Slice tool {i}."))
    assert (await sfs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await sfs.grant(f"/bin/s{total - 2:04d}", "ann", "list", authority=SYSTEM)).success
    assert (await sfs.grant(f"/bin/s{total - 1:04d}", "ann", "list", authority=SYSTEM)).success

    page_ls = await sfs.ls("/bin", limit=2, authority=ANN)
    assert page_ls.success and page_ls.paths == (f"/bin/s{total - 2:04d}", f"/bin/s{total - 1:04d}")
    page_glob = await sfs.glob("*", paths=["/bin"], kind="file", limit=2, authority=ANN)
    assert page_glob.success and page_glob.paths == (f"/bin/s{total - 2:04d}", f"/bin/s{total - 1:04d}")

    real_rungs_at = slice_storage.rungs_at
    calls = 0

    async def _fail_second_slice(*args: Any, **kwargs: Any) -> Rungs:
        nonlocal calls
        calls += 1
        if calls == 2:
            return Rungs(ops=(RUNGS_AT,), errors=[classified(ErrorKind.unavailable, Path("/"), detail="slice2")])
        return await real_rungs_at(*args, **kwargs)

    slice_storage.rungs_at = _fail_second_slice  # type: ignore[method-assign]
    calls = 0
    failed_ls = await sfs.ls("/bin", limit=2, authority=ANN)
    assert not failed_ls.success and failed_ls.errors[0].kind == ErrorKind.unavailable
    calls = 0
    failed_glob = await sfs.glob("*", paths=["/bin"], limit=2, authority=ANN)
    assert not failed_glob.success and failed_glob.errors[0].kind == ErrorKind.unavailable

    async def _boom_rungs_at(*_args: Any, **_kwargs: Any) -> Rungs:
        msg = "connection dropped"
        raise TransportError(msg)

    slice_storage.rungs_at = _boom_rungs_at  # type: ignore[method-assign]
    boom = await sfs.stat("/bin/s0000", authority=ANN)
    assert not boom.success and [e.kind for e in boom.errors] == [ErrorKind.backend_unavailable]
    await sfs.close()


async def test_wire_ceilings_glob_point_roots_locate_posture_and_columns(tmp_path: FsPath) -> None:
    """Mutant: bypass wire ceilings, skip rest in paged glob, bypass locate /bin posture, or drop set/list columns."""
    # 1. Mixed stored + /bin batch read obeys read_bytes ceiling in both path orders on SQLite and InMemory.
    sql_store = SQLiteStorage(path=tmp_path / "ceilings.db")
    fs = AsyncVirtualFileSystem(storage=sql_store)
    assert (await fs.write(path="/docs/small.txt", content="hello", parents=True, authority=SYSTEM)).success
    fs.add_tool(_make_tool("alpha", "Alpha needle " + ("a" * 300)))
    fs.add_tool(_make_tool("big_tool", "Big manual " + ("x" * 2000)))

    with verb_ceilings(read_bytes=100):
        mixed1 = await fs.read(paths=["/docs/small.txt", "/bin/big_tool"], authority=SYSTEM)
        assert mixed1.paths == ("/docs/small.txt",)
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in mixed1.errors)

        mixed2 = await fs.read(paths=["/bin/big_tool", "/docs/small.txt"], authority=SYSTEM)
        assert mixed2.paths == ("/bin/big_tool",)
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in mixed2.errors)

        bin_only = await fs.read(paths=["/bin/alpha", "/bin/big_tool", "/bin/does_not_exist"], authority=SYSTEM)
        assert bin_only.paths == ("/bin/alpha",)
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in bin_only.errors)

        bin_then_stored = await fs.read(paths=["/bin/alpha", "/bin/big_tool", "/docs/small.txt"], authority=SYSTEM)
        assert bin_then_stored.paths == ("/bin/alpha",)
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in bin_then_stored.errors)

    mem_fs = AsyncVirtualFileSystem()
    assert (await mem_fs.write(path="/docs/small.txt", content="hello", parents=True, authority=SYSTEM)).success
    mem_fs.add_tool(_make_tool("big_tool", "Big manual " + ("x" * 2000)))
    with verb_ceilings(read_bytes=100):
        mem_mix = await mem_fs.read(paths=["/docs/small.txt", "/bin/big_tool"], authority=SYSTEM)
        assert mem_mix.paths == ("/docs/small.txt",)
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in mem_mix.errors)
    await mem_fs.close()

    # Merged /bin (3 rows) + /dev (5 rows) crosses row_ceiling(6) only after merging.
    with row_ceiling(6):
        merged_cap = await fs.glob("*", paths=["/bin", "/dev"], authority=SYSTEM)
        assert len(merged_cap.rows) == 6
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in merged_cap.errors)

    # 2. Unpaged ls, batched ls, unpaged glob, and mixed /bin+/dev glob obey row_ceiling.
    for i in range(12):
        fs.add_tool(_make_tool(f"c{i:02d}", f"Ceiling tool {i}."))
    with row_ceiling(5):
        ls_capped = await fs.ls("/bin", authority=SYSTEM)
        assert len(ls_capped.rows) == 5
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in ls_capped.errors)

        batch_ls_capped = await fs.ls(paths=["/bin"] * 5, authority=SYSTEM)
        assert len(batch_ls_capped.rows) == 5
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in batch_ls_capped.errors)

        batch_pts_capped = await fs.ls(paths=[f"/bin/c{i:02d}" for i in range(8)], authority=SYSTEM)
        assert len(batch_pts_capped.rows) == 5
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in batch_pts_capped.errors)

        glob_capped = await fs.glob("*", paths=["/bin"], authority=SYSTEM)
        assert len(glob_capped.rows) == 5
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in glob_capped.errors)

        mixed_glob_capped = await fs.glob("*", paths=["/bin", "/dev"], authority=SYSTEM)
        assert len(mixed_glob_capped.rows) == 5
        assert any(e.kind == ErrorKind.truncated and e.severity == Severity.warning for e in mixed_glob_capped.errors)

    # 3. locate("/bin", exists=True) obeys /bin anonymous posture while /bin/<name> stays absent.
    assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    loc_denied = await fs.locate("/bin", exists=True, authority=ANON)
    assert loc_denied.exists is None and loc_denied.note is not None
    assert (await fs.set_posture("/bin", "list", authority=SYSTEM)).success
    loc_allowed = await fs.locate("/bin", exists=True, authority=ANON)
    assert loc_allowed.exists is True and loc_allowed.kind == "directory"
    loc_tool = await fs.locate("/bin/alpha", exists=True, authority=ANON)
    assert loc_tool.exists is False

    # 4. grep/stat accept set, list, and tuple columns on /bin; search on absent tool returns not_found.
    assert (await fs.grant("/bin/alpha", "ann", "read", authority=SYSTEM)).success
    col_set: Any = {"content"}
    col_list: Any = ["content"]
    col_tuple: Any = ("content",)
    for cols in (col_set, col_list, col_tuple):
        g_col = await fs.grep("needle", paths=["/bin"], columns=cols, authority=ANN)
        assert g_col.success and g_col.paths == ("/bin/alpha",) and g_col.one().content is not None
    stat_list_cols: Any = ["can_read"]
    st_list = await fs.stat("/bin/alpha", columns=stat_list_cols, authority=ANN)
    assert st_list.success and st_list.one().can_read is True
    sr_absent = await fs.search("needle", paths=["/bin/does_not_exist"], authority=ANN)
    assert [e.kind for e in sr_absent.errors] == [ErrorKind.not_found]
    await fs.close()

    # 5. Paged glob over /bin + point roots sorting past CATALOGUE_SLICE never skips tools in rest.
    gfs = AsyncVirtualFileSystem()
    for i in range(CATALOGUE_SLICE + 10):
        gfs.add_tool(_make_tool(f"t{i:04d}", f"Tool {i}."))
    gfs.add_tool(_make_tool("z1", "Point root z1."))
    gfs.add_tool(_make_tool("z2", "Point root z2."))
    assert (await gfs.set_posture("/bin", "none", authority=SYSTEM)).success
    for path in (f"/bin/t{CATALOGUE_SLICE + 4:04d}", "/bin/z1", "/bin/z2"):
        assert (await gfs.grant(path, "ann", "list", authority=SYSTEM)).success
    whole_mix = await gfs.glob("*", paths=["/bin", "/bin/z1", "/bin/z2"], authority=ANN)
    drained_mix = await _drain_glob(gfs, "*", paths=["/bin", "/bin/z1", "/bin/z2"], limit=1, authority=ANN)
    assert (
        tuple(r.path for r in drained_mix)
        == whole_mix.paths
        == (
            Path("/bin"),
            Path(f"/bin/t{CATALOGUE_SLICE + 4:04d}"),
            Path("/bin/z1"),
            Path("/bin/z2"),
        )
    )
    await gfs.close()

    # 6. SQLite trailing hidden tool has identical SQL count and failure behavior on after="/bin/alpha".
    s_with = SQLiteStorage(path=tmp_path / "with.db")
    s_without = SQLiteStorage(path=tmp_path / "without.db")
    f_with = AsyncVirtualFileSystem(storage=s_with)
    f_without = AsyncVirtualFileSystem(storage=s_without)
    for target_fs in (f_with, f_without):
        target_fs.add_tool(_make_tool("alpha", "Visible."))
        assert (await target_fs.set_posture("/bin", "none", authority=SYSTEM)).success
        assert (await target_fs.grant("/bin/alpha", "ann", "read", authority=SYSTEM)).success
        assert (await target_fs.ls("/bin", authority=ANN)).success
    f_with.add_tool(_make_tool("zzz_hidden", "Hidden trailing."))
    for call in (
        lambda f: f.ls("/bin", after="/bin/alpha", limit=1, authority=ANN),
        lambda f: f.tree("/bin", after="/bin/alpha", limit=1, authority=ANN),
        lambda f: f.glob("*", paths=["/bin"], after="/bin/alpha", limit=1, authority=ANN),
    ):
        sql_w = recorded(s_with)
        sql_wo = recorded(s_without)
        r_w = await call(f_with)
        r_wo = await call(f_without)
        assert r_w.success == r_wo.success and r_w.rows == r_wo.rows and r_w.next_after == r_wo.next_after
        assert len(sql_w) == len(sql_wo)
    await f_with.close()
    await f_without.close()


# ---------------------------------------------------------------------------
# Scale count test (10,000 tools on SQLite & Postgres)
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("engine", ENGINES)
async def test_ten_thousand_tools_rights_and_page_counts(engine: str, tmp_path: FsPath) -> None:
    """Mutant: ask per-tool rungs_at, exceed 1 posture read, or exceed 2 rungs_at per sparse page."""
    async with _engine_storage(engine, tmp_path) as (fs, storage):
        for i in range(10_000):
            fs.add_tool(_make_tool(f"t{i:05d}", f"Tool {i}."))
        assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success

        # Grant 1 in 100 tools (100 total).
        expected_visible = tuple(Path(f"/bin/t{i:05d}") for i in range(0, 10_000, 100))
        for path in expected_visible:
            assert (await fs.grant(str(path), "ann", "list", authority=SYSTEM)).success

        # Warm shadowed check before counting.
        assert (await fs.stat("/bin", authority=ANN)).success

        rungs_calls = 0
        asked_widths: list[int] = []
        real_rungs_at = storage.rungs_at

        async def _counted_rungs_at(*args: Any, **kwargs: Any) -> Rungs:
            nonlocal rungs_calls
            rungs_calls += 1
            asked_widths.append(len(kwargs["paths"]))
            return await real_rungs_at(*args, **kwargs)

        storage.rungs_at = _counted_rungs_at  # type: ignore[method-assign]

        # Unlimited ls /bin: 1 rungs_at and 1 posture read.
        sql = recorded(storage)
        whole = await fs.ls("/bin", authority=ANN)
        assert whole.success and whole.paths == expected_visible
        assert rungs_calls == 1
        posture_reads = [
            s
            for s in sql
            if (low := " ".join(s.lower().split())).startswith("select")
            and "vfs_grants" in low
            and "path_prefix" in low.partition(" where ")[2]
        ]
        assert len(posture_reads) == 1

        # Sparse 1-in-100: page of 50 asks Slice 1 (CATALOGUE_SLICE + head) then rest -> exactly 2 calls.
        rungs_calls = 0
        asked_widths.clear()
        first_page = await fs.ls("/bin", limit=50, authority=ANN)
        assert first_page.success and len(first_page.rows) == 50
        assert rungs_calls == 2 and asked_widths[0] == CATALOGUE_SLICE + 1

        drained, _ = await _drain_ls(fs, "/bin", limit=50, authority=ANN)
        assert tuple(r.path for r in drained) == expected_visible

        # None granted: page of 50 asks Slice 1 then rest -> exactly 2 calls.
        bob = Authority.of(Principal("bob"))
        rungs_calls = 0
        empty_page = await fs.ls("/bin", limit=50, authority=bob)
        assert empty_page.success and empty_page.rows == () and empty_page.next_after is None
        assert rungs_calls == 2

        # Dense: grant /bin list to carol -> page of 50 finishes in 1 slice call of 256 + head.
        carol = Authority.of(Principal("carol"))
        assert (await fs.grant("/bin", "carol", "list", authority=SYSTEM)).success
        rungs_calls = 0
        asked_widths.clear()
        dense_page = await fs.ls("/bin", limit=50, authority=carol)
        assert dense_page.success and len(dense_page.rows) == 50 and dense_page.next_after is not None
        assert rungs_calls == 1 and asked_widths == [CATALOGUE_SLICE + 1]
