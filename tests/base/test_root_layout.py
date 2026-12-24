"""Tests for the Unix root layout: views, mutation grammar, /dev, /proc, and shadowed rows."""

from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event

from tests.support.base_doubles import BindableStorage
from tests.support.cursor_contract import plan_of
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded, sqlite_steps
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs import base as base_module
from vfs import views as views_module
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import TransportError
from vfs.storage.backends.database import DatabaseStorage
from vfs.tools import shipped_words

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SHIPPED_PATHS = tuple(Path(f"/bin/{word}") for word in shipped_words())
ANON = Authority.anonymous()

BARE = frozenset({"path", "kind"})
VIEW_PATHS = ("/dev", "/mcp", "/trash")
DEV_STREAMS = ("/dev/null", "/dev/stderr", "/dev/stdin", "/dev/stdout")


# ---------------------------------------------------------------------------
# Root listing and tree
# ---------------------------------------------------------------------------


async def test_ls_root_shows_the_three_listed_views_to_system_and_named_caller_under_none_posture() -> None:
    """Mutant: withhold the three view rows or check rights on them, and ann under posture none sees no views."""
    fs = AsyncVirtualFileSystem()
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success

    for who, stored in ((SYSTEM, ("/bin",)), (ANN, ())):
        listed = await fs.ls("/", authority=who)
        assert listed.success
        assert listed.paths == (*stored, "/dev", "/home", "/mcp", "/trash")
        assert all((row.kind, row.populated) == ("directory", BARE) for row in listed.rows if row.path in VIEW_PATHS)
        assert all(row.kind == "directory" for row in listed.rows)

    anon = await fs.ls("/", authority=ANON)
    assert anon.success is False
    assert [e.kind for e in anon.errors] == [ErrorKind.unauthenticated]
    await fs.close()


async def test_ls_root_pages_at_limit_one_with_each_view_once() -> None:
    """Mutant: merge views after paging or drop a frontier key, and limit=1 repeats or skips a view."""
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/a.txt", content="a", authority=SYSTEM)).success
    assert (await fs.write(path="/z.txt", content="z", authority=SYSTEM)).success

    whole = await fs.ls("/", authority=SYSTEM)
    assert whole.success
    assert whole.paths == ("/a.txt", "/bin", "/dev", "/home", "/mcp", "/trash", "/z.txt")

    drained: list[Path] = []
    after: str | None = None
    while True:
        page = await fs.ls("/", after=after, limit=1, authority=SYSTEM)
        assert page.success
        assert len(page.rows) <= 1
        drained.extend(page.paths)
        if page.next_after is None:
            break
        after = str(page.next_after)
    assert tuple(drained) == whole.paths
    await fs.close()


async def test_tree_root_lists_each_view_once_and_never_walks_beneath_it() -> None:
    """Mutant: walk beneath /dev in tree /, and /dev/null appears in tree /."""
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/docs/a.md", content="hi", parents=True, authority=SYSTEM)).success

    treed = await fs.tree("/", authority=SYSTEM)
    assert treed.success
    assert tuple(p for p in treed.paths if not p.startswith("/bin/")) == (
        "/bin",
        "/dev",
        "/docs",
        "/docs/a.md",
        "/home",
        "/mcp",
        "/trash",
    )
    assert sorted(p for p in treed.paths if p.startswith("/bin/")) == sorted(SHIPPED_PATHS)
    for view in VIEW_PATHS:
        [row] = [r for r in treed.rows if r.path == view]
        assert (row.kind, row.populated) == ("directory", BARE)
    await fs.close()


