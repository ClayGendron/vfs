"""Tests for MCP verb dispatch: mkedge provenance, fetch_columns, paging clamp, and client vid."""

from __future__ import annotations

import base64
import contextlib
from typing import TYPE_CHECKING, Any

import mcp_types
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tests.mcp.conftest import SYSTEM, mcp_http_client
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, DatabaseStorage, InMemoryStorage
from vfs.mcp import HttpTransport, http_app
from vfs.mcp.serve import WIRE_LIST_ROWS

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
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
async def _verbs_session(app: Any, token: str) -> AsyncIterator[ClientSession]:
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
        for _ in range(10):  # pragma: no branch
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
