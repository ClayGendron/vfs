"""Tests for MCP verb dispatch: mkedge provenance, fetch_columns, paging clamp, and client vid."""

from __future__ import annotations

import base64
import contextlib
import json
import threading
from typing import TYPE_CHECKING, Any

import mcp_types
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import event

from tests.mcp.conftest import SYSTEM, mcp_http_client
from tests.support.base_doubles import NO_TOOLS, ReadFamilyStorage, RecorderStorage
from tests.support.integrity_contract import plant_rewrite
from tests.support.lantern_files import one_large_file
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import (
    AsyncToolContext,
    AsyncVirtualFileSystem,
    Authority,
    DatabaseStorage,
    EditOperation,
    InMemoryStorage,
    Principal,
    ToolContext,
    tool,
)
from vfs import offload as offload_mod
from vfs.deadline import row_ceiling, verb_ceilings
from vfs.mcp import HttpTransport, http_app
from vfs.mcp import line_tool as line_tool_mod
from vfs.mcp import verb_tool as verb_tool_mod
from vfs.mcp.budgets import WireBudgets
from vfs.mcp.line_tool import call_cli
from vfs.mcp.verb_tool import WIRE_LIST_ROWS, wire_ceilings
from vfs.models import EntryRow, GrepHit, GrepLine
from vfs.models import version as version_mod
from vfs.ops import ByteRange, TwoPathOperation
from vfs.params import INT_CEILING
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, Run
from vfs.storage.backends.database.point_reads import _charged_body_bytes

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator
    from pathlib import Path as FilePath

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _service_token() -> str:
    return sign(lawful_claims(sub="member-7"))


def _user_actor_token() -> str:
    return sign(lawful_claims(sub="member-7", act={"sub": "helper-user", "kind": "user"}))


def _spy_kwargs(monkeypatch: pytest.MonkeyPatch, target: Any, attr: str) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []
    original = getattr(target, attr)

    async def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(dict(kwargs))
        return await original(*args, **kwargs)

    monkeypatch.setattr(target, attr, spy)
    return seen


@contextlib.asynccontextmanager
async def _verbs_session(app: Any, token: str) -> AsyncGenerator[ClientSession]:
    async with (
        mcp_http_client(app, headers={"Authorization": f"Bearer {token}"}) as hc,
        streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
        ClientSession(read_s, write_s) as session,
    ):
        await session.initialize()
        yield session


@pytest.fixture
async def verbs_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    """In-memory VFS seeded with text and image files and a ``read_write`` grant for ``member-7``."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/doc.md", content="v1", authority=SYSTEM)).success
        assert (await fs.write(path="/other.md", content="other", authority=SYSTEM)).success
        assert (await fs.write(path="/pixel.png", data=PNG_1X1, authority=SYSTEM)).success
        assert (await fs.grant("/", "member-7", "read_write", authority=SYSTEM)).success
        yield fs
    finally:
        await fs.close()


@pytest.fixture
async def verbs_app(verbs_fs: AsyncVirtualFileSystem) -> Any:
    """Streamable HTTP app over ``verbs_fs`` (enter ``app.lifespan()`` in the test task)."""
    return await http_app(verbs_fs, HttpTransport(token_verifier=verifier()))


@pytest.fixture
async def shared_workers(tmp_path: FilePath) -> AsyncIterator[tuple[Any, Any]]:
    """Two independent ASGI workers sharing one SQLite database with zero shared session state."""
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'shared.db'}"
    fs_a = AsyncVirtualFileSystem(storage=DatabaseStorage(url=db_url, posture="read"))
    fs_b = AsyncVirtualFileSystem(storage=DatabaseStorage(url=db_url, posture="read"))
    try:
        assert (await fs_a.write(path="/doc.md", content="v1", authority=SYSTEM)).success
        assert (await fs_a.grant("/", "member-7", "read_write", authority=SYSTEM)).success
        app_a = await http_app(fs_a, HttpTransport(token_verifier=verifier()))
        app_b = await http_app(fs_b, HttpTransport(token_verifier=verifier()))
        yield app_a, app_b
    finally:
        await fs_a.close()
        await fs_b.close()


async def test_the_search_tool_keeps_every_file_beside_one_large_one() -> None:
    """Guards: files left out of a reply that one large file's regions filled."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        for path, body in one_large_file().items():
            assert (await fs.write(path=path, content=body, authority=SYSTEM)).success
        assert (await storage.rebuild()).success
        app = await http_app(fs, HttpTransport(token_verifier=verifier()))
        async with app.lifespan(), _verbs_session(app, _service_token()) as session:
            found = await session.call_tool("search", {"query": "lantern", "limit": 10, "globs": ["*.md"]})
    finally:
        await fs.close()
    assert found.is_error is False and found.structured_content is not None
    held = {row["path"]: len(row["regions"]) for row in found.structured_content["rows"]}
    assert len(held) == 10 and 3 < held.pop("/big.md") <= 51 and set(held.values()) == {1}
    [block] = found.content
    assert isinstance(block, mcp_types.TextContent) and "output truncated" not in block.text


@pytest.mark.parametrize("op", ("ls", "tree", "glob"))
async def test_listing_tool_schema_clamps_limit_maximum(verbs_app: Any, op: str) -> None:
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        listed = await session.list_tools()
    by_name = {tool.name: tool for tool in listed.tools}
    assert by_name[op].input_schema["properties"]["limit"]["maximum"] == WIRE_LIST_ROWS