async def test_ls_root_adds_no_storage_statement() -> None:
    """Mutant: query the storage for views on ls /, and the router issues more statements than storage.ls."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/docs/a.md", content="hi", parents=True, authority=SYSTEM)).success

    # Warm the first-use shadowed-row check before measuring steady-state ls /.
    assert (await fs.ls("/", authority=SYSTEM)).success

    via_router = recorded(storage)
    assert (await fs.ls("/", authority=SYSTEM)).success
    router_count = len(via_router.verbs())

    via_storage = recorded(storage)
    assert (await storage.ls(path=Path("/"), authority=SYSTEM)).success
    storage_count = len(via_storage.verbs())

    assert router_count == storage_count
    await fs.close()


# ---------------------------------------------------------------------------
# Mutation grammar at views and inside mounts
# ---------------------------------------------------------------------------


async def test_mutations_at_views_are_refused_invalid_with_zero_statements() -> None:
    """Mutant: drop the root-view grammar check, and writes beneath /mcp reach storage."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/seed.txt", content="seed", authority=SYSTEM)).success
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)

    stmts = recorded(storage)
    calls = [
        fs.write(path="/mcp/x", content="x", parents=True, authority=SYSTEM),
        fs.mkdir("/mcp/x", parents=True, authority=SYSTEM),
        fs.delete("/mcp/x", authority=SYSTEM),
        fs.move("/seed.txt", "/mcp/x", authority=SYSTEM),
        fs.copy("/seed.txt", "/mcp/x", authority=SYSTEM),
        fs.copy("/mcp/x", "/copied.txt", authority=SYSTEM),
        fs.copy("/mcp/x", "/data/copied.txt", authority=SYSTEM),
        fs.copy("/data/x", "/mcp/x", authority=SYSTEM),
        fs.edit("/mcp/x", old="a", new="b", authority=SYSTEM),
        fs.restore("/trash/mcp/x", authority=SYSTEM),
        fs.restore("/trash/seed.txt", to="/mcp/x", authority=SYSTEM),
    ]
    for coro in calls:
        res = await coro
        assert res.success is False
        assert [e.kind for e in res.errors] == [ErrorKind.invalid]
        assert "Cannot write beneath '/mcp': vfs serves what is there" in (res.error_message or "")
    assert stmts == []

    # Inside a mount, /data/bin/x is ordinary (including copy out of it).
    in_mount = await fs.write(path="/data/bin/x", content="ok", parents=True, authority=SYSTEM)
    assert in_mount.success
    assert (await fs.copy("/data/bin/x", "/data/copied", authority=SYSTEM)).success
    assert (await fs.read("/data/copied", authority=SYSTEM)).one().content == "ok"
    await fs.close()


async def test_every_mutation_refused_at_the_trash_view_says_the_one_view_refusal() -> None:
    """Mutant: word a copy out of /trash, or a restore at a mount's trash head, with the storage's own words."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    for path in ("/docs/a.md", "/data/c.md"):
        assert (await fs.write(path=path, content="x", parents=True, authority=SYSTEM)).success
        assert (await fs.delete(path, authority=SYSTEM)).success
    assert (await fs.write(path="/live.md", content="x", authority=SYSTEM)).success

    words = "Invalid: Cannot write beneath '/trash': vfs serves what is there"
    for target in ("/trash", "/trash/data", "/trash/docs/a.md", "/trash/data/c.md"):
        calls = [
            fs.write(path=target, content="x", authority=SYSTEM),
            fs.mkdir(target, authority=SYSTEM),
            fs.delete(target, authority=SYSTEM),
            fs.move(target, "/x.md", authority=SYSTEM),
            fs.move("/live.md", target, authority=SYSTEM),
            fs.copy(target, "/x.md", authority=SYSTEM),
            fs.copy(target, "/data/x.md", authority=SYSTEM),
            fs.copy("/live.md", target, authority=SYSTEM),
            fs.edit(target, old="x", new="y", authority=SYSTEM),
        ]
        if target in ("/trash", "/trash/data"):
            calls.append(fs.restore(target, authority=SYSTEM))
        for coro in calls:
            res = await coro
            assert [(e.kind, str(e.path), e.message) for e in res.errors] == [(ErrorKind.invalid, target, words)]
    await fs.close()


async def test_the_grant_verbs_are_refused_at_a_view_that_judges_no_right() -> None:
    """Mutant: store a posture at /dev that no read of the view asks, and answer it as set."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    stmts = recorded(storage)
    for target in ("/dev", "/dev/null", "/proc", "/proc/mounts"):
        view = "/" + target.split("/")[1]
        for coro in (
            fs.grant(target, "ann", "read", authority=SYSTEM),
            fs.revoke(target, "ann", authority=SYSTEM),
            fs.set_posture(target, "none", authority=SYSTEM),
            fs.grants(target, authority=SYSTEM),
        ):
            res = await coro
            assert [(e.kind, str(e.path)) for e in res.errors] == [(ErrorKind.invalid, target)]
            assert f"no right is stored beneath '{view}'" in res.errors[0].message
    assert stmts == []

    # A connected server is shown by the rights at its path, so /mcp takes them; so does /dev inside a mount.
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    for target in ("/mcp", "/mcp/gh", "/data/dev"):
        assert (await fs.set_posture(target, "none", authority=SYSTEM)).success
    await fs.close()


# ---------------------------------------------------------------------------
# /dev, /proc, empty views, batches, fanout, and posture
# ---------------------------------------------------------------------------


