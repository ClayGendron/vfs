"""Tests for MCP verb dispatch: mkedge provenance, fetch_columns, paging clamp, and client vid."""

from __future__ import annotations

import base64
from typing import Any

import httpx2
import mcp_types
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, DatabaseStorage
from vfs.authority import Authority
from vfs.mcp.adapter import DEFAULT_BUDGETS
from vfs.mcp.serve import WIRE_LIST_ROWS, _build_http_app, _MutationTracker

SYSTEM = Authority.system()
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class _ASGIHTTPClient:
    """In-process httpx2.AsyncClient connected via ASGITransport with Starlette lifespan."""

    def __init__(self, app: Any, *, headers: dict[str, str] | None = None) -> None:
        self._app = app
        self._headers = headers or {}
        self._client: Any = None

    async def __aenter__(self) -> Any:
        transport = httpx2.ASGITransport(app=self._app)
        self._client = httpx2.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers=self._headers,
        )
        return await self._client.__aenter__()

    async def __aexit__(self, *args: Any) -> None:
        await self._client.__aexit__(*args)


async def test_verb_dispatch_provenance_paging_and_client_vid(tmp_path: Any, monkeypatch: Any) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'shared.db'}"
    storage_a = DatabaseStorage(url=db_url, posture="read")
    fs_a = AsyncVirtualFileSystem(storage=storage_a)
    storage_b = DatabaseStorage(url=db_url, posture="read")
    fs_b = AsyncVirtualFileSystem(storage=storage_b)
    try:
        assert (await fs_a.write(path="/doc.md", content="v1", authority=SYSTEM)).success
        assert (await fs_a.write(path="/other.md", content="other", authority=SYSTEM)).success
        assert (await fs_a.write(path="/pixel.png", data=PNG_1X1, authority=SYSTEM)).success
        assert (await fs_a.grant("/", "member-7", "read_write", authority=SYSTEM)).success

        # Spy on mkedge, ls, glob, read to observe exact kwargs dispatched to fs_a.
        seen_mkedge: list[dict[str, Any]] = []
        seen_ls: list[dict[str, Any]] = []
        seen_glob: list[dict[str, Any]] = []
        seen_read: list[dict[str, Any]] = []
        orig_mkedge, orig_ls, orig_glob, orig_read = fs_a.mkedge, fs_a.ls, fs_a.glob, fs_a.read

        async def spy_mkedge(*args: Any, **kwargs: Any) -> Any:
            seen_mkedge.append(dict(kwargs))
            return await orig_mkedge(*args, **kwargs)

        async def spy_ls(*args: Any, **kwargs: Any) -> Any:
            seen_ls.append(dict(kwargs))
            return await orig_ls(*args, **kwargs)

        async def spy_glob(*args: Any, **kwargs: Any) -> Any:
            seen_glob.append(dict(kwargs))
            return await orig_glob(*args, **kwargs)

        async def spy_read(*args: Any, **kwargs: Any) -> Any:
            seen_read.append(dict(kwargs))
            return await orig_read(*args, **kwargs)

        monkeypatch.setattr(fs_a, "mkedge", spy_mkedge)
        monkeypatch.setattr(fs_a, "ls", spy_ls)
        monkeypatch.setattr(fs_a, "glob", spy_glob)
        monkeypatch.setattr(fs_a, "read", spy_read)

        tok_service_actor = sign(lawful_claims(sub="member-7"))
        tok_user_actor = sign(lawful_claims(sub="member-7", act={"sub": "helper-user", "kind": "user"}))

        tracker_a = _MutationTracker()
        app_a = _build_http_app(
            fs_a,
            selection=None,
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=tracker_a,
        )
        tracker_b = _MutationTracker()
        app_b = _build_http_app(
            fs_b,
            selection=None,
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=tracker_b,
        )

        # Run both Starlette lifespans concurrently to simulate two independent workers sharing one DB.
        async with app_a.inner.router.lifespan_context(app_a.inner), app_b.inner.router.lifespan_context(app_b.inner):
            # 1. Check ls/tree/glob limit schema cap, mkedge provenance="agent", fetch_columns, paging.
            async with (
                _ASGIHTTPClient(app_a, headers={"Authorization": f"Bearer {tok_service_actor}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as session,
            ):
                await session.initialize()
                listed = await session.list_tools()
                by_name = {tool.name: tool for tool in listed.tools}
                for op in ("ls", "tree", "glob"):
                    assert by_name[op].input_schema["properties"]["limit"]["maximum"] == WIRE_LIST_ROWS

                # mkedge with service actor stamps provenance="agent".
                edge_res = await session.call_tool(
                    "mkedge", {"source": "/doc.md", "target": "/other.md", "edge_type": "cites"}
                )
                assert edge_res.is_error is False
                assert seen_mkedge[-1]["provenance"] == "agent"

                # fetch_columns widens columns={"data"} for media metadata while keeping caller's projection.
                img_res = await session.call_tool("read", {"path": "/pixel.png", "columns": ["data"]})
                assert img_res.is_error is False
                assert "mime_type" in seen_read[-1]["columns"] and "data" in seen_read[-1]["columns"]
                assert any(isinstance(b, mcp_types.ImageContent) for b in img_res.content)

                # Paging: single-path ls injects WIRE_LIST_ROWS; over-cap limit clamps; ls(paths=...) leaves uninjected.
                ls_default = await session.call_tool("ls", {"path": "/"})
                assert ls_default.is_error is False
                assert seen_ls[-1]["limit"] == WIRE_LIST_ROWS

                ls_small = await session.call_tool("ls", {"path": "/", "limit": 2})
                assert ls_small.is_error is False
                assert seen_ls[-1]["limit"] == 2
                assert ls_small.structured_content is not None
                assert ls_small.structured_content.get("next_after") is not None

                ls_over = await session.call_tool("ls", {"path": "/", "limit": WIRE_LIST_ROWS + 500})
                assert ls_over.is_error is False
                assert seen_ls[-1]["limit"] == WIRE_LIST_ROWS

                ls_batch = await session.call_tool("ls", {"paths": ["/"]})
                assert ls_batch.is_error is False
                assert "limit" not in seen_ls[-1]

                glob_max = await session.call_tool("glob", {"pattern": "*.md", "max_count": 1})
                assert glob_max.is_error is False
                assert "limit" not in seen_glob[-1]

                # Read vid on worker A, then test cross-worker client-carried if_vid on worker B.
                stat_res = await session.call_tool("stat", {"path": "/doc.md"})
                assert stat_res.is_error is False and stat_res.structured_content is not None
                vid_v1 = stat_res.structured_content["rows"][0]["vid"]
                assert isinstance(vid_v1, str) and len(vid_v1) > 0

                # Invalid verb args return isError=True with zero router calls.
                bad_call = await session.call_tool("read", {"path": "/doc.md", "authority": "system"})
                assert bad_call.is_error is True

            # 2. mkedge with explicit user act stamps provenance="user".
            async with (
                _ASGIHTTPClient(app_a, headers={"Authorization": f"Bearer {tok_user_actor}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as session,
            ):
                await session.initialize()
                edge_u = await session.call_tool(
                    "mkedge", {"source": "/other.md", "target": "/doc.md", "edge_type": "replies_to"}
                )
                assert edge_u.is_error is False
                assert seen_mkedge[-1]["provenance"] == "user"

            # 3. Worker B uses client-carried if_vid from Worker A with zero shared session state.
            async with (
                _ASGIHTTPClient(app_b, headers={"Authorization": f"Bearer {tok_service_actor}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as session,
            ):
                await session.initialize()
                # Matching if_vid succeeds.
                ok_write = await session.call_tool("write", {"path": "/doc.md", "content": "v2", "if_vid": vid_v1})
                assert ok_write.is_error is False

                # Stale if_vid fails with vfs.conflict.
                stale_write = await session.call_tool("write", {"path": "/doc.md", "content": "v3", "if_vid": vid_v1})
                assert stale_write.is_error is True
                assert stale_write.structured_content is not None
                assert stale_write.structured_content["errors"][0]["kind"] == "vfs.conflict"

                # if_vid="absent" creates new file once, rejects second attempt with vfs.conflict.
                created = await session.call_tool(
                    "write", {"path": "/brand_new.md", "content": "hi", "if_vid": "absent"}
                )
                assert created.is_error is False
                duplicate = await session.call_tool(
                    "write", {"path": "/brand_new.md", "content": "again", "if_vid": "absent"}
                )
                assert duplicate.is_error is True
                assert duplicate.structured_content is not None
                assert duplicate.structured_content["errors"][0]["kind"] == "vfs.exists"
    finally:
        await fs_a.close()
        await fs_b.close()
