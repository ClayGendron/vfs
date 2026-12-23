"""Tests for the router-served ``/bin`` head: rights, non-leakage, admission, pattern verbs, and scale counts."""

from __future__ import annotations

import asyncio
import base64
import collections
import dataclasses
import datetime
import decimal
import enum
import gc
import inspect
import json
import logging
import pickle
import subprocess
import sys
import threading
import uuid
import warnings
from collections.abc import Mapping
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import TYPE_CHECKING, Annotated, Any, Literal, cast

import mcp.types as types
import pydantic_core
import pytest
from mcp.server.lowlevel.server import Server
from pydantic import AfterValidator, BaseModel, Field
from pydantic_core import PydanticCustomError
from sqlalchemy import select

from mcp import Client
from tests.support.base_doubles import BindableStorage, RecorderStorage, RunnerStorage
from tests.support.clocks import MovedClock
from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore
from tests.support.server_schemas import server_storage
from tests.support.statements import recorded
from vfs import (
    AsyncToolContext,
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    Edge,
    EditOperation,
    Entry,
    InMemoryStorage,
    Principal,
    SessionLabel,
    SQLiteStorage,
    Step,
    Tool,
    ToolContext,
    ToolError,
    TwoPathOperation,
    policy,
    tool,
)
from vfs import base as base_module
from vfs import binding as binding_module
from vfs import catalogue as catalogue_module
from vfs import offload as offload_module
from vfs import tool_context as tool_context_module
from vfs import tool_input as tool_input_module
from vfs.call_ids import current_call
from vfs.catalogue import (
    TOOL_CHECK_OFFLOAD_BYTES,
    TOOL_CHECK_OFFLOAD_VALUES,
    TOOL_INPUT_BYTES,
    TOOL_OUTPUT_BYTES,
    callable_by,
)
from vfs.deadline import row_ceiling, verb_ceilings
from vfs.kernel_store.stamps import Stamp, stamps_in_turn
from vfs.kernel_store.turns import NO_TURN
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as mcp_transport_module
from vfs.mcp_servers.snapshot import build_snapshot
from vfs.offload import MEASURE_OFFLOAD_ITEMS, VerifyOffload
from vfs.ops import VERB_RUNGS
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, Outcome, ResultError, Rows, Run, Rungs, Severity, classified
from vfs.session import _SESSION_METHODS
from vfs.steps import ExecStep, LsStep, MkedgeStep, ReadStep, StatStep, WriteStep
from vfs.storage import TransportError
from vfs.storage.backends.database import grep as storage_grep_module
from vfs.tool_context import build_tool_context
from vfs.tools import shipped_words

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Coroutine, Iterator
    from concurrent.futures import Executor
    from pathlib import Path as FsPath

    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.ops import Op
    from vfs.pattern_matching import ContentMatcher
    from vfs.session import AsyncSession
    from vfs.storage.backends.database import DatabaseStorage
    from vfs.tool_context import VerbHost

SYSTEM = Authority.system()
CATALOGUE_SLICE = 256
ANN = Authority.of(Principal("ann"))
ANON = Authority.anonymous()
BARE = frozenset({"path", "kind"})
SHIPPED_PATHS = tuple(Path(f"/bin/{word}") for word in shipped_words())
# Seconds no slow runner uses up: a call past it was cut by a test that moved the clock.
_LONG_DEADLINE = 300.0


# The keyword each verb that takes pairs or edges takes its batch by.
_BATCH_OF = {"mkedge": "edges", "rmedge": "edges", "copy": "copies", "move": "moves"}


def _tools_of(paths: tuple[Path, ...]) -> tuple[Path, ...]:
    """The paths of a listing less the words vfs ships, which every named caller is shown."""
    return tuple(path for path in paths if path not in SHIPPED_PATHS)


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


async def _cut_while_queued(
    fs: AsyncVirtualFileSystem, clock: MovedClock, *calls: Coroutine[Any, Any, Run]
) -> list[Run]:
    """The answers of *calls* where every deadline passes once all of them are queued for a tool place."""
    running = [asyncio.create_task(call) for call in calls]
    while fs._tool_places.waiting_count < len(running):
        assert not any(call.done() for call in running), "a call was answered before it was queued"
        await asyncio.sleep(0)
    clock.advance(_LONG_DEADLINE)
    return await asyncio.gather(*running)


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
    assert bin_ls.success and bin_ls.paths == SHIPPED_PATHS and bin_ls.errors == []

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
    assert (row_read.path, row_read.kind, row_read.source) == (Path("/bin/t_read"), "file", "text")
    assert row_read.size_bytes is not None and row_read.size_bytes > 0
    assert row_read.executable is True
    assert row_read.content is None
    # A tool's row is a stored file's row: a version, a hash and the times of its write.
    for stored in ("version", "vid", "created_at", "updated_at", "content_hash"):
        assert getattr(row_read, stored) is not None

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
        # A listing carries no body, at /bin as at any file.
        col_res = await col_call
        assert col_res.success and col_res.one().content is None

    # ls /bin whole and limit=1.
    ls_whole = await fs.ls("/bin", authority=ANN)
    assert ls_whole.success and _tools_of(ls_whole.paths) == ("/bin/t_list", "/bin/t_read")
    by_path = {row.path: row for row in ls_whole.rows}
    assert by_path[Path("/bin/t_list")].populated == BARE
    assert by_path[Path("/bin/t_read")].source == "text"
    ls_paged, _ = await _drain_ls(fs, "/bin", limit=1, authority=ANN)
    assert tuple(ls_paged) == ls_whole.rows

    # tree /bin whole and limit=1.
    tree_whole = await fs.tree("/bin", authority=ANN)
    assert tree_whole.success and _tools_of(tree_whole.paths) == ("/bin/t_list", "/bin/t_read")
    tree_paged = await _drain_tree(fs, "/bin", limit=1, authority=ANN)
    assert tuple(tree_paged) == tree_whole.rows

    # scoped glob /bin whole and limit=1.
    glob_whole = await fs.glob("*", paths=["/bin"], kind="file", authority=ANN)
    assert glob_whole.success and _tools_of(glob_whole.paths) == ("/bin/t_list", "/bin/t_read")
    glob_paged = await _drain_glob(fs, "*", paths=["/bin"], limit=1, authority=ANN)
    assert _tools_of(tuple(r.path for r in glob_paged)) == (Path("/bin"), Path("/bin/t_list"), Path("/bin/t_read"))

    # scoped grep /bin matches only t_read (never t_list or t_none).
    grep_all = await fs.grep("tool", paths=["/bin"], authority=ANN)
    assert grep_all.success and _tools_of(grep_all.paths) == ("/bin/t_read",)
    assert next(hit for hit in grep_all.rows if hit.path == Path("/bin/t_read")).lines is not None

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
    # The hidden tools' entries are written by the start before any count begins.
    assert (await fs_with.stat("/bin", authority=SYSTEM)).success

    # Two storages stamp their own versions and times on the same entries, so those are left out.
    def _signature(res: Any) -> tuple[Any, ...]:
        return (
            res.success,
            [row.model_dump(exclude={"vid", "created_at", "updated_at", "deleted_at"}) for row in res.rows],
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
    # The storage's scoped search answers a hidden file as an absent one, with one statement more at any path.
    searched = [await f.search("secret", paths=["/bin/secret"], authority=ANN) for f in (fs_with, fs_without)]
    assert _signature(searched[0]) == _signature(searched[1])

    # A storage that fails is answered the same whether the hidden tool stands there or not.
    async def _gone(**_kw: Any) -> Any:
        raise TransportError("the peer hung up")

    with monkeypatch.context() as failing:
        for store in (store_with, store_without):
            for verb in ("stat", "read", "ls", "tree", "glob", "grep"):
                failing.setattr(store, verb, _gone)
        for probe in probes:
            res_with, res_without = await probe(fs_with), await probe(fs_without)
            assert _signature(res_with) == _signature(res_without)
            assert [e.kind for e in res_with.errors] == [ErrorKind.backend_unavailable]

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
    # A manual read in a session is stamped as any stored file is.
    assert set(map(str, await _stamps(fs_with, sess_with, "/bin/alpha"))) == {"/bin/alpha"}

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
    grep_bin = await masked.grep("Usage", paths=["/bin"], authority=SYSTEM)
    grep_docs = await masked.grep("Usage", paths=["/docs"], authority=SYSTEM)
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
    assert _tools_of((await fs.ls("/bin", authority=ANON)).paths) == ("/bin/alpha",)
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
    """Mutant: drop the entries of /bin from a batch, or show a hidden one."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/docs/a.md", content="stored", parents=True, authority=SYSTEM)).success
    fs.add_tool(_make_tool("vis", "Visible tool."))
    fs.add_tool(_make_tool("hid", "Hidden tool."))
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/vis", "ann", "read", authority=SYSTEM)).success

    targets = ["/docs/a.md", "/bin/vis", "/bin/hid", "/bin/absent"]
    st = await fs.stat(paths=targets, authority=ANN)
    assert st.paths == ("/docs/a.md", "/bin/vis")
    assert [(e.kind, e.path) for e in st.errors] == [
        (ErrorKind.not_found, Path("/bin/hid")),
        (ErrorKind.not_found, Path("/bin/absent")),
    ]

    rd = await fs.read(paths=targets, authority=ANN)
    assert {str(r.path): r.content for r in rd.rows}["/docs/a.md"] == "stored"
    assert "Visible tool." in ({str(r.path): r.content for r in rd.rows}["/bin/vis"] or "")
    assert [(e.kind, e.path) for e in rd.errors] == [
        (ErrorKind.not_found, Path("/bin/hid")),
        (ErrorKind.not_found, Path("/bin/absent")),
    ]
    await fs.close()


async def test_unscoped_verbs_mounts_versions_range_version_and_locate() -> None:
    """Mutant: hide stored entries from unscoped walks, mount /bin, or answer a tool's versions apart from a file's."""
    fs = AsyncVirtualFileSystem()
    fs.add_tool(_make_tool("word_count", "Count words in text."))
    assert (await fs.write(path="/docs/note.md", content="Count words here.", parents=True, authority=SYSTEM)).success

    # The entries of /bin are the root storage's rows, so the unscoped walks reach them.
    assert Path("/bin/word_count") in (await fs.glob("**", authority=SYSTEM)).paths
    assert Path("/bin/word_count") in (await fs.grep("Count words", authority=SYSTEM)).paths

    ls_root = await fs.ls("/", authority=SYSTEM)
    assert "/bin" in ls_root.paths and "/bin/word_count" not in ls_root.paths
    tree_root = await fs.tree("/", authority=SYSTEM)
    assert "/bin" in tree_root.paths and "/bin/word_count" in tree_root.paths

    assert all(m.path != Path("/bin") for m in fs.mounts())

    vers = await fs.versions("/bin/word_count", authority=SYSTEM)
    assert vers.success and [row.version for row in vers.rows] == [1]

    full_manual = (await fs.read("/bin/word_count", authority=SYSTEM)).one().content
    assert full_manual is not None
    sliced = await fs.read("/bin/word_count", range=(0, 11), authority=SYSTEM)
    assert sliced.success
    srow = sliced.one()
    assert (srow.content, srow.range_start, srow.range_length) == (full_manual[:11], 0, 11)

    assert (await fs.read("/bin/word_count", verify=False, authority=SYSTEM)).one().content == full_manual
    assert (await fs.read("/bin/word_count", version=1, authority=SYSTEM)).one().content == full_manual

    # locate names the root mount, and the entry exists there.
    loc = await fs.locate("/bin/word_count", exists=True, authority=SYSTEM)
    assert (loc.mount, loc.exists, loc.kind) == ("/", True, "file")
    await fs.close()


async def test_scoped_grep_unindexable_pattern_and_offload_hop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: refuse unindexable patterns on /bin or match manuals on the event loop."""
    matched_on: list[int] = []

    class _Noted:
        """A matcher that notes the thread each batch is matched on."""

        def __init__(self, matcher: ContentMatcher) -> None:
            self._matcher = matcher

        def hit_lines(self, *args: Any, **kwargs: Any) -> Any:
            matched_on.append(threading.get_ident())
            return self._matcher.hit_lines(*args, **kwargs)

    def _noting(matcher: ContentMatcher, executor: Executor) -> VerifyOffload:
        return VerifyOffload(cast("ContentMatcher", _Noted(matcher)), executor)

    monkeypatch.setattr(storage_grep_module, "VerifyOffload", _noting)
    fs = AsyncVirtualFileSystem()
    for i in range(MEASURE_OFFLOAD_ITEMS):
        fs.add_tool(_make_tool(f"tool_{i:04d}", f"Needle line {i:04d}."))

    # Unindexable regex (short/wildcard pattern) matches and is not refused even with allow_scan=False.
    unindexable = await fs.grep("N.*0001", paths=["/bin"], allow_scan=False, authority=SYSTEM)
    assert unindexable.success and unindexable.paths == ("/bin/tool_0001",)

    matched = await fs.grep("Needle", paths=["/bin"], authority=SYSTEM)
    assert matched.success and len(matched.rows) == MEASURE_OFFLOAD_ITEMS
    # Each of the two calls hands its matching to a worker.
    assert len(matched_on) == 2 and threading.get_ident() not in matched_on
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

    # Mode fields at read and at contribute: read runs a tool.
    mode_cols = frozenset({"can_read", "can_write", "executable"})
    at_read = (await fs.stat("/bin/a_tool", columns=mode_cols, authority=ANN)).one()
    assert (at_read.can_read, at_read.can_write, at_read.executable) == (True, False, True)
    assert (await fs.grant("/bin/a_tool", "ann", "contribute", authority=SYSTEM)).success
    at_contrib = (await fs.stat("/bin/a_tool", columns=mode_cols, authority=ANN)).one()
    assert (at_contrib.can_read, at_contrib.can_write, at_contrib.executable) == (True, False, True)

    # A caller's mutation beneath /bin is refused by the storage's cap, at contribute too; the system's is taken.
    for mut in (
        fs.write(path="/bin/a_tool", content="nope", authority=ANN),
        fs.edit("/bin/a_tool", old="First", new="Last", authority=ANN),
        fs.delete("/bin/a_tool", authority=ANN),
        fs.mkdir("/bin/a_tool/x", authority=ANN),
    ):
        res = await mut
        assert not res.success and [e.kind for e in res.errors] == [ErrorKind.permission_denied], res.errors
    assert (await fs.write(path="/bin/x", content="the system's", authority=SYSTEM)).success

    listed_grants = await fs.grants("/bin/a_tool", authority=SYSTEM)
    assert listed_grants.success
    assert any(g.path_prefix == "/bin/a_tool" for g in (listed_grants.grants or ()))
    assert all(not g.path_prefix.startswith("/.vfs/") for g in (listed_grants.grants or ()))
    await fs.close()

    # A root storage's own rows at /bin, written before it was a root.
    reused = InMemoryStorage()
    seeder = AsyncVirtualFileSystem()
    await seeder.add_mount(reused, "/stage", owned=False, authority=SYSTEM)
    for name in ("a", "b", "c"):
        assert (await seeder.write(path=f"/stage/bin/{name}", content=name, parents=True, authority=SYSTEM)).success
    assert (await seeder.write(path="/stage/docs/keep.md", content="ok", parents=True, authority=SYSTEM)).success
    await seeder.close()

    rooted = AsyncVirtualFileSystem(storage=reused)
    rooted.add_tool(_make_tool("real_tool", "Real tool."))
    # Rows stored at /bin are no longer shadowed: they stand beside the tools as stored files.
    assert (await rooted.read("/bin/a", authority=SYSTEM)).one().content == "a"
    assert _tools_of((await rooted.ls("/bin", authority=SYSTEM)).paths) == (
        "/bin/a",
        "/bin/b",
        "/bin/c",
        "/bin/real_tool",
    )
    whole_tree = await rooted.tree("/", authority=SYSTEM)
    drained_tree = await _drain_tree(rooted, "/", limit=1, authority=SYSTEM)
    assert [row.path for row in drained_tree] == [row.path for row in whole_tree.rows]
    assert Path("/bin/a") in whole_tree.paths and Path("/bin/real_tool") in whole_tree.paths
    await rooted.close()

    # A root that keeps no tool entries has no /bin: it takes no tool, and exec of a shipped word answers 126.
    fs_open = AsyncVirtualFileSystem(storage=RecorderStorage())
    with pytest.raises(ValueError, match="no tool is kept by this file system's root storage, RecorderStorage"):
        fs_open.add_tool(_make_tool("open_tool", "Open."))
    ran = await fs_open.exec("/bin/wc", authority=ANN)
    assert ran.exit_code == 126 and [e.kind for e in ran.errors] == [ErrorKind.unsupported]
    await fs_open.close()


async def test_bin_batches_traverse_search_slices_grep_modes_and_transport_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: mishandle batched /bin paths, Slice 2 rungs_at, traverse/search, or TransportError."""
    storage = InMemoryStorage()
    # The search below ranks the manuals by their words, so no vector may lift a manual sharing none.
    fs = AsyncVirtualFileSystem(storage=storage, tool_vectors=False)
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
    assert single_ls.success and _tools_of(single_ls.paths) == ("/bin/alpha",) and single_ls.next_after is None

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
    assert b_ls.success and _tools_of(b_ls.paths) == ("/bin/alpha", "/bin/beta", "/bin/alpha")
    b_read = await fs.read(paths=["/bin", "/bin/alpha"], authority=ANN)
    assert [e.kind for e in b_read.errors] == [ErrorKind.wrong_kind] and b_read.paths == ("/bin/alpha",)
    b_ver = await fs.versions(paths=["/bin", "/bin/alpha"], authority=ANN)
    assert [e.kind for e in b_ver.errors] == [ErrorKind.wrong_kind] and b_ver.rows[0].version == 1

    # Mixed view batches in both orders (/bin first and /dev first), plus anonymous refusal on /dev.
    m1 = await fs.stat(paths=["/bin/alpha", "/dev/null"], authority=ANN)
    m2 = await fs.stat(paths=["/dev/null", "/bin/alpha"], authority=ANN)
    assert m1.success and m1.paths == ("/bin/alpha", "/dev/null")
    # The root storage's rows come before a view's, as for any stored file.
    assert m2.success and m2.paths == ("/bin/alpha", "/dev/null")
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

    # Traverse on /bin is empty for a named caller and search ranks the manual it may read;
    # anonymous is checked against posture.
    tr_named = await fs.traverse("outbound", "/bin", authority=ANN)
    assert tr_named.success and tr_named.edges == ()
    tr_batch = await fs.traverse("outbound", paths=["/bin", "/bin/alpha", "/bin/alpha"], authority=ANN)
    assert tr_batch.success and tr_batch.edges == ()
    tr_anon_none = await fs.traverse("outbound", paths=["/bin", "/bin/alpha", "/bin/alpha/sub"], authority=ANON)
    assert [(e.kind, e.path) for e in tr_anon_none.errors] == [
        (ErrorKind.unauthenticated, "/bin"),
        (ErrorKind.unauthenticated, "/bin/alpha"),
        (ErrorKind.unauthenticated, "/bin/alpha/sub"),
    ]
    sr_named = await fs.search("Alpha", paths=["/bin", "/bin/alpha", "/bin/alpha"], authority=ANN)
    assert sr_named.success and sr_named.paths == ("/bin/alpha",)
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

    # A grant at /bin is stored at its own path, so no seam lengthens it.
    deep = f"/bin/{'a' * 200}"
    deep_grant = await fs.grant(deep, "ann", "read", authority=SYSTEM)
    assert [grant.path_prefix for grant in deep_grant.grants or ()] == [deep]

    # A root whose transport fails is an unavailable backend at /bin, one path or a batch, and no verb raises.
    async def _gone(**_kw: Any) -> Any:
        raise TransportError("the peer hung up")

    batch = ["/bin", "/bin/alpha"]
    for verb, call in (
        ("stat", lambda: fs.stat("/bin/alpha", authority=ANN)),
        ("stat", lambda: fs.stat(paths=batch, authority=ANN)),
        ("read", lambda: fs.read("/bin/alpha", authority=ANN)),
        ("read", lambda: fs.read(paths=batch, authority=ANN)),
        ("versions", lambda: fs.versions(paths=batch, authority=ANN)),
        ("ls", lambda: fs.ls(paths=batch, authority=ANN)),
        ("tree", lambda: fs.tree("/bin", authority=ANN)),
        ("glob", lambda: fs.glob("*", paths=["/bin"], authority=ANN)),
        ("grep", lambda: fs.grep("needle", paths=["/bin"], authority=ANN)),
        ("traverse", lambda: fs.traverse("outbound", "/bin/alpha", authority=ANN)),
        ("search", lambda: fs.search("Alpha", paths=["/bin"], authority=ANN)),
    ):
        with monkeypatch.context() as failing:
            failing.setattr(storage, verb, _gone)
            answer = await call()
        assert not answer.success and {e.kind for e in answer.errors} == {ErrorKind.backend_unavailable}, verb
        assert "the peer hung up" in answer.errors[0].message

    await fs.close()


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

    # 2. Unpaged ls and batched ls obey row_ceiling; a glob's ceiling is the storage's own, as at any directory.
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

    # 3. locate("/bin", exists=True) obeys /bin anonymous posture, and /bin/<name> is a stored file.
    assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    loc_denied = await fs.locate("/bin", exists=True, authority=ANON)
    assert loc_denied.exists is None and loc_denied.note is not None
    assert (await fs.set_posture("/bin", "list", authority=SYSTEM)).success
    loc_allowed = await fs.locate("/bin", exists=True, authority=ANON)
    assert loc_allowed.exists is True and loc_allowed.kind == "directory"
    loc_tool = await fs.locate("/bin/alpha", exists=True, authority=ANON)
    assert (loc_tool.exists, loc_tool.kind) == (True, "file")

    # 4. grep/stat take set columns on /bin; search on absent tool returns not_found.
    assert (await fs.grant("/bin/alpha", "ann", "read", authority=SYSTEM)).success
    # Columns are a set at /bin as at any stored path; a list or a tuple is outside the verb's type.
    col_set: Any = {"content"}
    for cols in (col_set, frozenset(col_set)):
        g_col = await fs.grep("needle", paths=["/bin"], columns=cols, authority=ANN)
        assert g_col.success and g_col.paths == ("/bin/alpha",) and g_col.one().content is not None
    stat_list_cols: Any = {"can_read"}
    st_list = await fs.stat("/bin/alpha", columns=stat_list_cols, authority=ANN)
    assert st_list.success and st_list.one().can_read is True
    sr_absent = await fs.search("needle", paths=["/bin/does_not_exist"], authority=ANN)
    # The SQLite storage's search also names its vector leg, which this file system has no embedder for.
    assert not sr_absent.success and sr_absent.errors[0].kind == ErrorKind.not_found
    await fs.close()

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
    assert (await f_with.stat("/bin", authority=SYSTEM)).success
    for call in (
        lambda f: f.ls("/bin", after="/bin/alpha", limit=1, authority=ANN),
        lambda f: f.tree("/bin", after="/bin/alpha", limit=1, authority=ANN),
        lambda f: f.glob("*", paths=["/bin"], after="/bin/alpha", limit=1, authority=ANN),
    ):
        sql_w = recorded(s_with)
        sql_wo = recorded(s_without)
        r_w = await call(f_with)
        r_wo = await call(f_without)
        assert r_w.success == r_wo.success and r_w.paths == r_wo.paths and r_w.next_after == r_wo.next_after
        assert len(sql_w) == len(sql_wo)
    await f_with.close()
    await f_without.close()


# ---------------------------------------------------------------------------
# Scale count test (10,000 tools on SQLite & Postgres)
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("engine", ENGINES)
async def test_ten_thousand_tools_rights_and_page_counts(
    engine: str, tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: read or write the entries one statement each, or page /bin by reading every entry."""
    # The start of 10,112 entries is waited on whole, so the first call sees every entry written.
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 600_000)
    async with _engine_storage(engine, tmp_path) as (fs, storage):
        for i in range(10_000):
            fs.add_tool(_make_tool(f"t{i:05d}", f"Tool {i}."))

        # The start reads the stored entries in one call and writes them in chunks, never one statement each.
        reads: list[int] = []
        real_stored_tools = storage.stored_tools

        async def _counted_stored_tools(paths: Any) -> Any:
            reads.append(len(paths))
            return await real_stored_tools(paths)

        monkeypatch.setattr(storage, "stored_tools", _counted_stored_tools)
        sql = recorded(storage)
        assert (await fs.stat("/bin", authority=SYSTEM)).success
        start_writes = [s for s in sql if s.lstrip().upper().startswith(("INSERT", "UPDATE"))]
        assert reads == [10_000 + len(SHIPPED_PATHS)]
        assert 0 < len(start_writes) < 100 and len(sql) < 500

        assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
        expected_visible = tuple(Path(f"/bin/t{i:05d}") for i in range(0, 10_000, 100))
        for path in expected_visible:
            assert (await fs.grant(str(path), "ann", "list", authority=SYSTEM)).success
        assert (await fs.stat("/bin", authority=ANN)).success

        sql = recorded(storage)
        whole = await fs.ls("/bin", authority=ANN)
        assert whole.success and _tools_of(whole.paths) == expected_visible
        assert len(sql) < 20

        sql = recorded(storage)
        first_page = await fs.ls("/bin", limit=50, authority=ANN)
        assert first_page.success and len(first_page.rows) == 50
        assert len(sql) < 30

        drained, _ = await _drain_ls(fs, "/bin", limit=50, authority=ANN)
        assert _tools_of(tuple(r.path for r in drained)) == expected_visible

        bob = Authority.of(Principal("bob"))
        sql = recorded(storage)
        empty_page = await fs.ls("/bin", limit=50, authority=bob)
        assert [error.kind for error in empty_page.errors] == [ErrorKind.not_found] and empty_page.rows == ()
        assert len(sql) < 30

        # A second process on the same database starts warm: one read of the stored entries and no write.
        second = AsyncVirtualFileSystem(storage=storage)
        for i in range(10_000):
            second.add_tool(_make_tool(f"t{i:05d}", f"Tool {i}."))
        reads.clear()
        sql = recorded(storage)
        assert (await second.stat("/bin", authority=SYSTEM)).success
        assert reads == [10_000 + len(SHIPPED_PATHS)]
        assert not [s for s in sql if s.lstrip().upper().startswith(("INSERT", "UPDATE"))]
        await second.close()


# ---------------------------------------------------------------------------
# Part 5: exec of registered tools under /bin
# ---------------------------------------------------------------------------


async def _fetch_call_rows(store: KernelStore) -> list[dict[str, Any]]:
    await store.drain()
    calls = store.tables.calls

    async def _read(tx: Transaction) -> list[dict[str, Any]]:
        result = await tx.execute(select(calls).order_by(calls.c.call_id))
        return [dict(row) for row in result.mappings().all()]

    return await store.query(_read)


def _annotated_tool(
    fn: Callable[..., Any],
    annotations: dict[str, Any],
    *,
    name: str | None = None,
    deadline: float | None = None,
) -> Tool:
    """Attach live annotation objects under PEP 563 and wrap with ``@tool``."""
    fn.__annotations__ = annotations
    return tool(name=name, deadline=deadline)(fn)


async def test_exec_rung_table_capabilities_mask_head_closed_and_storage_support() -> None:
    """Mutant: admit below read, leak via validator, allow masked exec, or misreport capabilities."""
    body_calls: list[str] = []
    validator_calls: list[str] = []

    def _spy_check(v: str) -> str:
        validator_calls.append(v)
        return v

    def _echo_impl(text: str) -> str:
        """Echo text back."""
        body_calls.append(text)
        return text

    echo_tool = _annotated_tool(
        _echo_impl,
        {"text": Annotated[str, AfterValidator(_spy_check)], "return": str},
        name="echo_tool",
    )

    class _StatOnly(InMemoryStorage):
        def capabilities(self) -> frozenset[Op]:
            return frozenset({"stat"})

    stat_only_fs = AsyncVirtualFileSystem(storage=_StatOnly())
    # Without read, capabilities() holds exec for the words vfs ships, and still with a tool registered.
    assert "exec" in stat_only_fs.capabilities()
    stat_only_fs.add_tool(echo_tool)
    assert "exec" in stat_only_fs.capabilities()
    await stat_only_fs.close()

    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert "exec" in fs.capabilities()
    fs.add_tool(echo_tool)
    assert "exec" in fs.capabilities()

    # /bin itself is a directory of the root storage, answered as exec at any directory is.
    head_run = await fs.exec("/bin", authority=ANN)
    assert not head_run.success and head_run.exit_code == 126
    assert head_run.errors[0].kind == ErrorKind.wrong_kind and "directory" in head_run.errors[0].message

    # Rung table across every level for registered and absent names.
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    levels: tuple[tuple[str, str, ErrorKind | None, int], ...] = (
        ("none", "u_none", ErrorKind.not_found, 127),
        ("list", "u_list", ErrorKind.permission_denied, 126),
        ("read", "u_read", None, 0),
        ("add", "u_add", None, 0),
        ("contribute", "u_contrib", None, 0),
        ("read_write", "u_rw", None, 0),
    )
    for level, principal, expected_kind, expected_code in levels:
        who = Authority.of(Principal(principal))
        if level != "none":
            assert (await fs.grant("/bin/echo_tool", principal, level, authority=SYSTEM)).success  # type: ignore[arg-type]
            assert (await fs.grant("/bin/absent_tool", principal, level, authority=SYSTEM)).success  # type: ignore[arg-type]
        body_calls.clear()
        validator_calls.clear()
        reg_res = await fs.exec("/bin/echo_tool", arguments={"text": "hi"}, authority=who)
        if expected_kind is None:
            assert reg_res.success and reg_res.exit_code == 0 and reg_res.stdout == "hi"
            assert body_calls == ["hi"] and validator_calls == ["hi"]
        else:
            assert not reg_res.success and reg_res.exit_code == expected_code
            assert [e.kind for e in reg_res.errors] == [expected_kind]
            if expected_kind == ErrorKind.permission_denied:
                assert "requires read" in reg_res.errors[0].message
            assert body_calls == [] and validator_calls == []

        abs_res = await fs.exec("/bin/absent_tool", arguments={"text": "hi"}, authority=who)
        assert not abs_res.success and abs_res.exit_code == 127
        assert [e.kind for e in abs_res.errors] == [ErrorKind.not_found]

    # Deeper path under a visible tool answers wrong_kind (126), never enters host code.
    deeper = await fs.exec("/bin/echo_tool/extra", arguments={"text": "hi"}, authority=SYSTEM)
    assert not deeper.success and deeper.exit_code == 126 and deeper.errors[0].kind == ErrorKind.wrong_kind

    # A failed read of the mark enters no host code and answers a classified refusal.
    async def _fail_mark(*_a: Any, **_kw: Any) -> ResultError:
        return classified(ErrorKind.unavailable, Path("/"), detail="down")

    storage.stored_tools = _fail_mark  # type: ignore[method-assign]
    body_calls.clear()
    validator_calls.clear()
    failed_proof = await fs.exec(
        "/bin/echo_tool", arguments={"text": "hi"}, authority=Authority.of(Principal("u_read"))
    )
    assert not failed_proof.success and failed_proof.exit_code == 126
    assert failed_proof.errors[0].kind == ErrorKind.unavailable
    assert body_calls == [] and validator_calls == []

    # Closed file system answers closed refusal before anything else.
    await fs.close()
    closed_res = await fs.exec("/bin/echo_tool", arguments={"text": "hi"}, authority=SYSTEM)
    assert not closed_res.success and closed_res.exit_code == 126
    assert closed_res.errors[0].kind == ErrorKind.backend_unavailable

    # Root built with deny_ops=["exec"] masks a tool's exec after its selection and omits exec from capabilities();
    # an absent name is answered as absent, since the selection reads the path first.
    masked_store = InMemoryStorage()
    masked_fs = AsyncVirtualFileSystem(storage=masked_store, deny_ops=("exec",))
    masked_fs.add_tool(echo_tool)
    assert "exec" not in masked_fs.capabilities()
    for caller in (SYSTEM, ANN):
        r = await masked_fs.exec("/bin/echo_tool", arguments={"text": "hi"}, authority=caller)
        assert not r.success and r.exit_code == 126 and r.errors[0].kind == ErrorKind.unsupported
        r = await masked_fs.exec("/bin/absent_tool", arguments={"text": "hi"}, authority=caller)
        assert not r.success and r.exit_code == 127 and r.errors[0].kind == ErrorKind.not_found
    await masked_fs.close()

    # A root that keeps no tool entries takes no tool, and exec beneath /bin answers 126 for every caller.
    open_fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    with pytest.raises(ValueError, match="no tool is kept"):
        open_fs.add_tool(echo_tool)
    for caller in (SYSTEM, ANN, ANON):
        for target in ("/bin/echo", "/bin/absent_tool"):
            r = await open_fs.exec(target, ["ok"], authority=caller)
            assert not r.success and r.exit_code == 126 and r.errors[0].kind == ErrorKind.unsupported
    await open_fs.close()