async def test_dev_lists_the_four_streams_and_answers_reads_and_shell_lines() -> None:
    """Mutant: omit /dev handling, and ls /dev or read /dev/null fails or hits storage."""
    fs = AsyncVirtualFileSystem()

    listed = await fs.ls("/dev", authority=ANN)
    assert listed.success
    assert listed.paths == DEV_STREAMS
    assert all((row.kind, row.populated) == ("file", BARE) for row in listed.rows)
    assert (await fs.stat("/dev", authority=ANN)).one().kind == "directory"
    tree_dev = await fs.tree("/dev", max_depth=1, authority=ANN)
    assert tree_dev.success and tree_dev.paths == DEV_STREAMS
    assert [e.kind for e in (await fs.tree("/dev", max_depth=0, authority=ANN)).errors] == [ErrorKind.invalid]

    for stream in DEV_STREAMS:
        st = await fs.stat(stream, authority=ANN)
        assert st.success
        assert (st.one().path, st.one().kind, st.one().populated) == (Path(stream), "file", BARE)

    null = await fs.read("/dev/null", authority=ANN)
    assert null.success
    assert null.one().content == ""
    assert null.one().size_bytes == 0

    null_bytes = await fs.read("/dev/null", columns=frozenset({"data", "mime_type"}), range=(5, 10), authority=ANN)
    assert null_bytes.success
    row = null_bytes.one()
    assert (row.data, row.mime_type, row.range_start, row.range_length, row.range_verified) == (
        b"",
        "text/plain",
        5,
        0,
        False,
    )

    assert [e.kind for e in (await fs.read("/dev/null", version=1, authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.read("/dev", authority=ANN)).errors] == [ErrorKind.wrong_kind]
    assert [e.kind for e in (await fs.versions("/dev", authority=ANN)).errors] == [ErrorKind.wrong_kind]
    assert [e.kind for e in (await fs.versions("/dev/null", authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.stat("/dev/missing", authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.versions("/dev/missing", authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.stat("/dev/null/sub", authority=ANN)).errors] == [ErrorKind.wrong_kind]
    assert [e.kind for e in (await fs.versions("/dev/null/sub", authority=ANN)).errors] == [ErrorKind.wrong_kind]

    for stream in ("/dev/stdin", "/dev/stdout", "/dev/stderr"):
        res = await fs.read(stream, authority=ANN)
        assert res.success is False
        assert [(e.kind, e.path) for e in res.errors] == [(ErrorKind.invalid, Path(stream))]
        assert "a stream belongs to a line of the shell" in (res.error_message or "")

    # Inside a line, ls /dev lists the four streams and redirections behave as Unix.
    ls_line = await fs.cli("ls /dev", authority=ANN)
    assert ls_line.success and ls_line.exit_code == 0
    assert ls_line.stdout.splitlines() == ["null", "stderr", "stdin", "stdout"]

    cat_null = await fs.cli("cat /dev/null", authority=ANN)
    assert cat_null.success and cat_null.exit_code == 0 and cat_null.stdout == ""

    red_null = await fs.cli("echo x > /dev/null", authority=ANN)
    assert red_null.success and red_null.exit_code == 0 and red_null.stdout == ""

    cat_stdin = await fs.cli("cat < /dev/stdin", stdin=b"hello\n", authority=ANN)
    assert cat_stdin.success and cat_stdin.exit_code == 0 and cat_stdin.stdout == "hello\n"
    await fs.close()


async def test_proc_and_empty_views_answer_single_batch_and_fanout_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: route view reads to storage, and empty views or mixed batches fail or hit storage."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/docs/a.md", content="hello", parents=True, authority=SYSTEM)).success

    # /proc is held and absent.
    assert "/proc" not in (await fs.ls("/", authority=SYSTEM)).paths
    assert [(e.kind, e.path) for e in (await fs.stat("/proc", authority=SYSTEM)).errors] == [
        (ErrorKind.not_found, Path("/proc"))
    ]

    # Empty listed views answer as empty directories.
    assert (await fs.stat("/bin", authority=ANN)).one().kind == "directory"
    assert (await fs.ls("/bin", authority=ANN)).paths == SHIPPED_PATHS
    assert (await fs.tree("/mcp", authority=ANN)).paths == ()
    assert [e.kind for e in (await fs.read("/bin", authority=ANN)).errors] == [ErrorKind.wrong_kind]
    assert [e.kind for e in (await fs.versions("/bin", authority=ANN)).errors] == [ErrorKind.wrong_kind]
    assert [e.kind for e in (await fs.stat("/bin/nope", authority=ANN)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.versions("/bin/nope", authority=ANN)).errors] == [ErrorKind.not_found]

    # locate(exists=True) answers views through the view layer with zero root-storage statements.
    stmts = recorded(storage)
    loc_dev = await fs.locate("/dev", exists=True, authority=ANN)
    loc_null = await fs.locate("/dev/null", exists=True, authority=ANN)
    loc_proc = await fs.locate("/proc", exists=True, authority=ANN)
    loc_sub = await fs.locate("/dev/null/sub", exists=True, authority=ANN)
    assert (loc_dev.exists, loc_dev.kind, loc_dev.note) == (True, "directory", None)
    assert (loc_null.exists, loc_null.kind, loc_null.note) == (True, "file", None)
    assert (loc_proc.exists, loc_proc.kind, loc_proc.note) == (False, None, None)
    assert loc_sub.exists is None and loc_sub.note is not None
    assert stmts == []
    loc_bin = await fs.locate("/bin", exists=True, authority=ANN)
    assert (loc_bin.exists, loc_bin.kind, loc_bin.note) == (True, "directory", None)

    # Batched view-only and mixed view + stored reads.
    batch_stat = await fs.stat(paths=["/dev/null", "/bin", "/proc"], authority=ANN)
    assert batch_stat.paths == ("/bin", "/dev/null")
    assert [(e.kind, e.path) for e in batch_stat.errors] == [(ErrorKind.not_found, Path("/proc"))]

    mixed_read = await fs.read(paths=["/dev/null", "/docs/a.md"], authority=SYSTEM)
    assert mixed_read.success
    assert {str(r.path): r.content for r in mixed_read.rows} == {"/dev/null": "", "/docs/a.md": "hello"}

    batch_versions = await fs.versions(paths=["/dev/null", "/bin/nope"], authority=ANN)
    assert [e.kind for e in batch_versions.errors] == [ErrorKind.not_found, ErrorKind.not_found]

    # traverse on view paths (single and batched) answers empty Graph without touching root storage.
    stmts.clear()
    for trav in (
        await fs.traverse("outbound", "/dev", authority=ANN),
        await fs.traverse("outbound", "/proc", authority=ANN),
        await fs.traverse("outbound", paths=["/mcp", "/dev/null"], authority=ANN),
    ):
        assert trav.success and trav.nodes == () and trav.edges == ()
    assert stmts == []

    # Scoped fanout over views alone (including file roots and root self-matches) and mixed with stored roots.
    glob_dev = await fs.glob("*", paths=["/dev"], authority=ANN)
    assert glob_dev.success and glob_dev.paths == ("/dev", *DEV_STREAMS)
    glob_dev_files = await fs.glob("*", paths=["/dev"], kind="file", authority=ANN)
    assert glob_dev_files.success and glob_dev_files.paths == DEV_STREAMS
    glob_dev_self = await fs.glob("dev", paths=["/dev"], authority=ANN)
    assert glob_dev_self.success and glob_dev_self.paths == ("/dev",)
    glob_null = await fs.glob("*", paths=["/dev/null"], authority=ANN)
    assert glob_null.success and glob_null.paths == ("/dev/null",)
    glob_null_name = await fs.glob("null", paths=["/dev/null"], authority=ANN)
    assert glob_null_name.success and glob_null_name.paths == ("/dev/null",)
    glob_bin = await fs.glob("bin", paths=["/bin"], authority=ANN)
    assert glob_bin.success and glob_bin.paths == ("/bin",)
    glob_cap = await fs.glob("*", paths=["/dev"], max_count=2, authority=ANN)
    assert glob_cap.success and len(glob_cap.rows) == 2
    glob_mixed = await fs.glob("*", paths=["/dev", "/docs"], authority=SYSTEM)
    assert glob_mixed.success and set(glob_mixed.paths) == {"/dev", *DEV_STREAMS, "/docs", "/docs/a.md"}

    glob_multi = await fs.glob(
        "*",
        paths=["/dev", "/dev/null", "/dev/null/sub", "/dev/missing", "/proc", "/bin", "/bin/missing"],
        authority=ANN,
    )
    assert sorted(glob_multi.paths) == sorted(("/bin", *SHIPPED_PATHS, "/dev", *DEV_STREAMS))
    assert sorted(e.kind for e in glob_multi.errors) == sorted(
        [ErrorKind.wrong_kind, ErrorKind.not_found, ErrorKind.not_found, ErrorKind.not_found]
    )
    assert (await fs.grep("hello", paths=["/dev"], authority=ANN)).paths == ()
    assert (await fs.grep("hello", paths=["/dev", "/docs"], authority=SYSTEM)).paths == ("/docs/a.md",)

    # Wall-time truncation in view fanout adds a truncated warning.
    async def timed_out(*_args: Any) -> tuple[list[Any], bool]:
        return [], False

    monkeypatch.setattr(views_module, "judge_in_hand", timed_out)
    cut = await fs.glob("*", paths=["/dev"], authority=ANN)
    assert [e.kind for e in cut.errors] == [ErrorKind.truncated]
    await fs.close()


@pytest.mark.parametrize("op", ["stat", "read"])
async def test_a_mixed_root_batch_rebases_each_path_once_to_split_it(op: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: rebase a path again for each test of the split, and the calls grow faster than twice the batch."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    rebase = base_module.rebase_face_path
    calls = 0

    def counted(local: Path, mount: Path) -> Path:
        nonlocal calls
        calls += 1
        return rebase(local, mount)

    monkeypatch.setattr(base_module, "rebase_face_path", counted)
    per_size = []
    for size in (100, 200):
        calls = 0
        paths = ["/dev", *(f"/d/f{i}.md" for i in range(size)), "/trash/mcp/x.md"]
        answer = await getattr(fs, op)(paths=paths, authority=SYSTEM)
        assert (ErrorKind.not_found, Path("/trash/mcp/x.md")) in [(e.kind, e.path) for e in answer.errors]
        per_size.append(calls)
    # The gate rebases each path once and the split once more.
    assert per_size[1] - per_size[0] == 2 * 100, per_size
    await fs.close()


async def test_views_enforce_anonymous_posture_hop_budget_and_transport_errors() -> None:
    """Mutant: hardcode level='list' or omit batch hop budget on views, and posture/budget rules break."""
    fs = AsyncVirtualFileSystem()
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success

    # Under posture 'none', anonymous view calls refuse with unauthenticated stamped at target path(s).
    for coro, expected_paths in (
        (fs.ls("/dev", authority=ANON), [Path("/dev")]),
        (fs.stat("/dev/null", authority=ANON), [Path("/dev/null")]),
        (fs.stat(paths=["/dev/null", "/mcp"], authority=ANON), [Path("/dev/null"), Path("/mcp")]),
        (fs.glob("*", paths=["/dev"], authority=ANON), [Path("/dev")]),
        (fs.traverse("outbound", "/dev", authority=ANON), [Path("/dev")]),
        (fs.restore("/trash/a.md", authority=ANON), [Path("/trash/a.md")]),
    ):
        res = await coro
        assert res.success is False
        assert [(e.kind, e.path) for e in res.errors] == [(ErrorKind.unauthenticated, p) for p in expected_paths]
    loc_denied = await fs.locate("/dev/null", exists=True, authority=ANON)
    assert loc_denied.exists is None and loc_denied.note is not None

    # Under posture 'list', list-rung verbs pass while read-rung verbs refuse unauthenticated at the target path.
    assert (await fs.set_posture("/", "list", authority=SYSTEM)).success
    assert (await fs.stat("/dev/null", authority=ANON)).success
    assert (await fs.ls("/dev", authority=ANON)).success
    assert (await fs.glob("*", paths=["/dev/null"], authority=ANON)).success
    assert (await fs.traverse("outbound", "/dev", authority=ANON)).success
    for coro, expected_path in (
        (fs.read("/dev/null", authority=ANON), Path("/dev/null")),
        (fs.read("/dev/stdin", authority=ANON), Path("/dev/stdin")),
        (fs.versions("/dev/null", authority=ANON), Path("/dev/null")),
        (fs.grep("hello", paths=["/dev"], authority=ANON), Path("/dev")),
        (fs.search("hello", paths=["/dev"], authority=ANON), Path("/dev")),
    ):
        res = await coro
        assert res.success is False
        assert [(e.kind, e.path) for e in res.errors] == [(ErrorKind.unauthenticated, expected_path)]
    await fs.close()

    # Hop budget exhaustion refuses both single and batched view listings before answering.
    zero_hop = AsyncVirtualFileSystem(hop_budget=0)
    for coro in (
        zero_hop.ls("/dev", authority=ANN),
        zero_hop.stat("/dev/null", authority=ANN),
        zero_hop.stat(paths=["/dev/null", "/mcp"], authority=ANN),
        zero_hop.ls(paths=["/dev", "/mcp"], authority=ANN),
    ):
        assert [e.kind for e in (await coro).errors] == [ErrorKind.budget_exhausted]
    await zero_hop.close()

    # A TransportError from holds() during anonymous view check surfaces as backend_unavailable.
    class BrokenHolds(BindableStorage):
        async def holds(self, *, authority: Authority | None = None, **kwargs: Any) -> Any:
            msg = "down"
            raise TransportError(msg)

    broken = AsyncVirtualFileSystem(storage=BrokenHolds())
    assert [e.kind for e in (await broken.ls("/dev", authority=ANON)).errors] == [ErrorKind.backend_unavailable]
    await broken.close()

    # A root storage without glob refuses scoped glob on a view with unsupported.
    no_glob = BindableStorage(caps=frozenset({"read", "stat", "ls", "tree"}))
    limited = AsyncVirtualFileSystem(storage=no_glob)
    assert [e.kind for e in (await limited.glob("*", paths=["/dev"], authority=ANN)).errors] == [ErrorKind.unsupported]
    await limited.close()


# ---------------------------------------------------------------------------
# Shadowed rows in a root storage and unscoped pattern verbs
# ---------------------------------------------------------------------------


async def test_shadowed_root_row_is_hidden_and_logged_once(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: skip the first-use shadowed probe, leak via traverse/restore, or repeat it on every call."""
    reused = InMemoryStorage()
    setup = AsyncVirtualFileSystem()
    await setup.add_mount(reused, "/data", owned=False, authority=SYSTEM)
    assert (await setup.write(path="/data/mcp/x.md", content="hidden", parents=True, authority=SYSTEM)).success
    assert (await setup.write(path="/data/mcp/gone.md", content="gone", parents=True, authority=SYSTEM)).success
    assert (await setup.delete("/data/mcp/gone.md", authority=SYSTEM)).success
    assert (await setup.write(path="/data/trash/delme.md", content="del", parents=True, authority=SYSTEM)).success
    assert (await setup.delete("/data/trash/delme.md", authority=SYSTEM)).success
    assert (await setup.write(path="/data/mcp-foo.md", content="sibling", authority=SYSTEM)).success
    assert (await setup.write(path="/data/docs/a.md", content="visible", parents=True, authority=SYSTEM)).success
    assert (await setup.write(path="/data/docs/gone.md", content="restorable", parents=True, authority=SYSTEM)).success
    assert (await setup.delete("/data/docs/gone.md", authority=SYSTEM)).success
    assert (
        await setup.mkedge(source="/data/docs/a.md", target="/data/mcp/x.md", edge_type="uses", authority=SYSTEM)
    ).success
    assert (
        await setup.mkedge(source="/data/mcp/x.md", target="/data/docs/a.md", edge_type="back", authority=SYSTEM)
    ).success
    await setup.close()

    # A transient failure during the shadowed probe retries on the next call and still logs once.
    transient = AsyncVirtualFileSystem(storage=reused)
    real_glob = reused.glob
    failed_once = False

    async def flaky_glob(*args: Any, **kwargs: Any) -> Any:
        nonlocal failed_once
        if not failed_once:
            failed_once = True
            msg = "transient"
            raise TransportError(msg)
        return await real_glob(*args, **kwargs)

    monkeypatch.setattr(reused, "glob", flaky_glob)
    with caplog.at_level(logging.WARNING, logger="vfs.base"):
        assert (await transient.read("/docs/a.md", authority=SYSTEM)).success
        assert not [r for r in caplog.records if r.levelno == logging.WARNING]
        assert (await transient.read("/docs/a.md", authority=SYSTEM)).success
    transient_warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(transient_warnings) == 2 and any("mcp" in w for w in transient_warnings)
    monkeypatch.undo()
    caplog.clear()

    fs = AsyncVirtualFileSystem(storage=reused)
    stmts = recorded(reused)
    with caplog.at_level(logging.WARNING, logger="vfs.base"):
        first_read, second_concurrent = await asyncio.gather(
            fs.read("/docs/a.md", authority=SYSTEM),
            fs.read("/mcp-foo.md", authority=SYSTEM),
        )
    assert first_read.success and first_read.one().content == "visible"
    assert second_concurrent.success and second_concurrent.one().content == "sibling"

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert any("mcp" in w and "mount this storage beneath the root to read it" in w for w in warnings)

    # First call issued exactly one extra SQL statement for the four view names; subsequent calls issue none.
    stmts.clear()
    second_read = await fs.read("/docs/a.md", authority=SYSTEM)
    assert second_read.success
    steady_count = len(stmts.verbs())

    fresh_fs = AsyncVirtualFileSystem(storage=reused)
    stmts.clear()
    with caplog.at_level(logging.WARNING, logger="vfs.base"):
        assert (await fresh_fs.read("/docs/a.md", authority=SYSTEM)).success
    first_count = len(stmts.verbs())
    assert first_count == steady_count + 1

    # Shadowed row is never shown through ls, tree, glob, grep, or traverse (nodes or edges).
    ls_mcp = await fs.ls("/mcp", authority=SYSTEM)
    assert ls_mcp.success and ls_mcp.paths == ()
    assert "/mcp/x.md" not in (await fs.tree("/", authority=SYSTEM)).paths
    unscoped = (await fs.glob("**", authority=SYSTEM)).paths
    assert tuple(p for p in unscoped if p != "/bin" and not p.startswith("/bin/")) == (
        "/home",
        "/docs",
        "/docs/a.md",
        "/mcp-foo.md",
    )
    assert (await fs.grep("hidden", authority=SYSTEM)).paths == ()
    walk_from_visible = await fs.traverse("outbound", "/docs/a.md", authority=SYSTEM)
    assert walk_from_visible.success and walk_from_visible.paths == ("/docs/a.md",) and walk_from_visible.edges == ()
    walk_from_shadow = await fs.traverse("outbound", "/mcp/x.md", authority=SYSTEM)
    assert walk_from_shadow.nodes == () and walk_from_shadow.edges == ()
    assert walk_from_shadow.errors == []

    # Neither old seam restore nor restore targeting a root view mutates shadowed rows in root storage.
    assert [e.kind for e in (await fs.restore("/.vfs/trash/mcp/gone.md", authority=SYSTEM)).errors] == [
        ErrorKind.invalid
    ]
    assert [e.kind for e in (await fs.restore("/trash/mcp/gone.md", authority=SYSTEM)).errors] == [ErrorKind.invalid]
    assert [e.kind for e in (await fs.restore("/trash/trash/delme.md", authority=SYSTEM)).errors] == [ErrorKind.invalid]
    assert [
        e.kind for e in (await fs.restore("/trash/mcp/gone.md", to="/docs/escaped.md", authority=SYSTEM)).errors
    ] == [ErrorKind.invalid]
    assert (await fs.ls("/trash", authority=SYSTEM)).paths == ("/trash/docs/gone.md",)
    assert (await fs.tree("/trash", authority=SYSTEM)).paths == ("/trash/docs", "/trash/docs/gone.md")
    for above in ("/trash/mcp", "/trash/trash"):
        assert [e.kind for e in (await fs.stat(above, authority=SYSTEM)).errors] == [ErrorKind.not_found]
    assert (await fs.glob("**", paths=("/trash",), authority=SYSTEM)).paths == ("/trash", "/trash/docs/gone.md")
    assert (await fs.grep("gone", paths=("/trash",), authority=SYSTEM)).paths == ()
    assert (await fs.search("gone", paths=("/trash",), authority=SYSTEM)).paths == ()
    assert [e.kind for e in (await fs.stat("/trash/mcp/gone.md", authority=SYSTEM)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.read("/trash/mcp/gone.md", authority=SYSTEM)).errors] == [ErrorKind.not_found]
    mixed_stat = await fs.stat(paths=["/docs/a.md", "/trash/mcp/gone.md"], authority=SYSTEM)
    assert mixed_stat.paths == ("/docs/a.md",)
    assert [(e.kind, e.path) for e in mixed_stat.errors] == [(ErrorKind.not_found, Path("/trash/mcp/gone.md"))]
    assert [e.kind for e in (await fs.restore("/trash/delme.md", authority=SYSTEM)).errors] == [ErrorKind.not_found]
    assert [e.kind for e in (await fs.restore("/trash/delme.md", to="/docs/escaped.md", authority=SYSTEM)).errors] == [
        ErrorKind.not_found
    ]
    assert [e.kind for e in (await fs.restore(paths=["/trash/delme.md"], authority=SYSTEM)).errors] == [
        ErrorKind.not_found
    ]
    restored = await fs.restore(paths=["/trash/docs/gone.md"], authority=SYSTEM)
    assert restored.success and restored.paths == ("/docs/gone.md",)
    assert (await reused.stat(path=Path("/mcp/gone.md"), authority=SYSTEM)).success is False
    assert (await reused.stat(path=Path("/trash/delme.md"), authority=SYSTEM)).success is False

    # Restore /docs/gone.md back to deleted before checking tree / paging expectation.
    assert (await fs.delete("/docs/gone.md", authority=SYSTEM)).success

    drained_tree: list[Path] = []
    after: str | None = None
    while True:
        page = await fs.tree("/", after=after, limit=1, authority=SYSTEM)
        assert page.success
        drained_tree.extend(page.paths)
        if page.next_after is None:
            break
        after = str(page.next_after)
    assert tuple(p for p in drained_tree if not p.startswith("/bin/")) == (
        "/bin",
        "/dev",
        "/docs",
        "/docs/a.md",
        "/home",
        "/mcp",
        "/mcp-foo.md",
        "/trash",
    )
    await transient.close()
    await fresh_fs.close()
    await fs.close()


async def test_callers_waiting_on_a_failing_shadowed_probe_share_its_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: each caller queued behind a failed probe runs its own, or a later call stops retrying."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    attempts = 0
    release = asyncio.Event()

    async def failing_glob(*args: Any, **kwargs: Any) -> Any:
        nonlocal attempts
        attempts += 1
        await release.wait()
        msg = "down"
        raise TransportError(msg)

    monkeypatch.setattr(storage, "glob", failing_glob)
    release.set()
    assert (await fs.write(path="/a.md", content="x", authority=SYSTEM)).success
    assert attempts == 1
    release.clear()
    calls = [asyncio.create_task(fs.stat("/a.md", authority=SYSTEM)) for _ in range(20)]
    for _ in range(100):
        await asyncio.sleep(0)
    release.set()
    assert all(r.success for r in await asyncio.gather(*calls))
    assert attempts == 2
    assert (await fs.stat("/a.md", authority=SYSTEM)).success
    assert attempts == 3
    await fs.close()


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
async def test_shadowed_probe_seeks_four_keys_whatever_the_corpus(env_var: str | None, tmp_path: pathlib.Path) -> None:
    """Mutant: probe the four names by a pattern the engine cannot key, and the first call walks every row."""
    async with _root_storage(env_var, tmp_path) as storage:
        costs = []
        for start, end in ((0, 1_000), (1_000, 8_000)):
            # The file system of the step before closed the storage it was given.
            assert (await storage.first_touch()).success
            entries = [Entry(path=Path(f"/docs/f{i:05}.md"), content="x") for i in range(start, end)]
            assert (await storage.write(entries=entries, parents=True)).success
            costs.append(await _shadowed_probe_cost(storage, tmp_path / "root.db"))
        small, large = costs
        assert small == large and small[0] == [], costs


async def test_unscoped_glob_and_grep_match_nothing_inside_a_view() -> None:
    """Mutant: match views in unscoped glob or grep, and /dev or deleted rows appear."""
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/docs/a.md", content="quaggaroo", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/docs/gone.md", content="quaggaroo", authority=SYSTEM)).success
    assert (await fs.delete("/docs/gone.md", authority=SYSTEM)).success

    globbed = await fs.glob("**", authority=SYSTEM)
    assert globbed.success
    assert tuple(p for p in globbed.paths if p != "/bin" and not p.startswith("/bin/")) == (
        "/home",
        "/docs",
        "/docs/a.md",
    )
    assert sorted(p for p in globbed.paths if p.startswith("/bin/")) == sorted(SHIPPED_PATHS)

    grepped = await fs.grep("quaggaroo", authority=SYSTEM)
    assert grepped.success
    assert grepped.paths == ("/docs/a.md",)
    await fs.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _root_storage(env_var: str | None, tmp_path: pathlib.Path) -> AsyncGenerator[DatabaseStorage]:
    """A root storage: a SQLite file at ``root.db`` under *tmp_path*, or a schema of its own on the named server."""
    if env_var is None:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path / 'root.db'}")
        try:
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var) as served:
        yield served


async def _shadowed_probe_cost(storage: DatabaseStorage, database: pathlib.Path) -> tuple[list[str], int]:
    """A new file system's shadowed probe: the engine's walks of the entries table, and the work it does.

    On SQLite the walks are the plan's steps that are no equality seek (a scan, or a range on a key) and the
    work its hundreds of VM steps; on Postgres the walks are left to the work, the rows its scans visit.
    """
    sent: list[tuple[str, Any]] = []

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        sent.append((statement, parameters))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.stat("/docs", authority=SYSTEM)).success
    finally:
        event.remove(engine, "before_cursor_execute", record)
        await fs.close()
    [(sql, parameters)] = [(s, p) for s, p in sent if "/proc" in tuple(p)]
    if engine.dialect.name != "sqlite":
        _indexes, visited = await plan_of(storage, sql, parameters)
        assert visited is not None
        return [], visited
    async with storage._host.engine.connect() as conn:
        plan = (await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, parameters)).all()
    details = [str(row[-1]) for row in plan]
    walks = [d for d in details if d.startswith("SCAN") or (d.startswith("SEARCH") and re.search("[<>]", d))]
    return walks, sqlite_steps(str(database), sql, tuple(parameters))