async def test_mkedge_stamps_agent_provenance_for_service_actor(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_mkedge = _spy_kwargs(monkeypatch, verbs_fs, "mkedge")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("mkedge", {"source": "/doc.md", "target": "/other.md", "edge_type": "cites"})
    assert result.is_error is False
    assert seen_mkedge[-1]["provenance"] == "agent"


async def test_mkedge_stamps_user_provenance_for_user_actor(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_mkedge = _spy_kwargs(monkeypatch, verbs_fs, "mkedge")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _user_actor_token()) as session:
        result = await session.call_tool(
            "mkedge", {"source": "/other.md", "target": "/doc.md", "edge_type": "replies_to"}
        )
    assert result.is_error is False
    assert seen_mkedge[-1]["provenance"] == "user"


async def test_read_widens_data_projection_for_image_metadata(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_read = _spy_kwargs(monkeypatch, verbs_fs, "read")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("read", {"path": "/pixel.png", "columns": ["data"]})
    assert result.is_error is False
    assert "mime_type" in seen_read[-1]["columns"] and "data" in seen_read[-1]["columns"]
    assert any(isinstance(block, mcp_types.ImageContent) for block in result.content)


async def test_ls_injects_default_wire_limit(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_ls = _spy_kwargs(monkeypatch, verbs_fs, "ls")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("ls", {"path": "/"})
    assert result.is_error is False
    assert seen_ls[-1]["limit"] == WIRE_LIST_ROWS


async def test_ls_preserves_small_limit_with_cursor(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_ls = _spy_kwargs(monkeypatch, verbs_fs, "ls")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("ls", {"path": "/", "limit": 2})
    assert result.is_error is False
    assert seen_ls[-1]["limit"] == 2
    assert result.structured_content is not None
    assert result.structured_content.get("next_after") is not None


async def test_ls_clamps_over_cap_limit(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_ls = _spy_kwargs(monkeypatch, verbs_fs, "ls")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("ls", {"path": "/", "limit": WIRE_LIST_ROWS + 500})
    assert result.is_error is False
    assert seen_ls[-1]["limit"] == WIRE_LIST_ROWS


async def test_batch_ls_omits_default_limit(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_ls = _spy_kwargs(monkeypatch, verbs_fs, "ls")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("ls", {"paths": ["/"]})
    assert result.is_error is False
    assert "limit" not in seen_ls[-1]


async def test_glob_with_max_count_omits_default_limit(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_glob = _spy_kwargs(monkeypatch, verbs_fs, "glob")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("glob", {"pattern": "*.md", "max_count": 1})
    assert result.is_error is False
    assert "limit" not in seen_glob[-1]


async def test_invalid_verb_arguments_return_error_without_dispatch(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_read = _spy_kwargs(monkeypatch, verbs_fs, "read")
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        result = await session.call_tool("read", {"path": "/doc.md", "authority": "system"})
    assert result.is_error is True
    assert seen_read == []


async def test_cross_worker_write_with_matching_if_vid_succeeds(shared_workers: tuple[Any, Any]) -> None:
    app_a, app_b = shared_workers
    token = _service_token()
    async with app_a.lifespan(), app_b.lifespan():
        async with _verbs_session(app_a, token) as session_a:
            stat_res = await session_a.call_tool("stat", {"path": "/doc.md"})
        assert stat_res.is_error is False and stat_res.structured_content is not None
        vid_v1 = stat_res.structured_content["rows"][0]["vid"]
        assert isinstance(vid_v1, str) and len(vid_v1) > 0

        async with _verbs_session(app_b, token) as session_b:
            write_res = await session_b.call_tool("write", {"path": "/doc.md", "content": "v2", "if_vid": vid_v1})
    assert write_res.is_error is False


async def test_cross_worker_write_with_stale_if_vid_returns_conflict(shared_workers: tuple[Any, Any]) -> None:
    app_a, app_b = shared_workers
    token = _service_token()
    async with app_a.lifespan(), app_b.lifespan():
        async with _verbs_session(app_a, token) as session_a:
            stat_res = await session_a.call_tool("stat", {"path": "/doc.md"})
        assert stat_res.is_error is False and stat_res.structured_content is not None
        vid_v1 = stat_res.structured_content["rows"][0]["vid"]

        async with _verbs_session(app_b, token) as session_b:
            first = await session_b.call_tool("write", {"path": "/doc.md", "content": "v2", "if_vid": vid_v1})
            assert first.is_error is False
            stale = await session_b.call_tool("write", {"path": "/doc.md", "content": "v3", "if_vid": vid_v1})
    assert stale.is_error is True
    assert stale.structured_content is not None
    assert stale.structured_content["errors"][0]["kind"] == "vfs.conflict"


async def test_write_with_absent_if_vid_creates_new_file(shared_workers: tuple[Any, Any]) -> None:
    _, app_b = shared_workers
    async with app_b.lifespan(), _verbs_session(app_b, _service_token()) as session_b:
        created = await session_b.call_tool("write", {"path": "/brand_new.md", "content": "hi", "if_vid": "absent"})
    assert created.is_error is False


async def test_write_with_absent_if_vid_rejects_existing_file(shared_workers: tuple[Any, Any]) -> None:
    _, app_b = shared_workers
    async with app_b.lifespan(), _verbs_session(app_b, _service_token()) as session_b:
        duplicate = await session_b.call_tool("write", {"path": "/doc.md", "content": "again", "if_vid": "absent"})
    assert duplicate.is_error is True
    assert duplicate.structured_content is not None
    assert duplicate.structured_content["errors"][0]["kind"] == "vfs.exists"


async def test_versions_tool_pages_a_long_history_with_every_version_once(
    verbs_fs: AsyncVirtualFileSystem, verbs_app: Any
) -> None:
    for n in range(1, 451):
        assert (await verbs_fs.write(path="/log.txt", content=f"entry {n}\n", authority=SYSTEM)).success
    seen: list[int] = []
    cut_pages = 0
    arguments: dict[str, Any] = {"path": "/log.txt", "limit": 420}
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        for _ in range(10):
            page = (await session.call_tool("versions", arguments)).structured_content
            assert page is not None
            seen.extend(row["version"] for row in page["rows"])
            cut_pages += any(error["kind"] == "vfs.budget_exhausted.truncated" for error in page["errors"])
            key = page.get("next_versions", {}).get("/log.txt")
            if key is None:
                break
            arguments = {"path": "/log.txt", "limit": 420, "after": key}
    assert cut_pages >= 1
    assert seen == list(range(450, 0, -1))


async def test_non_pageable_verb_schemas_and_dispatch_enforce_wire_ceilings(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_glob = _spy_kwargs(monkeypatch, verbs_fs, "glob")
    seen_traverse = _spy_kwargs(monkeypatch, verbs_fs, "traverse")
    seen_versions = _spy_kwargs(monkeypatch, verbs_fs, "versions")
    seen_search = _spy_kwargs(monkeypatch, verbs_fs, "search")

    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        listed = await session.list_tools()
        by_name = {tool.name: tool for tool in listed.tools}
        assert by_name["glob"].input_schema["properties"]["max_count"]["maximum"] == WIRE_LIST_ROWS
        assert by_name["traverse"].input_schema["properties"]["limit"]["maximum"] == verb_tool_mod.WIRE_TRAVERSE_LIMIT
        assert by_name["traverse"].input_schema["properties"]["limit"]["type"] == "integer"
        assert by_name["traverse"].input_schema["properties"]["depth"]["maximum"] == verb_tool_mod.WIRE_TRAVERSE_DEPTH
        assert by_name["traverse"].input_schema["properties"]["depth"]["type"] == "integer"
        assert by_name["versions"].input_schema["properties"]["limit"]["maximum"] == verb_tool_mod.WIRE_VERSIONS_LIMIT
        assert by_name["search"].input_schema["properties"]["limit"]["maximum"] == verb_tool_mod.WIRE_SEARCH_LIMIT

        # Out-of-range non-pageable maxima and traverse null bounds are refused with vfs.invalid, never silently cut.
        refused_calls = [
            ("glob", {"pattern": "**/*", "max_count": INT_CEILING}),
            ("traverse", {"method": "outbound", "path": "/", "edge_types": ["fs"], "depth": None, "limit": 10}),
            ("traverse", {"method": "outbound", "path": "/", "edge_types": ["fs"], "depth": 2, "limit": None}),
            ("traverse", {"method": "outbound", "path": "/", "depth": INT_CEILING, "limit": 10}),
            ("traverse", {"method": "outbound", "path": "/", "depth": 2, "limit": INT_CEILING}),
            ("versions", {"path": "/doc.md", "limit": INT_CEILING}),
            ("search", {"query": "v1", "limit": INT_CEILING}),
        ]
        for op_name, args in refused_calls:
            res = await session.call_tool(op_name, args)
            assert res.is_error is True, (op_name, args)
            assert res.structured_content is not None
            assert res.structured_content["errors"][0]["kind"] == "vfs.invalid"

        # Calls within the advertised ceilings succeed and reach storage unchanged.
        assert not (await session.call_tool("glob", {"pattern": "**/*", "max_count": 5})).is_error
        assert not (
            await session.call_tool("traverse", {"method": "outbound", "path": "/", "depth": 2, "limit": 50})
        ).is_error
        assert not (await session.call_tool("versions", {"path": "/doc.md", "limit": 10})).is_error
        assert not (await session.call_tool("search", {"query": "v1", "limit": 5})).is_error

    assert [call["max_count"] for call in seen_glob] == [5]
    assert [(call["depth"], call["limit"]) for call in seen_traverse] == [(2, 50)]
    assert [call["limit"] for call in seen_versions] == [10]
    assert [call["limit"] for call in seen_search] == [5]


async def test_a_wire_bound_refusal_names_its_field_as_every_other_refusal_of_an_argument_does(
    verbs_app: Any,
) -> None:
    """Guards one label form, ``<verb>.<field>``: a caller matches a refusal to the argument it sent by it."""
    depth, rows = verb_tool_mod.WIRE_TRAVERSE_DEPTH, WIRE_LIST_ROWS
    refused_calls = [
        ("glob", {"pattern": "**/*", "max_count": INT_CEILING}, f"glob.max_count: must be <= {rows} over MCP"),
        (
            "traverse",
            {"method": "outbound", "path": "/", "depth": INT_CEILING},
            f"traverse.depth: must be <= {depth} over MCP",
        ),
        (
            "traverse",
            {"method": "outbound", "path": "/", "depth": None},
            f"traverse.depth: must be an integer <= {depth} (null is not allowed over MCP)",
        ),
        ("traverse", {"method": "outbound", "path": "/", "depth": 0}, "traverse.depth: must be >= 1"),
    ]
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        for op_name, args, detail in refused_calls:
            res = await session.call_tool(op_name, args)
            assert res.structured_content is not None
            assert res.structured_content["errors"][0]["message"] == f"Invalid: {detail}", (op_name, args)


@pytest.mark.parametrize(
    "op_name, args",
    [("ls", {"paths": ["/"]}), ("glob", {"pattern": "*.md", "max_count": 1})],
    ids=["a batch ls", "a glob with max_count"],
)
async def test_a_limit_on_a_call_that_does_not_page_is_refused_as_that_whatever_its_size(
    verbs_app: Any, op_name: str, args: dict[str, Any]
) -> None:
    """Guards the reason given: a limit past the wire's ceiling refused for its size, where none is taken at all."""
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        small = await session.call_tool(op_name, {**args, "limit": 10})
        large = await session.call_tool(op_name, {**args, "limit": WIRE_LIST_ROWS + 1})
    assert small.is_error is True and large.is_error is True
    assert small.structured_content is not None and large.structured_content is not None
    assert large.structured_content["errors"] == small.structured_content["errors"]
    assert "over MCP" not in small.structured_content["errors"][0]["message"]


async def test_a_write_entry_the_wire_admits_and_the_model_refuses_is_invalid_and_reaches_no_storage(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards the deferred measurement: an entry that fails as it is built must answer a refusal, not raise."""
    seen_write = _spy_kwargs(monkeypatch, verbs_fs, "write")
    entries = [{"path": "/fine.txt", "content": "fine"}, {"path": "/null.txt", "content": "null\x00byte"}]
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        res = await session.call_tool("write", {"entries": entries})
    assert res.is_error is True
    assert res.structured_content is not None
    assert res.structured_content["errors"][0]["kind"] == "vfs.invalid"
    assert "null bytes" in res.structured_content["errors"][0]["message"]
    assert seen_write == []


async def test_batch_ls_over_mcp_is_bounded_by_wire_list_rows(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for i in range(6):
        assert (await verbs_fs.write(path=f"/many/f{i}.txt", content="x", parents=True, authority=SYSTEM)).success
    monkeypatch.setattr(verb_tool_mod, "WIRE_LIST_ROWS", 3)
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        res = await session.call_tool("ls", {"paths": ["/many"]})
    assert res.structured_content is not None
    assert len(res.structured_content["rows"]) <= 3
    assert any(err["kind"] == "vfs.budget_exhausted.truncated" for err in res.structured_content["errors"])


async def test_batch_ls_over_mcp_uses_chunked_statement_count_and_matches_uncapped() -> None:
    """Batch ``ls`` under ``row_ceiling`` keeps chunked statement count and matches uncapped rows."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "list", authority=SYSTEM)).success
        for i in range(40):
            for j in range(2):
                assert (await fs.write(path=f"/d{i:02d}/f{j}.txt", content="x", parents=True, authority=SYSTEM)).success
        paths = [f"/d{i:02d}" for i in range(40)]

        selects: list[str] = []

        def on_exec(_conn: Any, _cursor: Any, stmt: str, *_args: Any) -> None:
            if stmt.lstrip().upper().startswith("SELECT"):
                selects.append(stmt)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
        try:
            for caller in (SYSTEM, Authority.of(Principal("alice"))):
                await fs.ls(paths=paths, authority=caller)
                selects.clear()
                uncapped = await fs.ls(paths=paths, authority=caller)
                uncapped_count = len(selects)
                selects.clear()
                with row_ceiling(WIRE_LIST_ROWS):
                    capped = await fs.ls(paths=paths, authority=caller)
                capped_count = len(selects)
                assert [str(r.path) for r in capped.rows] == [str(r.path) for r in uncapped.rows]
                assert capped_count == uncapped_count
                assert capped_count < 10
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
    finally:
        await fs.close()


async def test_batch_ls_over_mcp_never_leaks_or_starves_visible_rows_behind_hidden_siblings(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await verbs_fs.mkdir("/shared", authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/shared", "list", authority=SYSTEM)).success
    for i in range(5):
        path = f"/shared/a{i}.txt"
        assert (await verbs_fs.write(path=path, content="secret", authority=SYSTEM)).success
        assert (await verbs_fs.set_posture(path, "none", authority=SYSTEM)).success
    bob_token = sign(lawful_claims(sub="bob"))
    monkeypatch.setattr(verb_tool_mod, "WIRE_LIST_ROWS", 3)
    async with verbs_app.lifespan():
        # With zero visible files, Bob must not receive a truncation warning revealing >3 hidden siblings.
        async with _verbs_session(verbs_app, bob_token) as session:
            empty = await session.call_tool("ls", {"paths": ["/shared"]})
        assert empty.structured_content is not None
        assert empty.structured_content["rows"] == []
        assert empty.structured_content["errors"] == []

        # A visible file sorting after >WIRE_LIST_ROWS hidden siblings must still be returned, untruncated.
        assert (await verbs_fs.write(path="/shared/zzz_bob.txt", content="mine", authority=SYSTEM)).success
        async with _verbs_session(verbs_app, bob_token) as session:
            found = await session.call_tool("ls", {"paths": ["/shared"]})
        assert found.structured_content is not None
        assert [row["path"] for row in found.structured_content["rows"]] == ["/shared/zzz_bob.txt"]
        assert found.structured_content["errors"] == []


async def test_batch_versions_over_mcp_respects_wire_row_ceiling(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = [f"/hist/f{i}.txt" for i in range(3)]
    for path in paths:
        for v in range(3):
            assert (await verbs_fs.write(path=path, content=f"v{v}", parents=True, authority=SYSTEM)).success
    monkeypatch.setattr(verb_tool_mod, "WIRE_LIST_ROWS", 4)
    async with verbs_app.lifespan(), _verbs_session(verbs_app, _service_token()) as session:
        res = await session.call_tool("versions", {"paths": paths, "limit": 10})
    assert res.structured_content is not None
    assert len(res.structured_content["rows"]) == 4
    assert any(err["kind"] == "vfs.budget_exhausted.truncated" for err in res.structured_content["errors"])


async def test_keyed_large_write_replays_after_revoke_and_offloads_hashing(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Large MCP ``write.entries`` offloads hashing and still replays a keyed write after a grant revoke."""
    assert (await verbs_fs.mkdir("/box", authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/box", "none", authority=SYSTEM)).success
    assert (await verbs_fs.grant("/box", "writer-1", "read_write", authority=SYSTEM)).success
    writer_token = sign(lawful_claims(sub="writer-1"))

    seen_threads: list[str] = []
    real_measure = version_mod.measure_text

    def spy_measure(text: str) -> Any:
        seen_threads.append(threading.current_thread().name)
        return real_measure(text)

    monkeypatch.setattr(version_mod, "measure_text", spy_measure)
    monkeypatch.setattr(offload_mod, "MEASURE_OFFLOAD_BYTES", 64)
    payload = {
        "entries": [{"path": "/box/big.txt", "content": "x" * 128}],
        "request_key": "req-large-replay-1",
    }
    async with verbs_app.lifespan():
        async with _verbs_session(verbs_app, writer_token) as session:
            first = await session.call_tool("write", payload)
        assert first.is_error is False
        assert any(name.startswith("vfs-offload") for name in seen_threads), seen_threads

        # Revoking the caller's grant must not break replay of the already-committed keyed write.
        assert (await verbs_fs.revoke("/box", "writer-1", authority=SYSTEM)).success
        async with _verbs_session(verbs_app, writer_token) as session:
            replayed = await session.call_tool("write", payload)
        assert first.structured_content is not None
        assert replayed.is_error is False
        assert replayed.structured_content is not None
        assert replayed.structured_content["success"] is True
        assert replayed.structured_content["rows"] == first.structured_content["rows"]
        assert any(err["kind"] == "vfs.replayed" for err in replayed.structured_content["errors"])


async def test_mcp_write_entries_admits_add_rung_caller_on_large_if_absent_and_absent_if_vids(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await verbs_fs.mkdir("/inbox", authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/inbox", "none", authority=SYSTEM)).success
    assert (await verbs_fs.grant("/inbox", "adder", "add", authority=SYSTEM)).success
    adder_token = sign(lawful_claims(sub="adder"))
    monkeypatch.setattr(offload_mod, "MEASURE_OFFLOAD_BYTES", 64)
    async with verbs_app.lifespan(), _verbs_session(verbs_app, adder_token) as session:
        r1 = await session.call_tool(
            "write",
            {"entries": [{"path": "/inbox/one.txt", "content": "a" * 128}], "if_absent": True},
        )
        assert r1.is_error is False
        r2 = await session.call_tool(
            "write",
            {
                "entries": [{"path": "/inbox/two.txt", "content": "b" * 128}],
                "if_vids": {"/inbox/two.txt": "absent"},
            },
        )
        assert r2.is_error is False


async def test_batch_read_over_mcp_respects_wire_read_byte_ceiling_without_leaking_hidden_files(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Batch ``read`` stops loading bodies past ``WIRE_READ_BYTES`` and never counts hidden files against the cap."""
    assert (await verbs_fs.mkdir("/pub", authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/pub", "read", authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/hidden.txt", content="h" * 5_000, authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/hidden.txt", "none", authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/list_only.txt", content="l" * 5_000, authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/list_only.txt", "list", authority=SYSTEM)).success
    for name in ("a.txt", "b.txt", "c.txt"):
        assert (await verbs_fs.write(path=f"/pub/{name}", content="x" * 500, authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/pub/gone.txt", content="g" * 500, authority=SYSTEM)).success
    assert (await verbs_fs.delete(path="/pub/gone.txt", authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/pub/big.txt", content="z" * 1_500, authority=SYSTEM)).success

    bob_token = sign(lawful_claims(sub="bob"))
    monkeypatch.setattr(verb_tool_mod, "WIRE_READ_BYTES", 1_000)

    storage = verbs_fs.mounts()[0].storage
    assert isinstance(storage, DatabaseStorage)
    fetched_content_paths: list[str] = []

    def on_exec(_conn: Any, _cursor: Any, stmt: str, params: Any, *_args: Any) -> None:
        if "vfs_content" in stmt and "length(" not in stmt.lower():
            fetched_content_paths.extend(str(p) for p in params if isinstance(p, str))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
    try:
        async with verbs_app.lifespan(), _verbs_session(verbs_app, bob_token) as session:
            # Hidden, list-only, and directory targets contribute 0 bytes; /pub/a and /pub/b fit; /pub/c is cut.
            res = await session.call_tool(
                "read",
                {"paths": ["/hidden.txt", "/list_only.txt", "/pub", "/pub/a.txt", "/pub/b.txt", "/pub/c.txt"]},
            )
            assert res.structured_content is not None
            assert [row["path"] for row in res.structured_content["rows"]] == ["/pub/a.txt", "/pub/b.txt"]
            kinds = {e["kind"] for e in res.structured_content["errors"]}
            assert {
                "vfs.not_found",
                "vfs.permission_denied",
                "vfs.wrong_kind",
                "vfs.budget_exhausted.truncated",
            } <= kinds
            assert "/pub/c.txt" not in fetched_content_paths

            # Trashed paths are charged on the deleted side just like live paths.
            trashed = await session.call_tool("read", {"paths": ["/trash/pub/gone.txt", "/pub/a.txt", "/pub/b.txt"]})
            assert trashed.structured_content is not None
            assert [row["path"] for row in trashed.structured_content["rows"]] == [
                "/trash/pub/gone.txt",
                "/pub/a.txt",
            ]
            assert any(e["kind"] == "vfs.budget_exhausted.truncated" for e in trashed.structured_content["errors"])

            # Duplicate path amplification counts every requested occurrence toward the byte ceiling.
            dup = await session.call_tool("read", {"paths": ["/pub/a.txt"] * 5})
            assert dup.structured_content is not None
            assert len(dup.structured_content["rows"]) == 2
            assert any(e["kind"] == "vfs.budget_exhausted.truncated" for e in dup.structured_content["errors"])

            # A single oversized file still reads cleanly, and as first item in a batch cuts before the second.
            single = await session.call_tool("read", {"path": "/pub/big.txt"})
            assert single.structured_content is not None
            assert [row["path"] for row in single.structured_content["rows"]] == ["/pub/big.txt"]
            batch_big = await session.call_tool("read", {"paths": ["/pub/big.txt", "/pub/a.txt"]})
            assert batch_big.structured_content is not None
            assert [row["path"] for row in batch_big.structured_content["rows"]] == ["/pub/big.txt"]
            assert any(e["kind"] == "vfs.budget_exhausted.truncated" for e in batch_big.structured_content["errors"])

            # A batch that fits within WIRE_READ_BYTES returns every file with no truncation warning.
            within = await session.call_tool("read", {"paths": ["/pub/a.txt", "/pub/b.txt"]})
            assert within.structured_content is not None
            assert [row["path"] for row in within.structured_content["rows"]] == ["/pub/a.txt", "/pub/b.txt"]
            assert within.structured_content["errors"] == []
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)


async def test_ranged_batch_read_and_column_specific_sizing_under_wire_read_bytes(
    verbs_fs: AsyncVirtualFileSystem,
    verbs_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ranged batch reads enforce ``WIRE_READ_BYTES`` and unrequested body columns never cause false truncation."""
    assert (await verbs_fs.mkdir("/pub", authority=SYSTEM)).success
    assert (await verbs_fs.set_posture("/pub", "read", authority=SYSTEM)).success
    for name in ("a.txt", "b.txt", "c.txt"):
        assert (await verbs_fs.write(path=f"/pub/{name}", content="x" * 500, authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/pub/big.txt", content="t" * 1_500, authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/pub/big.bin", data=b"\x00" * 1_500, authority=SYSTEM)).success
    assert (await verbs_fs.write(path="/pub/tiny.bin", data=b"\x01" * 100, authority=SYSTEM)).success

    bob_token = sign(lawful_claims(sub="bob"))
    monkeypatch.setattr(verb_tool_mod, "WIRE_READ_BYTES", 1_000)
    async with verbs_app.lifespan(), _verbs_session(verbs_app, bob_token) as session:
        # Huge range length cannot bypass WIRE_READ_BYTES for text or binary batches.
        ranged_text = await session.call_tool(
            "read", {"paths": ["/pub/a.txt", "/pub/b.txt", "/pub/c.txt"], "range": [0, INT_CEILING]}
        )
        assert ranged_text.structured_content is not None
        assert [row["path"] for row in ranged_text.structured_content["rows"]] == ["/pub/a.txt", "/pub/b.txt"]
        assert any(e["kind"] == "vfs.budget_exhausted.truncated" for e in ranged_text.structured_content["errors"])

        ranged_bin = await session.call_tool(
            "read", {"paths": ["/pub/big.bin"] * 3, "columns": ["data"], "range": [0, INT_CEILING]}
        )
        assert ranged_bin.structured_content is not None
        assert len(ranged_bin.structured_content["rows"]) == 1
        assert any(e["kind"] == "vfs.budget_exhausted.truncated" for e in ranged_bin.structured_content["errors"])

        # Narrow slices totaling under WIRE_READ_BYTES all fit without truncation.
        narrow = await session.call_tool(
            "read", {"paths": ["/pub/a.txt", "/pub/b.txt", "/pub/c.txt"], "range": [0, 100]}
        )
        assert narrow.structured_content is not None
        assert [row["path"] for row in narrow.structured_content["rows"]] == ["/pub/a.txt", "/pub/b.txt", "/pub/c.txt"]
        assert narrow.structured_content["errors"] == []

        # Default read (content only) charges 0 bytes for an unrendered binary, so /pub/a.txt is not truncated.
        unrendered = await session.call_tool("read", {"paths": ["/pub/big.bin", "/pub/a.txt"]})
        assert unrendered.structured_content is not None
        assert [row["path"] for row in unrendered.structured_content["rows"]] == ["/pub/big.bin", "/pub/a.txt"]
        assert not any(e["kind"] == "vfs.budget_exhausted.truncated" for e in unrendered.structured_content["errors"])

        # Data-only read charges 0 bytes for a text file (no blob row), so /pub/tiny.bin is not truncated.
        text_then_bin = await session.call_tool(
            "read", {"paths": ["/pub/big.txt", "/pub/tiny.bin"], "columns": ["data"]}
        )
        assert text_then_bin.structured_content is not None
        assert [row["path"] for row in text_then_bin.structured_content["rows"]] == ["/pub/big.txt", "/pub/tiny.bin"]
        assert not any(
            e["kind"] == "vfs.budget_exhausted.truncated" for e in text_then_bin.structured_content["errors"]
        )

    # Direct check of Postgres convert_to prefix charge and dual-body sizing.
    row_map: Any = {"content_bytes": 2_000, "blob_bytes": 500}
    assert (
        _charged_body_bytes(
            row_map, want_content=True, want_data=False, span=ByteRange(100, 300), body_slice="convert_to"
        )
        == 400
    )
    assert _charged_body_bytes(row_map, want_content=True, want_data=True, span=None, body_slice="blob_cast") == 2_500


async def test_multi_mount_and_non_db_batch_read_shares_one_read_byte_budget() -> None:
    """Multi-mount batch reads (including 1 path per mount and custom backends) share one ``read_bytes`` ledger."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        await fs.add_mount(InMemoryStorage(), "/m2")
        assert (await fs.write(path="/a.txt", content="a" * 700, authority=SYSTEM)).success
        assert (await fs.write(path="/b.txt", content="b" * 500, authority=SYSTEM)).success
        assert (await fs.write(path="/c.txt", content="c" * 500, authority=SYSTEM)).success
        assert (await fs.write(path="/m2/d.txt", content="d" * 600, authority=SYSTEM)).success

        # 1 path per mount across 2 mounts cannot escape the shared 1,000-byte budget.
        with verb_ceilings(read_bytes=1_000):
            one_each = await fs.read(paths=["/a.txt", "/m2/d.txt"], authority=SYSTEM)
        assert [str(r.path) for r in one_each.rows] == ["/a.txt"]
        assert any(e.kind == ErrorKind.truncated for e in one_each.errors)

        # Truncation on mount 1 skips mount 2 completely without duplicating warnings.
        with verb_ceilings(read_bytes=1_000):
            skip_second = await fs.read(paths=["/b.txt", "/c.txt", "/a.txt", "/m2/d.txt"], authority=SYSTEM)
        assert [str(r.path) for r in skip_second.rows] == ["/b.txt", "/c.txt"]
        assert sum(e.kind == ErrorKind.truncated for e in skip_second.errors) == 1

        # Custom non-database backend is also bounded by the router fallback budget check.
        class _StaticRead(ReadFamilyStorage):
            async def read(self, *, path: Any = None, paths: Any = None, **_kwargs: Any) -> Rows[EntryRow]:
                targets = [path] if path is not None else list(paths or ())
                made = [
                    EntryRow(
                        path=Path(str(t)),
                        kind="file",
                        content="x" * 600 if str(t).endswith(".txt") else None,
                        data=b"\x01" * 600 if str(t).endswith(".bin") else None,
                        populated=frozenset({"path", "kind", "content", "data"}),
                    )
                    for t in targets
                ]
                return Rows[EntryRow](ops=("read",), rows=made)

        await fs.add_mount(_StaticRead(), "/custom")
        with verb_ceilings(read_bytes=1_000):
            custom_fit = await fs.read(paths=["/custom/one.txt", "/custom/two.bin"], authority=SYSTEM)
        assert [str(r.path) for r in custom_fit.rows] == ["/custom/one.txt"]
        assert any(e.kind == ErrorKind.truncated for e in custom_fit.errors)

        with verb_ceilings(read_bytes=2_000):
            custom_all = await fs.read(paths=["/custom/one.txt", "/custom/two.bin"], authority=SYSTEM)
        assert [str(r.path) for r in custom_all.rows] == ["/custom/one.txt", "/custom/two.bin"]
        assert custom_all.errors == []
    finally:
        await fs.close()


async def test_grep_content_edit_expansion_and_omitted_versions_limit_respect_wire_ceilings() -> None:
    """``grep(..., columns={'content'})``, ``edit`` expansion bombs, and omitted ``versions`` limit obey ceilings."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        for i in range(4):
            assert (await fs.write(path=f"/doc{i}.txt", content="match " + ("x" * 500), authority=SYSTEM)).success
        assert (await fs.write(path="/bomb.txt", content="aaaaaaaa", authority=SYSTEM)).success
        for v in range(5):
            assert (await fs.write(path="/hist.txt", content=f"v{v}", authority=SYSTEM)).success

        # Grep carrying full file content stops at read_bytes with a truncation warning.
        with verb_ceilings(read_bytes=1_000):
            grepped = await fs.grep("match", columns=frozenset({"content"}), allow_scan=True, authority=SYSTEM)
        assert len(grepped.rows) == 1
        assert any(e.kind == ErrorKind.truncated for e in grepped.errors)

        # Sequential replace_all doubling and single-edit growth past edit_bytes are refused before allocation.
        with verb_ceilings(edit_bytes=64):
            bomb = await fs.edit(
                "/bomb.txt",
                edits=[EditOperation(old="a", new="a" * 20, replace_all=True)],
                authority=SYSTEM,
            )
            single_over = await fs.edit("/bomb.txt", old="aaaaaaaa", new="b" * 80, authority=SYSTEM)
        assert bomb.success is False and bomb.errors[0].kind == ErrorKind.invalid
        assert single_over.success is False and single_over.errors[0].kind == ErrorKind.invalid

        # Direct storage.read batch also enforces read_bytes when called outside the router's ReadBudget.
        with verb_ceilings(read_bytes=700):
            direct = await storage.read(paths=[Path("/doc0.txt"), Path("/doc1.txt")], authority=SYSTEM)
        assert [str(r.path) for r in direct.rows] == ["/doc0.txt"]
        assert any(e.kind == ErrorKind.truncated for e in direct.errors)

        # Omitting limit on versions still obeys versions_limit when tighter than the default page size.
        with verb_ceilings(versions_limit=2):
            hist = await fs.versions(path="/hist.txt", authority=SYSTEM)
        assert hist.success is True
        assert len(hist.rows) == 2
        assert Path("/hist.txt") in hist.next_versions

        # A StaleSnapshot integrity redrive must not double-charge the shared ReadBudget or swallow the error.
        assert (await fs.write(path="/ok.txt", content="a" * 500, authority=SYSTEM)).success
        assert (await fs.write(path="/corrupt.txt", content="b" * 500, authority=SYSTEM)).success
        await plant_rewrite(storage, "/corrupt.txt", "z" * 500)
        with verb_ceilings(read_bytes=1_000):
            checked = await fs.read(paths=["/ok.txt", "/corrupt.txt"], authority=SYSTEM)
        assert checked.success is False
        assert [str(r.path) for r in checked.rows] == ["/ok.txt"]
        assert any(e.kind == ErrorKind.integrity and str(e.path) == "/corrupt.txt" for e in checked.errors)
        assert not any(e.kind == ErrorKind.truncated for e in checked.errors)
    finally:
        await fs.close()


async def test_cross_mount_copy_succeeds_under_wire_read_bytes_ceiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cross-mount batch copy stays reliable under ``wire_ceilings()`` and still reports real drift as conflict."""
    src_storage = InMemoryStorage()
    dst_storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=src_storage)
    try:
        await fs.add_mount(dst_storage, "/dst")
        assert (await fs.write(path="/a.txt", content="a" * 3_000, authority=SYSTEM)).success
        assert (await fs.write(path="/b.txt", content="b" * 3_000, authority=SYSTEM)).success
        assert (await fs.write(path="/c.txt", content="c" * 1_500, authority=SYSTEM)).success
        assert (await fs.write(path="/d.txt", content="d" * 1_500, authority=SYSTEM)).success

        # Combined page bytes (6,000) exceed WIRE_READ_BYTES (4,000) but stay below TRANSFER_PAGE_BYTES (8 MiB):
        # _pages slices at the wire ceiling and internal_read() exempts page fetches from read_bytes truncation.
        monkeypatch.setattr(verb_tool_mod, "WIRE_READ_BYTES", 4_000)
        with wire_ceilings():
            copied = await fs.copy(
                copies=[
                    TwoPathOperation(src="/a.txt", dest="/dst/a.txt"),
                    TwoPathOperation(src="/b.txt", dest="/dst/b.txt"),
                ],
                authority=SYSTEM,
            )
        assert copied.success is True
        assert copied.failures == []
        assert [e.kind for e in copied.errors] == [ErrorKind.cross_mount]
        read_back = await fs.read(paths=["/dst/a.txt", "/dst/b.txt"], authority=SYSTEM)
        assert [row.content for row in read_back.rows] == ["a" * 3_000, "b" * 3_000]

        # Even if a second file in one page grows past read_bytes between sizing and body read,
        # internal_read() prevents silent wire truncation so drift surfaces as conflict, not bogus not_found.
        orig_read = src_storage.read
        grew = False

        async def grow_after_sizing(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
            nonlocal grew
            res = await orig_read(*args, **kwargs)
            cols = kwargs.get("columns")
            if not grew and cols is not None and "content" not in cols:
                grew = True
                assert (await fs.write(path="/d.txt", content="D" * 3_500, authority=SYSTEM)).success
            return res

        monkeypatch.setattr(src_storage, "read", grow_after_sizing)
        with wire_ceilings():
            drifted = await fs.copy(
                copies=[
                    TwoPathOperation(src="/c.txt", dest="/dst/c.txt"),
                    TwoPathOperation(src="/d.txt", dest="/dst/d.txt"),
                ],
                authority=SYSTEM,
            )
        assert drifted.success is False
        assert any(e.kind == ErrorKind.conflict and str(e.path) == "/d.txt" for e in drifted.errors)
        assert not any(e.kind == ErrorKind.not_found for e in drifted.errors)
    finally:
        await fs.close()


async def test_multi_mount_and_non_db_grep_content_shares_one_read_byte_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``grep(..., columns={'content'})`` enforces ``read_bytes`` cumulatively across mounts and custom storages."""
    root_storage = InMemoryStorage()
    m2_storage = InMemoryStorage()
    m3_storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root_storage)
    try:
        await fs.add_mount(m2_storage, "/m2")
        await fs.add_mount(m3_storage, "/m3")
        assert (await fs.write(path="/a.txt", content="needle " + ("a" * 600), authority=SYSTEM)).success
        assert (await fs.write(path="/a2.txt", content="needle " + ("z" * 600), authority=SYSTEM)).success
        assert (await fs.write(path="/m2/b.txt", content="needle " + ("b" * 600), authority=SYSTEM)).success
        assert (await fs.write(path="/m3/c.txt", content="needle " + ("c" * 600), authority=SYSTEM)).success

        # Direct storage.grep enforces ambient read_bytes when called outside AsyncVirtualFileSystem.
        with verb_ceilings(read_bytes=700):
            direct = await root_storage.grep(
                pattern="needle", columns=frozenset({"content"}), allow_scan=True, authority=SYSTEM
            )
        assert [str(r.path) for r in direct.rows] == ["/a.txt"]
        assert any(e.kind == ErrorKind.truncated for e in direct.errors)

        # Across three mounts, mount 1 spends 607 bytes, mount 2 hits the 1,000-byte ceiling, and mount 3 is skipped.
        assert (await fs.delete(path="/a2.txt", authority=SYSTEM)).success
        m3_calls = _spy_kwargs(monkeypatch, m3_storage, "grep")
        with verb_ceilings(read_bytes=1_000):
            across = await fs.grep(
                "needle", columns=frozenset({"content"}), globs_not=NO_TOOLS, allow_scan=True, authority=SYSTEM
            )
        assert [str(r.path) for r in across.rows] == ["/a.txt"]
        assert sum(e.kind == ErrorKind.truncated for e in across.errors) == 1
        assert m3_calls == []

        # Custom non-database backend is also bounded by the router fallback grep budget check.
        class _StaticGrep(RecorderStorage):
            async def grep(self, *_args: Any, **_kwargs: Any) -> Rows[GrepHit]:
                line = GrepLine(number=1, start=0, end=6, content="needle")
                rows = [
                    GrepHit(
                        path=Path("/one.txt"),
                        kind="file",
                        content="needle " + ("x" * 600),
                        lines=(line,),
                        populated=frozenset({"path", "kind", "content", "lines"}),
                    ),
                    GrepHit(
                        path=Path("/two.txt"),
                        kind="file",
                        content="needle " + ("y" * 600),
                        lines=(line,),
                        populated=frozenset({"path", "kind", "content", "lines"}),
                    ),
                ]
                return Rows[GrepHit](ops=("grep",), rows=rows)

        await fs.add_mount(_StaticGrep(), "/custom")
        with verb_ceilings(read_bytes=1_000):
            custom_cut = await fs.grep("needle", paths=["/custom"], columns=frozenset({"content"}), authority=SYSTEM)
        assert [str(r.path) for r in custom_cut.rows] == ["/custom/one.txt"]
        assert any(e.kind == ErrorKind.truncated for e in custom_cut.errors)

        with verb_ceilings(read_bytes=2_000):
            custom_all = await fs.grep("needle", paths=["/custom"], columns=frozenset({"content"}), authority=SYSTEM)
        assert [str(r.path) for r in custom_all.rows] == ["/custom/one.txt", "/custom/two.txt"]
        assert custom_all.errors == []
    finally:
        await fs.close()


@pytest.mark.parametrize("name", ["survey_async", "survey_plain"])
async def test_a_tools_own_calls_carry_no_reply_ceiling_and_its_reply_is_still_cut(
    name: str, verbs_fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: hand a tool the ceilings of the door that ran it, or lift them for the reply as well."""
    for module in (verb_tool_mod, line_tool_mod):
        monkeypatch.setattr(module, "WIRE_LIST_ROWS", 2)
    monkeypatch.setattr(verb_tool_mod, "WIRE_READ_BYTES", 10)
    monkeypatch.setattr(verb_tool_mod, "WIRE_SEARCH_LIMIT", 2)
    paths = [f"/three/{index}.md" for index in range(3)]
    asked: dict[str, dict[str, Any]] = {
        "read": {"paths": paths},
        "ls": {"paths": ["/three"]},
        "glob": {"pattern": "/three/*.md", "max_count": 3},
        "search": {"query": "lantern", "limit": 3, "paths": ["/three"]},
    }

    def told(verb: str, answer: Any) -> list[Any]:
        return [verb, answer.success, len(answer.rows), [error.message for error in answer.errors]]

    @tool
    async def survey_async(ctx: AsyncToolContext) -> str:
        """Count what each verb answers, then print more than a reply holds."""
        counts = [told(verb, await getattr(ctx, verb)(**given)) for verb, given in asked.items()]
        return json.dumps(counts) + "\n" + "x" * 5_000

    @tool
    def survey_plain(ctx: ToolContext) -> str:
        """Count what each verb answers, then print more than a reply holds."""
        counts = [told(verb, getattr(ctx, verb)(**given)) for verb, given in asked.items()]
        return json.dumps(counts) + "\n" + "x" * 5_000

    verbs_fs.add_tool(survey_async)
    verbs_fs.add_tool(survey_plain)
    for path in paths:
        written = await verbs_fs.write(path=path, content="lantern " * 4, parents=True, authority=SYSTEM)
        assert written.success, written.errors
    caller = Authority.of(Principal("member-7"))
    whole = [["read", True, 3, []], ["ls", True, 3, []], ["glob", True, 3, []], ["search", True, 3, []]]

    called = verb_tool_mod.VerbCall.parse("exec", {"path": f"/bin/{name}"}, authority=caller)
    assert isinstance(called, verb_tool_mod.VerbCall)
    ran = await called.run(verbs_fs)
    assert isinstance(ran, Run)
    budgets = WireBudgets(text=1_000)
    replies = [
        called.reply(ran, revision="2025-06-18", budgets=budgets),
        await call_cli(verbs_fs, {"line": name}, authority=caller, revision="2025-06-18", budgets=budgets),
    ]
    for reply in replies:
        [block] = reply.content
        assert isinstance(block, mcp_types.TextContent)
        assert json.loads(block.text.splitlines()[0]) == whole
        assert len(block.text) <= budgets.text

    # The same read as a call of the endpoint is held to the ceiling the tool's was not.
    read = verb_tool_mod.VerbCall.parse("read", {"paths": paths}, authority=caller)
    assert isinstance(read, verb_tool_mod.VerbCall)
    held = await read.run(verbs_fs)
    assert isinstance(held, Rows)
    assert (len(held.rows), [error.kind for error in held.errors]) == (1, [ErrorKind.truncated])