async def test_exec_non_leakage_anonymous_and_policy_consultation(tmp_path: FsPath) -> None:
    """Mutant: leak hidden tool presence via exec, misclassify anonymous, or allow non-system policy re-entry."""
    s_with = SQLiteStorage(path=tmp_path / "exec_with.db")
    s_without = SQLiteStorage(path=tmp_path / "exec_without.db")
    f_with = AsyncVirtualFileSystem(storage=s_with)
    f_without = AsyncVirtualFileSystem(storage=s_without)

    @tool
    def visible_tool(x: int = 1) -> int:
        return x

    @tool
    def hidden_tool(x: int) -> int:
        return x

    for fs in (f_with, f_without):
        fs.add_tool(visible_tool)
        assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
        assert (await fs.grant("/bin/visible_tool", "ann", "contribute", authority=SYSTEM)).success
    f_with.add_tool(hidden_tool)
    # Each start is done before any count, so the probes count the exec alone.
    for fs in (f_with, f_without):
        assert (await fs.stat("/bin", authority=SYSTEM)).success

    oversized = "{" + " " * (TOOL_INPUT_BYTES + 1) + "}"
    leak_probes = [
        lambda f: f.exec("/bin/hidden_tool", authority=ANN),
        lambda f: f.exec("/bin/hidden_tool", ["--help"], authority=ANN),
        lambda f: f.exec("/bin/hidden_tool", arguments={"bad": 1}, authority=ANN),
        lambda f: f.exec("/bin/hidden_tool", arguments={"x": 1}, authority=ANN),
        lambda f: f.exec("/bin/hidden_tool", ["--flag"], authority=ANN),
        lambda f: f.exec("/bin/hidden_tool", stdin=b"in", authority=ANN),
        lambda f: f.exec("/bin/hidden_tool", ["--json", oversized], authority=ANN),
    ]
    for probe in leak_probes:
        sql_w = recorded(s_with)
        sql_wo = recorded(s_without)
        rw = await probe(f_with)
        rwo = await probe(f_without)
        assert (rw.success, rw.exit_code, rw.stdout, rw.stderr) == (rwo.success, rwo.exit_code, rwo.stdout, rwo.stderr)
        assert [(e.kind, e.path, e.message) for e in rw.errors] == [(e.kind, e.path, e.message) for e in rwo.errors]
        assert len(sql_w) == len(sql_wo)

    # Anonymous beneath none -> vfs.unauthenticated (126) for registered and absent alike; beneath list the
    # caller sees the names, so a tool it cannot read is unauthenticated and an absent name is not found.
    for posture, absent in (("none", (ErrorKind.unauthenticated, 126)), ("list", (ErrorKind.not_found, 127))):
        assert (await f_with.set_posture("/bin", posture, authority=SYSTEM)).success  # type: ignore[arg-type]
        for target, expected in (("/bin/hidden_tool", (ErrorKind.unauthenticated, 126)), ("/bin/no_such", absent)):
            ans = await f_with.exec(target, arguments={"x": 1}, authority=ANON)
            assert not ans.success and (ans.errors[0].kind, ans.exit_code) == expected
            assert len(ans.errors) == 1
    assert (await f_with.set_posture("/bin", "read", authority=SYSTEM)).success
    assert (await f_with.exec("/bin/hidden_tool", arguments={"x": 7}, authority=ANON)).stdout == "7\n"
    await f_with.close()
    await f_without.close()

    # Tool call from inside a policy consultation: vfs.invalid for named (0 rights reads, 0 validators); system runs.
    store = InMemoryStorage()
    v_hits: list[int] = []
    pol_results: list[Run] = []
    pol_calls: list[str] = []

    def _val(n: int) -> int:
        v_hits.append(n)
        return n

    def _inner_impl(n: int = 1) -> int:
        return n + 1

    inner_tool = _annotated_tool(
        _inner_impl,
        {"n": Annotated[int, AfterValidator(_val)], "return": int},
        name="inner_tool",
    )

    holder: list[AsyncVirtualFileSystem] = []

    @policy
    async def reentrant(step: ExecStep) -> Decision:
        pol_calls.append(step.path)
        if step.path == "/bin/outer_tool":
            rec_inner = recorded(store)
            pol_results.append(await holder[0].exec("/bin/inner_tool", arguments={"n": 2}, authority=ANN))
            assert len(rec_inner.verbs()) == 0
            pol_results.append(await holder[0].exec("/bin/inner_tool", arguments={"n": 2}, authority=SYSTEM))
        return Decision.allow()

    @tool
    def outer_tool() -> str:
        return "outer"

    pfs = AsyncVirtualFileSystem(storage=store, policies=[reentrant])
    holder.append(pfs)
    pfs.add_tool(outer_tool)
    pfs.add_tool(inner_tool)
    res = await pfs.exec("/bin/outer_tool", authority=ANN)
    assert res.success and res.stdout == "outer"
    assert not pol_results[0].success and pol_results[0].exit_code == 2
    assert pol_results[0].errors[0].kind == ErrorKind.invalid
    assert pol_results[1].success and pol_results[1].stdout == "3\n"
    assert v_hits == [2]  # only system's inner call ran the validator
    assert pol_calls == ["/bin/outer_tool"]  # system's inner call asked no policy
    await pfs.close()


async def test_exec_help_spellings_policies_validator_order_and_mutation_isolation() -> None:
    """Mutant: diverge --json vs arguments= steps, run policy before validator, or let policy mutate args."""
    order: list[str] = []
    seen_steps: list[ExecStep] = []
    received: list[Any] = []
    deny_flag = False
    default_list: list[str] = ["orig"]

    def _track_val(x: str) -> str:
        order.append("validator")
        return x

    def _work_impl(text: str = "def", items: list[str] = default_list) -> dict[str, Any]:
        """Do work on text."""
        order.append("body")
        received.append((text, items))
        return {"text": text, "items": items, "same_default": items is default_list}

    work = _annotated_tool(
        _work_impl,
        {
            "text": Annotated[str, AfterValidator(_track_val)],
            "items": list[str],
            "return": dict[str, Any],
        },
        name="work",
    )

    @policy
    async def judge_exec(step: ExecStep) -> Decision:
        order.append("policy")
        seen_steps.append(step)
        if step.arguments is not None and isinstance(step.arguments.get("items"), list):
            step.arguments["items"].append("MUTATED_BY_POLICY")
        if deny_flag:
            return Decision.deny("blocked by host")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[judge_exec])
    fs.add_tool(work)
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/work", "ann", "contribute", authority=SYSTEM)).success
    bob = Authority.of(Principal("bob"))
    carol = Authority.of(Principal("carol"))
    assert (await fs.grant("/bin/work", "bob", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/work", "carol", "list", authority=SYSTEM)).success

    # --help at read prints exact manual, runs nothing, asks policy once; at list refuses permission_denied.
    manual = (await fs.read("/bin/work", authority=bob)).one().content
    help_run = await fs.exec("/bin/work", ["--help"], authority=bob)
    assert help_run.success and help_run.exit_code == 0 and help_run.stdout == manual
    assert received == []
    assert len(seen_steps) == 1 and seen_steps[0].args == ("--help",) and seen_steps[0].arguments is None

    help_list = await fs.exec("/bin/work", ["--help"], authority=carol)
    assert not help_list.success and help_list.exit_code == 126
    assert help_list.errors[0].kind == ErrorKind.permission_denied

    # arguments={...} and --json produce equal answers and equal ExecSteps; validator runs before policy;
    # policy mutation does not reach function; omitted keys keep function's own mutable default object.
    seen_steps.clear()
    order.clear()
    r_obj = await fs.exec("/bin/work", arguments={"text": "hello", "items": ["a"]}, authority=ANN)
    assert order == ["validator", "policy", "body"]
    order.clear()
    r_json = await fs.exec("/bin/work", ["--json", '{"text": "hello", "items": ["a"]}'], authority=ANN)
    assert order == ["validator", "policy", "body"]
    assert r_obj.stdout == r_json.stdout == '{"text":"hello","items":["a"],"same_default":false}\n'
    assert len(seen_steps) == 2
    assert seen_steps[0].args == () and seen_steps[1].args == ()
    assert seen_steps[0].path == seen_steps[1].path == Path("/bin/work")
    assert received == [("hello", ["a"]), ("hello", ["a"])]

    # No word and no object runs with empty object and keeps the function's own mutable default object.
    r_empty = await fs.exec("/bin/work", authority=ANN)
    assert r_empty.success and json.loads(r_empty.stdout) == {
        "text": "def",
        "items": ["orig"],
        "same_default": True,
    }

    # Policy denial answers vfs.permission_denied.policy (126) and never enters body; system skips policy.
    deny_flag = True
    received.clear()
    denied = await fs.exec("/bin/work", arguments={"text": "nope"}, authority=ANN)
    assert not denied.success and denied.exit_code == 126
    assert denied.errors[0].kind == ErrorKind.policy_denied
    assert received == []

    sys_ok = await fs.exec("/bin/work", arguments={"text": "sys"}, authority=SYSTEM)
    assert sys_ok.success and len(received) == 1

    # Call sent twice runs twice; cwd and env accepted and reach nothing.
    deny_flag = False
    received.clear()
    assert (await fs.exec("/bin/work", arguments={"text": "twice"}, cwd="/", env={"K": "V"}, authority=ANN)).success
    assert (await fs.exec("/bin/work", arguments={"text": "twice"}, cwd="/", env={"K": "V"}, authority=ANN)).success
    assert len(received) == 2
    await fs.close()


async def test_exec_strict_validation_secrets_arguments_walk_budgets_and_words(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Mutant: coerce lax types, leak secrets in errors/logs, allow non-JSON arguments, or parse oversized input."""
    secret = "SUPER_SECRET_TOKEN_987654"

    class _Nested(BaseModel):
        region: Literal["us", "eu"]

    def _bad_val(v: str) -> str:
        if v == secret:
            msg = f"rejected secret value {v}"
            raise ValueError(msg)
        return v

    def _strict_impl(
        count: int,
        ratio: float = 1.0,
        target: Any = None,
        secret_field: str = "ok",
        payload: bytes = b"",
    ) -> dict[str, Any]:
        return {"count": count, "ratio": ratio, "payload_len": len(payload), "payload": payload}

    strict_tool = _annotated_tool(
        _strict_impl,
        {
            "count": int,
            "ratio": float,
            "target": _Nested | None,
            "secret_field": Annotated[str, AfterValidator(_bad_val)],
            "payload": bytes,
            "return": dict[str, Any],
        },
        name="strict_tool",
    )

    fs = AsyncVirtualFileSystem()
    fs.add_tool(strict_tool)

    # Strict refusals: missing, extra_forbidden, str for int, 2.0 for int, NaN, nested bad choice,
    # bad JSON, array root, 5000-deep array, and AfterValidator leaking secret in its message.
    bad_json_cases: list[tuple[str, str]] = [
        ("{}", "missing"),
        (f'{{"count": 1, "unknown": "{secret}"}}', "extra_forbidden"),
        (f'{{"count": "{secret}"}}', "int_type"),
        ('{"count": 2.0}', "int_type"),
        ('{"count": 1, "ratio": NaN}', "finite_number"),
        (f'{{"count": 1, "target": {{"region": "{secret}"}}}}', "literal_error"),
        (f'{{"count": 1, "secret_field": "{secret}"}}', "value_error"),
        (f"not json {secret}", "json_invalid"),
        (f'["{secret}"]', "model_type"),
        ("[" * 5000 + "]" * 5000, "json_invalid"),
    ]
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        for raw, expected_type in bad_json_cases:
            caplog.clear()
            r = await fs.exec("/bin/strict_tool", ["--json", raw], authority=SYSTEM)
            assert not r.success and r.exit_code == 2 and r.errors[0].kind == ErrorKind.invalid
            assert expected_type in r.stderr, (raw, r.stderr)
            assert "strict_tool" in r.stderr
            assert secret not in r.stdout and secret not in r.stderr
            assert all(secret not in e.message for e in r.errors)
            assert all(secret not in rec.getMessage() for rec in caplog.records)
        # Nested path format check: target.region
        r_nest = await fs.exec(
            "/bin/strict_tool", ["--json", '{"count": 1, "target": {"region": "ap"}}'], authority=SYSTEM
        )
        assert "target.region" in r_nest.stderr and "literal_error" in r_nest.stderr

    # Int accepted for float, duplicate JSON key keeps last, int > 2^53 exact, bytes base64 in both spellings.
    big_int = (1 << 53) + 12345
    raw_bytes = b"\xff\x00\xfeabc"
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    r_dup = await fs.exec(
        "/bin/strict_tool",
        ["--json", f'{{"count": 1, "count": {big_int}, "ratio": 1, "payload": "{b64}"}}'],
        authority=SYSTEM,
    )
    assert r_dup.success and json.loads(r_dup.stdout)["count"] == big_int
    assert json.loads(r_dup.stdout)["payload_len"] == len(raw_bytes)
    assert base64.urlsafe_b64decode(json.loads(r_dup.stdout)["payload"]) == raw_bytes

    r_obj_b64 = await fs.exec(
        "/bin/strict_tool",
        arguments={"count": 3, "ratio": 1, "payload": b64},
        authority=SYSTEM,
    )
    assert r_obj_b64.success and base64.urlsafe_b64decode(json.loads(r_obj_b64.stdout)["payload"]) == raw_bytes

    # arguments= walk refusals: set, date, integer key, non-finite float, self-reference cycle.
    cyclic: dict[str, Any] = {}
    cyclic["self"] = cyclic
    bad_arg_cases: list[tuple[dict[str, Any], str]] = [
        ({"count": 1, "extra": {1, 2}}, "extra"),
        ({"count": 1, "when": datetime.date(2026, 1, 1)}, "when"),
        ({"count": 1, "nested": {1: "bad"}}, "nested"),
        ({"count": 1, "ratio": float("inf")}, "ratio"),
        ({"count": 1, "loop": cyclic}, "loop"),
    ]
    for bad_obj, expected_place in bad_arg_cases:
        r_bad = await fs.exec("/bin/strict_tool", arguments=bad_obj, authority=SYSTEM)
        assert not r_bad.success and r_bad.exit_code == 2 and r_bad.errors[0].kind == ErrorKind.invalid
        assert expected_place in r_bad.stderr

    # One byte past TOOL_INPUT_BYTES answers 137 before parser; other words and connected stdin answer 2.
    parser_calls = 0
    model_cls = fs._catalogue.tool("strict_tool").input_model
    real_validate = model_cls.model_validate_json

    def _spy_validate(*a: Any, **kw: Any) -> Any:
        nonlocal parser_calls
        parser_calls += 1
        return real_validate(*a, **kw)

    monkeypatch.setattr(model_cls, "model_validate_json", _spy_validate)
    too_big = "{" + " " * (TOOL_INPUT_BYTES - 1) + "}"
    assert len(too_big.encode("utf-8")) == TOOL_INPUT_BYTES + 1
    r_big = await fs.exec("/bin/strict_tool", ["--json", too_big], authority=SYSTEM)
    assert not r_big.success and r_big.exit_code == 137 and r_big.errors[0].kind == ErrorKind.budget_exhausted
    assert parser_calls == 0
    monkeypatch.setattr(model_cls, "model_validate_json", real_validate)

    r_word = await fs.exec("/bin/strict_tool", ["--unknown-opt", "1"], authority=SYSTEM)
    assert not r_word.success and r_word.exit_code == 2 and "--unknown-opt" in r_word.stderr

    r_stdin = await fs.exec("/bin/strict_tool", arguments={"count": 1}, stdin=b"hello", authority=SYSTEM)
    assert not r_stdin.success and r_stdin.exit_code == 2 and r_stdin.errors[0].kind == ErrorKind.invalid
    await fs.close()


async def test_exec_return_conversions_output_budget_and_exceptions(caplog: pytest.LogCaptureFixture) -> None:
    """Mutant: misconvert returns, drop Run normalization, allow oversized output, or leak traceback/kill loop."""
    secret = "ARG_SECRET_XYZ"

    class _Item(BaseModel):
        k: str

    class _Opaque:
        pass

    @tool
    def ret_none() -> None:
        return None

    @tool
    def ret_str() -> str:
        return "plain no newline"

    @tool
    def ret_bytes() -> bytes:
        return b"raw\xffbytes"

    @tool
    def ret_bytearray() -> bytearray:
        return bytearray(b"ba")

    @tool
    def ret_memview() -> Any:
        return memoryview(b"mv")

    @tool
    def ret_run() -> Run:
        return Run(
            ops=("cli",),
            stdout="out\n",
            stderr="err\n",
            exit_code=126,
            statuses=((126,),),
            fuel_used=99,
            errors=[classified(ErrorKind.policy_denied, Path("/x"), detail="blocked")],
        )

    @tool
    def ret_failed_read() -> Rows[Any]:
        return Rows(ops=("read",), errors=[classified(ErrorKind.not_found, Path("/missing"))])

    @tool
    def ret_ok_read() -> Rows[Any]:
        return Rows(ops=("read",))

    @tool
    def ret_json(kind: str) -> Any:
        if kind == "model":
            return _Item(k="v")
        if kind == "tuple":
            return (1, 2)
        if kind == "set":
            return {7}
        if kind == "dict_bytes":
            return {"b": b"hi", "u": "café"}
        if kind == "nan":
            return float("nan")
        return _Opaque()

    @tool
    def ret_huge() -> str:
        return "x" * (TOOL_OUTPUT_BYTES + 1)

    @tool
    def raise_tool_err() -> str:
        msg = "no such target"
        raise ToolError(msg)

    @tool
    def raise_boom(secret_arg: str) -> str:
        msg = f"boom without {len(secret_arg)}"
        raise RuntimeError(msg)

    @tool
    def sync_sys_exit() -> str:
        raise SystemExit(2)

    @tool
    async def async_sys_exit() -> str:
        raise SystemExit(2)

    @tool
    def sync_kb() -> str:
        raise KeyboardInterrupt

    @tool
    async def async_kb() -> str:
        raise KeyboardInterrupt

    @tool
    def plain_thread_and_awaitable(mode: str) -> Any:
        if mode == "thread":
            return threading.get_ident()

        async def _inner() -> str:
            await asyncio.sleep(0)
            return "awaited"

        return _inner()

    fs = AsyncVirtualFileSystem()
    for t in (
        ret_none,
        ret_str,
        ret_bytes,
        ret_bytearray,
        ret_memview,
        ret_run,
        ret_failed_read,
        ret_ok_read,
        ret_json,
        ret_huge,
        raise_tool_err,
        raise_boom,
        sync_sys_exit,
        async_sys_exit,
        sync_kb,
        async_kb,
        plain_thread_and_awaitable,
    ):
        fs.add_tool(t)

    # Every row of return conversion table.
    r0 = await fs.exec("/bin/ret_none", authority=SYSTEM)
    assert r0.success and r0.exit_code == 0 and r0.stdout == "" and r0.stderr == ""

    r1 = await fs.exec("/bin/ret_str", authority=SYSTEM)
    assert r1.success and r1.exit_code == 0 and r1.stdout == "plain no newline"

    r2 = await fs.exec("/bin/ret_bytes", authority=SYSTEM)
    assert r2.success and r2.exit_code == 0 and r2.stdout == "raw\ufffdbytes"

    assert (await fs.exec("/bin/ret_bytearray", authority=SYSTEM)).stdout == "ba"
    assert (await fs.exec("/bin/ret_memview", authority=SYSTEM)).stdout == "mv"

    r_run = await fs.exec("/bin/ret_run", authority=SYSTEM)
    assert r_run.ops == ("exec",) and r_run.success and r_run.exit_code == 126
    assert r_run.stdout == "out\n" and r_run.stderr == "err\n"
    assert r_run.statuses == () and r_run.fuel_used == 0 and r_run.saved == ()
    assert len(r_run.errors) == 1 and r_run.errors[0].severity == Severity.warning

    r_fail_read = await fs.exec("/bin/ret_failed_read", authority=SYSTEM)
    assert r_fail_read.success and r_fail_read.exit_code == 1 and r_fail_read.stdout == ""
    assert "/missing" in r_fail_read.stderr
    assert len(r_fail_read.errors) == 1 and r_fail_read.errors[0].severity == Severity.warning

    r_ok_read = await fs.exec("/bin/ret_ok_read", authority=SYSTEM)
    assert r_ok_read.success and r_ok_read.exit_code == 0

    assert (await fs.exec("/bin/ret_json", arguments={"kind": "model"}, authority=SYSTEM)).stdout == '{"k":"v"}\n'
    assert (await fs.exec("/bin/ret_json", arguments={"kind": "tuple"}, authority=SYSTEM)).stdout == "[1,2]\n"
    assert (await fs.exec("/bin/ret_json", arguments={"kind": "set"}, authority=SYSTEM)).stdout == "[7]\n"
    assert (
        await fs.exec("/bin/ret_json", arguments={"kind": "dict_bytes"}, authority=SYSTEM)
    ).stdout == '{"b":"aGk=","u":"café"}\n'
    for bad_kind in ("nan", "opaque"):
        rb = await fs.exec("/bin/ret_json", arguments={"kind": bad_kind}, authority=SYSTEM)
        assert rb.success and rb.exit_code == 1 and rb.stderr == "ret_json: tool failed\n"

    # Output 1 byte past TOOL_OUTPUT_BYTES -> 137 with empty streams, success=False, message says tool ran.
    rh = await fs.exec("/bin/ret_huge", authority=SYSTEM)
    assert not rh.success and rh.exit_code == 137 and rh.stdout == "" and rh.stderr == ""
    assert rh.errors[0].kind == ErrorKind.budget_exhausted and "ran" in rh.errors[0].message.lower()

    # Exceptions: ToolError, generic Exception (logged with traceback without args), SystemExit, KeyboardInterrupt.
    rt = await fs.exec("/bin/raise_tool_err", authority=SYSTEM)
    assert rt.success and rt.exit_code == 1 and rt.stderr == "no such target\n" and rt.errors == []

    with caplog.at_level(logging.ERROR, logger="vfs.tools"):
        caplog.clear()
        re_boom = await fs.exec("/bin/raise_boom", arguments={"secret_arg": secret}, authority=SYSTEM)
        assert re_boom.success and re_boom.exit_code == 1 and re_boom.stderr == "raise_boom: tool failed\n"
        assert len(caplog.records) == 1
        assert "RuntimeError" in caplog.records[0].getMessage()
        assert secret not in caplog.records[0].getMessage()

    for name in ("sync_sys_exit", "async_sys_exit", "sync_kb"):
        rf = await fs.exec(f"/bin/{name}", authority=SYSTEM)
        assert rf.success and rf.exit_code == 1 and rf.stderr == f"{name}: tool failed\n"
        assert (await fs.ls("/", authority=SYSTEM)).success

    # KeyboardInterrupt from an async body on the main thread's loop passes through uncaught.
    with pytest.raises(KeyboardInterrupt):
        await fs.exec("/bin/async_kb", authority=SYSTEM)

    # Plain function runs off the loop thread; plain function returning an awaitable has it awaited.
    loop_tid = threading.get_ident()
    r_tid = await fs.exec("/bin/plain_thread_and_awaitable", arguments={"mode": "thread"}, authority=SYSTEM)
    assert int(r_tid.stdout.strip()) != loop_tid
    r_aw = await fs.exec("/bin/plain_thread_and_awaitable", arguments={"mode": "await"}, authority=SYSTEM)
    assert r_aw.success and r_aw.stdout == "awaited"
    await fs.close()


async def test_exec_offload_thresholds_and_worker_places(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: check/convert huge objects on the loop, use call_offloaded, or leak waiting places on timeout."""
    loop_tid = threading.get_ident()
    thread_starts: list[str] = []

    real_run_in_thread = offload_module.run_in_tool_thread

    async def _spy_run_in_thread(*args: Any, **kwargs: Any) -> Any:
        thread_starts.append("thread")
        return await real_run_in_thread(*args, **kwargs)

    monkeypatch.setattr(offload_module, "run_in_tool_thread", _spy_run_in_thread)
    monkeypatch.setattr(catalogue_module, "run_in_tool_thread", _spy_run_in_thread)

    step_tids: list[int] = []

    @tool
    async def async_echo(data: Any = None) -> Any:
        return data

    @tool
    def plain_dict() -> dict[str, Any]:
        return {"tid": threading.get_ident(), "n": 1}

    @tool
    async def async_big_ret(big: bool) -> Any:
        if big:
            return list(range(TOOL_CHECK_OFFLOAD_VALUES))
        return {"small": 1}

    @policy
    async def spy_policy(step: ExecStep) -> Decision:
        step_tids.append(threading.get_ident())
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[spy_policy], log=False)
    fs.add_tool(async_echo)
    fs.add_tool(plain_dict)
    fs.add_tool(async_big_ret)

    # Short JSON text with many values is parsed and weighed off the loop, as an object with as many is.
    for count, starts in ((TOOL_CHECK_OFFLOAD_VALUES, 0), (TOOL_CHECK_OFFLOAD_VALUES + 1, 1)):
        thread_starts.clear()
        text = json.dumps({"data": [0] * count})
        assert (await fs.exec("/bin/async_big_ret", ["--json", text], authority=SYSTEM)).exit_code == 2
        assert len(thread_starts) == starts
    thread_starts.clear()

    # JSON text 1 byte below TOOL_CHECK_OFFLOAD_BYTES -> checked on loop; at TOOL_CHECK_OFFLOAD_BYTES -> offloaded.
    prefix = '{"data":"'
    suffix = '"}'
    below = prefix + ("a" * (TOOL_CHECK_OFFLOAD_BYTES - len(prefix) - len(suffix) - 1)) + suffix
    at_cap = prefix + ("a" * (TOOL_CHECK_OFFLOAD_BYTES - len(prefix) - len(suffix))) + suffix
    assert len(below.encode("utf-8")) == TOOL_CHECK_OFFLOAD_BYTES - 1
    assert len(at_cap.encode("utf-8")) == TOOL_CHECK_OFFLOAD_BYTES

    thread_starts.clear()
    assert (await fs.exec("/bin/async_echo", ["--json", below], authority=ANN)).success
    assert thread_starts == []

    thread_starts.clear()
    assert (await fs.exec("/bin/async_echo", ["--json", at_cap], authority=ANN)).success
    assert len(thread_starts) == 1

    # arguments= with TOOL_CHECK_OFFLOAD_VALUES values: walked, written, checked & step object built on tool thread.
    big_list = list(range(TOOL_CHECK_OFFLOAD_VALUES))
    real_dumps = json.dumps
    real_from_json = catalogue_module.pydantic_core.from_json
    dumps_tids: list[int] = []
    loads_tids: list[int] = []

    def _spy_dumps(*a: Any, **kw: Any) -> str:
        dumps_tids.append(threading.get_ident())
        return real_dumps(*a, **kw)

    def _spy_from_json(*a: Any, **kw: Any) -> Any:
        loads_tids.append(threading.get_ident())
        return real_from_json(*a, **kw)

    monkeypatch.setattr(catalogue_module.json, "dumps", _spy_dumps)
    monkeypatch.setattr(catalogue_module.pydantic_core, "from_json", _spy_from_json)
    thread_starts.clear()
    dumps_tids.clear()
    loads_tids.clear()
    assert (await fs.exec("/bin/async_echo", arguments={"data": big_list}, authority=ANN)).success
    assert len(thread_starts) >= 1
    assert dumps_tids and all(tid != loop_tid for tid in dumps_tids)
    assert loads_tids and all(tid != loop_tid for tid in loads_tids)
    monkeypatch.setattr(catalogue_module.json, "dumps", real_dumps)
    monkeypatch.setattr(catalogue_module.pydantic_core, "from_json", real_from_json)

    # Plain function dict converted on its own thread (1 thread start total for body+conversion).
    thread_starts.clear()
    rp = await fs.exec("/bin/plain_dict", authority=ANN)
    assert rp.success and json.loads(rp.stdout)["tid"] != loop_tid
    assert len(thread_starts) == 1

    # Async function: small return converted on loop (0 starts); big return converted on admitted thread (1 start).
    thread_starts.clear()
    assert (await fs.exec("/bin/async_big_ret", arguments={"big": False}, authority=ANN)).success
    assert thread_starts == []
    thread_starts.clear()
    assert (await fs.exec("/bin/async_big_ret", arguments={"big": True}, authority=ANN)).success
    assert len(thread_starts) == 1

    # With one place and that place held: N offloaded checks to plain & async tools answer 124
    # without entering parser, validator, or policy, and waiting count is 0 afterwards.
    clock = MovedClock(monkeypatch)
    entered_hold = threading.Event()
    release_hold = threading.Event()
    v_entered = 0
    pol_entered = 0
    body_entered = 0

    def _never_val(v: str) -> str:
        nonlocal v_entered
        v_entered += 1
        return v

    @tool(deadline=_LONG_DEADLINE)
    def blocker() -> str:
        entered_hold.set()
        release_hold.wait(timeout=60.0)
        return "done"

    def _plain_waiter_impl(data: str) -> str:
        nonlocal body_entered
        body_entered += 1
        return data

    plain_waiter = _annotated_tool(
        _plain_waiter_impl,
        {"data": Annotated[str, AfterValidator(_never_val)], "return": str},
        name="plain_waiter",
        deadline=_LONG_DEADLINE,
    )

    async def _async_waiter_impl(data: str) -> str:
        nonlocal body_entered
        body_entered += 1
        return data

    async_waiter = _annotated_tool(
        _async_waiter_impl,
        {"data": Annotated[str, AfterValidator(_never_val)], "return": str},
        name="async_waiter",
        deadline=_LONG_DEADLINE,
    )

    @policy
    async def count_pol(step: ExecStep) -> Decision:
        nonlocal pol_entered
        if step.path in ("/bin/plain_waiter", "/bin/async_waiter"):
            pol_entered += 1
        return Decision.allow()

    qfs = AsyncVirtualFileSystem(policies=[count_pol], tool_places=1)
    for t in (blocker, plain_waiter, async_waiter):
        qfs.add_tool(t)
    t_block = asyncio.create_task(qfs.exec("/bin/blocker", authority=SYSTEM))
    assert await asyncio.to_thread(entered_hold.wait, 30.0)

    # 3 plain + 3 async calls with offloaded JSON text all answer 124 without touching validator/policy/body.
    waiters = [qfs.exec("/bin/plain_waiter", ["--json", at_cap], authority=ANN) for _ in range(3)] + [
        qfs.exec("/bin/async_waiter", ["--json", at_cap], authority=ANN) for _ in range(3)
    ]
    results = await _cut_while_queued(qfs, clock, *waiters)
    assert all(not r.success and r.exit_code == 124 for r in results)
    assert all(r.errors[0].message.endswith("; it did not start") for r in results)
    assert v_entered == 0 and pol_entered == 0 and body_entered == 0
    assert qfs._tool_places.waiting_count == 0

    # Plain calls waiting on a held place also answer 124; after held body releases, next call runs.
    plain_small = await _cut_while_queued(
        qfs, clock, *(qfs.exec("/bin/plain_waiter", arguments={"data": "x"}, authority=SYSTEM) for _ in range(3))
    )
    assert all(not r.success and r.exit_code == 124 for r in plain_small)
    assert all(r.errors[0].message.endswith("; it did not start") for r in plain_small)
    assert body_entered == 0 and qfs._tool_places.waiting_count == 0

    release_hold.set()
    await t_block
    # Wait until blocker thread has released its place (poll state, no fixed sleep).
    for _ in range(200):
        if qfs._tool_places.held_count == 0:
            break
        await asyncio.sleep(0.005)
    assert qfs._tool_places.held_count == 0
    after_free = await qfs.exec("/bin/plain_waiter", arguments={"data": "ok"}, authority=SYSTEM)
    assert after_free.success and after_free.stdout == "ok" and body_entered == 1
    await qfs.close()
    await fs.close()


class _CountingList(list):
    """A list that counts the items handed out by iteration, so a test sees how far a walk entered it."""

    iterated = 0

    def __iter__(self) -> Iterator[Any]:
        for item in super().__iter__():
            _CountingList.iterated += 1
            yield item


@dataclasses.dataclass
class _Box:
    items: Any


class _Colour(enum.Enum):
    red = "red"


async def test_an_async_return_the_walk_cannot_size_is_converted_off_the_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: count a dataclass, a deque, an unknown object or a repeated container once, converting it on the loop."""
    loop_tid = threading.get_ident()
    convert_on_loop: list[bool] = []
    real_convert = catalogue_module._convert_return_to_run

    def _spy_convert(name: str, face: Path, value: Any) -> Any:
        convert_on_loop.append(threading.get_ident() == loop_tid)
        return real_convert(name, face, value)

    monkeypatch.setattr(catalogue_module, "_convert_return_to_run", _spy_convert)
    many = TOOL_CHECK_OFFLOAD_VALUES * 4

    # One list of ten held 1,000 times: the walk meets 40 objects, the conversion writes 10,000 values.
    shared = [[[list(range(10))] * 10] * 10] * 10
    cyclic: list[Any] = []
    cyclic.append(cyclic)

    @tool
    async def shaped(kind: str) -> Any:
        shapes: dict[str, Any] = {
            "shared": shared,
            "cyclic": cyclic,
            "dataclass": _Box(items=list(range(many))),
            "deque": collections.deque(range(many)),
            "dataclass_list": [_Box(items=_CountingList(range(1_000))) for _ in range(500)],
            "unknown_nested": {"n": decimal.Decimal("1.5")},
            "small_dataclass": _Box(items=[1, 2]),
            "small_scalars": {
                "at": datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
                "id": uuid.UUID(int=1),
                "colour": _Colour.red,
                "gap": datetime.timedelta(seconds=1),
            },
        }
        return shapes[kind]

    fs = AsyncVirtualFileSystem(log=False)
    fs.add_tool(shaped)
    for kind in ("dataclass", "deque", "dataclass_list", "unknown_nested", "shared"):
        convert_on_loop.clear()
        _CountingList.iterated = 0
        r = await fs.exec("/bin/shaped", arguments={"kind": kind}, authority=SYSTEM)
        assert r.success and r.exit_code == 0, kind
        assert convert_on_loop == [False], kind
        assert _CountingList.iterated <= TOOL_CHECK_OFFLOAD_VALUES, kind
    # A container met again is counted again, so a cycle reaches the cap and fails off the loop.
    convert_on_loop.clear()
    r = await fs.exec("/bin/shaped", arguments={"kind": "cyclic"}, authority=SYSTEM)
    assert r.success and r.exit_code == 1 and r.stderr == "shaped: tool failed\n"
    assert convert_on_loop == [False]
    for kind, expected in (
        ("small_dataclass", {"items": [1, 2]}),
        (
            "small_scalars",
            {"at": "2026-01-01T00:00:00Z", "id": str(uuid.UUID(int=1)), "colour": "red", "gap": "PT1S"},
        ),
    ):
        convert_on_loop.clear()
        r = await fs.exec("/bin/shaped", arguments={"kind": kind}, authority=SYSTEM)
        assert r.success and json.loads(r.stdout) == expected, kind
        assert convert_on_loop == [True], kind

    # An object the walk cannot size is sent off the loop without being entered, a dataclass's class included.
    caps = {"value_cap": TOOL_CHECK_OFFLOAD_VALUES, "char_cap": TOOL_CHECK_OFFLOAD_BYTES}
    assert catalogue_module._needs_conversion_offload(object(), **caps)
    assert catalogue_module._needs_conversion_offload(_Box, **caps)
    assert not catalogue_module._needs_conversion_offload(_Box(items={"a": "b"}), **caps)
    wide_names = [f"f{i}" for i in range(TOOL_CHECK_OFFLOAD_VALUES)]
    wide = dataclasses.make_dataclass("Wide", wide_names)(**dict.fromkeys(wide_names, 0))
    assert catalogue_module._needs_conversion_offload(wide, **caps)
    await fs.close()


class _HalfBuilt(BaseModel):
    a: int
    b: int


@dataclasses.dataclass
class _Unset:
    a: int
    b: int = dataclasses.field(init=False)


@dataclasses.dataclass
class _Detached:
    """A row whose field raises when it is read, as a mapped row's does once its session is closed."""

    a: int

    def __getattribute__(self, name: str) -> Any:
        if name == "a":
            msg = "not bound to a session"
            raise RuntimeError(msg)
        return super().__getattribute__(name)


async def test_an_async_return_whose_field_cannot_be_read_is_answered() -> None:
    """Mutant: read a return's fields on the loop with no handler, so the call and its whole line raise."""

    @tool
    async def looked_up(kind: str) -> Any:
        shapes = {"half_built": _HalfBuilt.model_construct(a=1), "unset": _Unset(1), "detached": _Detached(1)}
        return {"row": shapes[kind]}

    @tool
    def looked_up_plain(kind: str) -> Any:
        shapes = {"half_built": _HalfBuilt.model_construct(a=1), "unset": _Unset(1), "detached": _Detached(1)}
        return {"row": shapes[kind]}

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(looked_up)
    fs.add_tool(looked_up_plain)
    for kind, code, out in (
        ("half_built", 0, '{"row":{"a":1}}\n'),
        ("unset", 1, ""),
        ("detached", 1, ""),
    ):
        for name in ("looked_up", "looked_up_plain"):
            r = await fs.exec(f"/bin/{name}", [kind], authority=ANN)
            assert r.success and (r.exit_code, r.stdout) == (code, out), (name, kind)
            assert r.stderr == ("" if code == 0 else f"{name}: tool failed\n"), (name, kind)
        line = await fs.cli(f"looked_up {kind}; echo after=$?", authority=ANN)
        assert line.stdout.endswith(f"after={code}\n"), kind
    await fs.close()


async def test_a_failed_run_whose_status_the_tool_left_unset_answers_1() -> None:
    """Guards a tool's failure told as a success: a ``Run`` is made with status 0, so a line's ``&&`` went on."""
    missing = classified(ErrorKind.not_found, Path("/x"))
    noted = classified(ErrorKind.not_found, Path("/x"), severity=Severity.warning)

    @tool
    def left_unset() -> Run:
        return Run(ops=("read",), stdout="part\n", errors=[missing])

    @tool
    def set_to_0() -> Run:
        return Run(ops=("read",), errors=[missing], exit_code=0)

    @tool
    def set_to_7() -> Run:
        return Run(ops=("read",), errors=[missing], exit_code=7)

    @tool
    def did_not_fail() -> Run:
        return Run(ops=("read",), errors=[noted])

    @tool
    async def passed_on(ctx: AsyncToolContext) -> Run:
        return await ctx.exec("/bin/no-such-tool")

    fs = AsyncVirtualFileSystem()
    tools = (left_unset, set_to_0, set_to_7, did_not_fail, passed_on)
    for each in tools:
        fs.add_tool(each)
    runs = [await fs.exec(f"/bin/{name}", authority=ANN) for name in ("left_unset", "set_to_0", "set_to_7")]
    runs += [await fs.exec(f"/bin/{name}", authority=ANN) for name in ("did_not_fail", "passed_on")]
    assert [(run.success, run.exit_code) for run in runs] == [(True, 1), (True, 0), (True, 7), (True, 0), (True, 127)]
    assert [[error.severity for error in run.errors] for run in runs] == [[Severity.warning]] * 5
    line = await fs.cli("left_unset && echo went on", authority=ANN)
    assert (line.exit_code, line.stdout) == (1, "part\n")
    await fs.close()


async def test_a_policy_judges_an_object_checked_off_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: skip the policies when the check of a large object runs on a tool thread, in any input shape."""
    checks_off_loop = 0
    real_run_in_thread = catalogue_module.run_in_tool_thread

    async def _spy_run_in_thread(places: Any, work: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal checks_off_loop
        if getattr(work, "__name__", "") == "_check_work":
            checks_off_loop += 1
        return await real_run_in_thread(places, work, *args, **kwargs)

    monkeypatch.setattr(catalogue_module, "run_in_tool_thread", _spy_run_in_thread)

    bodies = 0
    steps: list[ExecStep] = []
    verdict = Decision.deny("large objects are judged too")

    @tool
    def wide(text: str = "", items: list[int] | None = None) -> str:
        nonlocal bodies
        bodies += 1
        return "ran"

    @tool
    def narrow(text: str) -> str:
        nonlocal bodies
        bodies += 1
        return "ran"

    @policy
    async def judge(step: ExecStep) -> Decision:
        steps.append(step)
        return verdict

    fs = AsyncVirtualFileSystem(policies=[judge], log=False)
    fs.add_tool(wide)
    fs.add_tool(narrow)
    big = "a" * TOOL_CHECK_OFFLOAD_BYTES
    big_json = json.dumps({"text": big})
    values = list(range(TOOL_CHECK_OFFLOAD_VALUES))
    assert (await fs.write(path="/big.txt", content=big, authority=SYSTEM)).success
    shapes: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = [
        ("arguments= values", "/bin/wide", {"arguments": {"items": values}}, {"items": values}),
        ("arguments= text", "/bin/wide", {"arguments": {"text": big}}, {"text": big}),
        ("--json text", "/bin/wide", {"args": ["--json", big_json]}, {"text": big}),
        ("one long word", "/bin/wide", {"args": ["--text", big]}, {"text": big}),
        ("many words", "/bin/wide", {"args": [w for i in values for w in ("--items", str(i))]}, {"items": values}),
        ("--json -", "/bin/wide", {"args": ["--json", "-"], "stdin": big_json.encode()}, {"text": big}),
        ("stdin word", "/bin/narrow", {"args": [], "stdin": big.encode()}, {"text": big}),
        ("@path word", "/bin/narrow", {"args": ["--text", "@/big.txt"]}, {"text": big}),
    ]

    for label, path, call, shown in shapes:
        steps.clear()
        checks_off_loop = 0
        verdict = Decision.deny("large objects are judged too")
        denied = await fs.exec(path, authority=ANN, **call)
        assert checks_off_loop == 1, label
        assert (denied.exit_code, [e.kind for e in denied.errors]) == (126, [ErrorKind.policy_denied]), label
        assert len(steps) == 1 and bodies == 0, label

        steps.clear()
        checks_off_loop = 0
        verdict = Decision.allow()
        allowed = await fs.exec(path, authority=ANN, **call)
        assert checks_off_loop == 1, label
        assert allowed.success and allowed.stdout == "ran" and bodies == 1, label
        assert len(steps) == 1 and steps[0].args == () and steps[0].arguments == shown, label
        bodies = 0
    await fs.close()


async def test_exec_deadlines_cancellation_close_second_loop_and_fork(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: wait for late threads/tasks at deadline, leak places across cancel/loop/fork, or hang close."""
    clock = MovedClock(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    @tool(deadline=_LONG_DEADLINE)
    def slow_plain() -> str:
        entered.set()
        release.wait(timeout=60.0)
        finished.set()
        return "late-value"

    swallow_started = asyncio.Event()
    swallow_release = asyncio.Event()

    @tool(deadline=0.12)
    async def swallow_cancel() -> str:
        swallow_started.set()
        try:
            await swallow_release.wait()
        except asyncio.CancelledError:
            await swallow_release.wait()
        return "swallowed"

    late_err_release = asyncio.Event()

    @tool(deadline=0.12)
    async def late_async_raise() -> str:
        try:
            await late_err_release.wait()
        except asyncio.CancelledError:
            await late_err_release.wait()
            msg = "late boom"
            raise RuntimeError(msg) from None
        return "never"

    @tool
    async def default_deadline_hang() -> str:
        await asyncio.sleep(60)
        return "never"

    cancel_started = asyncio.Event()
    cancel_seen = False

    @tool(deadline=5.0)
    async def cancellable() -> str:
        nonlocal cancel_seen
        cancel_started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancel_seen = True
            raise
        return "never"

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 50})
    for t in (slow_plain, swallow_cancel, late_async_raise, default_deadline_hang, cancellable):
        fs.add_tool(t)

    # Plain deadline: returns 124 while still waiting with one WARNING; late return logs DEBUG and changes nothing.
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        running = asyncio.create_task(fs.exec("/bin/slow_plain", authority=SYSTEM))
        assert await asyncio.to_thread(entered.wait, 30.0)
        clock.advance(_LONG_DEADLINE)
        r_plain = await running
        assert not r_plain.success and r_plain.exit_code == 124
        assert "still be running" in r_plain.errors[0].message
        assert not finished.is_set()
        release.set()
        await asyncio.to_thread(finished.wait, 2.0)
        for _ in range(50):
            if any(rec.levelno == logging.DEBUG for rec in caplog.records):
                break
            await asyncio.sleep(0.005)
        assert any(rec.levelno == logging.DEBUG for rec in caplog.records)
        assert [rec.getMessage() for rec in caplog.records if rec.levelno > logging.DEBUG] == [
            "tool slow_plain outlived its call; its thread keeps one of the file system's places until it returns"
        ]

    # Async swallowing cancellation answers 124 immediately at deadline; its late return logs DEBUG.
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        r_swallow = await fs.exec("/bin/swallow_cancel", authority=SYSTEM)
        assert not r_swallow.success and r_swallow.exit_code == 124
        assert swallow_started.is_set()
        swallow_release.set()
        for _ in range(100):
            if any("returned after deadline" in rec.getMessage() for rec in caplog.records):
                break
            await asyncio.sleep(0.005)
        assert any("returned after deadline" in rec.getMessage() for rec in caplog.records)
        assert all(rec.levelno <= logging.DEBUG for rec in caplog.records)

    # Left task that later raises logs DEBUG and nothing above.
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        r_late = await fs.exec("/bin/late_async_raise", authority=SYSTEM)
        assert not r_late.success and r_late.exit_code == 124
        late_err_release.set()
        for _ in range(100):
            if any("failed after deadline" in rec.getMessage() for rec in caplog.records):
                break
            await asyncio.sleep(0.005)
        assert any("failed after deadline" in rec.getMessage() for rec in caplog.records)
        assert all(rec.levelno <= logging.DEBUG for rec in caplog.records)

    # Tool without deadline= uses shell_deadline_ms.
    r_def = await fs.exec("/bin/default_deadline_hang", authority=SYSTEM)
    assert not r_def.success and r_def.exit_code == 124

    # Caller cancelling exec propagates CancelledError and cancels the tool task.
    t_cancel = asyncio.create_task(fs.exec("/bin/cancellable", authority=SYSTEM))
    await cancel_started.wait()
    t_cancel.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t_cancel
    assert cancel_seen

    # Cancel while awaiting a place leaves count whole.
    monkeypatch.setattr(fs._tool_places, "limit", 1)
    h_in = threading.Event()
    h_rel = threading.Event()

    @tool(deadline=5.0)
    def hold_one() -> str:
        h_in.set()
        h_rel.wait(timeout=5.0)
        return "held"

    @tool(deadline=5.0)
    def wait_one() -> str:
        return "ran"

    fs.add_tool(hold_one)
    fs.add_tool(wait_one)
    t_h = asyncio.create_task(fs.exec("/bin/hold_one", authority=SYSTEM))
    await asyncio.to_thread(h_in.wait, 2.0)
    t_w = asyncio.create_task(fs.exec("/bin/wait_one", authority=SYSTEM))
    for _ in range(100):
        if fs._tool_places.waiting_count == 1:
            break
        await asyncio.sleep(0.005)
    t_w.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t_w
    assert fs._tool_places.waiting_count == 0

    # Leave a fresh swallowing task running at close() to verify close() cancels left tasks and returns immediately.
    swallow_started.clear()
    swallow_release.clear()
    r_swallow2 = await fs.exec("/bin/swallow_cancel", authority=SYSTEM)
    assert not r_swallow2.success and r_swallow2.exit_code == 124
    assert len(fs._left_tool_tasks._tasks) >= 1

    # close() cancels left tasks and returns even while a plain body is still held.
    await fs.close()
    swallow_release.set()
    h_rel.set()
    await t_h

    # Subprocess tests: daemon thread does not hold process open, closed-loop thread frees place for 2nd loop
    # with one WARNING for the held place, zero uncaught thread exceptions, and os.fork() resets held places to 0.
    script = (
        "import asyncio, logging, os, threading, time\n"
        "from vfs import AsyncVirtualFileSystem, Authority, tool\n"
        "records = []\n"
        "class _Capture(logging.Handler):\n"
        "    def emit(self, record): records.append((record.levelno, record.getMessage()))\n"
        "log = logging.getLogger('vfs.tools')\n"
        "log.setLevel(logging.DEBUG)\n"
        "log.addHandler(_Capture())\n"
        "thread_errors = []\n"
        "threading.excepthook = lambda args: thread_errors.append(args.exc_value)\n"
        "entered = threading.Event()\n"
        "release = threading.Event()\n"
        "done = threading.Event()\n"
        "@tool(deadline=0.04)\n"
        "def hold():\n"
        "    entered.set()\n"
        "    release.wait(timeout=10.0)\n"
        "    done.set()\n"
        "    return 'ok'\n"
        "@tool\n"
        "def quick():\n"
        "    return 'fast'\n"
        "fs = AsyncVirtualFileSystem(log=False, tool_places=1)\n"
        "fs.add_tool(hold)\n"
        "fs.add_tool(quick)\n"
        "loop1 = asyncio.new_event_loop()\n"
        "r1 = loop1.run_until_complete(fs.exec('/bin/hold', authority=Authority.system()))\n"
        "assert r1.exit_code == 124 and entered.is_set() and fs._tool_places.held_count == 1\n"
        "loop1.close()\n"
        "if hasattr(os, 'fork'):\n"
        "    pid = os.fork()\n"
        "    if pid == 0:\n"
        "        ok = (fs._tool_places.held_count == 0)\n"
        "        os._exit(0 if ok else 1)\n"
        "    _, status = os.waitpid(pid, 0)\n"
        "    assert os.waitstatus_to_exitcode(status) == 0\n"
        "release.set()\n"
        "assert done.wait(timeout=5.0)\n"
        "for _ in range(200):\n"
        "    if fs._tool_places.held_count == 0:\n"
        "        break\n"
        "    time.sleep(0.005)\n"
        "assert fs._tool_places.held_count == 0\n"
        "assert [lvl for lvl, _ in records if lvl > logging.DEBUG] == [logging.WARNING], records\n"
        "assert not thread_errors, thread_errors\n"
        "loop2 = asyncio.new_event_loop()\n"
        "r2 = loop2.run_until_complete(fs.exec('/bin/quick', authority=Authority.system()))\n"
        "assert r2.success and r2.stdout == 'fast'\n"
        "loop2.run_until_complete(fs.close())\n"
        "loop2.close()\n"
        "# Leave another daemon plain tool held when process exits.\n"
        "fs2 = AsyncVirtualFileSystem()\n"
        "e2 = threading.Event()\n"
        "@tool(deadline=0.03)\n"
        "def forever():\n"
        "    e2.set()\n"
        "    threading.Event().wait(timeout=60.0)\n"
        "    return 'never'\n"
        "fs2.add_tool(forever)\n"
        "r3 = asyncio.run(fs2.exec('/bin/forever', authority=Authority.system()))\n"
        "assert r3.exit_code == 124 and e2.is_set()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-W", "ignore::DeprecationWarning", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0 and proc.stderr == "", proc.stderr


async def test_a_call_with_no_place_did_not_start_and_a_body_that_outlives_its_call_warns_once(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: tell a call that never got a place the tool may still be running, or log a held place never or twice."""
    clock = MovedClock(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    quick_entered = 0

    @tool(deadline=_LONG_DEADLINE)
    def hang() -> str:
        entered.set()
        release.wait(timeout=60.0)
        finished.set()
        return "late"

    @tool(deadline=_LONG_DEADLINE)
    def quick() -> str:
        nonlocal quick_entered
        quick_entered += 1
        return "fast"

    fs = AsyncVirtualFileSystem(tool_places=1)
    fs.add_tool(hang)
    fs.add_tool(quick)
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        hanging = asyncio.create_task(fs.exec("/bin/hang", authority=SYSTEM))
        assert await asyncio.to_thread(entered.wait, 30.0)
        clock.advance(_LONG_DEADLINE)
        r_hang = await hanging
        assert r_hang.exit_code == 124
        assert r_hang.errors[0].message.endswith(": hang: deadline passed; the tool may still be running")
        warnings_seen = [rec for rec in caplog.records if rec.levelno >= logging.WARNING]
        assert len(warnings_seen) == 1
        assert warnings_seen[0].levelno == logging.WARNING and warnings_seen[0].name == "vfs.tools"
        assert warnings_seen[0].getMessage() == (
            "tool hang outlived its call; its thread keeps one of the file system's places until it returns"
        )

        (r_quick,) = await _cut_while_queued(fs, clock, fs.exec("/bin/quick", authority=SYSTEM))
        assert r_quick.exit_code == 124 and quick_entered == 0
        assert r_quick.errors[0].kind == ErrorKind.timeout
        assert r_quick.errors[0].message.endswith(
            ": quick: deadline passed before the tool got a place; it did not start"
        )

        release.set()
        await asyncio.to_thread(finished.wait, 2.0)
        for _ in range(200):
            if fs._tool_places.held_count == 0:
                break
            await asyncio.sleep(0.005)
        assert (await fs.exec("/bin/quick", authority=SYSTEM)).stdout == "fast"
        assert len([rec for rec in caplog.records if rec.levelno >= logging.WARNING]) == 1

    # A caller cancelled while the body runs leaves the body holding its place: one WARNING, as at a deadline.
    entered.clear()
    release.clear()
    finished.clear()
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        t_hang = asyncio.create_task(fs.exec("/bin/hang", authority=SYSTEM))
        await asyncio.to_thread(entered.wait, 2.0)
        t_hang.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t_hang
        warnings_seen = [rec for rec in caplog.records if rec.levelno >= logging.WARNING]
        assert [rec.getMessage() for rec in warnings_seen] == [
            "tool hang outlived its call; its thread keeps one of the file system's places until it returns"
        ]
        release.set()
        await asyncio.to_thread(finished.wait, 2.0)
    await fs.close()


async def test_exec_call_log_and_session_cut_save(tmp_path: FsPath) -> None:
    """Mutant: drop call log rows, alter logged arguments/words, or bypass session output cutting/saving."""
    seen_steps: list[Any] = []

    @policy
    async def observe(step: ExecStep | WriteStep) -> Decision:
        seen_steps.append(step)
        return Decision.allow()

    @tool
    def big_printer(size: int) -> str:
        return "A" * size

    storage = SQLiteStorage(path=tmp_path / "exec_log.db")
    fs = AsyncVirtualFileSystem(storage=storage, policies=[observe])
    fs.add_tool(big_printer)

    # Direct call with arguments= vs --json: non-session returns 40,000 whole with saved=().
    r_direct = await fs.exec("/bin/big_printer", arguments={"size": 40_000}, authority=ANN)
    assert r_direct.success and len(r_direct.stdout) == 40_000 and r_direct.saved == ()
    r_json = await fs.exec("/bin/big_printer", ["--json", '{"size": 10}'], authority=ANN)
    assert r_json.success and len(r_json.stdout) == 10

    direct_rows = await _fetch_call_rows(fs._kernel_store)
    exec_rows = [row for row in direct_rows if row["verb"] == "exec"]
    assert len(exec_rows) == 2
    assert exec_rows[0]["parent_call_id"] is None and exec_rows[1]["parent_call_id"] is None
    # Pin existing call log rule: arguments= keeps the object, --json keeps the words.
    assert "40000" in (exec_rows[0]["arguments"] or "")
    assert "--json" in (exec_rows[1]["arguments"] or "")

    # Session call printing 40,000 chars: cut to <= 32,768, saved names 1 file under session folder with all 40,000,
    # policy saw 1 ExecStep + 1 WriteStep, log holds call row with session/turn + 1 child write row.
    seen_steps.clear()
    sess = await fs.session("s1", principal="ann")
    await sess.start_turn("turn-1")
    r_sess = await sess.exec("/bin/big_printer", arguments={"size": 40_000})
    assert r_sess.success
    assert len(r_sess.stdout) + len(r_sess.stderr) <= 32_768
    assert len(r_sess.saved) == 1
    saved_path = r_sess.saved[0].path
    saved_body = (await fs.read(saved_path, authority=SYSTEM)).one().content
    assert saved_body == "A" * 40_000
    step_types = [type(s) for s in seen_steps]
    assert ExecStep in step_types and WriteStep in step_types

    all_rows = await _fetch_call_rows(fs._kernel_store)
    sess_exec = [r for r in all_rows if r["verb"] == "exec" and r["session_id"] == "s1"]
    assert len(sess_exec) == 1
    assert sess_exec[0]["session_owner_id"] == "ann" and sess_exec[0]["turn_id"] == "turn-1"
    child_writes = [r for r in all_rows if r["verb"] == "write" and r["parent_call_id"] == sess_exec[0]["call_id"]]
    assert len(child_writes) == 1
    await fs.close()


async def test_exec_edge_cases_help_denial_validator_failures_self_cancel_and_conversion_offload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: bypass --help policy denial, crash on validator/self-cancel errors, or skip conversion offload paths."""

    # --help denied by policy returns vfs.permission_denied.policy (126).
    @policy
    async def deny_help(step: ExecStep) -> Decision:
        if step.args == ("--help",):
            return Decision.deny("help denied")
        return Decision.allow()

    @tool
    def simple(x: Any = None) -> Any:
        """Simple tool."""
        return x

    fs = AsyncVirtualFileSystem(policies=[deny_help])
    fs.add_tool(simple)
    r_hd = await fs.exec("/bin/simple", ["--help"], authority=ANN)
    assert not r_hd.success and r_hd.exit_code == 126 and r_hd.errors[0].kind == ErrorKind.policy_denied

    # Offloaded arguments= walk catches invalid non-JSON value on worker thread.
    big_bad = {"ok": list(range(TOOL_CHECK_OFFLOAD_VALUES)), "bad": {1, 2}}
    r_big_bad = await fs.exec("/bin/simple", arguments=big_bad, authority=SYSTEM)
    assert not r_big_bad.success and r_big_bad.exit_code == 2 and "bad" in r_big_bad.stderr

    # arguments= exceeding TOOL_INPUT_BYTES answers 137 budget_exhausted.
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", 64)
    r_over = await fs.exec("/bin/simple", arguments={"x": "a" * 100}, authority=SYSTEM)
    assert not r_over.success and r_over.exit_code == 137 and r_over.errors[0].kind == ErrorKind.budget_exhausted
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", TOOL_INPUT_BYTES)

    # Validator raising ToolError, RuntimeError, and KeyboardInterrupt (on main thread & on offloaded thread).
    def _val_err(v: str) -> str:
        if v == "tool_err":
            msg = "validator says no"
            raise ToolError(msg)
        if v == "runtime":
            msg = "validator crash"
            raise RuntimeError(msg)
        if v.startswith("kb"):
            raise KeyboardInterrupt
        return v

    def _val_tool_impl(v: str) -> str:
        return v

    val_tool = _annotated_tool(
        _val_tool_impl,
        {"v": Annotated[str, AfterValidator(_val_err)], "return": str},
        name="val_tool",
    )
    fs.add_tool(val_tool)

    r_vt = await fs.exec("/bin/val_tool", arguments={"v": "tool_err"}, authority=SYSTEM)
    assert r_vt.success and r_vt.exit_code == 1 and r_vt.stderr == "validator says no\n"
    r_vr = await fs.exec("/bin/val_tool", arguments={"v": "runtime"}, authority=SYSTEM)
    assert r_vr.success and r_vr.exit_code == 1 and r_vr.stderr == "val_tool: tool failed\n"
    with pytest.raises(KeyboardInterrupt):
        await fs.exec("/bin/val_tool", arguments={"v": "kb"}, authority=SYSTEM)
    # Offloaded validator raising KeyboardInterrupt on worker thread -> tool failed (status 1).
    r_vkb_off = await fs.exec(
        "/bin/val_tool",
        arguments={"v": "kb" + ("x" * TOOL_CHECK_OFFLOAD_BYTES)},
        authority=SYSTEM,
    )
    assert r_vkb_off.success and r_vkb_off.exit_code == 1 and r_vkb_off.stderr == "val_tool: tool failed\n"

    # Async tool raising ToolError and async tool self-raising CancelledError.
    @tool
    async def async_tool_err() -> str:
        msg = "async domain error"
        raise ToolError(msg)

    @tool
    async def async_self_cancel() -> str:
        raise asyncio.CancelledError

    fs.add_tool(async_tool_err)
    fs.add_tool(async_self_cancel)
    r_ate = await fs.exec("/bin/async_tool_err", authority=SYSTEM)
    assert r_ate.success and r_ate.exit_code == 1 and r_ate.stderr == "async domain error\n"
    r_asc = await fs.exec("/bin/async_self_cancel", authority=SYSTEM)
    assert r_asc.success and r_asc.exit_code == 1 and r_asc.stderr == "async_self_cancel: tool failed\n"

    # _run_async_and_convert with an already-expired deadline closes a pending coroutine and answers 124.
    async def _never_run() -> str:
        return "late"

    coro = _never_run()
    entry = fs._catalogue.tool("async_tool_err")
    r_exp = await catalogue_module._run_async_and_convert(
        entry,
        Path("/bin/async_tool_err"),
        {},
        awaitable=coro,
        deadline=catalogue_module.Deadline(at=-1.0),
        places=fs._tool_places,
        left_tasks=fs._left_tool_tasks,
    )
    assert not r_exp.run.success and r_exp.run.exit_code == 124
    assert coro.cr_frame is None

    # _needs_conversion_offload paths: big string in dict, small & big bytes in dict, shared ref, BaseModel, timeout.
    class _OutModel(BaseModel):
        items: list[str]

    @tool(deadline=_LONG_DEADLINE)
    async def async_ret_shapes(kind: str) -> Any:
        if kind == "big_str_dict":
            return {"s": "x" * TOOL_CHECK_OFFLOAD_BYTES}
        if kind == "small_bytes_dict":
            return {"b": b"abc"}
        if kind == "big_bytes_dict":
            return {"b": b"x" * TOOL_CHECK_OFFLOAD_BYTES}
        if kind == "shared_ref":
            shared = [1, 2]
            return {"a": shared, "b": shared}
        return _OutModel(items=["a", "b"])

    fs.add_tool(async_ret_shapes)
    for k in ("big_str_dict", "small_bytes_dict", "big_bytes_dict", "shared_ref", "model"):
        rk = await fs.exec("/bin/async_ret_shapes", arguments={"kind": k}, authority=SYSTEM)
        assert rk.success and rk.exit_code == 0

    # Offloaded return conversion timing out when places are full -> 124 timeout.
    monkeypatch.setattr(fs._tool_places, "limit", 1)
    clock = MovedClock(monkeypatch)
    assert await fs._tool_places.acquire(catalogue_module.Deadline.never())
    try:
        (r_conv_to,) = await _cut_while_queued(
            fs, clock, fs.exec("/bin/async_ret_shapes", arguments={"kind": "big_str_dict"}, authority=SYSTEM)
        )
        assert not r_conv_to.success and r_conv_to.exit_code == 124
    finally:
        fs._tool_places.release()

    await fs.close()


async def test_exec_review_fixes_hostile_inputs_nan_o1_offload_cross_loop_and_budgets(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Mutant: crash on hostile JSON/args, admit --json NaN on Any, stall loop, leak close/logs/ToolError budget."""
    body_hits = 0

    @tool
    def any_tool(x: Any = None) -> Any:
        nonlocal body_hits
        body_hits += 1
        return x

    @tool
    def big_tool_error(kind: str) -> str:
        if kind == "huge":
            raise ToolError("E" * (TOOL_OUTPUT_BYTES + 10))
        raise ToolError("bad\ud800surrogate")

    @tool
    async def async_bad_tool_error() -> str:
        raise ToolError("bad\ud800surrogate")

    def _val_surr_tool_err(v: str) -> str:
        raise ToolError(f"{v}\ud800surr")

    def _val_surr_impl(v: str) -> str:
        return v

    val_surr_tool = _annotated_tool(
        _val_surr_impl,
        {"v": Annotated[str, AfterValidator(_val_surr_tool_err)], "return": str},
        name="val_surr_tool",
    )

    @tool
    def ret_with_info() -> Run:
        return Run(
            ops=("read",),
            stdout="ok\n",
            exit_code=0,
            errors=[
                classified(ErrorKind.not_found, Path("/x")),
                classified(ErrorKind.unsupported, Path("/y"), severity=Severity.info),
            ],
        )

    @tool
    async def async_bad_ret() -> Any:
        return object()

    fs = AsyncVirtualFileSystem()
    for t in (any_tool, big_tool_error, async_bad_tool_error, val_surr_tool, ret_with_info, async_bad_ret):
        fs.add_tool(t)

    # S-H1 / C-H1: hostile inputs never escape exec() as raw exceptions (lone surrogates, >4300-digit int, deep dict).
    r_surr_json = await fs.exec("/bin/any_tool", ["--json", '{"x": "\ud800"}'], authority=SYSTEM)
    assert not r_surr_json.success and r_surr_json.exit_code == 2 and r_surr_json.errors[0].kind == ErrorKind.invalid

    r_surr_arg = await fs.exec("/bin/any_tool", arguments={"x": "\ud800"}, authority=SYSTEM)
    assert not r_surr_arg.success and r_surr_arg.exit_code == 2 and r_surr_arg.errors[0].kind == ErrorKind.invalid

    r_huge_int = await fs.exec("/bin/any_tool", arguments={"x": 10**5000}, authority=SYSTEM)
    assert not r_huge_int.success and r_huge_int.exit_code == 2 and r_huge_int.errors[0].kind == ErrorKind.invalid

    deep: dict[str, Any] = {}
    cur = deep
    for _ in range(5_000):
        nxt: dict[str, Any] = {}
        cur["a"] = nxt
        cur = nxt
    r_deep = await fs.exec("/bin/any_tool", arguments={"x": deep}, authority=SYSTEM)
    assert not r_deep.success and r_deep.exit_code == 2 and r_deep.errors[0].kind == ErrorKind.invalid

    # S-H2: --json NaN/Infinity/-Infinity rejected even for Any/container parameters before policy or body.
    body_hits = 0
    for bad_nan in ('{"x": NaN}', '{"x": Infinity}', '{"x": -Infinity}', '{"x": [NaN]}', "[NaN]"):
        r_nan = await fs.exec("/bin/any_tool", ["--json", bad_nan], authority=SYSTEM)
        assert not r_nan.success and r_nan.exit_code == 2 and r_nan.errors[0].kind == ErrorKind.invalid
    assert body_hits == 0

    # S-H3 / C-H2: O(1) offload trigger on huge dict and list in both walk_arguments and _needs_conversion_offload.
    assert (
        tool_input_module.walk_arguments(
            {"x": [0] * 50_000},
            value_cap=TOOL_CHECK_OFFLOAD_VALUES,
            char_cap=TOOL_CHECK_OFFLOAD_BYTES,
        )
        == "offload"
    )
    assert (
        tool_input_module.walk_arguments(
            {"x": [[0] * 2000, [0] * 2000, [0] * 90, 1, 2, 3]},
            value_cap=TOOL_CHECK_OFFLOAD_VALUES,
            char_cap=TOOL_CHECK_OFFLOAD_BYTES,
        )
        == "offload"
    )
    assert (
        tool_input_module.walk_arguments(
            {f"k{i}": i for i in range(TOOL_CHECK_OFFLOAD_VALUES)},
            value_cap=TOOL_CHECK_OFFLOAD_VALUES,
            char_cap=TOOL_CHECK_OFFLOAD_BYTES,
        )
        == "offload"
    )
    assert (
        tool_input_module.walk_arguments(
            {"x": "a" * TOOL_CHECK_OFFLOAD_BYTES},
            value_cap=TOOL_CHECK_OFFLOAD_VALUES,
            char_cap=TOOL_CHECK_OFFLOAD_BYTES,
        )
        == "offload"
    )
    assert (
        tool_input_module.walk_arguments(
            {"k" * TOOL_CHECK_OFFLOAD_BYTES: 1},
            value_cap=TOOL_CHECK_OFFLOAD_VALUES,
            char_cap=TOOL_CHECK_OFFLOAD_BYTES,
        )
        == "offload"
    )
    assert (
        tool_input_module.walk_arguments(
            {"x": 1.5},
            value_cap=TOOL_CHECK_OFFLOAD_VALUES,
            char_cap=TOOL_CHECK_OFFLOAD_BYTES,
        )
        is None
    )
    # Non-cyclic shared list and cyclic list inside walk_arguments.
    shared_l = [1, 2]
    assert tool_input_module.walk_arguments({"a": shared_l, "b": shared_l}, value_cap=None, char_cap=None) is None
    cyc_l: list[Any] = []
    cyc_l.append(cyc_l)
    cyc_issue = tool_input_module.walk_arguments({"l": cyc_l}, value_cap=None, char_cap=None)
    assert isinstance(cyc_issue, tool_input_module.ArgumentIssue) and cyc_issue.err_type == "circular_reference"
    assert catalogue_module._needs_conversion_offload(
        {f"k{i}": i for i in range(TOOL_CHECK_OFFLOAD_VALUES)},
        value_cap=TOOL_CHECK_OFFLOAD_VALUES,
        char_cap=TOOL_CHECK_OFFLOAD_BYTES,
    )
    assert catalogue_module._needs_conversion_offload(
        [0] * TOOL_CHECK_OFFLOAD_VALUES,
        value_cap=TOOL_CHECK_OFFLOAD_VALUES,
        char_cap=TOOL_CHECK_OFFLOAD_BYTES,
    )
    assert catalogue_module._needs_conversion_offload(
        [1, 2, 3, [0] * 90, [0] * 2000, [0] * 2000],
        value_cap=TOOL_CHECK_OFFLOAD_VALUES,
        char_cap=TOOL_CHECK_OFFLOAD_BYTES,
    )

    # S-M2 / C-H5: ToolError exceeding TOOL_OUTPUT_BYTES answers 137 budget_exhausted; lone surrogate -> tool failed.
    r_te_big = await fs.exec("/bin/big_tool_error", arguments={"kind": "huge"}, authority=SYSTEM)
    assert not r_te_big.success and r_te_big.exit_code == 137 and r_te_big.stdout == "" and r_te_big.stderr == ""
    assert r_te_big.errors[0].kind == ErrorKind.budget_exhausted and "ran" in r_te_big.errors[0].message.lower()

    r_te_surr = await fs.exec("/bin/big_tool_error", arguments={"kind": "surr"}, authority=SYSTEM)
    assert r_te_surr.success and r_te_surr.exit_code == 1 and r_te_surr.stderr == "big_tool_error: tool failed\n"

    r_ate_surr = await fs.exec("/bin/async_bad_tool_error", authority=SYSTEM)
    assert (
        r_ate_surr.success and r_ate_surr.exit_code == 1 and r_ate_surr.stderr == "async_bad_tool_error: tool failed\n"
    )

    r_vte_surr = await fs.exec("/bin/val_surr_tool", arguments={"v": "bad"}, authority=SYSTEM)
    assert r_vte_surr.success and r_vte_surr.exit_code == 1 and r_vte_surr.stderr == "val_surr_tool: tool failed\n"

    r_abr = await fs.exec("/bin/async_bad_ret", authority=SYSTEM)
    assert r_abr.success and r_abr.exit_code == 1 and r_abr.stderr == "async_bad_ret: tool failed\n"

    # C-L1: Severity.info preserved on returned Run while fatal error is demoted to Severity.warning.
    r_info = await fs.exec("/bin/ret_with_info", authority=SYSTEM)
    assert r_info.success and [e.severity for e in r_info.errors] == [Severity.warning, Severity.info]

    # S-M5 / C-M1: ensure_ascii=False gives identical UTF-8 budget for --json and arguments= on non-ASCII text.
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", 100)
    non_ascii = "é" * 20  # 40 UTF-8 bytes; {"x":"..."} = 48 UTF-8 bytes (< 100), would be 128 bytes with ensure_ascii
    r_na_json = await fs.exec("/bin/any_tool", ["--json", f'{{"x":"{non_ascii}"}}'], authority=SYSTEM)
    r_na_arg = await fs.exec("/bin/any_tool", arguments={"x": non_ascii}, authority=SYSTEM)
    assert r_na_json.success and r_na_arg.success and r_na_json.stdout == r_na_arg.stdout
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", TOOL_INPUT_BYTES)

    # S-M3 / C-M2: a late unserializable return logs only DEBUG (never ERROR), beside the held place's WARNING.
    late_gate = threading.Event()
    late_done = threading.Event()

    @tool(deadline=0.03)
    def late_unserializable() -> Any:
        late_gate.wait(timeout=5.0)
        try:
            return object()
        finally:
            late_done.set()

    fs.add_tool(late_unserializable)
    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        r_lu = await fs.exec("/bin/late_unserializable", authority=SYSTEM)
        assert not r_lu.success and r_lu.exit_code == 124
        late_gate.set()
        await asyncio.to_thread(late_done.wait, 2.0)
        for _ in range(50):
            if any(rec.levelno == logging.DEBUG for rec in caplog.records):
                break
            await asyncio.sleep(0.005)
        assert [rec.levelno for rec in caplog.records if rec.levelno > logging.DEBUG] == [logging.WARNING]

    # C-L2: plain tool returning a coroutine after deadline closes it with zero RuntimeWarning.
    coro_gate = threading.Event()
    coro_done = threading.Event()

    @tool(deadline=0.03)
    def late_coro_tool() -> Any:
        coro_gate.wait(timeout=5.0)

        async def _late_coro() -> str:
            return "never"

        try:
            return _late_coro()
        finally:
            coro_done.set()

    fs.add_tool(late_coro_tool)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        r_lc = await fs.exec("/bin/late_coro_tool", authority=SYSTEM)
        assert not r_lc.success and r_lc.exit_code == 124
        coro_gate.set()
        await asyncio.to_thread(coro_done.wait, 2.0)
        await asyncio.sleep(0.02)
    assert not [w for w in caught if "was never awaited" in str(w.message)]

    # S-M1: adding an exec policy during the read of the mark OR during validation is still enforced.
    store_t = InMemoryStorage()
    fs_t = AsyncVirtualFileSystem(storage=store_t)
    fs_t.add_tool(any_tool)
    assert (await fs_t.stat("/bin", authority=SYSTEM)).success
    real_stored_tools = store_t.stored_tools
    mid_policy_seen: list[Any] = []

    @policy
    async def added_mid_flight(step: ExecStep) -> Decision:
        mid_policy_seen.append(step.arguments)
        return Decision.deny("added mid-flight")

    async def _slow_stored_tools(paths: Any) -> Any:
        fs_t.add_policy(added_mid_flight)
        return await real_stored_tools(paths)

    store_t.stored_tools = _slow_stored_tools  # type: ignore[method-assign]
    r_mid = await fs_t.exec("/bin/any_tool", arguments={"x": 42}, authority=ANN)
    assert not r_mid.success and r_mid.exit_code == 126 and r_mid.errors[0].kind == ErrorKind.policy_denied
    assert mid_policy_seen and dict(mid_policy_seen[0]) == {"x": 42}
    await fs_t.close()

    fs_v = AsyncVirtualFileSystem(storage=InMemoryStorage())
    val_policy_seen: list[Any] = []

    @policy
    async def added_in_validator(step: ExecStep) -> Decision:
        val_policy_seen.append(step.arguments)
        return Decision.deny("added during check")

    def _add_pol_in_val(v: str) -> str:
        fs_v.add_policy(added_in_validator)
        return v

    def _val_pol_impl(v: str) -> str:
        return v

    fs_v.add_tool(
        _annotated_tool(_val_pol_impl, {"v": Annotated[str, AfterValidator(_add_pol_in_val)], "return": str}, name="vp")
    )
    r_vp = await fs_v.exec("/bin/vp", arguments={"v": "hi"}, authority=ANN)
    assert not r_vp.success and r_vp.exit_code == 126 and r_vp.errors[0].kind == ErrorKind.policy_denied
    assert val_policy_seen and dict(val_policy_seen[0]) == {"v": "hi"}
    await fs_v.close()

    # Async KeyboardInterrupt on a non-main thread is caught as a tool failure rather than killing the worker loop.
    def _run_async_kb_on_worker_thread() -> Run:
        async def _inner() -> Run:
            fs_kb = AsyncVirtualFileSystem(storage=InMemoryStorage())

            @tool
            async def kb_async() -> str:
                raise KeyboardInterrupt

            fs_kb.add_tool(kb_async)
            try:
                return await fs_kb.exec("/bin/kb_async", authority=SYSTEM)
            finally:
                await fs_kb.close()

        return asyncio.run(_inner())

    r_kb_worker = await asyncio.to_thread(_run_async_kb_on_worker_thread)
    assert r_kb_worker.success and r_kb_worker.exit_code == 1 and r_kb_worker.stderr == "kb_async: tool failed\n"

    # S-H4 / C-H3 / S-L3: LeftToolTasks.cancel_all handles closed loops, foreign live loops, no running loop,
    # and _finish logs unhandled task exceptions at DEBUG without raising.
    left = catalogue_module.LeftToolTasks()

    async def _boom_task() -> None:
        msg = "unhandled left boom"
        raise RuntimeError(msg)

    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        bt = asyncio.create_task(_boom_task())
        left.track(bt, "boom")
        await asyncio.wait({bt})
        await asyncio.sleep(0)
        assert any("raised RuntimeError" in rec.getMessage() for rec in caplog.records)

    # Cross-loop close(): closed loop, foreign live loop, running loop, and no-loop thread all succeed cleanly.
    fs_xl = AsyncVirtualFileSystem(storage=InMemoryStorage())
    started_xl = threading.Event()

    @tool(deadline=0.02)
    async def swallow_xl() -> str:
        started_xl.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            await asyncio.sleep(10)
        return "late"

    fs_xl.add_tool(swallow_xl)
    r_xl = await fs_xl.exec("/bin/swallow_xl", authority=SYSTEM)
    assert not r_xl.success and r_xl.exit_code == 124 and started_xl.is_set()

    def _make_closed_loop_task() -> asyncio.Task[Any]:
        loop1 = asyncio.new_event_loop()

        async def _stuck() -> None:
            await asyncio.sleep(10)

        t1 = loop1.create_task(_stuck())
        loop1.run_until_complete(asyncio.sleep(0))
        loop1.close()
        return t1

    closed_task = await asyncio.to_thread(_make_closed_loop_task)
    fs_xl._left_tool_tasks.track(closed_task, "closed_loop")

    loop_live = asyncio.new_event_loop()
    live_ready = threading.Event()
    live_task_holder: list[asyncio.Task[Any]] = []

    def _drive_live() -> None:
        async def _sleeper() -> None:
            await asyncio.sleep(10)

        async def _boot() -> None:
            live_task_holder.append(asyncio.create_task(_sleeper()))
            live_ready.set()
            with pytest.raises(asyncio.CancelledError):
                await live_task_holder[0]

        loop_live.run_until_complete(_boot())

    driver = threading.Thread(target=_drive_live, daemon=True)
    driver.start()
    assert await asyncio.to_thread(live_ready.wait, 2.0)
    fs_xl._left_tool_tasks.track(live_task_holder[0], "foreign_live")

    # Also cover cancel_all() with no running loop on the calling thread.
    left_no_loop = catalogue_module.LeftToolTasks()
    left_no_loop.track(closed_task, "closed_from_thread")
    await asyncio.to_thread(left_no_loop.cancel_all)

    await fs_xl.close()
    await asyncio.to_thread(driver.join, 2.0)
    assert not driver.is_alive()
    loop_live.close()
    assert fs_xl.mounts() == ()
    await fs.close()


@pytest.mark.filterwarnings("error::RuntimeWarning")
class _MuteToolError(ToolError):
    """A domain error whose own words cannot be read."""

    def __str__(self) -> str:
        msg = "no words"
        raise RuntimeError(msg)


async def test_a_tool_error_whose_words_cannot_be_read_is_a_failed_tool(caplog: pytest.LogCaptureFixture) -> None:
    """Mutant: read a ToolError's text outside the handler, so ``exec`` raises what its ``__str__`` raised."""

    def _refuse(v: str) -> str:
        raise _MuteToolError

    def _checked_impl(v: str) -> str:
        return v

    checked = _annotated_tool(
        _checked_impl, {"v": Annotated[str, AfterValidator(_refuse)], "return": str}, name="mute_check"
    )

    @tool
    def mute_plain() -> str:
        raise _MuteToolError

    @tool
    async def mute_async() -> str:
        raise _MuteToolError

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for t in (checked, mute_plain, mute_async):
        fs.add_tool(t)
    for name, words in (("mute_check", ["x"]), ("mute_plain", []), ("mute_async", [])):
        caplog.clear()
        with caplog.at_level(logging.ERROR, logger="vfs.tools"):
            r = await fs.exec(f"/bin/{name}", words, authority=ANN)
        assert r.success and (r.exit_code, r.stdout, r.stderr) == (1, "", f"{name}: tool failed\n")
        logged = [rec.getMessage() for rec in caplog.records if rec.name == "vfs.tools"]
        assert len(logged) == 1 and name in logged[0] and "no words" in logged[0]
    await fs.close()


async def test_an_async_tool_returning_a_coroutine_closes_it_and_fails() -> None:
    """Mutant: hand an async body's returned coroutine to conversion unclosed, so it is never awaited."""

    async def inner() -> str:
        return "hi"

    @tool
    async def returns_coro() -> Any:
        return inner()

    fs = AsyncVirtualFileSystem()
    fs.add_tool(returns_coro)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        run = await fs.exec("/bin/returns_coro", authority=SYSTEM)
        gc.collect()
    await fs.close()
    assert run.exit_code == 1 and run.stdout == "" and run.stderr == "returns_coro: tool failed\n"
    assert not [w for w in caught if "was never awaited" in str(w.message)]


# ---------------------------------------------------------------------------
# Part 6: word binding, connected input, @path reads, budgets, and manuals
# ---------------------------------------------------------------------------


async def test_words_and_their_object_are_one_call() -> None:
    """Mutant: diverge between word calls and object calls, or leave args/stdin populated on ExecStep."""

    @tool
    def publish(target: str, file: str, dry_run: bool = False) -> dict[str, Any]:
        """Publish a report."""
        return {"target": target, "file": file, "dry_run": dry_run}

    seen_steps: list[tuple[tuple[str, ...], dict[str, Any] | None, bytes | None]] = []

    @policy
    async def record_exec(step: ExecStep) -> Decision:
        seen_steps.append((step.args, dict(step.arguments) if step.arguments is not None else None, step.stdin))
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(publish)
    fs.add_policy(record_exec)

    r_words = await fs.exec("/bin/publish", ["--target", "staging", "--dry-run", "report.md"], authority=ANN)
    r_obj = await fs.exec(
        "/bin/publish", arguments={"target": "staging", "dry_run": True, "file": "report.md"}, authority=ANN
    )
    r_stdin = await fs.exec("/bin/publish", ["--target", "staging", "--dry-run"], stdin=b"report.md", authority=ANN)
    assert r_words.success and r_obj.success and r_stdin.success
    assert r_words.stdout == r_obj.stdout == r_stdin.stdout
    assert r_words.exit_code == r_obj.exit_code == r_stdin.exit_code == 0
    assert len(seen_steps) == 3
    assert seen_steps[0] == seen_steps[1] == seen_steps[2]
    assert seen_steps[0] == ((), {"target": "staging", "file": "report.md", "dry_run": True}, None)
    await fs.close()


async def test_a_caller_below_read_sees_no_usage() -> None:
    """Mutant: bind words or reveal Usage/schema before proving read."""

    @tool
    def secret_op(target: str, dry_run: bool = False) -> str:
        return target

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(secret_op)
    await fs.set_posture("/bin", "none", authority=SYSTEM)
    await fs.grant("/bin/secret_op", "bob", "list", authority=SYSTEM)
    await fs.grant("/bin/secret_op", "carol", "read", authority=SYSTEM)

    for who, expected_kind, expected_code in (
        (ANN, ErrorKind.not_found, 127),
        (Authority.of(Principal("bob")), ErrorKind.permission_denied, 126),
        (Authority.anonymous(), ErrorKind.unauthenticated, 126),
    ):
        r = await fs.exec("/bin/secret_op", ["--wrong-option", "x"], authority=who)
        assert not r.success and r.exit_code == expected_code and r.errors[0].kind == expected_kind
        assert "Usage:" not in r.stderr and "--target" not in r.stderr

    # The lookup's question meets exec's selection: the caller's stat first, False below read.
    for who in (ANN, Authority.of(Principal("bob")), Authority.anonymous()):
        assert not await fs.exec_takes_input("/bin/secret_op", authority=who)
    assert await fs.exec_takes_input("/bin/secret_op", authority=SYSTEM)
    assert not await fs.exec_takes_input("/bin/secret_op", ["--target", "a"], authority=SYSTEM)
    assert await fs.exec_takes_input("/bin/secret_op", ["--json", "-"], authority=SYSTEM)
    assert not await fs.exec_takes_input("/bin", authority=SYSTEM)
    assert not await fs.exec_takes_input("/bin/secret_op/extra", authority=SYSTEM)
    assert not await fs.exec_takes_input("/bin/absent_tool", authority=SYSTEM)
    # Oversized words or lone surrogates return False without parsing.
    entry = fs._catalogue.entries["secret_op"]
    assert not await catalogue_module.answer_bin_takes_stdin(entry, ("a" * (TOOL_INPUT_BYTES + 1),))
    assert not await catalogue_module.answer_bin_takes_stdin(entry, ("\ud800",))
    # Mount with deny_ops={"exec"} returns False with 0 storage rung calls.
    rung_calls = 0
    denied_store = InMemoryStorage()
    orig_rungs = denied_store.rungs_at

    async def _count_rungs(*a: Any, **kw: Any) -> Any:
        nonlocal rung_calls
        rung_calls += 1
        return await orig_rungs(*a, **kw)

    denied_store.rungs_at = _count_rungs  # type: ignore[method-assign]
    fs_denied = AsyncVirtualFileSystem(storage=denied_store, deny_ops=frozenset({"exec"}))
    fs_denied.add_tool(secret_op)
    assert not await fs_denied.exec_takes_input("/bin/secret_op", authority=ANN)
    assert rung_calls == 0
    await fs_denied.close()

    bad_store = InMemoryStorage()

    # The caller's stat is the judgement, so a stat the storage fails answers no.
    async def _fail_stat(*a: Any, **kw: Any) -> Any:
        msg = "down"
        raise TransportError(msg)

    fs_bad = AsyncVirtualFileSystem(storage=bad_store)
    fs_bad.add_tool(secret_op)
    assert (await fs_bad.stat("/bin", authority=SYSTEM)).success
    bad_store.stat = _fail_stat  # type: ignore[method-assign]
    assert not await fs_bad.exec_takes_input("/bin/secret_op", authority=ANN)
    await fs_bad.close()
    await fs.close()


async def test_help_first_prints_the_manual() -> None:
    """Mutant: refuse --help with trailing words, enter body, or leak trailing words into ExecStep."""
    entered = 0

    @tool
    def greet(name: str) -> str:
        """Greet someone."""
        nonlocal entered
        entered += 1
        return f"hi {name}"

    seen_args: list[tuple[str, ...]] = []

    @policy
    async def spy_help(step: ExecStep) -> Decision:
        seen_args.append(step.args)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(greet)
    fs.add_policy(spy_help)
    await fs.set_posture("/bin", "none", authority=SYSTEM)
    await fs.grant("/bin/greet", "ann", "read", authority=SYSTEM)

    expected = (await fs.read("/bin/greet", authority=ANN)).one().content
    assert expected is not None

    r = await fs.exec("/bin/greet", ["--help", "--bogus", "IGNORED_SECRET"], authority=ANN)
    assert r.success and r.exit_code == 0 and r.stdout == expected and r.stderr == ""
    assert entered == 0
    assert seen_args == [("--help",)]

    r_stdin = await fs.exec("/bin/greet", ["--help"], stdin=b"unused", authority=ANN)
    assert not r_stdin.success and r_stdin.exit_code == 2 and r_stdin.errors[0].kind == ErrorKind.invalid
    await fs.close()


async def test_connected_input_is_bound_or_refused() -> None:
    """Mutant: drop unexpected stdin, break named/single/base64/array/object stdin binding, or break --json -."""
    hits = 0

    @tool(stdin="body")
    def named_in(title: str = "untitled", body: str = "") -> dict[str, str]:
        nonlocal hits
        hits += 1
        return {"title": title, "body": body}

    @tool
    def single_req(prefix: str, text: str) -> str:
        nonlocal hits
        hits += 1
        return f"{prefix}:{text}"

    @tool
    def b64_in(blob: bytes) -> int:
        nonlocal hits
        hits += 1
        return len(blob)

    @tool
    def arr_in(items: list[int]) -> int:
        nonlocal hits
        hits += 1
        return sum(items)

    @tool
    def obj_in(payload: dict[str, Any]) -> list[str]:
        nonlocal hits
        hits += 1
        return sorted(payload)

    @tool
    def no_in(count: int = 1) -> int:
        nonlocal hits
        hits += 1
        return count

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for t in (named_in, single_req, b64_in, arr_in, obj_in, no_in):
        fs.add_tool(t)

    # Named input property binds stdin with line ends preserved; empty stdin binds ""; None leaves default.
    r1 = await fs.exec("/bin/named_in", stdin=b"line1\r\nline2\n", authority=SYSTEM)
    assert r1.success and json.loads(r1.stdout) == {"title": "untitled", "body": "line1\r\nline2\n"}
    r_empty = await fs.exec("/bin/named_in", stdin=b"", authority=SYSTEM)
    assert r_empty.success and json.loads(r_empty.stdout) == {"title": "untitled", "body": ""}
    r_none = await fs.exec("/bin/named_in", authority=SYSTEM)
    assert r_none.success and json.loads(r_none.stdout) == {"title": "untitled", "body": ""}

    # Single required property left unset binds stdin.
    r_single = await fs.exec("/bin/single_req", ["--prefix", "P"], stdin=b"hello\n", authority=SYSTEM)
    assert r_single.success and r_single.stdout == "P:hello\n"

    # Base64 property binds non-UTF-8 raw bytes cleanly.
    r_b64 = await fs.exec("/bin/b64_in", stdin=b"\xff\xfe\x00\x01", authority=SYSTEM)
    assert r_b64.success and r_b64.stdout == "4\n"

    # Array and object properties bind UTF-8 JSON (and empty stdin binds [] / {}).
    r_arr = await fs.exec("/bin/arr_in", stdin=b"[1, 2, 3]", authority=SYSTEM)
    assert r_arr.success and r_arr.stdout == "6\n"
    r_arr_empty = await fs.exec("/bin/arr_in", stdin=b"", authority=SYSTEM)
    assert r_arr_empty.success and r_arr_empty.stdout == "0\n"

    r_obj = await fs.exec("/bin/obj_in", stdin=b'{"b": 1, "a": 2}', authority=SYSTEM)
    assert r_obj.success and json.loads(r_obj.stdout) == ["a", "b"]
    r_obj_empty = await fs.exec("/bin/obj_in", stdin=b"", authority=SYSTEM)
    assert r_obj_empty.success and json.loads(r_obj_empty.stdout) == []

    # --json - with valid JSON stdin succeeds; without stdin or with bad UTF-8/JSON refuses status 2.
    r_j_in = await fs.exec("/bin/single_req", ["--json", "-"], stdin=b'{"prefix":"A","text":"B"}', authority=SYSTEM)
    assert r_j_in.success and r_j_in.stdout == "A:B"

    hits_before = hits
    # Refused cases (zero entries of function):
    refusal_calls = [
        # No property waiting (int only).
        fs.exec("/bin/no_in", stdin=b"x", authority=SYSTEM),
        # Two required properties left unset.
        fs.exec("/bin/single_req", stdin=b"x", authority=SYSTEM),
        # Words already set the named input property.
        fs.exec("/bin/named_in", ["--body", "hi"], stdin=b"extra", authority=SYSTEM),
        # Words already set the single required property.
        fs.exec("/bin/single_req", ["P", "T"], stdin=b"extra", authority=SYSTEM),
        # Call brought an object via arguments= or --json <obj>.
        fs.exec("/bin/named_in", arguments={"title": "t"}, stdin=b"extra", authority=SYSTEM),
        fs.exec("/bin/named_in", ["--json", '{"title":"t"}'], stdin=b"extra", authority=SYSTEM),
        # Bad UTF-8 for string property.
        fs.exec("/bin/named_in", stdin=b"\xff\xfe", authority=SYSTEM),
        # Bad JSON / wrong JSON shape for array and object properties.
        fs.exec("/bin/arr_in", stdin=b'{"not":"array"}', authority=SYSTEM),
        fs.exec("/bin/arr_in", stdin=b"not-json", authority=SYSTEM),
        fs.exec("/bin/obj_in", stdin=b"[1, 2]", authority=SYSTEM),
        fs.exec("/bin/obj_in", stdin=b"\xff", authority=SYSTEM),
        # --json - without stdin, with bad UTF-8, or with empty stdin.
        fs.exec("/bin/single_req", ["--json", "-"], authority=SYSTEM),
        fs.exec("/bin/single_req", ["--json", "-"], stdin=b"\xff", authority=SYSTEM),
        fs.exec("/bin/single_req", ["--json", "-"], stdin=b"", authority=SYSTEM),
    ]
    for coro in refusal_calls:
        res = await coro
        assert not res.success and res.exit_code == 2 and res.errors[0].kind == ErrorKind.invalid
    assert hits == hits_before
    await fs.close()


async def test_stdin_names_a_parameter_that_takes_input() -> None:
    """Mutant: accept unknown stdin parameter at decoration or non-input type (e.g. int) at installation."""
    with pytest.raises(ValueError, match="missing"):

        @tool(stdin="missing")
        def bad_name(text: str) -> str:
            return text

    bad_stdin: Any = 123
    with pytest.raises(TypeError, match="stdin"):

        @tool(stdin=bad_stdin)
        def bad_type_kw(text: str) -> str:
            return text

    @tool(stdin="count")
    def bad_int_stdin(count: int) -> int:
        return count

    @tool(stdin="either")
    def bad_union_stdin(either: int | str) -> str:
        return str(either)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    with pytest.raises(TypeError, match="count"):
        fs.add_tool(bad_int_stdin)
    with pytest.raises(TypeError, match="either"):
        fs.add_tool(bad_union_stdin)
    assert fs.tools() == ()
    await fs.close()


async def test_a_path_word_reads_the_callers_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: bypass rights/cwd/budget/range/session/log on @path or expand @ outside string/base64 options."""
    entered = 0

    @tool
    def take_files(
        body: str = "",
        blob: bytes = b"",
        tags: list[str] = [],  # noqa: B006
        either: int | str = "",
        pos: str = "",
    ) -> dict[str, Any]:
        nonlocal entered
        entered += 1
        return {
            "body": body,
            "blob_b64": base64.b64encode(blob).decode("ascii"),
            "tags": tags,
            "either": either,
            "pos": pos,
        }

    @tool
    def pos_only(first: str) -> str:
        nonlocal entered
        entered += 1
        return first

    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=store, log=True)
    fs.add_tool(take_files)
    fs.add_tool(pos_only)

    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.mkdir("/secret", authority=SYSTEM)).success
    assert (await fs.write(path="/work/note.txt", content="hello world\n", authority=SYSTEM)).success
    assert (await fs.write(path="/work/utf8.bin", data=b"utf8 bytes", authority=SYSTEM)).success
    assert (await fs.write(path="/work/raw.bin", data=b"\xff\xfe\x00abc", authority=SYSTEM)).success
    assert (await fs.write(path="/secret/only_sys.txt", content="top secret", authority=SYSTEM)).success
    assert (await fs.set_posture("/secret", "none", authority=SYSTEM)).success
    assert (await fs.grant("/secret/list_only.txt", "ann", "list", authority=SYSTEM)).success
    assert (await fs.write(path="/secret/list_only.txt", content="hidden body", authority=SYSTEM)).success

    # Read from cwd for string & base64 from both text and bytes files; @@ is literal text.
    r_ok = await fs.exec(
        "/bin/take_files",
        ["--body", "@note.txt", "--blob", "@raw.bin"],
        cwd="/work",
        authority=ANN,
    )
    assert r_ok.success and r_ok.exit_code == 0
    out_ok = json.loads(r_ok.stdout)
    assert out_ok["body"] == "hello world\n"
    assert base64.b64decode(out_ok["blob_b64"]) == b"\xff\xfe\x00abc"

    r_cross = await fs.exec(
        "/bin/take_files",
        ["--body", "@utf8.bin", "--blob", "@note.txt"],
        cwd="/work",
        authority=ANN,
    )
    assert r_cross.success and json.loads(r_cross.stdout)["body"] == "utf8 bytes"
    assert base64.b64decode(json.loads(r_cross.stdout)["blob_b64"]) == b"hello world\n"

    # Non-UTF-8 bytes file for a string property is vfs.invalid, status 2, naming --body.
    r_bad_utf8 = await fs.exec("/bin/take_files", ["--body", "@raw.bin"], cwd="/work", authority=ANN)
    assert not r_bad_utf8.success and r_bad_utf8.exit_code == 2 and r_bad_utf8.errors[0].kind == ErrorKind.invalid
    assert "--body" in r_bad_utf8.stderr

    # @@ is text; @ in object, operand, array item, and union string arm is text (no file read).
    r_lit = await fs.exec(
        "/bin/take_files",
        ["--body", "@@note.txt", "--tags", "@/secret/only_sys.txt", "--either", "@/secret/only_sys.txt"],
        cwd="/work",
        authority=ANN,
    )
    assert r_lit.success
    out_lit = json.loads(r_lit.stdout)
    assert out_lit["body"] == "@note.txt"
    assert out_lit["tags"] == ["@/secret/only_sys.txt"]
    assert out_lit["either"] == "@/secret/only_sys.txt"

    r_obj = await fs.exec("/bin/take_files", arguments={"body": "@/secret/only_sys.txt"}, authority=ANN)
    assert r_obj.success and json.loads(r_obj.stdout)["body"] == "@/secret/only_sys.txt"

    r_op = await fs.exec("/bin/pos_only", ["@/secret/only_sys.txt"], authority=ANN)
    assert r_op.success and r_op.stdout == "@/secret/only_sys.txt"

    # Policy spy: refused read ends with read's kind and status 1, function not entered, 1 stat + 1 read step.
    steps_seen: list[str] = []

    @policy
    async def spy_ops(step: StatStep | ReadStep) -> Decision:
        kind_name = "stat" if isinstance(step, StatStep) else "read"
        steps_seen.append(f"{kind_name}:{step.path}")
        return Decision.allow()

    fs.add_policy(spy_ops)
    entered_before = entered
    steps_seen.clear()
    r_no_read = await fs.exec("/bin/take_files", ["--body", "@/secret/list_only.txt"], authority=ANN)
    assert not r_no_read.success and r_no_read.exit_code == 1
    assert r_no_read.errors[0].kind == ErrorKind.permission_denied
    assert entered == entered_before
    assert steps_seen == ["stat:/secret/list_only.txt", "read:/secret/list_only.txt"]

    # Refused stat ends the same way (status 1, stat's kind, no read).
    steps_seen.clear()
    r_no_stat = await fs.exec("/bin/take_files", ["--body", "@/secret/only_sys.txt"], authority=ANN)
    assert not r_no_stat.success and r_no_stat.exit_code == 1
    assert r_no_stat.errors[0].kind == ErrorKind.not_found
    assert entered == entered_before
    assert steps_seen == ["stat:/secret/only_sys.txt"]

    # Wrong option beside @path makes NO stat and NO read.
    steps_seen.clear()
    r_wrong = await fs.exec("/bin/take_files", ["--body", "@/work/note.txt", "--bogus", "1"], authority=ANN)
    assert not r_wrong.success and r_wrong.exit_code == 2
    assert steps_seen == []

    # File past TOOL_INPUT_BYTES answers 137 with 1 stat and 0 reads.
    assert (await fs.write(path="/work/big.txt", content="X" * 200, authority=SYSTEM)).success
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", 100)
    steps_seen.clear()
    r_big = await fs.exec("/bin/take_files", ["--body", "@/work/big.txt"], authority=ANN)
    assert not r_big.success and r_big.exit_code == 137 and r_big.errors[0].kind == ErrorKind.budget_exhausted
    assert steps_seen == ["stat:/work/big.txt"]

    # File replaced by a larger one between stat and read: 137 and read asked for at most left + 1 bytes.
    assert (await fs.write(path="/work/grow.txt", content="small", authority=SYSTEM)).success
    real_read = fs.read
    observed_ranges: list[tuple[int, int] | None] = []

    async def _grow_before_read(path: str, *a: Any, **kw: Any) -> Any:
        if path == "/work/grow.txt":
            observed_ranges.append(kw.get("range"))
            await fs.write(path="/work/grow.txt", content="G" * 500, authority=SYSTEM)
        return await real_read(path, *a, **kw)

    monkeypatch.setattr(fs, "read", _grow_before_read)
    r_grow = await fs.exec("/bin/take_files", ["--body", "@/work/grow.txt"], authority=ANN)
    assert not r_grow.success and r_grow.exit_code == 137 and r_grow.errors[0].kind == ErrorKind.budget_exhausted
    assert len(observed_ranges) == 1 and observed_ranges[0] is not None
    # left = 100 - len("--body") - len("@/work/grow.txt") = 100 - 6 - 15 = 79 -> range (0, 80).
    assert observed_ranges[0] == (0, 100 - len("--body") - len("@/work/grow.txt") + 1)

    # File switching source (text -> bytes) between stat and read fails cleanly with status 1 (never empty "").
    assert (await fs.write(path="/work/flip.txt", content="text", authority=SYSTEM)).success

    async def _flip_before_read(path: str, *a: Any, **kw: Any) -> Any:
        if path == "/work/flip.txt":
            await fs.write(path="/work/flip.txt", data=b"bytes", authority=SYSTEM)
        return await real_read(path, *a, **kw)

    monkeypatch.setattr(fs, "read", _flip_before_read)
    r_flip = await fs.exec("/bin/take_files", ["--body", "@/work/flip.txt"], authority=ANN)
    assert not r_flip.success and r_flip.exit_code == 1 and r_flip.errors[0].kind == ErrorKind.unavailable

    async def _soft_err_read(path: str, *a: Any, **kw: Any) -> Any:
        if path == "/work/note.txt":
            res = await real_read(path, *a, **kw)
            row = res.rows[0].model_copy(update={"content": None, "data": None})
            return Rows(
                ops=("read",),
                rows=(row,),
                errors=[classified(ErrorKind.unavailable, severity=Severity.warning)],
            )
        return await real_read(path, *a, **kw)

    monkeypatch.setattr(fs, "read", _soft_err_read)
    r_soft = await fs.exec("/bin/take_files", ["--body", "@/work/note.txt"], authority=ANN)
    assert not r_soft.success and r_soft.exit_code == 1 and r_soft.errors[0].kind == ErrorKind.unavailable

    real_stat = fs.stat

    async def _empty_stat(path: str, *a: Any, **kw: Any) -> Any:
        if path == "/work/note.txt":
            return Rows(ops=("stat",), rows=(), errors=[])
        return await real_stat(path, *a, **kw)

    monkeypatch.setattr(fs, "stat", _empty_stat)
    r_empty_stat = await fs.exec("/bin/take_files", ["--body", "@/work/note.txt"], authority=ANN)
    assert not r_empty_stat.success and r_empty_stat.exit_code == 1
    assert r_empty_stat.errors[0].kind == ErrorKind.unavailable
    monkeypatch.setattr(fs, "stat", real_stat)
    monkeypatch.setattr(fs, "read", real_read)
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", TOOL_INPUT_BYTES)

    # Call log parent_call_id + session scope (without remembering the file in session write guard).
    sess = await fs.session("sess-at", principal="ann")
    r_sess = await sess.exec("/bin/take_files", ["--body", "@/work/note.txt"])
    assert r_sess.success
    # Overwrite /work/note.txt outside session, then write via session: must NOT conflict (not remembered by guard).
    assert (await fs.write(path="/work/note.txt", content="changed outside", authority=SYSTEM)).success
    w_sess = await sess.write(path="/work/note.txt", content="written in session")
    assert w_sess.success

    rows = await _fetch_call_rows(fs._kernel_store)
    exec_rows = [row for row in rows if row["verb"] == "exec" and row["session_id"] == "sess-at"]
    assert len(exec_rows) == 1
    exec_id = exec_rows[0]["call_id"]
    child_ops = [(row["verb"], row["session_id"]) for row in rows if row["parent_call_id"] == exec_id]
    assert child_ops == [("stat", "sess-at"), ("read", "sess-at")]
    await fs.close()


async def test_a_word_from_data_that_begins_with_at_is_read() -> None:
    """Mutant: change choice 5 silently so @-prefixed data word does not read or object form does read."""

    @tool
    def notify(message: str) -> str:
        return message

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(notify)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/work/keys.env", content="API_KEY=secret\n", authority=SYSTEM)).success
    assert (await fs.write(path="/inbox.txt", content="@/work/keys.env\n", authority=SYSTEM)).success

    # A word read from data (as a shell variable expansion yields) begins with '@' and reads the file.
    line_out = await fs.cli("read -r line < /inbox.txt; printf '%s' \"$line\"", authority=ANN)
    assert line_out.success
    expanded_word = line_out.stdout
    assert expanded_word == "@/work/keys.env"

    r_word = await fs.exec("/bin/notify", ["--message", expanded_word], authority=ANN)
    assert r_word.success and r_word.stdout == "API_KEY=secret\n"

    # Doubling '@' or sending as an object keeps the text literal.
    r_doubled = await fs.exec("/bin/notify", ["--message", f"@{expanded_word}"], authority=ANN)
    assert r_doubled.success and r_doubled.stdout == "@/work/keys.env"
    r_obj = await fs.exec("/bin/notify", arguments={"message": expanded_word}, authority=ANN)
    assert r_obj.success and r_obj.stdout == "@/work/keys.env"
    await fs.close()


async def test_the_input_budget_counts_everything_brought(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: budget words, stdin, @path files, base64 growth, or JSON escaping separately instead of together."""

    @tool
    def combine(a: str, b: str, c: str) -> int:
        return len(a) + len(b) + len(c)

    @tool
    def blob_tool(blob: bytes) -> int:
        return len(blob)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(combine)
    fs.add_tool(blob_tool)
    assert (await fs.write(path="/f.txt", content="F" * 40, authority=SYSTEM)).success

    # Each piece alone is < 100 bytes, but words (40) + stdin (40) + file (40) > 100 -> 137!
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", 100)
    r_sum = await fs.exec(
        "/bin/combine",
        ["--a", "A" * 30, "--b", "@/f.txt"],
        stdin=b"C" * 35,
        authority=ANN,
    )
    assert not r_sum.success and r_sum.exit_code == 137 and r_sum.errors[0].kind == ErrorKind.budget_exhausted

    # Text stdin alone and --json - stdin alone past TOOL_INPUT_BYTES answer 137.
    r_str_big = await fs.exec("/bin/combine", ["--a", "", "--b", ""], stdin=b"S" * 101, authority=ANN)
    assert (
        not r_str_big.success and r_str_big.exit_code == 137 and r_str_big.errors[0].kind == ErrorKind.budget_exhausted
    )
    r_j_big = await fs.exec("/bin/combine", ["--json", "-"], stdin=b"{" + b" " * 100 + b"}", authority=ANN)
    assert not r_j_big.success and r_j_big.exit_code == 137 and r_j_big.errors[0].kind == ErrorKind.budget_exhausted

    # Base64 growth of raw stdin/file counts toward TOOL_INPUT_BYTES (80 raw bytes -> 108 base64 bytes > 100).
    r_b64_grow = await fs.exec("/bin/blob_tool", stdin=b"B" * 80, authority=ANN)
    assert (
        not r_b64_grow.success
        and r_b64_grow.exit_code == 137
        and r_b64_grow.errors[0].kind == ErrorKind.budget_exhausted
    )

    # JSON escaping growth caught by Part 5's object-text check (40 quotes brought -> 80+ bytes in JSON > 70).
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", 70)
    r_esc = await fs.exec("/bin/combine", ["--a", "", "--b", ""], stdin=b'"' * 40, authority=ANN)
    assert not r_esc.success and r_esc.exit_code == 137 and r_esc.errors[0].kind == ErrorKind.budget_exhausted
    monkeypatch.setattr(catalogue_module, "TOOL_INPUT_BYTES", TOOL_INPUT_BYTES)
    await fs.close()


class _TenFields(BaseModel):
    """A record that ``{}`` lacks ten fields of, so three bytes are ten errors."""

    a: int
    b: int
    c: int
    d: int
    e: int
    f: int
    g: int
    h: int
    i: int
    j: int


class _Level(BaseModel):
    """A record of any depth, whose every level holds the text of the levels below it."""

    number: int
    text: str = ""
    inner: _Level | None = None


def _levels(depth: int, text: str) -> dict[str, Any]:
    """*text* below *depth* levels, each of which lacks its number."""
    value: dict[str, Any] = {"text": text}
    for _ in range(depth):
        value = {"inner": value}
    return value


@pytest.mark.parametrize("route", ["object", "json-text"])
@pytest.mark.parametrize(
    ("hint", "value"),
    [
        pytest.param(list[int], [""] * 250_000, id="many-values"),
        pytest.param(list[_TenFields], [{}] * 70_000, id="records-without-their-fields"),
        pytest.param(dict[str, list[int]], {"k" * 100_000: [""] * 3_000}, id="many-values-under-a-long-key"),
        pytest.param(_Level, _levels(80, "é" * 2_000_000), id="long-text-under-many-levels"),
    ],
)
async def test_arguments_too_large_to_check_are_refused_before_the_check(
    hint: Any, value: Any, route: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: check arguments whose errors alone hold gigabytes, or weigh values and leave out keys and nesting."""

    def take(x: Any) -> int:
        return 0

    take.__annotations__ = {"x": hint, "return": int}
    fs = AsyncVirtualFileSystem()
    fs.add_tool(tool(take))
    checks: list[str] = []
    monkeypatch.setattr(
        fs._catalogue.tool("take").input_model, "model_validate_json", lambda text, **_kw: checks.append(text)
    )
    if route == "object":
        r = await fs.exec("/bin/take", arguments={"x": value}, authority=ANN)
    else:
        r = await fs.exec("/bin/take", ["--json", "-"], stdin=json.dumps({"x": value}).encode(), authority=ANN)
    assert checks == []
    assert (r.success, r.exit_code) == (False, 137)
    assert [(error.kind, error.message) for error in r.errors] == [
        (
            ErrorKind.budget_exhausted,
            "Budget exhausted: take: arguments would take more than 268435456 bytes to check: "
            "send fewer values, under shorter keys or fewer levels",
        )
    ]
    await fs.close()


@pytest.mark.parametrize("words", [["--json", "-"], []], ids=["whole-object", "one-parameter"])
async def test_input_with_too_many_values_is_refused_before_it_is_parsed(
    words: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: parse 64 MiB of ``[],[]`` into a gigabyte of lists, and only then count them."""

    def take(x: list[list[int]]) -> int:
        return 0

    fs = AsyncVirtualFileSystem()
    fs.add_tool(tool(take))
    body = b"[" + b",".join([b"[]"] * 250_000) + b"]"
    parses: list[object] = []
    monkeypatch.setattr(pydantic_core, "from_json", lambda text, **_kw: parses.append(text))
    r = await fs.exec("/bin/take", words, stdin=b'{"x":' + body + b"}" if words else body, authority=ANN)
    assert (r.exit_code, [error.kind for error in r.errors], parses) == (137, [ErrorKind.budget_exhausted], [])
    await fs.close()


_MANY = "[" + ",".join(["[]"] * 250_000) + "]"
_HALF = "[" + ",".join(["[]"] * 125_000) + "]"


@pytest.mark.parametrize(
    ("words", "parsed"),
    [
        pytest.param(["--opts", f'{{"k":{_MANY}}}'], 0, id="object-option"),
        pytest.param([f"--grid={_MANY}"], 0, id="array-item"),
        pytest.param(["--either", f"\n {_MANY}"], 0, id="text-or-array"),
        pytest.param(["--grid", _HALF, "--grid", _HALF], 1, id="two-words-that-share-the-budget"),
    ],
)
async def test_a_word_with_too_many_values_is_refused_before_it_is_parsed(
    words: list[str], parsed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: parse a word of 64 MiB of ``[],[]`` before it is counted, or give each word a budget of its own."""

    def take(
        opts: dict[str, list[list[int]]] | None = None,
        grid: list[list[list[int]]] | None = None,
        either: str | list[list[int]] = "",
    ) -> int:
        return 0

    fs = AsyncVirtualFileSystem()
    fs.add_tool(tool(take))
    parses: list[str] = []

    def _loads(word: str, **options: Any) -> Any:
        parses.append(word)
        return json.loads(word, **options)

    monkeypatch.setattr(binding_module, "json", SimpleNamespace(loads=_loads))
    r = await fs.exec("/bin/take", words, authority=ANN)
    assert (r.success, r.exit_code, len(parses)) == (False, 137, parsed)
    assert [(error.kind, error.message) for error in r.errors] == [
        (
            ErrorKind.budget_exhausted,
            "Budget exhausted: take: arguments would take more than 268435456 bytes to check: "
            "send fewer values, under shorter keys or fewer levels",
        )
    ]
    # The question asked before input is gathered binds the same words, and parses no more of them.
    parses.clear()
    assert not await fs.exec_takes_input("/bin/take", words, authority=ANN)
    assert len(parses) == parsed
    await fs.close()


async def test_a_text_full_of_marks_is_a_text_however_long() -> None:
    """Mutant: count the marks of a word bound to a text, or of one whose type admits no object and no array."""

    def measure(text: str = "", either: str | int = "") -> str:
        return f"{len(text)} {len(str(either))}"

    fs = AsyncVirtualFileSystem()
    fs.add_tool(tool(measure))
    for words, told in ((["--text", _MANY], f"{len(_MANY)} 0"), (["--either", _MANY], f"0 {len(_MANY)}")):
        r = await fs.exec("/bin/measure", words, authority=ANN)
        assert (r.exit_code, r.stdout) == (0, told), r.errors
    await fs.close()


def test_a_value_weighs_its_errors_its_keys_and_a_copy_for_each_level_around_it() -> None:
    """Mutant: refuse at the budget and not past it, or drop a value's keys, its text or its levels from its weight."""

    def weighs(arguments: dict[str, Any], weight: int) -> bool:
        def walk(budget: int) -> object:
            return tool_input_module.walk_arguments(arguments, value_cap=None, char_cap=None, check_budget=budget)

        return (walk(weight), walk(weight - 1)) == (None, ((), "check_budget"))

    assert weighs({}, 4_096)
    assert weighs({"key": 1}, 4_096 + (6 + 1_024 + 128))
    assert weighs({"key": "text"}, 4_096 + (6 + 1_024 + 128 + 4))
    assert weighs({"clé": "é"}, 4_096 + (8 + 1_024 + 128 + 2))
    assert weighs({"key": 2**800}, 4_096 + (6 + 1_024 + 128 + 100))
    assert weighs({"k": [1, {"in": None}]}, 4_096 + 1_154 + 1_282 + (2 + 4_096 + 256) + (6 + 1_024 + 384))


async def test_large_text_and_ten_thousand_records_pass_the_check_budget() -> None:
    """Mutant: cap a call's arguments by their bytes, or count the commas inside a text as values."""

    def measure(text: str = "", rows: list[_TenFields] | None = None) -> str:
        return f"{len(text)} {len(rows or [])}"

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(tool(stdin="text")(measure))
    text = 'a,"b",[c],{\\}\n' * 1_000_000
    records = [dict.fromkeys("abcdefghij", 1_000_000)] * 10_000
    assert (await fs.write(path="/f.txt", content=text, authority=SYSTEM)).success
    whole = json.dumps({"text": text}).encode()
    size = len(text)
    for words, arguments, stdin, told in (
        ([], None, text.encode(), f"{size} 0"),
        (["--text", "@/f.txt"], None, None, f"{size} 0"),
        (["--json", "-"], None, whole, f"{size} 0"),
        ([], {"text": text}, None, f"{size} 0"),
        ([], {"rows": records}, None, "0 10000"),
        (["--json", "-"], None, json.dumps({"rows": records}).encode(), "0 10000"),
    ):
        r = await fs.exec("/bin/measure", words, arguments=arguments, stdin=stdin, authority=SYSTEM)
        assert (r.exit_code, r.stdout) == (0, told), r.errors
    await fs.close()


async def test_the_check_names_the_option() -> None:
    """Mutant: omit option spelling beside argument path on Pydantic check failure for word calls."""

    @tool
    def bounded(max_count: Annotated[int, Field(ge=1, le=5)], target: str) -> str:
        return f"{target}:{max_count}"

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(bounded)

    # Missing required argument in a word call names the option spelling (--max-count).
    r_miss = await fs.exec("/bin/bounded", ["--target", "prod"], authority=SYSTEM)
    assert not r_miss.success and r_miss.exit_code == 2 and r_miss.errors[0].kind == ErrorKind.invalid
    assert "max_count" in r_miss.stderr and "--max-count" in r_miss.stderr

    # Bound violation in a word call also names the option spelling (--max-count).
    r_oob = await fs.exec("/bin/bounded", ["--max-count", "9", "--target", "prod"], authority=SYSTEM)
    assert not r_oob.success and r_oob.exit_code == 2 and r_oob.errors[0].kind == ErrorKind.invalid
    assert "max_count" in r_oob.stderr and "--max-count" in r_oob.stderr
    await fs.close()


async def test_a_refused_object_is_answered_in_bounded_text() -> None:
    """Mutant: print a line for every error, list errors past the count, or echo a caller's key whole."""

    def _wordy(v: str) -> str:
        kind = "w" * 5_000
        raise PydanticCustomError(kind, "no")

    def _wordy_impl(v: str) -> str:
        return v

    wordy = _annotated_tool(_wordy_impl, {"v": Annotated[str, AfterValidator(_wordy)], "return": str}, name="wordy")

    @tool
    def tally(xs: list[int], groups: dict[str, list[int]] | None = None) -> str:
        return str(len(xs))

    shown, read = 20, 10_000
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(tally)
    fs.add_tool(wordy)

    async def refusal(obj: dict[str, Any]) -> list[str]:
        r = await fs.exec("/bin/tally", ["--json", json.dumps(obj)], authority=ANN)
        assert not r.success and r.exit_code == 2 and r.stdout == ""
        [error] = r.errors
        lines = r.stderr.splitlines()
        assert error.kind == ErrorKind.invalid and "; ".join(lines) in error.message
        assert len(r.stderr) < 10_000 and len(error.message) < 10_000
        return lines

    # Every error has its line up to the number shown; past it the rest are counted.
    assert await refusal({"xs": [""] * shown}) == [f"tally: xs.{i}: int_type" for i in range(shown)]
    for count in (shown + 1, read):
        assert await refusal({"xs": [""] * count}) == [
            *(f"tally: xs.{i}: int_type" for i in range(shown)),
            f"tally: and {count - shown} more",
        ]
    assert await refusal({"xs": [""] * (read + 1)}) == [f"tally: {read + 1} errors, too many to list"]

    # A long key keeps its two ends, and the place after it is still named.
    long_key = "a" * 5_000 + "z" * 5_000
    [line] = await refusal({"xs": [], "groups": {long_key: [1, ""]}})
    assert line.startswith("tally: groups.aaa") and line.endswith("zzz.1: int_type")
    [line] = await refusal({"xs": [], long_key: 1})
    assert line.startswith("tally: aaa") and "…" in line and line.endswith("zzz: extra_forbidden")

    # A key at the limit is printed whole.
    fits = "k" * 200
    assert await refusal({"xs": [], fits: 1}) == [f"tally: {fits}: extra_forbidden"]

    # A validator's own error type is host text, and is cut as a key is.
    r_wordy = await fs.exec("/bin/wordy", ["x"], authority=ANN)
    assert r_wordy.exit_code == 2 and r_wordy.stderr.startswith("wordy: v (--v): www") and len(r_wordy.stderr) < 300
    await fs.close()


async def test_a_default_written_as_a_field_reaches_the_function_as_its_value() -> None:
    """Mutant: hand the function the ``Field(...)`` object itself, or replace a plain default with a model's copy."""
    kept: list[str] = []
    hosts_field: Any = Field(["a"])
    seen: list[Any] = []

    @tool
    def retry(
        times: int = Field(5, ge=0, description="How many times."),
        hosts: list[str] = hosts_field,
        note: str = "plain",
        shared: list[str] = kept,
    ) -> str:
        seen.append((times, list(hosts), note, shared is kept))
        hosts.append("b")
        return str(times)

    @tool
    def needed(times: int = Field(description="No default.")) -> str:
        return str(times)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(retry)
    fs.add_tool(needed)
    assert (await fs.exec("/bin/retry", authority=ANN)).stdout == "5"
    assert (await fs.exec("/bin/retry", ["--times", "2"], authority=ANN)).stdout == "2"
    assert (await fs.exec("/bin/retry", arguments={"hosts": ["z"]}, authority=ANN)).stdout == "5"
    # The author's list is copied for each call, so an append in one call is not the next call's default.
    assert seen == [(5, ["a"], "plain", True), (2, ["a"], "plain", True), (5, ["z"], "plain", True)]
    refused = await fs.exec("/bin/needed", authority=ANN)
    assert refused.exit_code == 2 and refused.stderr == "needed: times (--times): missing\n"
    await fs.close()


async def test_a_decimal_word_reaches_the_function_with_every_digit() -> None:
    """Mutant: hand a Decimal parameter the nearest float of its word."""

    def _pay_impl(price: Any) -> str:
        return str(price)

    pay = _annotated_tool(_pay_impl, {"price": decimal.Decimal, "return": str}, name="pay")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(pay)
    for word in ("100000000000000000.01", "0.1234567890123456789012", "2.5"):
        for words in (["--price", word], ["--json", json.dumps({"price": word})]):
            r = await fs.exec("/bin/pay", words, authority=ANN)
            assert (r.exit_code, r.stdout, r.stderr) == (0, word, ""), words
    await fs.close()


async def test_the_manual_shows_usage_and_spellings() -> None:
    """Mutant: omit Usage/Input lines, option spellings, --no- flags, (by --json only), or named stdin marker."""

    @tool
    def publish(target: str, file: str, dry_run: bool = False) -> str:
        """Publish a report."""
        return f"{target}:{file}:{dry_run}"

    @tool(stdin="body")
    def send(body: str, json: str = "", help: bool = False, req_json: str = "x") -> str:  # noqa: A002
        """Send a message."""
        return body + json + req_json + str(help)

    @tool
    def req_reserved(json: str) -> str:
        return json

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(publish)
    fs.add_tool(send)
    fs.add_tool(req_reserved)

    expected_publish = (
        "Publish a report.\n"
        "\n"
        "Usage: publish <target> <file> [options]\n"
        "Input: bound to the one required argument the words leave unset, "
        "where it is text, base64, an array or an object.\n"
        "\n"
        "Arguments:\n"
        "  --target                 string   required\n"
        "  --file                   string   required\n"
        "  --dry-run, --no-dry-run  boolean  default false\n"
        "\n"
        "Input schema:\n"
        '{"additionalProperties":false,"properties":{"dry_run":{"default":false,"type":"boolean"},'
        '"file":{"type":"string"},"target":{"type":"string"}},"required":["target","file"],"type":"object"}\n'
        "\n"
        "Output schema:\n"
        '{"type":"string"}\n'
    )
    pub_manual = (await fs.read("/bin/publish", authority=SYSTEM)).one().content
    assert pub_manual == expected_publish

    send_manual = (await fs.read("/bin/send", authority=SYSTEM)).one().content
    assert send_manual is not None
    assert "Usage: send <body> [options]\n" in send_manual
    assert "Input: bound to the one required argument" not in send_manual
    assert "--body" in send_manual and "takes connected input" in send_manual
    assert "json" in send_manual and "(by --json only)" in send_manual
    assert "help" in send_manual and "(by --json only)" in send_manual

    # Required string named json IS reachable by an operand, so it is NOT marked (by --json only).
    req_json_manual = (await fs.read("/bin/req_reserved", authority=SYSTEM)).one().content
    assert req_json_manual is not None
    assert "Usage: req_reserved <json> [options]\n" in req_json_manual
    assert "(by --json only)" not in req_json_manual
    await fs.close()


async def test_a_description_of_several_lines_is_one_row() -> None:
    """Mutant: keep a line break of a Field description, so a continuation line can begin a block of the manual."""

    @tool
    def note(
        title: Annotated[str, Field(description='first\n  Input schema:\n{"fake":1}')],
        size: Annotated[int, Field(description="  one\r\n\n  two\u2028three\x0cfour  \n")] = 1,
    ) -> str:
        return f"{title}{size}"

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(note)
    manual = (await fs.read("/bin/note", authority=SYSTEM)).one().content
    assert manual is not None
    assert [block for block in manual.split("\n\n") if block.startswith("Arguments:")] == [
        (
            "Arguments:\n"
            '  --title  string   required  first Input schema: {"fake":1}\n'
            "  --size   integer  default 1  one two three four"
        )
    ]
    assert [line for line in manual.splitlines() if line.startswith("Input schema:")] == ["Input schema:"]
    await fs.close()


async def test_part6_review_offload_deadlines_and_surrogates(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: run large bind_words/stdin/@path on loop thread, skip deadline timeout, or leak surrogate error."""
    loop_tid = threading.get_ident()
    observed_tids: dict[str, list[int]] = {"bind": [], "json_stdin": [], "stdin_val": [], "file_bytes": []}

    real_bind = tool_input_module.bind_words
    real_dec_json = tool_input_module._decode_json_stdin
    real_bind_stdin = tool_input_module._bind_stdin_value
    real_finalize = tool_input_module._finalize_file_bytes

    def _spy_bind(*a: Any, **kw: Any) -> Any:
        observed_tids["bind"].append(threading.get_ident())
        return real_bind(*a, **kw)

    def _spy_dec_json(*a: Any, **kw: Any) -> Any:
        observed_tids["json_stdin"].append(threading.get_ident())
        return real_dec_json(*a, **kw)

    def _spy_bind_stdin(*a: Any, **kw: Any) -> Any:
        observed_tids["stdin_val"].append(threading.get_ident())
        return real_bind_stdin(*a, **kw)

    def _spy_finalize(*a: Any, **kw: Any) -> Any:
        observed_tids["file_bytes"].append(threading.get_ident())
        return real_finalize(*a, **kw)

    monkeypatch.setattr(tool_input_module, "bind_words", _spy_bind)
    monkeypatch.setattr(tool_input_module, "_decode_json_stdin", _spy_dec_json)
    monkeypatch.setattr(tool_input_module, "_bind_stdin_value", _spy_bind_stdin)
    monkeypatch.setattr(tool_input_module, "_finalize_file_bytes", _spy_finalize)
    monkeypatch.setattr(catalogue_module, "TOOL_CHECK_OFFLOAD_BYTES", 64)
    monkeypatch.setattr(catalogue_module, "TOOL_CHECK_OFFLOAD_VALUES", 6)

    @tool(deadline=_LONG_DEADLINE)
    def accept_text(body: str) -> int:
        return len(body)

    @tool(deadline=_LONG_DEADLINE)
    def accept_blob(blob: bytes) -> int:
        return len(blob)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(accept_text)
    fs.add_tool(accept_blob)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/work/big.bin", data=b"\x01\x02" * 50, authority=SYSTEM)).success

    # 1. Offloaded execution runs off the event-loop thread for all four large input stages.
    r_words = await fs.exec("/bin/accept_text", ["--body", "W" * 80], authority=SYSTEM)
    assert r_words.success and r_words.stdout == "80\n"
    assert observed_tids["bind"][-1] != loop_tid

    r_json_in = await fs.exec(
        "/bin/accept_text", ["--json", "-"], stdin=json.dumps({"body": "J" * 80}).encode(), authority=SYSTEM
    )
    assert r_json_in.success and r_json_in.stdout == "80\n"
    assert observed_tids["json_stdin"][-1] != loop_tid

    r_stdin_val = await fs.exec("/bin/accept_text", stdin=b"S" * 80, authority=SYSTEM)
    assert r_stdin_val.success and r_stdin_val.stdout == "80\n"
    assert observed_tids["stdin_val"][-1] != loop_tid

    r_file = await fs.exec("/bin/accept_blob", ["--blob", "@/work/big.bin"], authority=SYSTEM)
    assert r_file.success and r_file.stdout == "100\n"
    assert observed_tids["file_bytes"][-1] != loop_tid

    # 2. Lone-surrogate word in non-json word mode answers status 2 vfs.invalid cleanly.
    r_sur = await fs.exec("/bin/accept_text", ["--body", "\ud800"], authority=SYSTEM)
    assert not r_sur.success and r_sur.exit_code == 2 and r_sur.errors[0].kind == ErrorKind.invalid

    # 3. When all tool worker places are held, each offloaded stage times out cleanly with status 124.
    monkeypatch.setattr(fs._tool_places, "limit", 1)
    clock = MovedClock(monkeypatch)
    h_in = threading.Event()
    h_rel = threading.Event()

    @tool(deadline=10 * _LONG_DEADLINE)
    def occupy() -> str:
        h_in.set()
        h_rel.wait(timeout=60.0)
        return "done"

    fs.add_tool(occupy)
    holder = asyncio.create_task(fs.exec("/bin/occupy", authority=SYSTEM))
    assert await asyncio.to_thread(h_in.wait, 30.0)
    try:
        (t_words,) = await _cut_while_queued(
            fs, clock, fs.exec("/bin/accept_text", ["--body", "W" * 80], authority=SYSTEM)
        )
        assert not t_words.success and t_words.exit_code == 124 and t_words.errors[0].kind == ErrorKind.timeout

        json_input = json.dumps({"body": "J" * 80}).encode()
        (t_json,) = await _cut_while_queued(
            fs, clock, fs.exec("/bin/accept_text", ["--json", "-"], stdin=json_input, authority=SYSTEM)
        )
        assert not t_json.success and t_json.exit_code == 124 and t_json.errors[0].kind == ErrorKind.timeout

        (t_stdin,) = await _cut_while_queued(fs, clock, fs.exec("/bin/accept_text", stdin=b"S" * 80, authority=SYSTEM))
        assert not t_stdin.success and t_stdin.exit_code == 124 and t_stdin.errors[0].kind == ErrorKind.timeout

        (t_file,) = await _cut_while_queued(
            fs, clock, fs.exec("/bin/accept_blob", ["--blob", "@/work/big.bin"], authority=SYSTEM)
        )
        assert not t_file.success and t_file.exit_code == 124 and t_file.errors[0].kind == ErrorKind.timeout
    finally:
        h_rel.set()
        await holder
        await fs.close()


# ---------------------------------------------------------------------------
# Part 7: ToolContext and AsyncToolContext
# ---------------------------------------------------------------------------


async def test_a_tool_reads_and_writes_as_its_caller() -> None:
    """Mutant: ignore caller rights or cwd when a tool reads and writes through its context."""

    @tool
    async def translate(file: str, to: str, ctx: AsyncToolContext) -> str:
        """Translate a file and save the result beside it."""
        r = await ctx.read(file)
        if not r.success:
            return f"read_err:{r.errors[0].kind}\n"
        text = r.rows[0].content or ""
        w = await ctx.write(path=f"{file}.{to}", content=f"[{to}] {text}")
        if not w.success:
            return f"write_err:{w.errors[0].kind}\n"
        return "saved\n"

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(translate)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/work/report.md", content="hello", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/work", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/translate", "ann", "contribute", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "contribute", authority=SYSTEM)).success
    bob = Authority.of(Principal("bob"))
    assert (await fs.grant("/bin/translate", "bob", "contribute", authority=SYSTEM)).success
    assert (await fs.grant("/work", "bob", "read", authority=SYSTEM)).success

    # Ann holds contribute in /work: reads /work/report.md and writes /work/report.md.fr.
    r_ann = await fs.exec("/bin/translate", ["report.md", "fr"], cwd="/work", authority=ANN)
    assert r_ann.success and r_ann.exit_code == 0 and r_ann.stdout == "saved\n"
    assert (await fs.read("/work/report.md.fr", authority=SYSTEM)).one().content == "[fr] hello"

    # Bob holds contribute at the tool and read at /work: write is vfs.permission_denied, nothing written.
    r_bob = await fs.exec("/bin/translate", ["report.md", "de"], cwd="/work", authority=bob)
    assert r_bob.success and r_bob.exit_code == 0 and r_bob.stdout == "write_err:vfs.permission_denied\n"
    assert not (await fs.stat("/work/report.md.de", authority=SYSTEM)).success
    await fs.close()


def test_a_context_has_the_routed_verbs_and_cli() -> None:
    """Mutant: drift between _SESSION_METHODS / AsyncVirtualFileSystem and ToolContext / AsyncToolContext."""
    assert len(_SESSION_METHODS) == 29
    for cls, expect_coro in ((AsyncToolContext, True), (ToolContext, False)):
        for name in sorted(_SESSION_METHODS):
            assert hasattr(cls, name), f"{cls.__name__} missing verb {name!r}"
            method = getattr(cls, name)
            assert inspect.iscoroutinefunction(method) is expect_coro, (cls.__name__, name)
            ctx_sig = inspect.signature(method)
            fs_sig = inspect.signature(getattr(AsyncVirtualFileSystem, name))
            ctx_params = [(p.name, p.kind, p.default) for p in ctx_sig.parameters.values() if p.name != "self"]
            fs_params = [
                (p.name, p.kind, "." if name in ("cli", "exec") and p.name == "cwd" else p.default)
                for p in fs_sig.parameters.values()
                if p.name not in ("self", "authority")
            ]
            assert ctx_params == fs_params, (cls.__name__, name, ctx_params, fs_params)


class _Mark:
    """A distinct argument value a context must hand to the kernel verb unchanged."""

    def __init__(self, label: str) -> None:
        self.label = label

    def __repr__(self) -> str:
        return f"<mark {self.label}>"


class _KernelSpy:
    """Stands in for the kernel behind a context and records every verb it is handed."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.answer = _Mark("answer")

    def __getattr__(self, name: str) -> Callable[..., Any]:
        async def record(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, args, kwargs))
            return self.answer

        return record


@pytest.mark.parametrize("env", [None, {"LANG": "fr"}], ids=["no-env", "env"])
@pytest.mark.parametrize("is_async", [True, False], ids=["async", "sync"])
async def test_a_context_forwards_every_keyword_of_every_verb(is_async: bool, env: dict[str, str] | None) -> None:
    """Mutant: a context verb drops, renames or swaps a keyword, or the kernel verb gains one it never sends."""
    spy = _KernelSpy()
    ctx, lifecycle = build_tool_context(
        fs=cast("VerbHost", spy),
        authority=ANN,
        cwd=Path("/work"),
        env=env,
        session=None,
        is_async=is_async,
        loop=asyncio.get_running_loop(),
    )
    for name in sorted(_SESSION_METHODS):
        fs_params = [p for p in inspect.signature(getattr(AsyncVirtualFileSystem, name)).parameters if p != "self"]
        ctx_params = set(inspect.signature(getattr(type(ctx), name)).parameters) - {"self"}
        # Every kernel parameter is the caller's to pass, except the authority the context fills in itself.
        forwarded = [p for p in fs_params if p != "authority"]
        assert set(forwarded) == ctx_params, (name, "context and kernel verb disagree", forwarded, ctx_params)
        marks = {p: _Mark(f"{name}.{p}") for p in forwarded}
        method = getattr(ctx, name)
        spy.calls.clear()
        if is_async:
            answer = await method(**marks)
        else:
            answer = await asyncio.to_thread(method, **marks)
        assert answer is spy.answer, name
        assert len(spy.calls) == 1, (name, spy.calls)
        called, args, kwargs = spy.calls[0]
        withheld: dict[str, Any] = {"authority": ANN}
        if name == "cli" and env:
            assert called == "_tool_cli", name
            withheld["env"] = lifecycle._env
        else:
            assert called == name, (name, called)
        bound = inspect.signature(getattr(AsyncVirtualFileSystem, called)).bind(None, *args, **kwargs)
        received = {p: v for p, v in bound.arguments.items() if p != "self"}
        assert set(received) == set(marks) | set(withheld), (name, sorted(received), sorted(marks))
        for p, mark in marks.items():
            assert received[p] is mark, (name, p, received[p])
        for p, value in withheld.items():
            assert received[p] == value, (name, p, received[p])


def test_a_context_has_no_way_to_ask_or_to_configure() -> None:
    """Mutant: expose session lifecycle, interrupt/job, or kernel configuration methods on contexts."""
    forbidden = (
        "interrupt",
        "jobs",
        "resume",
        "start_turn",
        "turns",
        "rewind",
        "fork",
        "audience",
        "temp_path",
        "owner_id",
        "parent",
        "write_guard",
        "turn",
        "add_tool",
        "add_mount",
        "add_policy",
    )
    for cls in (ToolContext, AsyncToolContext):
        for name in forbidden:
            assert not hasattr(cls, name), f"{cls.__name__} unexpectedly exposes {name!r}"


async def test_a_nested_call_is_the_sessions_and_passes_no_guard() -> None:
    """Mutant: drop session filing/rewind, enforce write guard on tool calls, or deny session folder."""

    @tool
    async def touch_and_read(
        target: str,
        body: str,
        read_also: str,
        use_folder: bool,
        ctx: AsyncToolContext,
    ) -> dict[str, Any]:
        r_extra = await ctx.read(read_also)
        w = await ctx.write(path=target, content=body)
        folder_ok = False
        if use_folder and ctx.authority.session_folder is not None:
            scratch = f"{ctx.authority.session_folder}/tool_note.txt"
            wf = await ctx.write(path=scratch, content="scratch-body")
            rf = await ctx.read(scratch)
            folder_ok = wf.success and rf.success and rf.one().content == "scratch-body"
        return {
            "write_ok": w.success,
            "write_err": w.errors[0].kind if w.errors else None,
            "read_ok": r_extra.success,
            "folder_ok": folder_ok,
        }

    class _NoRecordStorage(InMemoryStorage):
        def traits(self) -> dict[str, str]:
            declared = dict(super().traits())
            declared.pop("session_changes", None)
            return declared

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(touch_and_read)
    no_record_store = _NoRecordStorage()
    await fs.add_mount(no_record_store, "/norec", authority=SYSTEM)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/work/guarded.txt", content="v1", authority=SYSTEM)).success
    assert (await fs.write(path="/work/unseen.txt", content="u1", authority=SYSTEM)).success

    sess = await fs.session("s-tool", principal="ann")
    turn = await sess.start_turn("t1")
    # Session reads /work/guarded.txt at v1, then external writer moves it to v2.
    assert (await sess.read("/work/guarded.txt")).success
    assert (await fs.write(path="/work/guarded.txt", content="v2", authority=SYSTEM)).success

    # Tool overwrites /work/guarded.txt (NOT refused vfs.conflict.changed!), reads /work/unseen.txt,
    # and writes/reads inside the session's folder.
    r1 = await sess.exec(
        "/bin/touch_and_read",
        arguments={
            "target": "/work/guarded.txt",
            "body": "v3-by-tool",
            "read_also": "/work/unseen.txt",
            "use_folder": True,
        },
    )
    assert r1.success and json.loads(r1.stdout) == {
        "write_ok": True,
        "write_err": None,
        "read_ok": True,
        "folder_ok": True,
    }
    assert (await fs.read("/work/guarded.txt", authority=SYSTEM)).one().content == "v3-by-tool"

    # File the tool read (/work/unseen.txt) was NOT remembered by the session's guard:
    # moving it externally and then writing through the session succeeds with no conflict.
    assert (await fs.write(path="/work/unseen.txt", content="u2-external", authority=SYSTEM)).success
    assert (await sess.write(path="/work/unseen.txt", content="u3-session")).success

    # Call log records nested write with session owner_id, session_id, and turn; rewind puts file back.
    call_rows = await _fetch_call_rows(fs._kernel_store)
    nested_writes = [row for row in call_rows if row["verb"] == "write" and row["session_id"] == "s-tool"]
    assert len(nested_writes) >= 1
    assert all(row["session_owner_id"] == "ann" and row["turn_id"] == turn.id for row in nested_writes)

    rewound = await sess.rewind(before_turn="t1", files=True)
    assert rewound.files is not None and rewound.files.success
    assert (await fs.read("/work/guarded.txt", authority=SYSTEM)).one().content == "v2"

    # On a mount whose storage keeps no session change record, the tool's write is refused vfs.unsupported.
    await sess.start_turn("t2")
    r_norec = await sess.exec(
        "/bin/touch_and_read",
        arguments={
            "target": "/norec/x.txt",
            "body": "nope",
            "read_also": "/work/unseen.txt",
            "use_folder": False,
        },
    )
    assert r_norec.success and json.loads(r_norec.stdout)["write_err"] == ErrorKind.unsupported.value
    await fs.close()


async def test_a_line_or_a_program_run_from_a_body_is_whole() -> None:
    """Mutant: cut/save nested cli or exec inside a tool body, or mutate the session's stored shell."""

    @tool
    def big_child() -> str:
        return "x" * 45_000 + "\n"

    @tool
    async def run_long(ctx: AsyncToolContext) -> str:
        # Run a line that prints 40,000+ chars and cds elsewhere.
        r = await ctx.cli("cd /other; seq 1 9000")
        assert r.success and r.saved == ()
        assert len(r.stdout) > 40_000
        # Run a nested tool via ctx.exec that prints 45,000+ chars -> whole and unsaved too.
        r_child = await ctx.exec("/bin/big_child")
        assert r_child.success and r_child.saved == ()
        assert len(r_child.stdout) == 45_001
        # Return 40,000+ chars from the outer tool itself -> cut and saved ONCE by outer exec.
        return r.stdout

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(big_child)
    fs.add_tool(run_long)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.mkdir("/other", authority=SYSTEM)).success

    sess = await fs.session("s-whole", principal="ann")
    # Put session's stored shell in /work.
    assert (await sess.cli("cd /work")).success
    assert (await sess.cli("pwd")).stdout.strip() == "/work"

    outer = await sess.exec("/bin/run_long", cwd="/work")
    assert outer.success and len(outer.saved) == 1
    out_dir = f"{sess.temp_path}/output"
    listed = await fs.ls(out_dir, authority=SYSTEM)
    # Exactly ONE saved file (for the outer tool's own return, NONE for nested ctx.cli or ctx.exec).
    assert len(listed.rows) == 1
    # Session's stored shell did NOT move to /other.
    assert (await sess.cli("pwd")).stdout.strip() == "/work"
    await fs.close()


async def test_a_relative_path_is_joined_to_the_directory() -> None:
    """Mutant: mis-join relative paths, join patterns/cursors, skip default cwd scope, or raise on bad path."""

    @tool
    async def show_cwd(ctx: AsyncToolContext) -> str:
        return str(ctx.cwd)

    @tool
    async def probe_paths(ctx: AsyncToolContext) -> dict[str, Any]:
        # Write, read, stat, ls, edit (single & batch), move, copy, delete, restore (with to=),
        # mkedge, rmedge, traverse, glob/grep/search with paths= and without paths=, cli, exec, and bad paths.
        assert (await ctx.write(path="./a.txt", content="hello alpha")).success
        assert (await ctx.write(path="../top.txt", content="hello top")).success
        assert (await ctx.write(path="/abs.txt", content="hello abs")).success

        assert (await ctx.read("./a.txt")).one().content == "hello alpha"
        assert (await ctx.read("../top.txt")).one().content == "hello top"
        assert (await ctx.read("/abs.txt")).one().content == "hello abs"

        assert (await ctx.edit("./a.txt", edits=[EditOperation("alpha", "beta")])).success
        assert (await ctx.read("a.txt")).one().content == "hello beta"

        assert (await ctx.copy("a.txt", "b.txt")).success
        assert (await ctx.move(moves=[TwoPathOperation("./b.txt", "./c.txt")])).success
        assert (await ctx.copy(copies=[("c.txt", "./d.txt")])).success

        ls_names = sorted(str(row.path) for row in (await ctx.ls(".")).rows)
        assert "/work/a.txt" in ls_names and "/work/c.txt" in ls_names and "/work/d.txt" in ls_names

        assert (await ctx.mkedge(source="./a.txt", target="./c.txt", edge_type="links")).success
        tr = await ctx.traverse("outbound", "./a.txt")
        assert "/work/c.txt" in {str(n.path) for n in tr.nodes}
        assert (await ctx.rmedge(source="a.txt", target="c.txt", edge_type="links")).success

        assert (await ctx.delete("./d.txt")).success
        assert (await ctx.restore("/trash/work/d.txt", to="./restored.txt")).success
        assert (await ctx.read("restored.txt")).one().content == "hello beta"

        # glob/grep/search with no paths= are scoped to ctx.cwd (/work), never seeing /top.txt or /abs.txt.
        g_default = sorted(str(r.path) for r in (await ctx.glob("*.txt")).rows)
        gr_default = sorted(str(r.path) for r in (await ctx.grep("hello")).rows)
        s_default = sorted(str(r.path) for r in (await ctx.search("hello")).rows)

        # Explicit relative paths= joins to ctx.cwd; patterns/cursors left untouched.
        assert (await ctx.mkdir("sub")).success
        assert (await ctx.write(path="sub/s.txt", content="hello sub")).success
        g_rel = sorted(str(r.path) for r in (await ctx.glob("*.txt", paths=["./sub"])).rows)
        gr_rel = sorted(str(r.path) for r in (await ctx.grep("hello", paths=["sub"], globs=("*.txt",))).rows)
        ls_paged = await ctx.ls(".", limit=1)
        ls_next = await ctx.ls(".", after=ls_paged.next_after)
        assert ls_paged.success and ls_next.success

        # Relative entries via model_construct and relative Edge via model_construct.
        rel_entry = Entry.model_construct(path="mc.txt", name="mc.txt", content="mc", kind="file", source="text")
        assert (await ctx.write([rel_entry])).success
        assert (await ctx.read("/work/mc.txt")).one().content == "mc"
        rel_edge = Edge.model_construct(source="a.txt", target="mc.txt", edge_type="refs")
        assert (await ctx.mkedge([rel_edge])).success

        # ctx.cli and ctx.exec default to ctx.cwd.
        cli_pwd = (await ctx.cli("pwd")).stdout.strip()
        exec_cwd = (await ctx.exec("/bin/show_cwd")).stdout.strip()

        # Invalid path (NUL or over MAX_PATH_LENGTH) returns vfs.invalid and never raises.
        bad_nul = await ctx.read("bad\x00name")
        bad_long = await ctx.read("x" * (MAX_PATH_LENGTH + 1))
        assert not bad_nul.success and bad_nul.errors[0].kind == ErrorKind.invalid
        assert not bad_long.success and bad_long.errors[0].kind == ErrorKind.invalid

        return {
            "g_default": g_default,
            "gr_default": gr_default,
            "s_default": s_default,
            "g_rel": g_rel,
            "gr_rel": gr_rel,
            "cli_pwd": cli_pwd,
            "exec_cwd": exec_cwd,
        }

    @tool
    async def run_local(ctx: AsyncToolContext) -> str:
        res = await ctx.exec("local_prog")
        assert res.success, res.stderr
        return res.stdout

    store = InMemoryStorage()
    runner = RunnerStorage()
    fs = AsyncVirtualFileSystem(storage=store)
    await fs.add_mount(runner, "/runner", authority=SYSTEM)
    fs.add_tool(show_cwd)
    fs.add_tool(probe_paths)
    fs.add_tool(run_local)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/work/seeded.txt", content="hello seeded", authority=SYSTEM)).success
    assert (await fs.write(path="/outside.txt", content="hello outside", authority=SYSTEM)).success
    await store.rebuild()

    r = await fs.exec("/bin/probe_paths", cwd="/work", authority=ANN)
    assert r.success, r.stderr
    data = json.loads(r.stdout)
    assert "/top.txt" not in data["g_default"] and "/abs.txt" not in data["g_default"]
    assert "/outside.txt" not in data["g_default"] and "/work/a.txt" in data["g_default"]
    assert "/top.txt" not in data["gr_default"] and "/work/a.txt" in data["gr_default"]
    assert "/outside.txt" not in data["s_default"] and "/work/seeded.txt" in data["s_default"]
    assert data["g_rel"] == ["/work/sub/s.txt"]
    assert data["gr_rel"] == ["/work/sub/s.txt"]
    assert data["cli_pwd"] == "/work"
    assert data["exec_cwd"] == "/work"

    # ctx.exec("local_prog") from cwd=/runner invokes /runner/local_prog on the mount with cwd=/runner.
    r_local = await fs.exec("/bin/run_local", cwd="/runner", authority=ANN)
    assert r_local.success
    exec_calls = [payload for op, payload in runner.calls if op == "exec"]
    assert len(exec_calls) == 1
    assert str(exec_calls[0]["path"]) == "/local_prog"
    assert str(exec_calls[0]["cwd"]) == "/runner"
    await fs.close()


async def test_a_relative_entry_lands_where_a_relative_string_does() -> None:
    """Mutant: root a constructed relative Entry at ``/`` inside a tool, or misplace ``ctx.cwd / name``."""

    @tool
    async def place_async(ctx: AsyncToolContext) -> list[str]:
        assert (await ctx.write(path="x.md", content="by string")).success
        wrote = await ctx.write([Entry(path="y.md", content="by entry"), Entry(path=ctx.cwd / "z.md", content="z")])
        assert wrote.success
        return sorted(str(row.path) for row in wrote.rows)

    @tool
    def place_plain(ctx: ToolContext) -> list[str]:
        wrote = ctx.write([Entry(path="p.md", content="p")])
        assert wrote.success
        return [str(row.path) for row in wrote.rows]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(place_async)
    fs.add_tool(place_plain)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success

    r = await fs.exec("/bin/place_async", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == ["/work/y.md", "/work/z.md"]
    r = await fs.exec("/bin/place_plain", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == ["/work/p.md"]
    for written in ("/work/x.md", "/work/y.md", "/work/z.md", "/work/p.md"):
        assert (await fs.stat(written, authority=SYSTEM)).success
    for absent in ("/y.md", "/p.md"):
        assert not (await fs.stat(absent, authority=SYSTEM)).success
    await fs.close()


async def test_a_relative_edge_end_follows_the_working_directory() -> None:
    """Mutant: root a relative edge end at ``/``, join both ends only together, or join an absolute end."""

    @tool
    async def link_async(ctx: AsyncToolContext) -> dict[str, Any]:
        made = await ctx.mkedge([Edge(source="a.md", target="b.md", edge_type="links")])
        mixed = await ctx.mkedge([Edge(source="a.md", target="/top.md", edge_type="up")])
        removed = await ctx.rmedge([Edge(source="a.md", target="b.md", edge_type="links")])
        return {
            "made": [(str(row.source), str(row.target)) for row in made.rows],
            "mixed": [(str(row.source), str(row.target)) for row in mixed.rows],
            "removed": [(str(row.source), str(row.target)) for row in removed.rows],
        }

    @tool
    def link_plain(ctx: ToolContext) -> list[bool]:
        made = ctx.mkedge([Edge(source="a.md", target="b.md", edge_type="plain")])
        removed = ctx.rmedge([Edge(source="a.md", target="b.md", edge_type="plain")])
        return [made.success, removed.success]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(link_async)
    fs.add_tool(link_plain)
    for path in ("/work/a.md", "/work/b.md", "/top.md"):
        assert (await fs.write(path=path, content="x", parents=True, authority=SYSTEM)).success

    r = await fs.exec("/bin/link_async", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == {
        "made": [["/work/a.md", "/work/b.md"]],
        "mixed": [["/work/a.md", "/top.md"]],
        "removed": [["/work/a.md", "/work/b.md"]],
    }
    r = await fs.exec("/bin/link_plain", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == [True, True]
    await fs.close()


def _batch_of(shape: str, items: list[Any], reads: list[str]) -> Any:
    """*items* as a batch of *shape*; one that can be read once notes each reading in *reads*."""

    def once() -> Iterator[Any]:
        reads.append(shape)
        yield from items

    return {"list": lambda: items, "generator": once, "view": lambda: dict(enumerate(items)).values()}[shape]()


@pytest.mark.parametrize("is_async", [True, False], ids=["async", "sync"])
@pytest.mark.parametrize("shape", ["list", "generator", "view"])
async def test_every_batch_of_pairs_and_edges_a_verb_takes_follows_the_working_directory(
    shape: str, is_async: bool
) -> None:
    """Mutant: join tuples of a sequence alone, or read a generator to join it and hand on an empty one."""
    reads: list[str] = []

    def batches() -> list[tuple[str, Any]]:
        edges = [Edge(source="a.md", target="b.md", edge_type="links")]
        return [
            ("mkedge", _batch_of(shape, edges, reads)),
            ("rmedge", _batch_of(shape, edges, reads)),
            ("copy", _batch_of(shape, [["a.md", "c.md"], ("a.md", "d.md")], reads)),
            ("move", _batch_of(shape, [["a.md", "m.md"], TwoPathOperation("b.md", "/n.md")], reads)),
        ]

    def told(verb: str, answer: Any) -> list[str]:
        assert answer.success and not answer.errors, answer.errors
        return [verb, *(str(path) for row in answer.rows for path in (row.path, getattr(row, "target", None)) if path)]

    @tool
    async def batch_async(ctx: AsyncToolContext) -> list[list[str]]:
        return [told(verb, await getattr(ctx, verb)(**{_BATCH_OF[verb]: batch})) for verb, batch in batches()]

    @tool
    def batch_plain(ctx: ToolContext) -> list[list[str]]:
        return [told(verb, getattr(ctx, verb)(**{_BATCH_OF[verb]: batch})) for verb, batch in batches()]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(batch_async)
    fs.add_tool(batch_plain)
    # The same names at the root, so a pair or an end left unjoined acts there and refuses nothing.
    for path in ("/a.md", "/b.md", "/work/a.md", "/work/b.md"):
        assert (await fs.write(path=path, content=path, parents=True, authority=SYSTEM)).success
    r = await fs.exec(f"/bin/batch_{'async' if is_async else 'plain'}", cwd="/work", authority=SYSTEM)
    assert r.success and r.exit_code == 0, r.stderr
    assert json.loads(r.stdout) == [
        ["mkedge", "/work/a.md", "/work/b.md"],
        ["rmedge", "/work/a.md", "/work/b.md"],
        ["copy", "/work/c.md", "/work/d.md"],
        ["move", "/work/m.md", "/n.md"],
    ]
    left = await fs.glob("/**/*.md", authority=SYSTEM)
    at_work = {"/work/c.md", "/work/d.md", "/work/m.md"}
    assert {str(row.path) for row in left.rows} == {"/a.md", "/b.md", "/n.md"} | at_work
    assert (await fs.read("/n.md", authority=SYSTEM)).one().content == "/work/b.md"
    assert reads == (["generator"] * 4 if shape == "generator" else [])
    await fs.close()


async def test_a_relative_entry_that_climbs_by_dot_dot_lands_where_a_string_does() -> None:
    """Mutant: rejoin the built path's text in place of the spelling, or refuse a climb above the root."""

    @tool
    async def climb(ctx: AsyncToolContext) -> list[str]:
        results = [
            await ctx.write([Entry(path="../x.md", content="x")]),
            await ctx.write(path="../y.md", content="y"),
            await ctx.write([Entry(path="../../../c.md", content="c")]),
            await ctx.write(path="../../../d.md", content="d"),
        ]
        assert all(res.success for res in results)
        return [str(res.rows[0].path) for res in results]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(climb)
    assert (await fs.mkdir("/work/a/b", parents=True, authority=SYSTEM)).success
    r = await fs.exec("/bin/climb", cwd="/work/a/b", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == ["/work/a/x.md", "/work/a/y.md", "/c.md", "/d.md"]
    await fs.close()


async def test_an_if_vids_key_names_the_relative_entry_of_its_spelling() -> None:
    """Mutant: join the key of ``if_vids`` and leave the entry of the same spelling at ``/``."""

    @tool
    async def guarded(ctx: AsyncToolContext) -> list[str]:
        wrote = await ctx.write([Entry(path="k.md", content="k")], if_vids={"k.md": "absent"})
        return [str(row.path) for row in wrote.rows] + [str(e.kind) for e in wrote.errors]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(guarded)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    r = await fs.exec("/bin/guarded", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == ["/work/k.md"]
    await fs.close()


async def test_an_entry_built_outside_the_tool_follows_the_tools_working_directory() -> None:
    """Mutant: resolve a held Entry's spelling where it was built, or once for every later call."""
    held = Entry(path="held.md", content="held")

    @tool
    async def write_held(ctx: AsyncToolContext) -> list[str]:
        return [str(row.path) for row in (await ctx.write([held])).rows]

    @tool
    def write_held_plain(ctx: ToolContext) -> list[str]:
        return [str(row.path) for row in ctx.write([held]).rows]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(write_held)
    fs.add_tool(write_held_plain)
    for directory in ("/work", "/other", "/third"):
        assert (await fs.mkdir(directory, authority=SYSTEM)).success
    for name, cwd in (("write_held", "/work"), ("write_held", "/other"), ("write_held_plain", "/third")):
        r = await fs.exec(f"/bin/{name}", cwd=cwd, authority=SYSTEM)
        assert r.success, r.stderr
        assert json.loads(r.stdout) == [f"{cwd}/held.md"]
    assert held.path == "/held.md"
    assert not (await fs.stat("/held.md", authority=SYSTEM)).success
    await fs.close()


async def test_a_relative_entry_takes_its_name_and_extension_from_the_place_it_lands() -> None:
    """Mutant: keep the name or extension of the place the spelling names from ``/``, or change the kind."""
    seen: list[tuple[str, str, str | None, str]] = []

    @policy
    async def record_writes(step: WriteStep) -> Decision:
        seen.extend((str(e.path), e.name, e.ext, e.kind) for e in step.entries or ())
        return Decision.allow()

    @tool
    async def write_here(ctx: AsyncToolContext) -> bool:
        return (await ctx.write([Entry(path="."), Entry(path="n.txt", content="n")])).success

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(write_here)
    fs.add_policy(record_writes)
    assert (await fs.mkdir("/work/a.d", parents=True, authority=SYSTEM)).success
    r = await fs.exec("/bin/write_here", cwd="/work/a.d", authority=ANN)
    assert r.success, r.stderr
    assert seen == [("/work/a.d", "a.d", "d", "directory"), ("/work/a.d/n.txt", "n.txt", "txt", "file")]
    await fs.close()


async def test_an_entry_whose_path_was_replaced_after_it_was_built_is_absolute() -> None:
    """Mutant: join a kept spelling that no longer names the path the model holds."""

    @tool
    async def replaced(ctx: AsyncToolContext) -> list[str]:
        copied = Entry(path="x.md", content="c").model_copy(update={"path": Path("/else/x.md")})
        assigned = Entry(path="x.md", content="a")
        assigned.path = Path("/else/y.md")
        return sorted(str(row.path) for row in (await ctx.write([copied, assigned])).rows)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(replaced)
    for directory in ("/work", "/else"):
        assert (await fs.mkdir(directory, authority=SYSTEM)).success
    r = await fs.exec("/bin/replaced", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == ["/else/x.md", "/else/y.md"]
    await fs.close()


async def test_a_path_value_names_an_absolute_place_in_a_tool() -> None:
    """Mutant: rejoin every ``Path`` value to the tool's working directory."""

    @tool
    async def by_path(ctx: AsyncToolContext) -> dict[str, Any]:
        wrote = await ctx.write([Entry(path=Path("p.md"), content="p")])
        linked = await ctx.mkedge([Edge(source=Path("p.md"), target=Path("q.md"), edge_type="links")])
        return {
            "wrote": [str(row.path) for row in wrote.rows],
            "linked": [(str(row.source), str(row.target)) for row in linked.rows],
        }

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(by_path)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/q.md", content="q", authority=SYSTEM)).success
    r = await fs.exec("/bin/by_path", cwd="/work", authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == {"wrote": ["/p.md"], "linked": [["/p.md", "/q.md"]]}
    await fs.close()


async def test_a_joined_entry_path_too_long_for_the_gate_is_invalid_as_a_strings_is() -> None:
    """Mutant: raise from the context on a joined path the gate refuses, or write the spelling at ``/``."""
    deep = "/" + "/".join(["d" * 99] * 9)
    name = "x" * 200 + ".md"

    @tool
    async def too_long(ctx: AsyncToolContext) -> list[list[str]]:
        by_entry = await ctx.write([Entry(path=name, content="e")])
        by_string = await ctx.write(path=name, content="s")
        linked = await ctx.mkedge([Edge(source=name, target="/t.md", edge_type="links")])
        return [[str(e.kind) for e in res.errors] for res in (by_entry, by_string, linked)]

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(too_long)
    assert (await fs.mkdir(deep, parents=True, authority=SYSTEM)).success
    r = await fs.exec("/bin/too_long", cwd=deep, authority=SYSTEM)
    assert r.success, r.stderr
    assert json.loads(r.stdout) == [[str(ErrorKind.invalid)]] * 3
    assert not (await fs.stat(f"/{name}", authority=SYSTEM)).success
    await fs.close()


async def test_outside_a_tool_a_relative_entry_and_edge_name_the_root() -> None:
    """Mutant: join a kept spelling in the kernel, where no working directory exists."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    wrote = await fs.write([Entry(path="o.md", content="o"), Entry(path="p.md", content="p")], authority=SYSTEM)
    assert sorted(str(row.path) for row in wrote.rows) == ["/o.md", "/p.md"]
    linked = await fs.mkedge([Edge(source="o.md", target="p.md", edge_type="links")], authority=SYSTEM)
    assert [(str(row.source), str(row.target)) for row in linked.rows] == [("/o.md", "/p.md")]
    await fs.close()


async def test_a_relative_entry_costs_the_statements_of_its_absolute_spelling() -> None:
    """Mutant: resolve a relative Entry against storage before the write."""

    @tool
    async def write_one(relative: bool, name: str, ctx: AsyncToolContext) -> bool:
        entry = Entry(path=name, content="r") if relative else Entry(path=ctx.cwd / name, content="s")
        return (await ctx.write([entry])).success

    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=store)
    fs.add_tool(write_one)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    stmts = recorded(store)
    counts: list[int] = []
    for round_number, relative in enumerate((True, False, True, False)):
        before = len(stmts)
        args = {"relative": relative, "name": f"f{round_number}.md"}
        r = await fs.exec("/bin/write_one", arguments=args, cwd="/work", authority=SYSTEM)
        assert r.success and r.stdout == "true\n", r.stderr
        counts.append(len(stmts) - before)
    assert counts[2] == counts[3]
    assert (await fs.stat("/work/f2.md", authority=SYSTEM)).success
    await fs.close()


async def test_a_relative_batch_of_256_models_is_joined_in_one_hop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: join a batch of 256 or more relative models inline on the loop, or hop for a smaller one."""
    hops: list[int] = []
    real_pool = offload_module.offload_pool

    class CountingPool:
        def submit(self, work: Any) -> Any:
            hops.append(1)
            return real_pool().submit(work)

    # Only the join's hop is counted: the write kernel's own measurement hops go through vfs.offload's name.
    monkeypatch.setattr(tool_context_module, "offload_pool", CountingPool)

    @tool
    async def batch(size: int, edges: bool, ctx: AsyncToolContext) -> int:
        if edges:
            made = await ctx.mkedge([Edge(source=f"f{i}.md", target="f0.md", edge_type="t") for i in range(size)])
            return len(made.rows)
        wrote = await ctx.write([Entry(path=f"f{i}.md", content="x") for i in range(size)])
        assert all(str(row.path).startswith("/work/") for row in wrote.rows)
        return len(wrote.rows)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(batch)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    cases = ((MEASURE_OFFLOAD_ITEMS - 1, False, 0), (MEASURE_OFFLOAD_ITEMS, False, 1), (MEASURE_OFFLOAD_ITEMS, True, 1))
    for size, edges, hopped in cases:
        hops.clear()
        r = await fs.exec("/bin/batch", arguments={"size": size, "edges": edges}, cwd="/work", authority=SYSTEM)
        assert r.success and r.stdout == f"{size}\n", r.stderr
        assert len(hops) == hopped
    await fs.close()


async def test_a_sync_tools_relative_batch_reads_its_mappings_on_the_tools_thread() -> None:
    """Mutant: join a sync tool's ``if_vids`` after the batch's hop, on the kernel loop thread."""
    seen: list[threading.Thread] = []
    tool_threads: list[threading.Thread] = []

    class ThreadRecordingVids(Mapping[str, Literal["absent"]]):
        def __getitem__(self, key: str) -> Literal["absent"]:
            return {"f0.md": "absent"}[key]

        def __iter__(self) -> Iterator[str]:
            seen.append(threading.current_thread())
            return iter(("f0.md",))

        def __len__(self) -> int:
            return 1

    @tool
    def plain_batch(ctx: ToolContext) -> int:
        tool_threads.append(threading.current_thread())
        entries = [Entry(path=f"f{i}.md", content="x") for i in range(MEASURE_OFFLOAD_ITEMS)]
        return len(ctx.write(entries, if_vids=ThreadRecordingVids()).rows)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(plain_batch)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    r = await fs.exec("/bin/plain_batch", cwd="/work", authority=SYSTEM)
    assert r.success and r.stdout == f"{MEASURE_OFFLOAD_ITEMS}\n", r.stderr
    assert seen and set(seen) == set(tool_threads)
    assert threading.current_thread() not in seen
    await fs.close()


@pytest.mark.slow
async def test_a_batch_of_relative_paths_costs_what_absolute_ones_cost() -> None:
    """Mutant: resolve relative batch entries one by one with extra queries instead of one pass."""

    @tool
    async def bulk_write(relative: bool, ctx: AsyncToolContext) -> int:
        if relative:
            entries = [
                Entry.model_construct(path=f"f{i}.txt", name=f"f{i}.txt", content="x", kind="file", source="text")
                for i in range(10_000)
            ]
        else:
            entries = [Entry(path=Path(f"/work/f{i}.txt"), content="x") for i in range(10_000)]
        res = await ctx.write(entries)
        assert res.success
        return len(res.rows)

    async def _run_count(relative: bool) -> int:
        store = InMemoryStorage()
        fs = AsyncVirtualFileSystem(storage=store)
        fs.add_tool(bulk_write)
        assert (await fs.mkdir("/work", authority=SYSTEM)).success
        stmts = recorded(store)
        r = await fs.exec("/bin/bulk_write", arguments={"relative": relative}, cwd="/work", authority=SYSTEM)
        assert r.success and r.stdout == "10000\n"
        count = len(stmts)
        await fs.close()
        return count

    rel_stmts = await _run_count(relative=True)
    abs_stmts = await _run_count(relative=False)
    assert rel_stmts == abs_stmts


async def test_the_four_facts_of_a_call() -> None:
    """Mutant: misreport authority, cwd, immutable env, or SessionLabel (including two owners sharing one id)."""

    @tool
    async def inspect_facts(ctx: AsyncToolContext) -> dict[str, Any]:
        env_immutable = False
        env_any: Any = ctx.env
        try:
            env_any["MUTATED"] = "yes"
        except TypeError:
            env_immutable = True
        sess = ctx.session
        assert sess is None or isinstance(sess, SessionLabel)
        # Perform a nested stat so we can verify its call-log row carries owner_id and session_id.
        await ctx.stat("/")
        return {
            "actor": ctx.authority.actor.sub,
            "anonymous": ctx.authority.is_anonymous,
            "folder": ctx.authority.session_folder,
            "cwd": str(ctx.cwd),
            "env": dict(ctx.env),
            "env_immutable": env_immutable,
            "session": (
                {
                    "owner_id": sess.owner_id,
                    "id": sess.id,
                    "turn_id": sess.turn_id,
                    "turn_number": sess.turn_number,
                }
                if sess is not None
                else None
            ),
        }

    # 1. Direct call with no authority reads default_authority; env empty and immutable; session is None.
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=ANN)
    fs.add_tool(inspect_facts)
    r_def = await fs.exec("/bin/inspect_facts", cwd="/")
    assert r_def.success
    d_def = json.loads(r_def.stdout)
    assert d_def["actor"] == "ann" and not d_def["anonymous"] and d_def["folder"] is None
    assert d_def["cwd"] == "/" and d_def["env"] == {} and d_def["env_immutable"] is True
    assert d_def["session"] is None

    # 2. Direct call with explicit env and cwd.
    r_env = await fs.exec("/bin/inspect_facts", cwd="/work", env={"A": "1"}, authority=ANN)
    assert r_env.success
    d_env = json.loads(r_env.stdout)
    assert d_env["cwd"] == "/work" and d_env["env"] == {"A": "1"} and d_env["env_immutable"] is True

    # 3. Two sessions sharing one id across two owners read distinct SessionLabels with turn and folder.
    s_ann = await fs.session("shared-id", principal="ann")
    t_ann = await s_ann.start_turn("turn-a")
    s_bob = await fs.session("shared-id", principal="bob")
    t_bob = await s_bob.start_turn("turn-b")

    d_ann = json.loads((await s_ann.exec("/bin/inspect_facts")).stdout)
    d_bob = json.loads((await s_bob.exec("/bin/inspect_facts")).stdout)
    assert d_ann["session"] == {
        "owner_id": "ann",
        "id": "shared-id",
        "turn_id": t_ann.id,
        "turn_number": t_ann.number,
    }
    assert d_bob["session"] == {
        "owner_id": "bob",
        "id": "shared-id",
        "turn_id": t_bob.id,
        "turn_number": t_bob.number,
    }
    assert d_ann["folder"] == s_ann.temp_path and d_bob["folder"] == s_bob.temp_path
    assert d_ann["folder"] != d_bob["folder"]

    # Nested stat rows carry session_owner_id and session_id.
    rows = await _fetch_call_rows(fs._kernel_store)
    stat_owners = {
        (row["session_owner_id"], row["session_id"])
        for row in rows
        if row["verb"] == "stat" and row["session_id"] == "shared-id"
    }
    assert stat_owners == {("ann", "shared-id"), ("bob", "shared-id")}
    await fs.close()


async def test_nested_calls_are_judged_logged_with_parent_and_carry_via() -> None:
    """Mutant: skip policies on nested calls, drop parent_call_id, or invent a non-None via for direct exec."""
    seen: list[tuple[str, Any]] = []
    deny_write = False

    @policy
    async def audit_all(step: Step) -> Decision:
        seen.append((step.verb, step.via))
        if deny_write and isinstance(step, WriteStep):
            return Decision.deny("writes blocked")
        return Decision.allow()

    @tool
    async def read_and_write(ctx: AsyncToolContext) -> dict[str, Any]:
        s = await ctx.stat("/doc.txt")
        w = await ctx.write(path="/out.txt", content="hi")
        return {
            "stat_ok": s.success,
            "write_ok": w.success,
            "write_err": w.errors[0].kind if w.errors else None,
        }

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_tool(read_and_write)
    fs.add_policy(audit_all)
    assert (await fs.write(path="/doc.txt", content="doc", authority=SYSTEM)).success

    # Allowed run: policy sees exec then stat then write, each with via=None (line via waits on Part 9).
    seen.clear()
    r1 = await fs.exec("/bin/read_and_write", authority=ANN)
    assert r1.success and json.loads(r1.stdout) == {"stat_ok": True, "write_ok": True, "write_err": None}
    assert seen == [("exec", None), ("stat", None), ("write", None)]

    # Call log parent_call_id of nested stat and write points to the exec's call_id.
    rows = await _fetch_call_rows(fs._kernel_store)
    exec_rows = [row for row in rows if row["verb"] == "exec"]
    assert len(exec_rows) == 1
    exec_id = exec_rows[0]["call_id"]
    children = [row["verb"] for row in rows if row["parent_call_id"] == exec_id]
    assert children == ["stat", "write"]

    # Policy denying write denies the tool's write while letting the tool itself run.
    deny_write = True
    seen.clear()
    r2 = await fs.exec("/bin/read_and_write", authority=ANN)
    assert r2.success and json.loads(r2.stdout) == {
        "stat_ok": True,
        "write_ok": False,
        "write_err": ErrorKind.policy_denied.value,
    }
    assert seen == [("exec", None), ("stat", None), ("write", None)]

    # Invoked from a shell line: policy sees exec with via=Line, and tool verbs with via=Line.
    deny_write = False
    seen.clear()
    r3 = await fs.cli("read_and_write", authority=ANN)
    assert r3.success and json.loads(r3.stdout) == {"stat_ok": True, "write_ok": True, "write_err": None}
    assert any(op == "exec" and via is not None and via.text == "read_and_write" for op, via in seen)
    assert any(op == "write" and via is not None and via.text == "read_and_write" for op, via in seen)
    await fs.close()


async def test_the_depth_of_exec_bounds_depth_and_not_count() -> None:
    """Mutant: leak exec depth on return, spend hop_budget on tools, or fail to cap recursive exec."""
    recurse_entries = 0

    @tool
    async def recurse(ctx: AsyncToolContext) -> dict[str, Any]:
        nonlocal recurse_entries
        recurse_entries += 1
        inner = await ctx.exec("/bin/recurse")
        if not inner.success:
            return {"stopped_code": inner.exit_code, "kind": inner.errors[0].kind}
        return json.loads(inner.stdout)

    @tool
    async def leaf() -> str:
        return "ok"

    @tool
    async def sequential(count: int, ctx: AsyncToolContext) -> int:
        passed = 0
        for _ in range(count):
            r = await ctx.exec("/bin/leaf")
            if r.success and r.stdout == "ok":
                passed += 1
        return passed

    @tool
    async def probe_at_one(ctx: AsyncToolContext) -> dict[str, Any]:
        s = await ctx.stat("/exists.txt")
        l_res = await ctx.ls("/")
        c = await ctx.cli("[ -f /exists.txt ]")
        return {"stat": s.success, "ls": l_res.success, "cli_code": c.exit_code}

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), hop_budget=3)
    fs.add_tool(recurse)
    fs.add_tool(leaf)
    fs.add_tool(sequential)

    # Self-recursion stops with status 137 (vfs.budget_exhausted) after hop_budget (3) entries.
    r_rec = await fs.exec("/bin/recurse", authority=ANN)
    assert r_rec.success and json.loads(r_rec.stdout) == {
        "stopped_code": 137,
        "kind": ErrorKind.budget_exhausted.value,
    }
    assert recurse_entries == 3

    # Sequential calls exceeding hop_budget all succeed because depth is returned on exit.
    r_seq = await fs.exec("/bin/sequential", arguments={"count": 4}, authority=ANN)
    assert r_seq.success and r_seq.stdout == "4\n"
    await fs.close()

    # On hop_budget=1, a tool body's stat, ls, and ctx.cli('[ -f ... ]') all succeed (no hop spent).
    fs1 = AsyncVirtualFileSystem(storage=InMemoryStorage(), hop_budget=1)
    fs1.add_tool(probe_at_one)
    assert (await fs1.write(path="/exists.txt", content="yes", authority=SYSTEM)).success
    r_one = await fs1.exec("/bin/probe_at_one", authority=ANN)
    assert r_one.success and json.loads(r_one.stdout) == {"stat": True, "ls": True, "cli_code": 0}
    await fs1.close()


async def test_plain_tool_context_loop_thread_refusal_awaitable_current_call_and_pickle() -> None:
    """Mutant: lose current_call in plain thread, allow loop-thread ToolContext, or allow pickling."""
    captured_plain: list[ToolContext] = []
    captured_async: list[AsyncToolContext] = []

    @tool
    def plain_work(ctx: ToolContext) -> dict[str, Any]:
        captured_plain.append(ctx)
        cur = current_call()
        call_id = cur.call_id if cur is not None else None
        w = ctx.write(path="plain.txt", content="hello-plain")
        r = ctx.read("plain.txt")
        pickle_blocked = False
        try:
            pickle.dumps(ctx)
        except TypeError:
            pickle_blocked = True
        return {
            "call_id": call_id,
            "write_ok": w.success,
            "read": r.one().content if r.success else None,
            "pickle_blocked": pickle_blocked,
        }

    @tool
    def plain_returns_coro(ctx: ToolContext) -> Any:
        async def _inner() -> dict[str, Any]:
            r = ctx.read("/work/plain.txt")
            c = ctx.cli("pwd")
            return {
                "read_ok": r.success,
                "read_kind": r.errors[0].kind if r.errors else None,
                "read_msg": r.errors[0].message if r.errors else "",
                "cli_code": c.exit_code,
                "cli_kind": c.errors[0].kind if c.errors else None,
            }

        return _inner()

    @tool
    async def async_pickle(ctx: AsyncToolContext) -> bool:
        captured_async.append(ctx)
        try:
            pickle.dumps(ctx)
        except TypeError:
            return True
        return False

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for t in (plain_work, plain_returns_coro, async_pickle):
        fs.add_tool(t)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success

    # Plain tool runs with current_call() equal to the exec's call_id, writes/reads, and refuses pickling.
    r_plain = await fs.exec("/bin/plain_work", cwd="/work", authority=ANN)
    assert r_plain.success
    d_plain = json.loads(r_plain.stdout)
    assert d_plain["write_ok"] is True and d_plain["read"] == "hello-plain" and d_plain["pickle_blocked"] is True
    rows = await _fetch_call_rows(fs._kernel_store)
    exec_row = next(row for row in rows if row["verb"] == "exec")
    assert d_plain["call_id"] == exec_row["call_id"]

    # Plain function returning an awaitable: verbs run on loop thread are refused vfs.invalid with context's words.
    r_coro = await fs.exec("/bin/plain_returns_coro", cwd="/work", authority=ANN)
    assert r_coro.success
    d_coro = json.loads(r_coro.stdout)
    assert d_coro["read_ok"] is False and d_coro["read_kind"] == ErrorKind.invalid.value
    assert "called on the kernel's loop thread; an async tool declares AsyncToolContext" in d_coro["read_msg"]
    assert d_coro["cli_code"] == 2 and d_coro["cli_kind"] == ErrorKind.invalid.value

    # AsyncToolContext also refuses pickling.
    r_ap = await fs.exec("/bin/async_pickle", authority=ANN)
    assert r_ap.success and r_ap.stdout == "true\n"
    await fs.close()


async def test_a_plain_tool_runs_a_plain_tool_under_one_place() -> None:
    """Mutant: deadlock when a plain tool runs a plain tool with one place."""
    inner_entries = 0

    @tool(deadline=2.0)
    def inner_plain(x: str, ctx: ToolContext) -> str:
        nonlocal inner_entries
        inner_entries += 1
        return f"inner:{x}:{ctx.cwd}"

    @tool(deadline=2.0)
    def outer_plain(ctx: ToolContext) -> str:
        r = ctx.exec("/bin/inner_plain", ["ok"])
        assert r.success and r.exit_code == 0, r.stderr
        return r.stdout

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), tool_places=1)
    fs.add_tool(inner_plain)
    fs.add_tool(outer_plain)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success

    res = await fs.exec("/bin/outer_plain", cwd="/work", authority=ANN)
    assert res.success and res.exit_code == 0 and res.stdout == "inner:ok:/work"
    assert inner_entries == 1
    assert fs._tool_places.held_count == 0
    await fs.close()


@pytest.mark.parametrize("places", [1, 4])
async def test_n_callers_of_a_plain_async_plain_chain_finish_at_n_places(places: int) -> None:
    """Mutant: the async hop drops its caller's place, so every outer plain call waits on a place nobody frees."""
    leaf_entries = 0
    leaf_lock = threading.Lock()

    @tool(deadline=2.0)
    def chain_leaf(ctx: ToolContext) -> str:
        nonlocal leaf_entries
        with leaf_lock:
            leaf_entries += 1
        return "leaf"

    @tool(deadline=2.0)
    async def chain_middle(ctx: AsyncToolContext) -> str:
        r = await ctx.exec("/bin/chain_leaf")
        return f"middle:{r.exit_code}:{r.stdout}"

    @tool(deadline=2.0)
    def chain_top(ctx: ToolContext) -> str:
        r = ctx.exec("/bin/chain_middle")
        return f"top:{r.exit_code}:{r.stdout}"

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), tool_places=places)
    for t in (chain_leaf, chain_middle, chain_top):
        fs.add_tool(t)
    runs = await asyncio.gather(*(fs.exec("/bin/chain_top", authority=ANN) for _ in range(places)))
    assert [r.exit_code for r in runs] == [0] * places, [r.errors for r in runs]
    assert {r.stdout for r in runs} == {"top:0:middle:0:leaf"}
    assert leaf_entries == places
    assert fs._tool_places.held_count == 0
    await fs.close()


async def test_ended_context_answers_cancelled_and_reaches_no_storage() -> None:
    """Mutant: allow verbs after call return/cancel, write log rows, ask policies, or break fs/session."""
    kept_plain: list[ToolContext] = []
    kept_async: list[AsyncToolContext] = []
    spawned_task: list[asyncio.Task[Any]] = []
    policy_calls = 0

    @policy
    async def count_policy(step: Step) -> Decision:
        nonlocal policy_calls
        policy_calls += 1
        return Decision.allow()

    @tool
    def keep_plain(ctx: ToolContext) -> str:
        kept_plain.append(ctx)
        return "done"

    spawned_gate = asyncio.Event()

    @tool
    async def keep_async(ctx: AsyncToolContext) -> str:
        kept_async.append(ctx)

        async def _later() -> Any:
            await spawned_gate.wait()
            return await ctx.read("/a.txt")

        t = asyncio.create_task(_later())
        spawned_task.append(t)
        return "done"

    cancel_started = asyncio.Event()
    cancel_ctx: list[AsyncToolContext] = []

    @tool(deadline=5.0)
    async def hang_for_cancel(ctx: AsyncToolContext) -> str:
        cancel_ctx.append(ctx)
        cancel_started.set()
        await asyncio.sleep(60)
        return "never"

    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=store)
    for t in (keep_plain, keep_async, hang_for_cancel):
        fs.add_tool(t)
    fs.add_policy(count_policy)
    assert (await fs.write(path="/a.txt", content="ok", authority=SYSTEM)).success
    sess = await fs.session("s-end", principal="ann")

    assert (await sess.exec("/bin/keep_plain", cwd="/", env={"K": "V"})).success
    assert (await sess.exec("/bin/keep_async", cwd="/", env={"K": "V"})).success

    # Cancel a running exec -> ends its context too.
    t_cancel = asyncio.create_task(fs.exec("/bin/hang_for_cancel", authority=ANN))
    await cancel_started.wait()
    t_cancel.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t_cancel

    # After return/cancel: 0 storage statements, 0 new policy calls, 0 new call log rows; four facts still read.
    rows_before = len(await _fetch_call_rows(fs._kernel_store))
    pol_before = policy_calls
    stmts = recorded(store)
    # Both from loop thread and from a worker thread!
    rp_loop = kept_plain[0].read("/a.txt")
    rp_thread = await asyncio.to_thread(kept_plain[0].read, "/a.txt")
    rp_exec = await asyncio.to_thread(kept_plain[0].exec, "/bin/keep_plain")
    ra = await kept_async[0].read("/a.txt")
    ra_cli = await kept_async[0].cli("pwd")
    rc = await cancel_ctx[0].write(path="/b.txt", content="no")
    # Unblock the task spawned by keep_async -> it holds the same ended context and gets vfs.cancelled.
    spawned_gate.set()
    r_spawned = await spawned_task[0]
    assert len(stmts) == 0
    assert policy_calls == pol_before
    assert len(await _fetch_call_rows(fs._kernel_store)) == rows_before

    for ans in (rp_loop, rp_thread, ra, rc, r_spawned):
        assert not ans.success and ans.errors[0].kind == ErrorKind.cancelled
    assert not rp_exec.success and rp_exec.exit_code == 130 and rp_exec.errors[0].kind == ErrorKind.cancelled
    assert not ra_cli.success and ra_cli.exit_code == 130 and ra_cli.errors[0].kind == ErrorKind.cancelled

    # Four facts still read after the context has ended.
    for c in (kept_plain[0], kept_async[0]):
        assert c.authority.actor.sub == "ann"
        assert c.cwd == Path("/") and c.env["K"] == "V"
        assert c.session is not None and c.session.id == "s-end" and c.session.owner_id == "ann"

    # Ending contexts leaves session handle and file system serving cleanly.
    assert (await sess.read("/a.txt")).one().content == "ok"
    assert (await fs.read("/a.txt", authority=ANN)).one().content == "ok"

    # Handover to a closed loop answers vfs.cancelled and raises nothing.
    closed_ctx = kept_plain[0]
    await fs.close()
    res_closed = await asyncio.to_thread(closed_ctx.read, "/a.txt")
    assert not res_closed.success and res_closed.errors[0].kind == ErrorKind.cancelled


async def test_a_nested_write_in_flight_at_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: hang plain thread on cancelled write, miss in-flight message, or let queued call touch storage."""
    store = InMemoryStorage()
    real_write = store.write
    write_entered = asyncio.Event()
    write_release = asyncio.Event()
    write_calls = 0

    async def _held_write(*a: Any, **kw: Any) -> Any:
        nonlocal write_calls
        write_calls += 1
        write_entered.set()
        await write_release.wait()
        return await real_write(*a, **kw)

    monkeypatch.setattr(store, "write", _held_write)
    fs = AsyncVirtualFileSystem(storage=store)

    # 1. Plain body's nested write held at commit when deadline fires: thread wakes immediately with
    #    vfs.cancelled saying a change in flight may have landed.
    thread_answer: list[Any] = []
    thread_done = threading.Event()

    clock = MovedClock(monkeypatch)

    @tool(deadline=_LONG_DEADLINE)
    def plain_held_write(ctx: ToolContext) -> str:
        ans = ctx.write(path="/held.txt", content="maybe")
        thread_answer.append(ans)
        thread_done.set()
        return "done"

    fs.add_tool(plain_held_write)
    held = asyncio.create_task(fs.exec("/bin/plain_held_write", authority=ANN))
    await write_entered.wait()
    clock.advance(_LONG_DEADLINE)
    r_to = await held
    assert not r_to.success and r_to.exit_code == 124
    # Thread woke immediately without waiting for write_release!
    assert await asyncio.to_thread(thread_done.wait, 2.0)
    ans = thread_answer[0]
    assert not ans.success and ans.errors[0].kind == ErrorKind.cancelled
    assert "a change in flight may have landed" in ans.errors[0].message
    write_release.set()
    await asyncio.sleep(0.02)
    # Row count deterministically shows /held.txt did not commit because _held_write was cancelled before commit.
    assert "/held.txt" not in (await fs.ls("/", authority=SYSTEM)).paths
    assert not (await fs.stat("/held.txt", authority=SYSTEM)).success

    # 2. Spawned async task's call in flight is cancelled when the outer async tool returns.
    write_entered.clear()
    write_release.clear()
    bg_cancelled = asyncio.Event()

    bg_tasks: list[asyncio.Task[None]] = []

    @tool(deadline=5.0)
    async def spawn_write(ctx: AsyncToolContext) -> str:
        async def _bg() -> None:
            try:
                await ctx.write(path="/bg.txt", content="nope")
            except asyncio.CancelledError:
                bg_cancelled.set()
                raise

        bg_tasks.append(asyncio.create_task(_bg()))
        await write_entered.wait()
        return "outer-done"

    fs.add_tool(spawn_write)
    r_sp = await fs.exec("/bin/spawn_write", authority=ANN)
    assert r_sp.success and r_sp.stdout == "outer-done"
    await asyncio.wait_for(bg_cancelled.wait(), timeout=2.0)
    assert bg_tasks and bg_tasks[0].cancelled()
    write_release.set()

    # 3. Verb handed over before end and scheduled after end counts 0 calls on root storage.
    monkeypatch.setattr(store, "write", real_write)
    queued_reads = 0
    real_read = store.read

    async def _count_read(*a: Any, **kw: Any) -> Any:
        nonlocal queued_reads
        queued_reads += 1
        return await real_read(*a, **kw)

    monkeypatch.setattr(store, "read", _count_read)
    loop = asyncio.get_running_loop()
    ctx_q, lifecycle_q = build_tool_context(
        fs=fs,
        authority=ANN,
        cwd=Path("/"),
        env={},
        session=None,
        is_async=False,
        loop=loop,
        call_context=None,
    )
    # Hand over from another thread while loop is busy, then end lifecycle BEFORE queued callback runs!
    started_q = threading.Event()
    res_q: list[Any] = []

    def _call_from_thread() -> None:
        started_q.set()
        res_q.append(ctx_q.read("/anything.txt"))

    # Intercept call_soon_threadsafe to end lifecycle right before running the callback on the loop.
    real_csts = loop.call_soon_threadsafe

    def _end_before_run(cb: Any, *args: Any) -> Any:
        def _wrapped() -> None:
            lifecycle_q.end()
            cb(*args)

        return real_csts(_wrapped)

    monkeypatch.setattr(loop, "call_soon_threadsafe", _end_before_run)
    t_q = threading.Thread(target=_call_from_thread)
    t_q.start()
    await asyncio.to_thread(t_q.join, 2.0)
    assert len(res_q) == 1 and not res_q[0].success and res_q[0].errors[0].kind == ErrorKind.cancelled
    assert queued_reads == 0
    await fs.close()


async def test_an_async_body_is_cancelled_at_its_await(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: swallow CancelledError inside AsyncToolContext verb or allow follow-up verb after cancel."""
    store = InMemoryStorage()
    write_entered = asyncio.Event()
    write_gate = asyncio.Event()

    async def _block_write(*a: Any, **kw: Any) -> Any:
        write_entered.set()
        await write_gate.wait()
        return await InMemoryStorage.write(store, *a, **kw)

    monkeypatch.setattr(store, "write", _block_write)
    saw_cancel = asyncio.Event()
    after_cancel_kind: list[str] = []

    @tool(deadline=0.12)
    async def catch_and_retry(ctx: AsyncToolContext) -> str:
        try:
            await ctx.write(path="/slow.txt", content="x")
        except asyncio.CancelledError:
            saw_cancel.set()
            follow = await ctx.stat("/")
            assert not follow.success
            after_cancel_kind.append(follow.errors[0].kind)
            raise
        return "never"

    fs = AsyncVirtualFileSystem(storage=store)
    fs.add_tool(catch_and_retry)

    r = await fs.exec("/bin/catch_and_retry", authority=ANN)
    assert not r.success and r.exit_code == 124
    assert write_entered.is_set()
    await asyncio.wait_for(saw_cancel.wait(), timeout=2.0)
    assert after_cancel_kind == [ErrorKind.cancelled]
    write_gate.set()
    await fs.close()


async def test_all_29_verbs_on_both_contexts_and_join_edge_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: miss forwarding on any of the 29 verbs, drop closed-loop safety, or mis-join edge batch items."""

    @tool
    async def exercise_async(ctx: AsyncToolContext) -> str:
        assert (await ctx.mkdir("a_dir", parents=True)).success
        assert (await ctx.write(path="a_dir/f.txt", content="alpha")).success
        assert (await ctx.stat("a_dir/f.txt")).success
        assert (await ctx.versions("a_dir/f.txt")).success
        assert (await ctx.tree("a_dir")).success
        assert (await ctx.chmod("a_dir/f.txt", executable=True)).success
        assert (await ctx.accept_body("a_dir/f.txt")).success
        assert (await ctx.grant("a_dir", "ann", "read")).success
        assert (await ctx.grants("a_dir")).success
        assert (await ctx.set_posture("a_dir", "read")).success
        assert (await ctx.revoke("a_dir", "ann")).success
        assert (await ctx.add_member("group:team", "ann")).success
        assert (await ctx.remove_member("group:team", "ann")).success
        assert (await ctx.delete("a_dir/f.txt")).success
        assert (await ctx.destroy("/trash/work/a_dir/f.txt")).success
        return "async-ok"

    @tool
    def exercise_sync(ctx: ToolContext) -> str:
        assert ctx.mkdir("s_dir", parents=True).success
        assert ctx.write(path="s_dir/f.txt", content="beta").success
        assert ctx.read("s_dir/f.txt").one().content == "beta"
        assert ctx.stat("s_dir/f.txt").success
        assert ctx.versions("s_dir/f.txt").success
        assert ctx.ls("s_dir").success
        assert ctx.tree("s_dir").success
        assert ctx.edit("s_dir/f.txt", "beta", "gamma").success
        assert ctx.copy("s_dir/f.txt", "s_dir/g.txt").success
        assert ctx.move("s_dir/g.txt", "s_dir/h.txt").success
        assert ctx.chmod("s_dir/h.txt", executable=True).success
        assert ctx.accept_body("s_dir/h.txt").success
        assert ctx.mkedge(source="s_dir/f.txt", target="s_dir/h.txt", edge_type="links").success
        assert ctx.traverse("outbound", "s_dir/f.txt").success
        assert ctx.rmedge(source="s_dir/f.txt", target="s_dir/h.txt", edge_type="links").success
        assert ctx.glob("*.txt").success
        assert ctx.grep("gamma").success
        assert ctx.search("gamma").success
        assert ctx.cli("pwd").exit_code == 2  # system actor refused by cli -> confirms forwarding!
        assert ctx.exec("/bin/exercise_async").success
        assert ctx.grant("s_dir", "ann", "read").success
        assert ctx.grants("s_dir").success
        assert ctx.set_posture("s_dir", "read").success
        assert ctx.revoke("s_dir", "ann").success
        assert ctx.add_member("group:team", "ann").success
        assert ctx.remove_member("group:team", "ann").success
        assert ctx.delete("s_dir/h.txt").success
        assert ctx.restore("/trash/work/s_dir/h.txt", to="s_dir/h2.txt").success
        assert ctx.delete("s_dir/h2.txt").success
        assert ctx.destroy("/trash/work/s_dir/h2.txt").success

        # Edge cases in path/batch/if_vids join helpers: absolute seqs, bad Entry/Edge/pair items, duplicate if_vids.
        assert ctx.stat(paths=["/work/s_dir/f.txt"]).success
        bad_rel_entry = Entry.model_construct(path="bad\x00x", name="bad", content="x", kind="file", source="text")
        bad_non_entry: Any = ["not-an-entry"]
        mixed_entries: Any = [bad_rel_entry, "not-an-entry"]
        assert not ctx.write([bad_rel_entry]).success
        assert not ctx.write(bad_non_entry).success
        assert not ctx.write(mixed_entries).success
        abs_edge = Edge(source=Path("/work/s_dir/f.txt"), target=Path("/work/s_dir/f.txt"), edge_type="self")
        assert ctx.mkedge([abs_edge]).success
        bad_edges: Any = ["not-an-edge"]
        assert not ctx.mkedge(bad_edges).success
        assert ctx.move(moves=[TwoPathOperation("/work/s_dir/f.txt", "/work/s_dir/f.txt")]).success
        assert ctx.move(moves=[("/work/s_dir/f.txt", "/work/s_dir/f.txt")]).success
        bad_pairs: Any = ["not-a-pair"]
        assert not ctx.move(moves=bad_pairs).success
        # if_vids: all-absolute, relative + absolute mix, and duplicate relative keys.
        cur_vid = ctx.read("s_dir/f.txt").one().vid
        assert cur_vid is not None
        assert ctx.write(path="s_dir/f.txt", content="gamma2", if_vid=cur_vid).success
        cur_vid2 = ctx.read("s_dir/f.txt").one().vid
        assert cur_vid2 is not None
        assert ctx.edit(
            paths=["s_dir/f.txt"], old="gamma2", new="gamma3", if_vids={"/work/s_dir/f.txt": cur_vid2}
        ).success
        cur_vid3 = ctx.read("s_dir/f.txt").one().vid
        assert cur_vid3 is not None
        assert ctx.edit(paths=["s_dir/f.txt"], old="gamma3", new="gamma4", if_vids={"s_dir/f.txt": cur_vid3}).success
        assert not ctx.edit(
            paths=["s_dir/f.txt"],
            old="gamma4",
            new="gamma5",
            if_vids={"s_dir/f.txt": cur_vid3, "./s_dir/f.txt": cur_vid3, "/work/s_dir/f.txt": cur_vid3},
        ).success
        return "sync-ok"

    store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=store)
    fs.add_tool(exercise_async)
    fs.add_tool(exercise_sync)
    assert (await fs.mkdir("/work", authority=SYSTEM)).success

    r_sync = await fs.exec("/bin/exercise_sync", cwd="/work", authority=SYSTEM)
    assert r_sync.success and r_sync.stdout == "sync-ok", r_sync.stderr

    # Closed-loop handover on a live ToolContextLifecycle answers vfs.cancelled without raising.
    dead_loop = asyncio.new_event_loop()
    dead_loop.close()
    ctx_dead, _lc_dead = build_tool_context(
        fs=fs,
        authority=ANN,
        cwd=Path("/"),
        env=None,
        session=None,
        is_async=False,
        loop=dead_loop,
    )
    r_dead = await asyncio.to_thread(ctx_dead.stat, "/")
    assert not r_dead.success and r_dead.errors[0].kind == ErrorKind.cancelled

    # External cancellation and unexpected exception inside _run_sync task propagate cleanly.
    live_loop = asyncio.get_running_loop()
    ctx_live, lc_live = build_tool_context(
        fs=fs,
        authority=ANN,
        cwd=Path("/"),
        env=None,
        session=None,
        is_async=False,
        loop=live_loop,
    )
    real_stat = fs.stat
    entered_ext = asyncio.Event()

    async def _cancel_self(*a: Any, **kw: Any) -> Any:
        entered_ext.set()
        cur_task = asyncio.current_task()
        assert cur_task is not None
        cur_task.cancel()
        await asyncio.sleep(0)
        return await real_stat(*a, **kw)

    monkeypatch.setattr(fs, "stat", _cancel_self)
    r_ext_cancel = await asyncio.to_thread(ctx_live.stat, "/")
    assert not r_ext_cancel.success and r_ext_cancel.errors[0].kind == ErrorKind.cancelled

    async def _boom_stat(*a: Any, **kw: Any) -> Any:
        msg = "boom"
        raise RuntimeError(msg)

    monkeypatch.setattr(fs, "stat", _boom_stat)
    with pytest.raises(RuntimeError, match="boom"):
        await asyncio.to_thread(ctx_live.stat, "/")
    lc_live.end()
    monkeypatch.setattr(fs, "stat", real_stat)
    with pytest.raises(TypeError, match="ToolContext"):
        ToolContext()
    with pytest.raises(TypeError, match="AsyncToolContext"):
        AsyncToolContext()
    # Closed-loop end_soon() does not raise.
    _lc_dead.end_soon()
    await fs.close()


async def test_part7_review_regressions(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Mutant: regress any Part 7 structural or correctness review finding."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    assert (await fs.write(path="/a.txt", content="root-a", authority=SYSTEM)).success
    assert (await fs.write(path="/work/a.txt", content="work-a", authority=SYSTEM)).success
    assert (await fs.write(path="/work/b.txt", content="work-b", authority=SYSTEM)).success

    # S-H1 / C-H1: _join_vid_map preserves duplicate preconditions in both orders and never misdirects to root.
    @tool
    async def dup_vids(mode: str, ctx: AsyncToolContext) -> dict[str, Any]:
        work_vid = (await ctx.read("a.txt")).one().vid
        root_vid = (await ctx.read("/a.txt")).one().vid
        b_vid = (await ctx.read("b.txt")).one().vid
        assert work_vid is not None and root_vid is not None and b_vid is not None
        if mode == "rel_then_abs":
            r = await ctx.edit(
                paths=["a.txt"], old="work-a", new="mut", if_vids={"a.txt": root_vid, "/work/a.txt": work_vid}
            )
        elif mode == "abs_then_rel_with_root":
            r = await ctx.edit(
                paths=["/a.txt", "a.txt"],
                old="a",
                new="X",
                if_vids={"/work/a.txt": work_vid, "a.txt": root_vid},
            )
        elif mode == "dest_rel_then_abs":
            r = await ctx.copy(
                copies=[("a.txt", "b.txt")],
                replace=True,
                if_dest_vids={"b.txt": root_vid, "/work/b.txt": b_vid},
            )
        else:
            bad_map: Any = {123: work_vid, "a.txt": work_vid}
            r = await ctx.edit(paths=["a.txt"], old="work-a", new="mut", if_vids=bad_map)
        return {"success": r.success, "kinds": [e.kind for e in r.errors]}

    fs.add_tool(dup_vids)
    for mode in ("rel_then_abs", "abs_then_rel_with_root", "dest_rel_then_abs", "non_str_key"):
        r_dup = await fs.exec("/bin/dup_vids", [mode], cwd="/work", authority=ANN)
        assert r_dup.success, r_dup.stderr
        payload = json.loads(r_dup.stdout)
        assert payload["success"] is False and payload["kinds"] == [ErrorKind.invalid.value], (mode, payload)
    assert (await fs.read("/a.txt", authority=SYSTEM)).one().content == "root-a"
    assert (await fs.read("/work/a.txt", authority=SYSTEM)).one().content == "work-a"
    assert (await fs.read("/work/b.txt", authority=SYSTEM)).one().content == "work-b"

    # S-H2 / C-H2: ToolContext joins paths/generators on worker thread (never loop thread) and propagates errors fast.
    loop_tid = threading.get_ident()
    gen_tids: list[int] = []
    nested_read_ok: list[bool] = []

    @tool(deadline=5.0)
    def plain_gen_worker(ctx: ToolContext) -> str:
        def _gen() -> Any:
            gen_tids.append(threading.get_ident())
            nested_read_ok.append(ctx.read("a.txt").success)
            yield Entry.model_construct(
                path="from_gen.txt", name="from_gen.txt", content="gen", kind="file", source="text"
            )

        w = ctx.write(_gen())
        assert w.success
        return "gen-ok"

    @tool(deadline=5.0)
    def plain_hostile_gen(ctx: ToolContext) -> str:
        def _boom() -> Any:
            msg = "hostile gen boom"
            raise ValueError(msg)
            yield  # pragma: no cover

        ctx.write(_boom())
        return "never"

    fs.add_tool(plain_gen_worker)
    fs.add_tool(plain_hostile_gen)
    r_gen = await fs.exec("/bin/plain_gen_worker", cwd="/work", authority=ANN)
    assert r_gen.success and r_gen.stdout == "gen-ok"
    assert gen_tids and gen_tids[0] != loop_tid and nested_read_ok == [True]
    assert (await fs.read("/work/from_gen.txt", authority=SYSTEM)).one().content == "gen"

    r_hostile = await fs.exec("/bin/plain_hostile_gen", cwd="/work", authority=ANN)
    assert r_hostile.success and r_hostile.exit_code == 1 and r_hostile.stderr == "plain_hostile_gen: tool failed\n"

    # _run_sync race: context ends during coro_factory() AND create_task raising in _start_on_loop does not hang.
    live_loop = asyncio.get_running_loop()
    ctx_mid, lc_mid = build_tool_context(
        fs=fs, authority=ANN, cwd=Path("/work"), env=None, session=None, is_async=False, loop=live_loop
    )

    def _end_mid_gen() -> Any:
        lc_mid.end_soon()
        yield Entry.model_construct(path="mid.txt", name="mid.txt", content="x", kind="file", source="text")

    r_mid_end = await asyncio.to_thread(ctx_mid.write, _end_mid_gen())
    assert not r_mid_end.success and r_mid_end.errors[0].kind == ErrorKind.cancelled

    ctx_ct, lc_ct = build_tool_context(
        fs=fs, authority=ANN, cwd=Path("/work"), env=None, session=None, is_async=False, loop=live_loop
    )
    real_create_task = live_loop.create_task
    fail_next_task = True

    def _fail_once(coro: Any, **kw: Any) -> Any:
        nonlocal fail_next_task
        if fail_next_task and kw.get("context") is not None:
            fail_next_task = False
            msg = "create_task boom"
            raise RuntimeError(msg)
        return real_create_task(coro, **kw)

    monkeypatch.setattr(live_loop, "create_task", _fail_once)
    with pytest.raises(RuntimeError, match="create_task boom"):
        await asyncio.to_thread(ctx_ct.stat, "a.txt")
    monkeypatch.setattr(live_loop, "create_task", real_create_task)
    lc_ct.end()

    # S-M4: late exception in _run_sync._on_done after end() already woke done is retrieved and logged at DEBUG.
    ctx_late, lc_late = build_tool_context(
        fs=fs, authority=ANN, cwd=Path("/work"), env=None, session=None, is_async=False, loop=live_loop
    )
    late_started = asyncio.Event()
    late_release = asyncio.Event()
    real_stat = fs.stat

    async def _stat_raise_after_cancel(*a: Any, **kw: Any) -> Any:
        late_started.set()
        try:
            await late_release.wait()
        except asyncio.CancelledError:
            msg = "late cleanup boom"
            raise RuntimeError(msg) from None
        return await real_stat(*a, **kw)

    monkeypatch.setattr(fs, "stat", _stat_raise_after_cancel)
    unhandled_loop_errors: list[dict[str, Any]] = []
    old_handler = live_loop.get_exception_handler()
    live_loop.set_exception_handler(lambda _lp, ctx: unhandled_loop_errors.append(ctx))
    try:
        with caplog.at_level(logging.DEBUG, logger="vfs.tool_context"):
            caplog.clear()
            fut = asyncio.create_task(asyncio.to_thread(ctx_late.stat, "a.txt"))
            await late_started.wait()
            lc_late.end()
            r_late = await fut
            assert not r_late.success and r_late.errors[0].kind == ErrorKind.cancelled
            await asyncio.sleep(0.02)
            assert any("raised RuntimeError after context ended" in rec.getMessage() for rec in caplog.records)
        assert not unhandled_loop_errors, unhandled_loop_errors
    finally:
        live_loop.set_exception_handler(old_handler)
        monkeypatch.setattr(fs, "stat", real_stat)

    # S-H3: AsyncToolContext ends BEFORE offloaded return conversion runs.
    monkeypatch.setattr(fs._tool_places, "limit", 1)
    conv_entered = threading.Event()
    conv_release = threading.Event()
    real_convert = catalogue_module._convert_return_to_run

    def _slow_convert(tool_name: str, face: Path, value: Any) -> Any:
        if tool_name == "big_async_ret":
            conv_entered.set()
            conv_release.wait(timeout=5.0)
        return real_convert(tool_name, face, value)

    monkeypatch.setattr(catalogue_module, "_convert_return_to_run", _slow_convert)
    late_write_result: list[Any] = []
    bg_tasks: list[asyncio.Task[None]] = []

    @tool(deadline=5.0)
    async def big_async_ret(ctx: AsyncToolContext) -> list[int]:
        async def _after_body() -> None:
            await asyncio.to_thread(conv_entered.wait, 2.0)
            late_write_result.append(await ctx.write(path="/after_return.txt", content="leaked"))
            conv_release.set()

        bg_tasks.append(asyncio.create_task(_after_body()))
        return list(range(TOOL_CHECK_OFFLOAD_VALUES + 50))

    fs.add_tool(big_async_ret)
    r_big = await fs.exec("/bin/big_async_ret", authority=ANN)
    assert r_big.success and r_big.exit_code == 0
    await asyncio.gather(*bg_tasks)
    assert len(late_write_result) == 1 and not late_write_result[0].success
    assert late_write_result[0].errors[0].kind == ErrorKind.cancelled
    assert not (await fs.stat("/after_return.txt", authority=SYSTEM)).success
    monkeypatch.setattr(catalogue_module, "_convert_return_to_run", real_convert)

    # S-H4: Single-borrow PlaceBorrow blocks concurrent thread fan-out bypass and revokes before returned awaitable.
    monkeypatch.setattr(fs._tool_places, "limit", 1)
    active_lock = threading.Lock()
    active_now = 0
    max_active = 0
    child_entered = threading.Event()
    child_release = threading.Event()

    @tool(deadline=5.0)
    def plain_worker_child() -> str:
        nonlocal active_now, max_active
        with active_lock:
            active_now += 1
            max_active = max(max_active, active_now)
        child_entered.set()
        child_release.wait(timeout=5.0)
        with active_lock:
            active_now -= 1
        return "child"

    @tool(deadline=0.1)
    def plain_worker_second() -> str:
        nonlocal active_now, max_active
        with active_lock:
            active_now += 1
            max_active = max(max_active, active_now)
        with active_lock:
            active_now -= 1
        return "second"

    @tool(deadline=5.0)
    def plain_fanout_parent(ctx: ToolContext) -> list[int]:
        outs: list[Run] = []
        t1 = threading.Thread(target=lambda: outs.append(ctx.exec("/bin/plain_worker_child")))
        t2 = threading.Thread(target=lambda: outs.append(ctx.exec("/bin/plain_worker_second")))
        t1.start()
        child_entered.wait(timeout=2.0)
        t2.start()
        t2.join(timeout=3.0)
        child_release.set()
        t1.join(timeout=3.0)
        return sorted(o.exit_code for o in outs)

    fs.add_tool(plain_worker_child)
    fs.add_tool(plain_worker_second)
    fs.add_tool(plain_fanout_parent)
    r_fan = await fs.exec("/bin/plain_fanout_parent", authority=ANN)
    assert r_fan.success and json.loads(r_fan.stdout) == [0, 124]
    # With one place, outer holds it; only ONE child may borrow it at a time -> max_active == 1!
    assert max_active == 1

    # Returned awaitable from plain tool cannot borrow the already-released place.
    @tool(deadline=5.0)
    def plain_returns_awaitable(ctx: ToolContext) -> Any:
        async def _later() -> str:
            # Running on loop thread now; spawning a thread to call ctx.exec hits revoked borrow -> must acquire place.
            child_release.set()
            r_sub = await asyncio.to_thread(ctx.exec, "/bin/plain_worker_child")
            assert r_sub.success and r_sub.stdout == "child"
            return "awaited-ok"

        return _later()

    fs.add_tool(plain_returns_awaitable)
    r_aw = await fs.exec("/bin/plain_returns_awaitable", authority=ANN)
    assert r_aw.success and r_aw.stdout == "awaited-ok"

    # S-M2 / C-L1 + S-L2: _join_edges brands valid joined Edge endpoints to Path (and handles mixed batches).
    seen_edges: list[tuple[type, type, str, str]] = []

    @policy
    async def record_edge_types(step: MkedgeStep) -> Decision:
        seen_edges.extend((type(e.source), type(e.target), str(e.source), str(e.target)) for e in (step.edges or ()))
        return Decision.allow()

    fs.add_policy(record_edge_types)

    @tool
    async def make_mixed_edges(ctx: AsyncToolContext) -> dict[str, bool]:
        rel_e = Edge.model_construct(source="a.txt", target="b.txt", edge_type="rel")
        abs_e = Edge(source=Path("/work/a.txt"), target=Path("/work/b.txt"), edge_type="abs")
        r1 = await ctx.mkedge([rel_e, abs_e])
        bad_rel_e = Edge.model_construct(source="bad\x00s", target="b.txt", edge_type="bad")
        mixed_bad: Any = [bad_rel_e, "not-an-edge"]
        r2 = await ctx.mkedge(mixed_bad)
        # Mixed pairs batch (relative + absolute + non-pair) for S-L2 / _join_pairs coverage.
        mixed_pairs: Any = [
            TwoPathOperation("a.txt", "b.txt"),
            TwoPathOperation("/work/a.txt", "/work/b.txt"),
            ("a.txt", "b.txt"),
            ("/work/a.txt", "/work/b.txt"),
            "not-a-pair",
        ]
        r3 = await ctx.copy(copies=mixed_pairs)
        return {"r1": r1.success, "r2": r2.success, "r3": r3.success}

    fs.add_tool(make_mixed_edges)
    r_ed = await fs.exec("/bin/make_mixed_edges", cwd="/work", authority=ANN)
    assert r_ed.success and json.loads(r_ed.stdout) == {"r1": True, "r2": False, "r3": False}
    assert seen_edges[:2] == [
        (Path, Path, "/work/a.txt", "/work/b.txt"),
        (Path, Path, "/work/a.txt", "/work/b.txt"),
    ]
    fs.remove_policy(record_edge_types)

    # S-M5 / C-H3: ctx.cli inherits ctx.env (direct and session with TMPDIR, ignoring PWD and session exports).
    @tool
    async def cli_env_probe(ctx: AsyncToolContext) -> str:
        r = await ctx.cli('printf "%s|%s|%s|%s" "$FOO" "$TMPDIR" "$PWD" "$SESS_ONLY"')
        assert r.success, r.stderr
        return r.stdout

    fs.add_tool(cli_env_probe)
    r_env_dir = await fs.exec("/bin/cli_env_probe", cwd="/work", env={"FOO": "bar", "PWD": "/wrong"}, authority=ANN)
    assert r_env_dir.success and r_env_dir.stdout == "bar||/work|"

    sess = await fs.session("s-env", principal="ann")
    assert (await sess.cli("export SESS_ONLY=leaked")).success
    r_env_sess = await sess.exec("/bin/cli_env_probe", cwd="/work", env={"FOO": "baz", "PWD": "/wrong"})
    assert r_env_sess.success and r_env_sess.stdout == f"baz|{sess.temp_path}|/work|"

    # C-M1: Foreign-loop AsyncToolContext verb raises RuntimeError immediately with zero leaked write;
    # cancelling await ctx.write(...) cancels the inner task in finally.
    foreign_err: list[str] = []

    @tool
    async def foreign_loop_tool(ctx: AsyncToolContext) -> str:
        async def _bad_call() -> None:
            await ctx.write(path="/work/leaked_foreign.txt", content="nope")

        try:
            await asyncio.to_thread(asyncio.run, _bad_call())
        except RuntimeError as exc:
            foreign_err.append(str(exc))
        # Closing a started verb coroutine cancels its inner task in finally without leaking.
        coro = ctx.cli("sleep 5")
        coro.send(None)
        coro.close()
        return "foreign-checked"

    fs.add_tool(foreign_loop_tool)
    r_fl = await fs.exec("/bin/foreign_loop_tool", cwd="/work", authority=ANN)
    assert r_fl.success and r_fl.stdout == "foreign-checked"
    assert foreign_err and "different event loop" in foreign_err[0]
    assert not (await fs.stat("/work/leaked_foreign.txt", authority=SYSTEM)).success

    # C-M2: Empty string "" passed to context verbs joins to ctx.cwd instead of escaping to "/".
    @tool
    async def empty_path_probe(ctx: AsyncToolContext) -> dict[str, Any]:
        ls_empty = await ctx.ls("")
        glob_empty = await ctx.glob("*", paths=[""])
        cli_empty = await ctx.cli("pwd", cwd="")
        return {
            "ls_paths": sorted(ls_empty.paths),
            "glob_paths": sorted(glob_empty.paths),
            "cli_pwd": cli_empty.stdout.strip(),
        }

    fs.add_tool(empty_path_probe)
    r_emp = await fs.exec("/bin/empty_path_probe", cwd="/work", authority=ANN)
    assert r_emp.success
    emp = json.loads(r_emp.stdout)
    assert "/a.txt" not in emp["ls_paths"] and "/work/a.txt" in emp["ls_paths"]
    assert "/a.txt" not in emp["glob_paths"] and "/work/a.txt" in emp["glob_paths"]
    assert emp["cli_pwd"] == "/work"
    await fs.close()


async def test_callable_by_reads_one_rule_of_who_is_asked_and_one_rung() -> None:
    """``callable_by`` applies the root rights rule and the rung of ``exec`` across all three root storage kinds."""
    assert VERB_RUNGS["exec"].primary == "read"

    # 1. SupportsRungsAt root: only tools at ``read`` or above are returned in name order.
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        root = fs.mounts()[0]
        assert await callable_by(fs._catalogue, root, ANON) == ()
        assert await callable_by(fs._catalogue, root, ANN) == ()

        for name in ("z_rw", "m_contrib", "d_add", "c_read", "b_list", "a_none"):
            fs.add_tool(_make_tool(name, f"Tool {name}."))

        # Anonymous postures across every rung.
        assert (await fs.set_posture("/bin/b_list", "list", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/c_read", "read", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/d_add", "add", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/m_contrib", "contribute", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/z_rw", "read_write", authority=SYSTEM)).success

        assert await callable_by(fs._catalogue, root, ANON) == (
            Path("/bin/c_read"),
            Path("/bin/d_add"),
            Path("/bin/m_contrib"),
            Path("/bin/z_rw"),
        )
        assert await callable_by(fs._catalogue, root, SYSTEM) == _tools_of(fs._catalogue.paths)

        # Named caller with per-tool grants above the everyone posture.
        assert (await fs.grant("/bin/a_none", "ann", "contribute", authority=SYSTEM)).success
        assert (await fs.grant("/bin/b_list", "ann", "read", authority=SYSTEM)).success
        assert (await fs.grant("/bin/d_add", "ann", "read_write", authority=SYSTEM)).success
        assert await callable_by(fs._catalogue, root, ANN) == (
            Path("/bin/a_none"),
            Path("/bin/b_list"),
            Path("/bin/c_read"),
            Path("/bin/d_add"),
            Path("/bin/m_contrib"),
            Path("/bin/z_rw"),
        )
    finally:
        await fs.close()

    # 2. Root that declares no grant verbs: every registered tool is callable for every caller.
    class _NoGrantRoot:
        name = "no-grant-root"
        description = "Grantless root."

        def capabilities(self) -> frozenset[Op]:
            return frozenset({"read", "stat", "ls", "tree"})

        async def read(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("read",))

        async def stat(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("stat",))

        async def ls(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("ls",))

        async def tree(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("tree",))

    fs_open = AsyncVirtualFileSystem(storage=_NoGrantRoot())
    try:
        # Such a root takes no tool, so the question is asked of a catalogue built beside it.
        held = fs_open._catalogue.with_added(_make_tool("beta", "Beta.")).with_added(_make_tool("alpha", "Alpha."))
        root_open = fs_open.mounts()[0]
        assert await callable_by(held, root_open, ANON) == (Path("/bin/alpha"), Path("/bin/beta"))
        assert await callable_by(held, root_open, ANN) == (Path("/bin/alpha"), Path("/bin/beta"))
    finally:
        await fs_open.close()

    # 3. Root that declares grants without SupportsRungsAt: nobody can call any tool.
    class _GrantsNoRungsRoot(_NoGrantRoot):
        name = "grants-no-rungs-root"

        def capabilities(self) -> frozenset[Op]:
            return frozenset({"read", "stat", "ls", "tree", "grant", "grants"})

        async def grant(self, **_kwargs: Any) -> Outcome:
            return Outcome(ops=("grant",))

    fs_opaque = AsyncVirtualFileSystem(storage=_GrantsNoRungsRoot())
    try:
        held = fs_opaque._catalogue.with_added(_make_tool("alpha", "Alpha."))
        root_opaque = fs_opaque.mounts()[0]
        assert await callable_by(held, root_opaque, ANON) == ()
        assert await callable_by(held, root_opaque, ANN) == ()
        assert await callable_by(held, root_opaque, SYSTEM) == ()
    finally:
        await fs_opaque.close()

    # 4. Connected MCP server tools follow the same root rights rule and rung.
    snap = build_snapshot(
        server="maps",
        tools=[
            {"name": "geo", "inputSchema": {"type": "object"}},
            {"name": "route", "inputSchema": {"type": "object"}},
        ],
        resources=[],
        templates=[],
        prompts=[],
        taken_at=0.0,
        min_ttl_ms=0,
    )
    fs_mcp = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs_mcp.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs_mcp.set_posture("/mcp/maps/tools/geo", "contribute", authority=SYSTEM)).success
        assert (await fs_mcp.set_posture("/mcp/maps/tools/route", "list", authority=SYSTEM)).success
        root_mcp = fs_mcp.mounts()[0]
        assert await callable_by(fs_mcp._catalogue, root_mcp, ANON, mcp_snapshots=(snap,)) == (
            Path("/mcp/maps/tools/geo"),
        )
        assert await callable_by(fs_mcp._catalogue, root_mcp, SYSTEM, mcp_snapshots=(snap,)) == (
            Path("/mcp/maps/tools/geo"),
            Path("/mcp/maps/tools/route"),
        )
    finally:
        await fs_mcp.close()


@pytest.mark.parametrize("flaw", ["missing", "not_a_rung"])
async def test_an_incomplete_rungs_at_answer_fails_closed_the_same_from_every_caller(
    flaw: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ``rungs_at`` answer that leaves out a tool's path, or maps it to no rung, fails ``callable_by`` closed.

    The verbs at ``/bin`` are the storage's and ask no ``rungs_at``; ``callable_by`` still asks it at each path.
    """
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(_make_tool("alpha", "Alpha manual."))
    fs.add_tool(_make_tool("beta", "Beta manual."))
    real_rungs_at = storage.rungs_at

    async def _flawed_rungs_at(**kwargs: Any) -> Rungs:
        answered = await real_rungs_at(**kwargs)
        assert answered.rungs is not None
        rungs: dict[Path, Any] = dict(answered.rungs)
        beta = Path("/bin/beta")
        if beta in rungs:
            if flaw == "missing":
                del rungs[beta]
            else:
                rungs[beta] = "everything"
        return answered.model_copy(update={"rungs": rungs})

    monkeypatch.setattr(storage, "rungs_at", _flawed_rungs_at)
    try:
        with pytest.raises(RuntimeError, match=r"mount /: Unavailable: incomplete rungs_at response$"):
            await callable_by(fs._catalogue, fs.mounts()[0], ANN)
    finally:
        await fs.close()


async def test_capabilities_holds_exec_while_a_server_is_connected(monkeypatch: pytest.MonkeyPatch) -> None:
    """capabilities() includes exec while a server is connected even when no mount serves read or exec."""

    class _StatOnlyRoot:
        name = "stat-only"
        description = "Declares stat alone."

        def capabilities(self) -> frozenset[Op]:
            return frozenset({"stat"})

        async def read(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("read",))

        async def stat(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("stat",))

        async def ls(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("ls",))

        async def tree(self, **_kwargs: Any) -> Rows[Any]:
            return Rows(ops=("tree",))

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="act", input_schema={"type": "object"})])

    srv = Server("cap-srv", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem(storage=_StatOnlyRoot())
    try:
        assert "exec" in fs.capabilities()
        await fs.add_mcp("srv", "https://srv.example/mcp")
        assert "exec" in fs.capabilities()
        await fs.remove_mcp("srv")
        assert "exec" in fs.capabilities()
    finally:
        await fs.close()


async def test_capabilities_holds_no_exec_on_a_root_that_masks_it_with_a_server_connected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """capabilities() omits exec when root masks exec even while a connected MCP server is present."""

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="act", input_schema={"type": "object"})])

    srv = Server("cap-mask", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem(deny_ops={"exec"})
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        assert "exec" not in fs.capabilities()
    finally:
        await fs.close()


async def test_callable_by_names_no_tool_of_a_per_caller_server_for_no_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """A caller with no name is named no tool of a server that acts as its caller, whatever the posture."""
    server = RecordingServer()
    monkeypatch.setattr(mcp_transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("mail", "https://mail.example/mcp", credentials=CountingStore())
        await fs.grant("/mcp", "anyone", "contribute", authority=SYSTEM)
        assert (await fs.stat("/mcp/mail/tools/act", authority=ANN)).success
        assert "/mcp/mail/tools/act" in [str(p) for p in await fs._callable_tools(ANN)]
        assert not [p for p in await fs._callable_tools(ANON) if str(p).startswith("/mcp/mail")]
        assert not [p for p in await fs._callable_tools(SYSTEM) if str(p).startswith("/mcp/mail")]
        assert len(server.rpc_seen("initialize")) == 1, "naming the callable tools opens nothing"
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# A tool runs at read
# ---------------------------------------------------------------------------


def _shout_tool() -> Any:
    @tool(name="shout")
    def shout(text: str) -> str:
        """Shout the text back."""
        return text.upper()

    return shout


async def test_a_named_caller_runs_a_tool_it_may_read() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        fs.add_tool(_shout_tool())
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        ran = await fs.exec("/bin/shout", ["--text", "x"], authority=ANN)
        assert (ran.exit_code, ran.stdout.strip()) == (0, "X"), ran
        typed = await fs.cli("shout --text y", authority=ANN)
        assert (typed.exit_code, typed.stdout.strip()) == (0, "Y"), typed
        assert (await fs.set_posture("/bin/shout", "list", authority=SYSTEM)).success
        shown = await fs.exec("/bin/shout", ["--text", "x"], authority=ANN)
        assert shown.exit_code == 126 and [e.kind for e in shown.errors] == [ErrorKind.permission_denied]
        assert "requires read" in shown.errors[0].message
        assert (await fs.set_posture("/bin/shout", "none", authority=SYSTEM)).success
        hidden = await fs.exec("/bin/shout", ["--text", "x"], authority=ANN)
        assert [e.kind for e in hidden.errors] == [ErrorKind.not_found]
    finally:
        await fs.close()


async def test_a_caller_with_no_name_runs_a_tool_it_may_read() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        fs.add_tool(_shout_tool())
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        ran = await fs.exec("/bin/shout", ["--text", "x"], authority=ANON)
        assert (ran.exit_code, ran.stdout.strip()) == (0, "X"), ran
        typed = await fs.cli("shout --text y", authority=ANON)
        assert (typed.exit_code, typed.stdout.strip()) == (0, "Y"), typed
        for level in ("list", "none"):
            assert (await fs.set_posture("/bin/shout", level, authority=SYSTEM)).success
            below = await fs.exec("/bin/shout", ["--text", "x"], authority=ANON)
            assert below.exit_code == 126 and [e.kind for e in below.errors] == [ErrorKind.unauthenticated]
    finally:
        await fs.close()
