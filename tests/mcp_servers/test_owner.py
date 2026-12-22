"""Owner task, concurrency places, child processes, HTTP reconnect, break detection, and frame bounds."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import stat as os_stat
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any

import httpx2
import mcp.types as types
import pytest
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel

from mcp import Client
from tests.support.mcp_http import RESOURCE_URI, RecordingServer, error, json_reply, ok
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.deadline import Deadline
from vfs.mcp_servers import call as call_module
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.reply import UnknownReplyBlock
from vfs.mcp_servers.snapshot import MCP_IN_FLIGHT, resource_id_of
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Callable


_PRODUCTION_PAGE = FsPath(__file__).resolve().parents[2] / "documentation" / "how-to" / "take-vfs-to-production.md"

_CHILD_ENV_SCRIPT = """
import json, os, sys
from mcp import types
from mcp.server.lowlevel.server import Server
from mcp.server.stdio import stdio_server
import asyncio

async def on_list_resources(ctx, params):
    return types.ListResourcesResult(
        resources=[
            types.Resource(uri="child://env", name="env", mime_type="application/json"),
            types.Resource(uri="child://pid", name="pid", mime_type="text/plain"),
        ]
    )

async def on_read_resource(ctx, params):
    uri = str(params.uri)
    if uri == "child://env":
        body = json.dumps(sorted(os.environ))
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=uri, mime_type="application/json", text=body)]
        )
    if uri == "child://pid":
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text=str(os.getpid()))]
        )
    raise ValueError(uri)

srv = Server("child", on_list_resources=on_list_resources, on_read_resource=on_read_resource)

async def main():
    async with stdio_server() as (r, w):
        await srv.run(r, w, srv.create_initialization_options())

asyncio.run(main())
"""


def _patch_server(monkeypatch: pytest.MonkeyPatch, factory: Callable[[Any], Server[Any]]) -> None:
    @asynccontextmanager
    async def _open(target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(factory(target), cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)


def _json_rpc_response(req_id: Any, result: dict[str, Any]) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result}).encode("utf-8")


def _build_mock_http_transport(
    *,
    session_id: str | None = "sess-1",
    fail_session_on_read: list[bool] | None = None,
    oversized_sse_bytes: int | None = None,
    post_log: list[tuple[str, str | None, int]] | None = None,
    server_error_code: int | None = None,
) -> httpx2.AsyncBaseTransport:
    """In-process Streamable HTTP MCP transport speaking 2025-06-18 JSON-RPC."""

    class _MockHttpTransport(httpx2.AsyncBaseTransport):
        def __init__(self) -> None:
            self.active_session = session_id

        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "GET":
                return httpx2.Response(405, request=request)
            if request.method == "DELETE":
                return httpx2.Response(204, request=request)
            body = json.loads(request.content.decode("utf-8"))
            method = body.get("method", "")
            req_id = body.get("id")
            hdr_session = request.headers.get("mcp-session-id")

            if method == "server/discover":
                err = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}}
                if post_log is not None:
                    post_log.append((method, hdr_session, 200))
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=json.dumps(err).encode(),
                    request=request,
                )

            if method == "initialize":
                headers = {"content-type": "application/json"}
                if self.active_session is not None:
                    headers["mcp-session-id"] = self.active_session
                payload = _json_rpc_response(
                    req_id,
                    {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"resources": {}, "tools": {}},
                        "serverInfo": {"name": "mock-http", "version": "1.0"},
                    },
                )
                if post_log is not None:
                    post_log.append((method, hdr_session, 200))
                return httpx2.Response(200, headers=headers, content=payload, request=request)

            if method == "notifications/initialized":
                if post_log is not None:
                    post_log.append((method, hdr_session, 202))
                return httpx2.Response(202, request=request)

            if method == "tools/list":
                payload = _json_rpc_response(
                    req_id,
                    {"tools": [{"name": "ping", "inputSchema": {"type": "object"}}]},
                )
                if post_log is not None:
                    post_log.append((method, hdr_session, 200))
                return httpx2.Response(
                    200, headers={"content-type": "application/json"}, content=payload, request=request
                )

            if method == "resources/list":
                payload = _json_rpc_response(
                    req_id,
                    {"resources": [{"uri": "http://mock/doc", "name": "doc", "mimeType": "text/plain"}]},
                )
                if post_log is not None:
                    post_log.append((method, hdr_session, 200))
                return httpx2.Response(
                    200, headers={"content-type": "application/json"}, content=payload, request=request
                )

            if method == "resources/templates/list":
                payload = _json_rpc_response(req_id, {"resourceTemplates": []})
                if post_log is not None:
                    post_log.append((method, hdr_session, 200))
                return httpx2.Response(
                    200, headers={"content-type": "application/json"}, content=payload, request=request
                )

            if method == "resources/read":
                if fail_session_on_read and fail_session_on_read[0]:
                    fail_session_on_read[0] = False
                    if post_log is not None:
                        post_log.append((method, hdr_session, 404))
                    return httpx2.Response(404, request=request)
                if server_error_code is not None:
                    err = {"jsonrpc": "2.0", "id": req_id, "error": {"code": server_error_code, "message": "boom"}}
                    if post_log is not None:
                        post_log.append((method, hdr_session, 200))
                    return httpx2.Response(
                        200,
                        headers={"content-type": "application/json"},
                        content=json.dumps(err).encode(),
                        request=request,
                    )
                if oversized_sse_bytes is not None:
                    sse_payload = (
                        b"event: message\ndata: "
                        + json.dumps(
                            {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "result": {
                                    "contents": [
                                        {
                                            "uri": "http://mock/doc",
                                            "mimeType": "text/plain",
                                            "text": "x" * oversized_sse_bytes,
                                        }
                                    ]
                                },
                            }
                        ).encode("utf-8")
                        + b"\n\n"
                    )

                    class _SseStream(httpx2.AsyncByteStream):
                        async def __aiter__(self) -> AsyncIterator[bytes]:
                            yield sse_payload

                    if post_log is not None:
                        post_log.append((method, hdr_session, 200))
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_SseStream(),
                        request=request,
                    )

                payload = _json_rpc_response(
                    req_id,
                    {"contents": [{"uri": "http://mock/doc", "mimeType": "text/plain", "text": "hello-http"}]},
                )
                if post_log is not None:
                    post_log.append((method, hdr_session, 200))
                return httpx2.Response(
                    200, headers={"content-type": "application/json"}, content=payload, request=request
                )

            return httpx2.Response(404, request=request)

    return _MockHttpTransport()


def test_an_unsent_outcome_is_neither_claimed_nor_settled() -> None:
    outcome = owner_module.CallOutcome.unsent(ErrorKind.timeout, 124, "the call was not sent")
    assert outcome == owner_module.CallOutcome(
        error_kind=ErrorKind.timeout,
        exit_code=124,
        detail="the call was not sent",
        settled=False,
        claim_committed=False,
    )


async def test_the_client_is_entered_and_left_in_one_task(monkeypatch: pytest.MonkeyPatch) -> None:
    enter_tasks: list[asyncio.Task[Any] | None] = []
    exit_tasks: list[asyncio.Task[Any] | None] = []

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="ping", input_schema={"type": "object"})])

    @asynccontextmanager
    async def _recording_open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        enter_tasks.append(asyncio.current_task())
        async with Client(Server("t", on_list_tools=on_list_tools), cache=None, input_required_max_rounds=0) as client:
            try:
                yield client
            finally:
                exit_tasks.append(asyncio.current_task())

    monkeypatch.setattr(owner_module, "open_mcp_client", _recording_open)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("maps", "https://maps.example/mcp")
    assert (await fs.ls("/mcp/maps/tools", authority=Authority.system())).paths == ("/mcp/maps/tools/ping",)
    await fs.remove_mcp("maps")
    await fs.close()

    assert len(enter_tasks) == 1 and len(exit_tasks) == 1
    assert enter_tasks[0] is not None
    assert enter_tasks[0] is exit_tasks[0]
    assert enter_tasks[0] is not asyncio.current_task()


async def test_a_cancelled_read_cancels_its_request_and_drops_a_late_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()
    calls = 0

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://doc", name="doc")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="second")]
        )

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://doc')}"
        first = asyncio.create_task(fs.read(res_path, authority=Authority.system()))
        await started.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        await asyncio.wait_for(cancelled.wait(), timeout=2.0)

        # Connection remains usable after a cancelled request.
        second = await fs.read(res_path, authority=Authority.system())
        assert second.success and second.one().content == "second"
        assert calls == 2
    finally:
        await fs.close()


async def test_the_seventeenth_read_waits_for_a_place(monkeypatch: pytest.MonkeyPatch) -> None:
    gates: list[asyncio.Event] = [asyncio.Event() for _ in range(MCP_IN_FLIGHT + 2)]
    entered_count = 0
    all_sixteen = asyncio.Event()
    seventeenth_entered = asyncio.Event()

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://item", name="item")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        nonlocal entered_count
        idx = entered_count
        entered_count += 1
        if entered_count == MCP_IN_FLIGHT:
            all_sixteen.set()
        if entered_count == MCP_IN_FLIGHT + 1:
            seventeenth_entered.set()
        await gates[idx].wait()
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text=f"v{idx}")]
        )

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        alice = Authority.of(Principal("alice"))
        # Warm up the shell host so the timed line below enters read_resource under its deadline.
        assert (await fs.cli("true", authority=alice)).success
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://item')}"
        sixteen = [asyncio.create_task(fs.read(res_path, authority=Authority.system())) for _ in range(MCP_IN_FLIGHT)]
        await asyncio.wait_for(all_sixteen.wait(), timeout=2.0)

        # A seventeenth read whose enclosing line deadline passes while waiting answers vfs.timeout.
        timed_line = await fs.cli(f"cat {res_path}", limits={"deadline_ms": 120}, authority=alice)
        assert not timed_line.success and any(err.kind is ErrorKind.timeout for err in timed_line.errors)
        assert entered_count == MCP_IN_FLIGHT

        # Another seventeenth read waits until one of the sixteen finishes and frees a place.
        seventeenth = asyncio.create_task(fs.read(res_path, authority=Authority.system()))
        await asyncio.sleep(0)
        assert not seventeenth_entered.is_set()
        gates[0].set()
        await asyncio.wait_for(seventeenth_entered.wait(), timeout=2.0)
        for gate in gates[1:]:
            gate.set()
        answers = await asyncio.gather(*sixteen, seventeenth)
        assert all(ans.success for ans in answers)
    finally:
        await fs.close()


@pytest.mark.slow
async def test_a_child_holds_no_variable_of_the_host(tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch) -> None:
    secret_key = "VFS_TEST_PARENT_ONLY_SECRET_11"
    monkeypatch.setenv(secret_key, "do-not-leak")
    script = tmp_path / "child_server.py"
    script.write_text(_CHILD_ENV_SCRIPT)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("child", [sys.executable, str(script)])
        env_path = f"/mcp/child/resources/{resource_id_of('child://env')}"
        ans = await fs.read(env_path, authority=Authority.system())
        assert ans.success
        env_keys = json.loads(ans.one().content or "[]")
        assert secret_key not in env_keys
        allowed = {"HOME", "LC_CTYPE", "LOGNAME", "PATH", "SHELL", "TERM", "USER"}
        assert set(env_keys) <= allowed | {k for k in env_keys if k.startswith("PYTHON")}
    finally:
        await fs.close()


@pytest.mark.slow
async def test_a_killed_child_is_started_again_by_a_read_and_not_before(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    script = tmp_path / "child_server.py"
    script.write_text(_CHILD_ENV_SCRIPT)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("child", [sys.executable, str(script)])
        pid_path = f"/mcp/child/resources/{resource_id_of('child://pid')}"
        first_pid = int((await fs.read(pid_path, authority=Authority.system())).one().content or "0")
        assert first_pid > 0

        # Kill the child; next read detects the break and returns backend_unavailable.
        os.kill(first_pid, 9)
        broken = await fs.read(pid_path, authority=Authority.system())
        assert not broken.success and broken.errors[0].kind is ErrorKind.backend_unavailable

        # No background restart happened without a read; reading again once eligible restarts it.
        now[0] += 1.0
        restarted = await fs.read(pid_path, authority=Authority.system())
        assert restarted.success
        second_pid = int(restarted.one().content or "0")
        assert second_pid > 0 and second_pid != first_pid
    finally:
        await fs.close()


async def test_a_notice_and_a_request_from_a_server_change_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    list_calls = 0

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal list_calls
        list_calls += 1
        return types.ListToolsResult(tools=[types.Tool(name="ping", input_schema={"type": "object"})])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://poke", name="poke")])

    server_refused_sampling = False

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        nonlocal server_refused_sampling
        await ctx.session.send_tool_list_changed()
        try:
            await ctx.session.list_roots()
        except Exception:
            server_refused_sampling = True
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="ok")]
        )

    srv = Server(
        "noisy",
        on_list_tools=on_list_tools,
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
    )
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("noisy", "https://noisy.example/mcp", list_floor_ms=60_000)
        assert list_calls == 1
        res_path = f"/mcp/noisy/resources/{resource_id_of('maps://poke')}"
        ans = await fs.read(res_path, authority=Authority.system())
        assert ans.success and ans.one().content == "ok"
        assert server_refused_sampling is True
        await asyncio.sleep(0)
        # List-changed notification triggered no walk.
        assert list_calls == 1
    finally:
        await fs.close()


async def test_a_read_outside_a_line_ends_at_its_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://hang", name="hang")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        await asyncio.Event().wait()
        return types.ReadResourceResult(contents=[])  # pragma: no cover

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 60})
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://hang')}"
        ans = await fs.read(res_path, authority=Authority.system())
        assert not ans.success and ans.errors[0].kind is ErrorKind.timeout
    finally:
        await fs.close()


async def test_a_walk_takes_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    read_started = asyncio.Event()
    release_read = asyncio.Event()
    walk_count = 0
    second_walk_done = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal walk_count
        walk_count += 1
        if walk_count == 2:
            second_walk_done.set()
        return types.ListToolsResult(tools=[types.Tool(name=f"t{walk_count}", input_schema={"type": "object"})])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://hold", name="hold")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        read_started.set()
        await release_read.wait()
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="done")]
        )

    srv = Server(
        "maps",
        on_list_tools=on_list_tools,
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
    )
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=10_000, in_flight=1)
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://hold')}"
        # Hold the single in_flight place.
        held = asyncio.create_task(fs.read(res_path, authority=Authority.system()))
        await read_started.wait()
        # Advance past the floor and trigger a walk while all in_flight places are full.
        now[0] += 15.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        await asyncio.wait_for(second_walk_done.wait(), timeout=2.0)
        assert walk_count == 2
        release_read.set()
        assert (await held).success
    finally:
        await fs.close()


async def test_what_breaks_a_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Server error reply other than -32000 leaves the connection whole.
    transport_err = _build_mock_http_transport(server_error_code=-32603)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: transport_err)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("whole", "http://mock.example/mcp")
        res_path = f"/mcp/whole/resources/{resource_id_of('http://mock/doc')}"
        refused = await fs.read(res_path, authority=Authority.system())
        assert not refused.success and refused.errors[0].kind is ErrorKind.backend_unavailable
        assert "the server refused the read" in refused.errors[0].message
        assert fs._mcp.servers["whole"].is_connected is True
    finally:
        await fs.close()

    # 2. HTTP 404 on a session-carrying POST breaks the connection.
    fail_once = [True]
    transport_404 = _build_mock_http_transport(session_id="sess-404", fail_session_on_read=fail_once)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: transport_404)
    fs2 = AsyncVirtualFileSystem()
    try:
        await fs2.add_mcp("sess", "http://mock.example/mcp")
        res_path = f"/mcp/sess/resources/{resource_id_of('http://mock/doc')}"
        broken = await fs2.read(res_path, authority=Authority.system())
        assert not broken.success and broken.errors[0].kind is ErrorKind.backend_unavailable
        assert fs2._mcp.servers["sess"].is_connected is False
    finally:
        await fs2.close()

    # 3. MCPError -32000 breaks the connection.
    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://drop", name="drop")])

    async def on_read_drop(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        raise MCPError(code=-32000, message="Connection closed")

    srv_drop = Server("drop", on_list_resources=on_list_resources, on_read_resource=on_read_drop)
    _patch_server(monkeypatch, lambda _t: srv_drop)
    fs3 = AsyncVirtualFileSystem()
    try:
        await fs3.add_mcp("drop", "https://drop.example/mcp")
        res_path = f"/mcp/drop/resources/{resource_id_of('maps://drop')}"
        dropped = await fs3.read(res_path, authority=Authority.system())
        assert not dropped.success and dropped.errors[0].kind is ErrorKind.backend_unavailable
        assert fs3._mcp.servers["drop"].is_connected is False
    finally:
        await fs3.close()


async def test_a_whole_connection_resets_the_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    attempts = 0
    should_fail_connect = False
    should_drop_read = False

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://r", name="r")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        if should_drop_read:
            raise MCPError(code=-32000, message="Connection closed")
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="ok")]
        )

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        nonlocal attempts
        attempts += 1
        if should_fail_connect:
            raise OSError("down")
        srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert attempts == 1
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://r')}"

        # Break connection and fail two reconnect attempts (backoff 250ms -> 500ms -> 1000ms).
        should_drop_read = True
        assert not (await fs.read(res_path, authority=Authority.system())).success
        should_fail_connect = True
        # Eligible immediately after first break: attempt 2 fails -> next at +0.25s.
        assert not (await fs.read(res_path, authority=Authority.system())).success
        assert attempts == 2
        # Before 250ms, no attempt is made.
        now[0] += 0.1
        assert not (await fs.read(res_path, authority=Authority.system())).success
        assert attempts == 2
        # Past 250ms: attempt 3 fails -> next at +0.50s.
        now[0] += 0.2
        assert not (await fs.read(res_path, authority=Authority.system())).success
        assert attempts == 3
        # Before 500ms, no attempt.
        now[0] += 0.3
        assert not (await fs.read(res_path, authority=Authority.system())).success
        assert attempts == 3
        # Past 500ms: reconnect succeeds and resets backoff to 250ms!
        now[0] += 0.3
        should_fail_connect = False
        should_drop_read = False
        ok = await fs.read(res_path, authority=Authority.system())
        assert ok.success and ok.one().content == "ok"
        assert attempts == 4

        # Break again, fail once: backoff must be reset to 250ms (NOT 1000ms).
        should_drop_read = True
        assert not (await fs.read(res_path, authority=Authority.system())).success
        should_fail_connect = True
        assert not (await fs.read(res_path, authority=Authority.system())).success
        assert attempts == 5
        now[0] += 0.26
        should_fail_connect = False
        should_drop_read = False
        ok2 = await fs.read(res_path, authority=Authority.system())
        assert ok2.success and attempts == 6
    finally:
        await fs.close()


async def test_a_server_over_http_is_made_again(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [500.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    fail_once = [True]
    post_log: list[tuple[str, str | None, int]] = []
    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _build_mock_http_transport(session_id="sess-http", fail_session_on_read=fail_once, post_log=post_log),
    )

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("http_srv", "http://mock.example/mcp")
        res_path = f"/mcp/http_srv/resources/{resource_id_of('http://mock/doc')}"
        # First read hits 404 with mcp-session-id -> breaks connection.
        first = await fs.read(res_path, authority=Authority.system())
        assert not first.success and first.errors[0].kind is ErrorKind.backend_unavailable
        assert fs._mcp.servers["http_srv"].is_connected is False

        # Next read reconnects over HTTP and succeeds.
        second = await fs.read(res_path, authority=Authority.system())
        assert second.success and second.one().content == "hello-http"
        assert fs._mcp.servers["http_srv"].is_connected is True
        init_count = sum(1 for method, _sid, _st in post_log if method == "initialize")
        assert init_count == 2
    finally:
        await fs.close()


async def test_the_loggers_the_production_page_names_are_the_ones_that_write_a_query(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: _build_mock_http_transport())
    page = _PRODUCTION_PAGE.read_text(encoding="utf-8")
    url = "http://mock.example/mcp?api_key=QUERY-SECRET"
    res_path = f"/mcp/srv/resources/{resource_id_of('http://mock/doc')}"

    async def _carrying_loggers() -> set[str]:
        caplog.clear()
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("srv", url)
            assert (await fs.read(res_path, authority=Authority.system())).success
        finally:
            await fs.close()
        return {record.name for record in caplog.records if "QUERY-SECRET" in record.getMessage()}

    caplog.set_level(logging.DEBUG)
    carrying = await _carrying_loggers()
    assert "httpx2" in carrying
    for name in carrying:
        assert f"`{name}`" in page, f"the production page does not name the {name} logger"
        caplog.set_level(logging.WARNING, logger=name)
    # With every named logger above INFO and the rest at DEBUG, no record carries the query.
    assert await _carrying_loggers() == set()


async def test_an_event_past_the_frame_bound_is_budget_exhausted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transport_module, "MCP_FRAME_BYTES", 512)
    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _build_mock_http_transport(oversized_sse_bytes=2048),
    )

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("sse", "http://mock.example/mcp")
        res_path = f"/mcp/sse/resources/{resource_id_of('http://mock/doc')}"
        ans = await fs.read(res_path, authority=Authority.system())
        assert not ans.success
        assert ans.errors[0].kind is ErrorKind.budget_exhausted
        assert fs._mcp.servers["sse"].is_connected is False
    finally:
        await fs.close()


@pytest.mark.slow
async def test_the_same_resolved_file_is_started_after_a_kill(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [2000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    subdir = tmp_path / "bin"
    subdir.mkdir()
    script = subdir / "child_server.py"
    script.write_text(f"#!{sys.executable}\n" + _CHILD_ENV_SCRIPT)
    script.chmod(script.stat().st_mode | os_stat.S_IXUSR)

    monkeypatch.chdir(tmp_path)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("rel", ["./bin/child_server.py"])
        pid_path = f"/mcp/rel/resources/{resource_id_of('child://pid')}"
        pid1 = int((await fs.read(pid_path, authority=Authority.system())).one().content or "0")
        assert pid1 > 0

        # Change working directory so a non-abspath relative path would fail to restart.
        other_dir = tmp_path / "elsewhere"
        other_dir.mkdir()
        monkeypatch.chdir(other_dir)

        os.kill(pid1, 9)
        broken = await fs.read(pid_path, authority=Authority.system())
        assert not broken.success
        now[0] += 1.0
        restarted = await fs.read(pid_path, authority=Authority.system())
        assert restarted.success
        pid2 = int(restarted.one().content or "0")
        assert pid2 > 0 and pid2 != pid1
    finally:
        await fs.close()


async def test_owner_transport_helpers_sse_crlf_and_exception_classification(monkeypatch: pytest.MonkeyPatch) -> None:
    # With no proxy named for https, the transport is the HTTP library's own, unwrapped.
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    transport = transport_module.build_http_transport()
    assert isinstance(transport, httpx2.AsyncHTTPTransport)
    await transport.aclose()

    # unwrap_exceptions flattens nested ExceptionGroups and classify_connect_error maps protocol RuntimeError.
    nested = ExceptionGroup("outer", [ExceptionGroup("inner", [RuntimeError("Unsupported protocol version: 99")])])
    leaves = transport_module.unwrap_exceptions(nested)
    assert len(leaves) == 1 and isinstance(leaves[0], RuntimeError)
    err = transport_module.classify_connect_error(
        "maps", transport_module.HttpTarget("https://maps.example/mcp"), "connect", nested
    )
    assert str(err) == "maps: speaks no protocol this client does"
    assert err.__cause__ is None

    # _ObservedSseStream handles CRLF/CR/LF across chunks, skips ':' comments, resets obs per POST, and wraps GET.
    class _ChunkedStream(httpx2.AsyncByteStream):
        def __init__(self, chunks: list[bytes]) -> None:
            self._chunks = chunks

        async def __aiter__(self) -> AsyncIterator[bytes]:
            for item in self._chunks:
                yield item

        async def aclose(self) -> None:
            return

    responses: list[httpx2.Response] = []

    class _SeqTransport(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            resp = responses.pop(0)
            resp.request = request
            return resp

    observed = transport_module.make_observed_transport(httpx2, _SeqTransport(), max_sse_event_size=32)
    obs = transport_module.HttpObservation()
    token = transport_module.ACTIVE_HTTP_OBS.set(obs)
    try:
        # 1. Comment lines split across chunks + exceeding max_sse_event_size do NOT trigger frame_exceeded.
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream(
                    [
                        b"",
                        b": keepalive " + b"x" * 100,
                        b" still comment\r",
                        b"\n: another " + b"y" * 100 + b"\n",
                        b"data: hello\r\n\r\ndata: world\r\n\r\n",
                    ]
                ),
            )
        )
        rpc_post = b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
        resp1 = await observed.handle_async_request(
            httpx2.Request("POST", "https://maps.example/mcp", content=rpc_post)
        )
        body1 = b"".join([chunk async for chunk in resp1.stream])
        await resp1.stream.aclose()
        assert b"hello" in body1 and obs.frame_exceeded is False

        # 2. Oversized non-comment mid-line sets frame_exceeded, and the next POST resets obs.
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream([b"data: ok\ndata: " + b"a" * 40 + b"\n", b"data: after\n\n"]),
            )
        )
        resp2 = await observed.handle_async_request(
            httpx2.Request("POST", "https://maps.example/mcp", content=rpc_post)
        )
        _ = b"".join([chunk async for chunk in resp2.stream])
        await resp2.stream.aclose()
        assert obs.frame_exceeded is True

        # Next POST resets obs.frame_exceeded, and a split-chunk oversized tail triggers it cleanly.
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream([b"data: 1234567890", b"1234567890123456789012345"]),
            )
        )
        resp3 = await observed.handle_async_request(
            httpx2.Request("POST", "https://maps.example/mcp", content=rpc_post)
        )
        assert obs.frame_exceeded is False
        _ = b"".join([chunk async for chunk in resp3.stream])
        await resp3.stream.aclose()
        assert obs.frame_exceeded is True

        # 3. GET SSE stream is also wrapped, handles leading empty line, oversized first line, and oversized tail.
        obs.reset()
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream([b"data: a\n", b"\n", b"data: " + b"p" * 40 + b"\n"]),
            )
        )
        resp4 = await observed.handle_async_request(httpx2.Request("GET", "https://maps.example/mcp"))
        _ = b"".join([chunk async for chunk in resp4.stream])
        await resp4.stream.aclose()
        assert obs.frame_exceeded is True

        obs.reset()
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream([b"data: ok\n\ndata: " + b"q" * 40]),
            )
        )
        resp5 = await observed.handle_async_request(httpx2.Request("GET", "https://maps.example/mcp"))
        _ = b"".join([chunk async for chunk in resp5.stream])
        await resp5.stream.aclose()
        assert obs.frame_exceeded is True
        assert transport_module.breaks_connection(
            RuntimeError("x"), transport_module.HttpObservation(status_code=404, had_session_id=True)
        )
        assert not transport_module.breaks_connection(
            RuntimeError("x"),
            transport_module.HttpObservation(
                status_code=404,
                had_session_id=True,
                body_chunks=[b'{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"missing"}}'],
            ),
        )
    finally:
        transport_module.ACTIVE_HTTP_OBS.reset(token)
        await observed.aclose()


async def test_sse_keepalive_comments_before_jsonrpc_error_keep_connection_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A server sending SSE keepalive comments larger than max_sse_event_size before a normal -32002 error
    # must report backend_unavailable ("the server refused the read") and keep the connection alive.
    monkeypatch.setattr(transport_module, "MCP_FRAME_BYTES", 256)

    class _CommentErrorTransport(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            body = json.loads(request.content.decode("utf-8"))
            method = body.get("method")
            req_id = body.get("id")
            if method == "initialize":
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "protocolVersion": body["params"]["protocolVersion"],
                                "capabilities": {"resources": {}},
                                "serverInfo": {"name": "mock", "version": "1.0"},
                            },
                        }
                    ).encode("utf-8"),
                    request=request,
                )
            if method == "notifications/initialized":
                return httpx2.Response(202, request=request)
            if method == "resources/list":
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {"resources": [{"uri": "http://mock/doc", "name": "doc"}]},
                        }
                    ).encode("utf-8"),
                    request=request,
                )
            if method == "resources/templates/list":
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=json.dumps({"jsonrpc": "2.0", "id": req_id, "result": {"resourceTemplates": []}}).encode(
                        "utf-8"
                    ),
                    request=request,
                )
            err_payload = json.dumps(
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32002, "message": "not found"}}
            )
            sse = f": {'keepalive-' * 40}\n\ndata: {err_payload}\n\n".encode()
            return httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse,
                request=request,
            )

    monkeypatch.setattr(transport_module, "build_http_transport", lambda: _CommentErrorTransport())
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("keepalive", "http://mock.example/mcp")
        res_path = f"/mcp/keepalive/resources/{resource_id_of('http://mock/doc')}"
        ans = await fs.read(res_path, authority=Authority.system())
        assert not ans.success
        assert ans.errors[0].kind is ErrorKind.backend_unavailable
        assert "the server refused the read" in ans.errors[0].message
        assert fs._mcp.servers["keepalive"].is_connected is True
    finally:
        await fs.close()


async def test_overlapping_maybe_refresh_and_walk_now_serialize_to_one_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    active_walks = 0
    max_concurrent = 0
    total_walks = 0
    walk_entered = asyncio.Event()
    walk_release = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal active_walks, max_concurrent, total_walks
        total_walks += 1
        active_walks += 1
        max_concurrent = max(max_concurrent, active_walks)
        try:
            if total_walks >= 2:
                walk_entered.set()
                await walk_release.wait()
            return types.ListToolsResult(tools=[types.Tool(name="ping", input_schema={"type": "object"})])
        finally:
            active_walks -= 1

    srv = Server("maps", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=1_000)
        owner = fs._mcp.servers["maps"]
        assert total_walks == 1

        now[0] += 5.0
        owner.maybe_refresh()
        await asyncio.wait_for(walk_entered.wait(), timeout=2.0)

        w1 = asyncio.create_task(owner.walk_now())
        w2 = asyncio.create_task(owner.walk_now())
        await asyncio.sleep(0)
        walk_release.set()
        assert await asyncio.gather(w1, w2) == [True, True]
        assert max_concurrent == 1
        assert total_walks == 2
    finally:
        await fs.close()


async def test_owner_edge_cases_for_reconnect_stop_timeout_and_pending_cmds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

    connect_gate = asyncio.Event()
    connect_entered = asyncio.Event()
    read_gate = asyncio.Event()
    read_entered = asyncio.Event()
    mode = ["ok"]  # "ok", "hold", "drop", "boom", "slow_timeout"
    connects = 0

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://r", name="r")])

    async def on_read_resource(ctx: Any, params: Any) -> types.ReadResourceResult:
        if mode[0] == "hold":
            read_entered.set()
            await read_gate.wait()
        elif mode[0] == "drop":
            raise MCPError(code=-32000, message="Connection closed")
        elif mode[0] == "boom":
            raise RuntimeError("unexpected transport failure")
        elif mode[0] == "slow_timeout":
            await asyncio.sleep(5.0)
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="ok")]
        )

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        nonlocal connects
        connects += 1
        if connects >= 2:
            connect_entered.set()
            await connect_gate.wait()
        srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    owner = owner_module.create_owner("maps", owner_module.HttpTarget("https://maps.example/mcp"), in_flight=1)
    await owner.start()
    try:
        assert owner.name == "maps"

        # 1. Pre-expired deadline returns timeout immediately.
        assert (await owner.read_resource("maps://r", Deadline.after(-1.0))).error_kind is ErrorKind.timeout

        # 2. Semaphore wait timeout (in_flight=1).
        mode[0] = "hold"
        holder = asyncio.create_task(owner.read_resource("maps://r", Deadline.after(5.0)))
        await asyncio.wait_for(read_entered.wait(), timeout=2.0)
        sem_timeout = await owner.read_resource("maps://r", Deadline.after(0.02))
        assert sem_timeout.error_kind is ErrorKind.timeout
        read_gate.set()
        assert (await holder).text == "ok"

        # 3. Cancelled pending read cmd & _run_read_cmd timeout & unexpected exception.
        loop = asyncio.get_running_loop()
        cancelled_cmd = owner_module._ReadCmd(uri="maps://r", deadline=Deadline.after(5.0), reply=loop.create_future())
        cancelled_cmd.cancel()
        expired_cmd = owner_module._ReadCmd(uri="maps://r", deadline=Deadline.after(-1.0), reply=loop.create_future())
        owner._pending_cmds.append(cancelled_cmd)
        owner._pending_cmds.append(expired_cmd)
        owner._wake_event.set()
        assert (await expired_cmd.reply).error_kind is ErrorKind.timeout

        mode[0] = "slow_timeout"
        timeout_res = await owner.read_resource("maps://r", Deadline.after(0.03))
        assert timeout_res.error_kind is ErrorKind.timeout

        # Unexpected exception on read_resource returns backend_unavailable and breaks connection.
        mode[0] = "ok"

        class _BoomClient:
            async def read_resource(self, uri: str, *, cache_mode: str) -> Any:
                raise RuntimeError("unexpected")

        boom_reply: asyncio.Future[owner_module.ResourceReadResult] = loop.create_future()
        boom_cmd = owner_module._ReadCmd(uri="maps://r", deadline=Deadline.after(5.0), reply=boom_reply)
        await owner._run_read_cmd(_BoomClient(), owner._generation, boom_cmd)
        assert (await boom_reply).error_kind is ErrorKind.backend_unavailable
        assert owner.is_connected is False

        # 4. Lazy reconnect triggered by maybe_refresh() and timed out by a joining read_resource().
        owner.maybe_refresh()
        await asyncio.wait_for(connect_entered.wait(), timeout=2.0)
        reconn_timeout = await owner.read_resource("maps://r", Deadline.after(0.02))
        assert reconn_timeout.error_kind is ErrorKind.timeout

        # 5. Reconnect completes, but caller's deadline has expired by the time it returns.
        read_after_reconn = asyncio.create_task(owner.read_resource("maps://r", Deadline.after(1.0)))
        await asyncio.sleep(0)
        now[0] += 5.0
        connect_gate.set()
        assert (await read_after_reconn).error_kind is ErrorKind.timeout
        assert owner.is_connected is True

        # 6. Pending commands drained by _fail_pending_cmds() on stop, and waiter waking after stop.
        read_entered.clear()
        read_gate.clear()
        mode[0] = "hold"
        holder2 = asyncio.create_task(owner.read_resource("maps://r", Deadline.after(5.0)))
        await asyncio.wait_for(read_entered.wait(), timeout=2.0)
        waiter_on_sem = asyncio.create_task(owner.read_resource("maps://r", Deadline.after(5.0)))
        await asyncio.sleep(0)

        walk_waiter: asyncio.Future[bool] = loop.create_future()
        read_waiter: asyncio.Future[owner_module.ResourceReadResult] = loop.create_future()
        owner._walk_waiters.append(walk_waiter)
        owner._pending_cmds.append(owner_module._WalkCmd())
        owner._pending_cmds.append(
            owner_module._ReadCmd(uri="maps://r", deadline=Deadline.after(5.0), reply=read_waiter)
        )
        owner.signal_stop()
        await owner.stop(timeout=2.0)
        read_gate.set()
        assert (await holder2).error_kind is ErrorKind.backend_unavailable
        assert (await waiter_on_sem).error_kind is ErrorKind.backend_unavailable
        assert walk_waiter.done() and walk_waiter.result() is False
        assert read_waiter.done() and read_waiter.result().error_kind is ErrorKind.backend_unavailable

        # Stopped owner no-ops maybe_refresh and refuses read_resource.
        owner.maybe_refresh()
        assert (await owner.read_resource("maps://r", Deadline.after(5.0))).error_kind is ErrorKind.backend_unavailable
    finally:
        await owner.stop(timeout=2.0)

    # 7. Stopping an owner while reconnect is pending resolves _reconnect_waiter to False.
    connect_entered.clear()
    connect_gate.clear()
    connects = 0
    mode[0] = "drop"
    owner2 = owner_module.create_owner("maps2", owner_module.HttpTarget("https://maps.example/mcp"))
    await owner2.start()
    try:
        assert (await owner2.read_resource("maps://r", Deadline.after(5.0))).error_kind is ErrorKind.backend_unavailable
        waiter = owner2._start_reconnect()
        await asyncio.wait_for(connect_entered.wait(), timeout=2.0)
        await owner2.stop(timeout=2.0)
        assert waiter.done() and waiter.result() is False
    finally:
        await owner2.stop(timeout=2.0)

    # 8. Owner stopped before _run starts resolves _initial_ready with ConnectionError; direct task cancel propagates.
    owner3 = owner_module.create_owner("maps3", owner_module.HttpTarget("https://maps.example/mcp"))
    owner3._initial_ready = asyncio.get_running_loop().create_future()
    owner3._stopped = True
    await owner3._run()
    assert owner3._initial_ready.done()
    with pytest.raises(ConnectionError, match="could not be reached"):
        owner3._initial_ready.result()

    block_forever = asyncio.Event()
    entered_cancel = asyncio.Event()

    @asynccontextmanager
    async def _blocking_open(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        entered_cancel.set()
        await block_forever.wait()
        yield None  # pragma: no cover

    monkeypatch.setattr(owner_module, "open_mcp_client", _blocking_open)
    owner4 = owner_module.create_owner("maps4", owner_module.HttpTarget("https://maps.example/mcp"))
    start_task = asyncio.create_task(owner4.start())
    await asyncio.wait_for(entered_cancel.wait(), timeout=2.0)
    assert owner4._owner_task is not None
    owner4._owner_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await start_task

    entered_cancel.clear()
    owner5 = owner_module.create_owner("maps5", owner_module.HttpTarget("https://maps.example/mcp"))
    stop_start_task = asyncio.create_task(owner5.start())
    await asyncio.wait_for(entered_cancel.wait(), timeout=2.0)
    owner5.signal_stop()
    with pytest.raises(RuntimeError, match="MCP server owner stopped"):
        await stop_start_task


async def test_call_tool_and_freshness_edge_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise ensure_fresh_snapshot, call_tool, _run_call_cmd, _run_claim_commit, and _fail_disconnected_cmd edges."""
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

    walk_gate = asyncio.Event()
    walk_entered = asyncio.Event()
    call_gate = asyncio.Event()
    call_entered = asyncio.Event()
    reconn_entered = asyncio.Event()
    reconn_gate = asyncio.Event()
    hold_walk = [False]
    connects = [0]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        if hold_walk[0]:
            walk_entered.set()
            await walk_gate.wait()
        return types.ListToolsResult(tools=[types.Tool(name="act", input_schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        call_entered.set()
        await call_gate.wait()
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("call-edges", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        connects[0] += 1
        if connects[0] >= 2:
            reconn_entered.set()
            await reconn_gate.wait()
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    async def _noop_commit(_deadline: Deadline) -> None:
        return None

    owner = owner_module.create_owner("edge", owner_module.HttpTarget("https://edge.example/mcp"), in_flight=1)
    await owner.start()
    try:
        digest = owner.snapshot.tools["act"].descriptor_digest

        # 1. ensure_fresh_snapshot when already walking: expired deadline, timeout wait, and successful join.
        hold_walk[0] = True
        walk_task = asyncio.create_task(owner.walk_now())
        await asyncio.wait_for(walk_entered.wait(), timeout=2.0)
        assert await owner.ensure_fresh_snapshot(Deadline.after(-1.0)) == "timeout"
        assert await owner.ensure_fresh_snapshot(Deadline.after(0.01)) == "timeout"
        join_task = asyncio.create_task(owner.ensure_fresh_snapshot(Deadline.after(5.0)))
        walk_gate.set()
        assert await join_task == "ok"
        assert await walk_task is True
        hold_walk[0] = False

        # 2. ensure_fresh_snapshot when due and deadline already expired -> "timeout".
        owner._forced_due = True
        assert await owner.ensure_fresh_snapshot(Deadline.after(-1.0)) == "timeout"
        owner._forced_due = False

        # 3. call_tool pre-acquire timeout, sem timeout, missing tool, break before commit, expired commit.
        res_exp = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(-1.0),
            commit_claim=_noop_commit,
        )
        assert (res_exp.error_kind, res_exp.exit_code) == (ErrorKind.timeout, 124)

        res_missing = await owner.call_tool(
            tool_name="ghost",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(5.0),
            commit_claim=_noop_commit,
        )
        assert (res_missing.error_kind, res_missing.exit_code) == (ErrorKind.not_found, 127)

        # Hold the single call place to hit semaphore timeout (lines 362-363).
        holder = asyncio.create_task(
            owner.call_tool(
                tool_name="act",
                expected_digest=digest,
                arguments={},
                deadline=Deadline.after(5.0),
                commit_claim=_noop_commit,
            )
        )
        await asyncio.wait_for(call_entered.wait(), timeout=2.0)
        sem_timeout = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(0.01),
            commit_claim=_noop_commit,
        )
        assert (sem_timeout.error_kind, sem_timeout.exit_code) == (ErrorKind.timeout, 124)
        call_gate.set()
        assert (await holder).reply is not None

        # Pre-commit _break_requested (line 388) and pre-commit expired deadline (line 390).
        owner._break_requested = True
        broken_res = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(5.0),
            commit_claim=_noop_commit,
        )
        assert (broken_res.error_kind, broken_res.exit_code) == (ErrorKind.backend_unavailable, 126)
        owner._break_requested = False

        # Reconnect timeout during call_tool (line 371) and expired deadline right after reconnect (line 390).
        owner._request_break(owner._generation)
        await asyncio.sleep(0.02)
        reconn_timeout = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(0.01),
            commit_claim=_noop_commit,
        )
        assert (reconn_timeout.error_kind, reconn_timeout.exit_code) == (ErrorKind.timeout, 124)
        await asyncio.wait_for(reconn_entered.wait(), timeout=2.0)
        reconn_call = asyncio.create_task(
            owner.call_tool(
                tool_name="act",
                expected_digest=digest,
                arguments={},
                deadline=Deadline.after(1.0),
                commit_claim=_noop_commit,
            )
        )
        await asyncio.sleep(0)
        now[0] += 5.0
        reconn_gate.set()
        assert (await reconn_call).error_kind is ErrorKind.timeout

        # Cancelled pending _CallCmd in _serve_connected (line 623) and _run_call_cmd direct edge checks (734-744).
        loop = asyncio.get_running_loop()
        pending_cancelled = owner_module._CallCmd(
            tool_name="act", arguments={}, deadline=Deadline.after(5.0), reply=loop.create_future()
        )
        pending_cancelled.cancel()
        owner._pending_cmds.append(pending_cancelled)
        owner._wake_event.set()
        await asyncio.sleep(0.01)

        await owner._run_call_cmd(None, owner._generation, pending_cancelled)
        wrong_gen_cmd = owner_module._CallCmd(
            tool_name="act", arguments={}, deadline=Deadline.after(5.0), reply=loop.create_future()
        )
        await owner._run_call_cmd(None, owner._generation - 1, wrong_gen_cmd)
        assert (await wrong_gen_cmd.reply).error_kind is ErrorKind.backend_unavailable

        exp_call_cmd = owner_module._CallCmd(
            tool_name="act", arguments={}, deadline=Deadline.after(-1.0), reply=loop.create_future()
        )
        await owner._run_call_cmd(None, owner._generation, exp_call_cmd)
        assert (await exp_call_cmd.reply).error_kind is ErrorKind.timeout

        # _run_claim_commit unexpected Exception -> unavailable (126).
        async def _boom_commit(*_a: Any, **_kw: Any) -> None:
            raise RuntimeError("boom")

        monkeypatch.setattr(call_module, "commit_claim", _boom_commit)
        boom_outcome = await call_module._run_claim_commit(
            None,  # ty: ignore[invalid-argument-type]
            call_id="01TEST",
            server="edge",
            tool="act",
            actor="ann",
            actor_kind="user",
            session_owner_id=None,
            session_id=None,
            deadline=Deadline.after(5.0),
        )
        assert boom_outcome is not None and (boom_outcome.error_kind, boom_outcome.exit_code) == (
            ErrorKind.unavailable,
            126,
        )
        monkeypatch.undo()
        monkeypatch.setattr(owner_module, "open_mcp_client", _open)
        monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

        # _fail_disconnected_cmd for _CallCmd: caller_cancelled, entered=True, entered=False (lines 1001-1014).
        c_cancel = owner_module._CallCmd(
            tool_name="act", arguments={}, deadline=Deadline.after(5.0), reply=loop.create_future()
        )
        c_cancel.caller_cancelled = True
        owner_module._fail_disconnected_cmd(c_cancel)
        assert not c_cancel.reply.done()

        c_entered = owner_module._CallCmd(
            tool_name="act", arguments={}, deadline=Deadline.after(5.0), reply=loop.create_future()
        )
        c_entered.entered = True
        owner_module._fail_disconnected_cmd(c_entered)
        assert c_entered.reply.result().error_kind is ErrorKind.in_doubt

        c_unsent = owner_module._CallCmd(
            tool_name="act", arguments={}, deadline=Deadline.after(5.0), reply=loop.create_future()
        )
        owner_module._fail_disconnected_cmd(c_unsent)
        assert (c_unsent.reply.result().error_kind, c_unsent.reply.result().exit_code) == (
            ErrorKind.backend_unavailable,
            126,
        )

        # Stopping while a caller waits on _call_sem hits line 367, and stopped owner hits 282 & 356.
        call_entered.clear()
        call_gate.clear()
        holder2 = asyncio.create_task(
            owner.call_tool(
                tool_name="act",
                expected_digest=digest,
                arguments={},
                deadline=Deadline.after(5.0),
                commit_claim=_noop_commit,
            )
        )
        await asyncio.wait_for(call_entered.wait(), timeout=2.0)
        waiter_call = asyncio.create_task(
            owner.call_tool(
                tool_name="act",
                expected_digest=digest,
                arguments={},
                deadline=Deadline.after(5.0),
                commit_claim=_noop_commit,
            )
        )
        await asyncio.sleep(0)
        owner.signal_stop()
        await owner.stop(timeout=2.0)
        call_gate.set()
        assert (await holder2).error_kind is ErrorKind.in_doubt
        assert (await waiter_call).error_kind is ErrorKind.backend_unavailable
        assert await owner.ensure_fresh_snapshot(Deadline.after(5.0)) == "disconnected"
        stopped_call = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(5.0),
            commit_claim=_noop_commit,
        )
        assert (stopped_call.error_kind, stopped_call.exit_code) == (ErrorKind.backend_unavailable, 126)
    finally:
        walk_gate.set()
        call_gate.set()
        reconn_gate.set()
        await owner.stop(timeout=2.0)

    # _run() re-raises BaseExceptionGroup of pure CancelledError escaping _serve_connected (line 522).
    owner_cg = owner_module.create_owner("cg", owner_module.HttpTarget("https://cg.example/mcp"))

    async def _fake_connect(_stack: Any, _dl: Any, *, initial: bool) -> Any:
        return object()

    async def _fake_serve(_client: Any, _gen: int) -> None:
        raise BaseExceptionGroup("cancelled", [asyncio.CancelledError()])

    monkeypatch.setattr(owner_cg, "_connect_and_walk_initial", _fake_connect)
    monkeypatch.setattr(owner_cg, "_serve_connected", _fake_serve)
    with pytest.raises(BaseExceptionGroup):
        await owner_cg._run()


async def test_transport_call_classification_and_observation_edges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover HttpObservation, _ObservedBodyStream, open_mcp_client(stdio), classify_call_error, and extract edges."""
    sdk = transport_module.require_mcp_sdk()

    # 1. HttpObservation body_is_valid_json and body_has_jsonrpc_error edge returns.
    empty_obs = transport_module.HttpObservation()
    assert empty_obs.body_is_valid_json() is False
    assert empty_obs.body_has_jsonrpc_error() is False
    bad_json_obs = transport_module.HttpObservation(body_chunks=[b"{bad"])
    assert bad_json_obs.body_has_jsonrpc_error() is False
    non_rpc_obs = transport_module.HttpObservation(body_chunks=[b'{"a":1}'])
    assert non_rpc_obs.body_has_jsonrpc_error() is False

    # 2. _ObservedBodyStream raises during iteration -> obs.stream_failed = True.
    class _FailingStream(httpx2.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b'{"partial":'
            raise httpx2.ReadError("cut")

        async def aclose(self) -> None:
            return None

    class _Inner(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                stream=_FailingStream(),
            )

    observed = transport_module.make_observed_transport(httpx2, _Inner(), max_sse_event_size=1024)
    obs = transport_module.HttpObservation(track_call_reply=True)
    tok = transport_module.ACTIVE_HTTP_OBS.set(obs)
    try:
        resp = await observed.handle_async_request(
            httpx2.Request("POST", "https://t.example/mcp", content=b'{"jsonrpc":"2.0","id":1,"method":"tools/call"}')
        )
        with pytest.raises(httpx2.ReadError):
            await resp.aread()
        assert obs.stream_failed is True
    finally:
        transport_module.ACTIVE_HTTP_OBS.reset(tok)

    # 3. _is_rpc_request_post edges: unread stream, empty/non-JSON/response -> False, request -> True.
    class _BadContentReq:
        @property
        def content(self) -> bytes:
            raise RuntimeError("streaming")

    assert transport_module._is_rpc_request_post(_BadContentReq()) is False
    assert transport_module._is_rpc_request_post(httpx2.Request("POST", "https://x")) is False
    assert transport_module._is_rpc_request_post(httpx2.Request("POST", "https://x", content=b"not-json")) is False
    assert (
        transport_module._is_rpc_request_post(
            httpx2.Request("POST", "https://x", content=b'{"jsonrpc":"2.0","id":1,"result":{}}')
        )
        is False
    )
    assert (
        transport_module._is_rpc_request_post(
            httpx2.Request("POST", "https://x", content=b'{"jsonrpc":"2.0","method":"notifications/initialized"}')
        )
        is False
    )
    assert (
        transport_module._is_rpc_request_post(
            httpx2.Request("POST", "https://x", content=b'{"jsonrpc":"2.0","id":1,"method":"tools/call"}')
        )
        is True
    )

    # 4. classify_call_error branches: frame_exceeded, transport_failed, 4xx+jsonrpc, 200+stream_failed,
    # non-HTTP ValidationError, and non-HTTP generic RuntimeError.
    c_frame = transport_module.classify_call_error(
        sdk, RuntimeError("sse"), transport_module.HttpObservation(frame_exceeded=True)
    )
    assert (c_frame.error_kind, c_frame.exit_code, c_frame.breaks_connection) == (
        ErrorKind.budget_exhausted,
        137,
        True,
    )

    c_net = transport_module.classify_call_error(
        sdk, RuntimeError("net"), transport_module.HttpObservation(is_http=True, transport_failed=True)
    )
    assert (c_net.error_kind, c_net.settled, c_net.breaks_connection) == (ErrorKind.in_doubt, False, True)

    rpc_body = b'{"jsonrpc":"2.0","id":1,"error":{"code":-32602,"message":"bad arg"}}'
    mcp_err = MCPError(-32602, "bad arg")
    c_400_rpc = transport_module.classify_call_error(
        sdk,
        mcp_err,
        transport_module.HttpObservation(
            is_http=True, status_code=400, content_type="application/json", body_chunks=[rpc_body]
        ),
    )
    assert (c_400_rpc.error_kind, c_400_rpc.exit_code, c_400_rpc.settled) == (ErrorKind.invalid, 2, True)

    c_stream = transport_module.classify_call_error(
        sdk,
        RuntimeError("cut"),
        transport_module.HttpObservation(
            is_http=True, status_code=200, content_type="application/json", stream_failed=True
        ),
    )
    assert (c_stream.error_kind, c_stream.settled, c_stream.breaks_connection) == (ErrorKind.in_doubt, False, True)

    class _Sample(BaseModel):
        x: int

    val_err: Exception | None = None
    try:
        _Sample.model_validate({"x": "not-an-int"})
    except Exception as exc:
        val_err = exc
    assert val_err is not None
    c_val = transport_module.classify_call_error(sdk, val_err, transport_module.HttpObservation())
    assert (c_val.error_kind, c_val.exit_code, c_val.settled) == (ErrorKind.backend_unavailable, 1, True)

    c_other = transport_module.classify_call_error(sdk, RuntimeError("weird"), transport_module.HttpObservation())
    assert (c_other.error_kind, c_other.settled, c_other.breaks_connection) == (ErrorKind.in_doubt, False, True)

    # 5. extract_raw_tool_reply unknown embedded resource and unknown top-level block -> UnknownReplyBlock.
    weird_embedded = sdk.EmbeddedResource.model_construct(type="resource", resource=object())
    fake_reply = sdk.CallToolResult.model_construct(content=[weird_embedded, object()], is_error=False)
    extracted = transport_module.extract_raw_tool_reply(sdk, fake_reply)
    assert len(extracted.blocks) == 2
    assert all(isinstance(b, UnknownReplyBlock) for b in extracted.blocks)

    # 6. open_mcp_client(StdioTarget) delegates to sdk.Client with StdioServerParameters (lines 363-365).
    seen_params: list[Any] = []

    class _FakeStdioClient:
        def __init__(self, params: Any, **kwargs: Any) -> None:
            seen_params.append((params, kwargs))

        async def __aenter__(self) -> _FakeStdioClient:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

    fake_sdk = replace(sdk, Client=_FakeStdioClient)
    monkeypatch.setattr(transport_module, "require_mcp_sdk", lambda: fake_sdk)
    async with transport_module.open_mcp_client(
        transport_module.StdioTarget(command="/bin/echo", args=("hi",)),
        frame_bytes=1024,
    ) as cli:
        assert isinstance(cli, _FakeStdioClient)
    assert len(seen_params) == 1 and seen_params[0][0].command == "/bin/echo"


def test_json_nested_past_the_parser_bound_is_a_body_that_cannot_be_parsed() -> None:
    """Every parse of HTTP bytes classifies a body too deep to parse as unparseable and raises nothing."""
    deep = b"[" * 1_000_000 + b"]" * 1_000_000

    refusal = transport_module.HttpObservation(status_code=400, body_chunks=[deep])
    assert refusal.body_is_valid_json() is False
    assert refusal.body_has_jsonrpc_error() is False
    expired = transport_module.HttpObservation(status_code=404, had_session_id=True, body_chunks=[deep])
    assert expired.is_session_expired() is True

    event = transport_module.HttpObservation()
    transport_module._observe_sse_message(event, deep)
    assert event.sse_invalid_json is True

    assert transport_module._is_rpc_request_post(httpx2.Request("POST", "https://x", content=deep)) is False


async def test_a_refusal_body_is_kept_only_to_its_bound_and_a_call_reply_whole() -> None:
    """A 4xx body is kept to the refusal bound and dropped past it; a call's 200 reply is kept whole to classify it."""
    sdk = transport_module.require_mcp_sdk()
    bound = transport_module.MCP_REFUSAL_BODY_BYTES
    small_error = b'{"jsonrpc":"2.0","id":1,"error":{"code":-32602,"message":"bad arg"}}'
    large_error = small_error[:-2] + b',"data":"' + b"x" * bound + b'"}}'
    large_reply = b'{"jsonrpc":"2.0","id":1,"result":{"pad":"' + b"y" * bound + b'"}}'

    class _Chunks(httpx2.AsyncByteStream):
        def __init__(self, body: bytes) -> None:
            self._body = body

        async def __aiter__(self) -> AsyncIterator[bytes]:
            for start in range(0, len(self._body), 4096):
                yield self._body[start : start + 4096]

        async def aclose(self) -> None:
            return None

    replies: list[tuple[int, bytes]] = []

    class _Inner(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            status, body = replies.pop(0)
            return httpx2.Response(status, headers={"content-type": "application/json"}, stream=_Chunks(body))

    observed = transport_module.make_observed_transport(httpx2, _Inner(), max_sse_event_size=1024)
    rpc_post = b'{"jsonrpc":"2.0","id":1,"method":"tools/call"}'

    async def observe(status: int, body: bytes, *, session: bool = False) -> transport_module.HttpObservation:
        obs = transport_module.HttpObservation(track_call_reply=True)
        replies.append((status, body))
        headers = {"mcp-session-id": "s"} if session else {}
        tok = transport_module.ACTIVE_HTTP_OBS.set(obs)
        try:
            resp = await observed.handle_async_request(
                httpx2.Request("POST", "https://t.example/mcp", content=rpc_post, headers=headers)
            )
            assert await resp.aread() == body
        finally:
            transport_module.ACTIVE_HTTP_OBS.reset(tok)
        return obs

    within = await observe(400, small_error)
    assert within.body_has_jsonrpc_error() is True
    c_within = transport_module.classify_call_error(sdk, MCPError(-32602, "bad arg"), within)
    assert (c_within.error_kind, c_within.exit_code, c_within.settled) == (ErrorKind.invalid, 2, True)

    past = await observe(400, large_error)
    assert sum(len(chunk) for chunk in past.body_chunks) == 0
    assert past.body_has_jsonrpc_error() is False
    c_past = transport_module.classify_call_error(sdk, MCPError(-32602, "bad arg"), past)
    assert (c_past.error_kind, c_past.detail, c_past.settled, c_past.breaks_connection) == (
        ErrorKind.backend_unavailable,
        transport_module.REFUSED_REQUEST_DETAIL,
        True,
        False,
    )
    past_404 = await observe(404, large_error, session=True)
    assert past_404.is_session_expired() is True

    whole = await observe(200, large_reply)
    assert b"".join(whole.body_chunks) == large_reply
    c_whole = transport_module.classify_call_error(sdk, MCPError(-32603, "invalid"), whole)
    assert (c_whole.error_kind, c_whole.detail, c_whole.settled) == (
        ErrorKind.backend_unavailable,
        transport_module.UNREADABLE_REPLY_DETAIL,
        True,
    )
    whole.reset()
    assert whole.body_chunks == []


async def test_sse_tracker_resumption_zero_walk_buffering_and_owner_race_edges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cover _SseEventTracker, GET resumption, zero walk buffering, post-sem walk fail, and same-tick done."""

    class _ChunkedStream(httpx2.AsyncByteStream):
        def __init__(self, chunks: list[bytes], *, fail_after: bool = False) -> None:
            self._chunks = chunks
            self._fail_after = fail_after

        async def __aiter__(self) -> AsyncIterator[bytes]:
            for item in self._chunks:
                yield item
            if self._fail_after:
                raise httpx2.ReadError("sse drop")

        async def aclose(self) -> None:
            return None

    responses: list[Any] = []

    class _SeqTransport(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            nxt = responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            nxt.request = request
            return nxt

    observed = transport_module.make_observed_transport(httpx2, _SeqTransport(), max_sse_event_size=64)
    rpc_post = b'{"jsonrpc":"2.0","id":1,"method":"tools/call"}'

    # 1. Walk observation (track_call_reply=False) does NOT buffer 200 application/json bodies.
    walk_obs = transport_module.HttpObservation(track_call_reply=False)
    tok = transport_module.ACTIVE_HTTP_OBS.set(walk_obs)
    try:
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                stream=_ChunkedStream([b'{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}']),
            )
        )
        r_walk = await observed.handle_async_request(
            httpx2.Request("POST", "https://t.example/mcp", content=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}')
        )
        _ = await r_walk.aread()
        assert walk_obs.body_chunks == []
    finally:
        transport_module.ACTIVE_HTTP_OBS.reset(tok)

    # 2. Call observation (track_call_reply=True) parses SSE events across chunks, comments, non-message events,
    # invalid JSON, unreadable JSON-RPC, frame breach tracker clears, and GET resumption transport error.
    call_obs = transport_module.HttpObservation(track_call_reply=True)
    tok = transport_module.ACTIVE_HTTP_OBS.set(call_obs)
    try:
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream(
                    [
                        b": keepalive\n",
                        b"event: custom\ndata: ignored\n\n",
                        b'event: message\ndata: {"jsonrpc":"2.0",',
                        b'"id":',
                        b"9}\n\n",
                        b'data: {"jsonrpc":"2.0","id":1,"result":{"content":[]}}\n\n',
                    ]
                ),
            )
        )
        r_sse = await observed.handle_async_request(httpx2.Request("POST", "https://t.example/mcp", content=rpc_post))
        _ = b"".join([c async for c in r_sse.stream])
        await r_sse.stream.aclose()
        assert call_obs.sse_unreadable_json is True and call_obs.sse_has_result is True

        # Frame breach in partial, first line, mid line, and tail clears tracker cleanly without crashing.
        for chunks in (
            [b"data: " + b"x" * 70],
            [b"data: " + b"x" * 70 + b"\n"],
            [b"data: ok\ndata: " + b"y" * 70 + b"\n"],
            [b"data: ok\ndata: " + b"z" * 70],
        ):
            responses.append(
                httpx2.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    stream=_ChunkedStream(chunks),
                )
            )
            r_over = await observed.handle_async_request(
                httpx2.Request("POST", "https://t.example/mcp", content=rpc_post)
            )
            _ = b"".join([c async for c in r_over.stream])
            await r_over.stream.aclose()
            assert call_obs.frame_exceeded is True

        # SSE stream read exception sets stream_failed; GET resumption exception sets resumption_failed.
        responses.append(
            httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkedStream([b"id: e1\n"], fail_after=True),
            )
        )
        r_drop = await observed.handle_async_request(httpx2.Request("POST", "https://t.example/mcp", content=rpc_post))
        with pytest.raises(httpx2.ReadError):
            _ = [c async for c in r_drop.stream]
        assert call_obs.stream_failed is True

        responses.append(httpx2.ConnectError("down"))
        with pytest.raises(httpx2.ConnectError):
            await observed.handle_async_request(
                httpx2.Request("GET", "https://t.example/mcp", headers={"last-event-id": "e1"})
            )
        assert call_obs.resumption_failed is True

        # GET without last-event-id raising leaves resumption_failed False after reset.
        call_obs.reset()
        responses.append(httpx2.ConnectError("unsolicited"))
        with pytest.raises(httpx2.ConnectError):
            await observed.handle_async_request(httpx2.Request("GET", "https://t.example/mcp"))
        assert call_obs.resumption_failed is False and call_obs.transport_failed is False

        # Non-200 GET without last-event-id leaves resumption_failed False.
        responses.append(httpx2.Response(405))
        r_405 = await observed.handle_async_request(httpx2.Request("GET", "https://t.example/mcp"))
        assert r_405.status_code == 405 and call_obs.resumption_failed is False
    finally:
        transport_module.ACTIVE_HTTP_OBS.reset(tok)

    # 3. Owner call_tool re-checks _last_walk_failed after _call_sem, and returns completed reply on same-tick timeout.
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="act", input_schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="done")])

    srv = Server("race-edges", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    async def _noop_commit(_dl: Deadline) -> None:
        return None

    owner = owner_module.create_owner("race", owner_module.HttpTarget("https://race.example/mcp"))
    await owner.start()
    try:
        digest = owner.snapshot.tools["act"].descriptor_digest

        # Post-semaphore _last_walk_failed refuses unsent (126).
        owner._last_walk_failed = True
        r_fail = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(5.0),
            commit_claim=_noop_commit,
        )
        assert (r_fail.error_kind, r_fail.exit_code, r_fail.claim_committed) == (
            ErrorKind.backend_unavailable,
            126,
            False,
        )
        owner._last_walk_failed = False

        # Same-tick reply.done() when asyncio.timeout raises TimeoutError returns the completed reply.
        real_timeout = asyncio.timeout
        call_count = [0]

        @asynccontextmanager
        async def _only_reply_timeout(delay: float | None) -> AsyncGenerator[None, None]:
            call_count[0] += 1
            if call_count[0] == 2:
                yield
                raise TimeoutError
            async with real_timeout(delay):
                yield

        monkeypatch.setattr(owner_module.asyncio, "timeout", _only_reply_timeout)
        r_same_tick = await owner.call_tool(
            tool_name="act",
            expected_digest=digest,
            arguments={},
            deadline=Deadline.after(5.0),
            commit_claim=_noop_commit,
        )
        assert r_same_tick.reply is not None and r_same_tick.error_kind is None
    finally:
        await owner.stop(timeout=2.0)


def _held_exit(exit_entered: asyncio.Event, exit_cancelled: list[str]) -> Any:
    """A client context whose exit waits forever unless cancelled."""

    @asynccontextmanager
    async def _held() -> AsyncGenerator[str, None]:
        try:
            yield "client"
        finally:
            exit_entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                exit_cancelled.append("cancelled")
                raise

    return _held()


async def test_an_abandoned_leave_lets_the_exception_that_ended_the_client_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(owner_module, "_LEAVE_MS", 50)
    exit_cancelled: list[str] = []
    leave = owner_module._ClientLeave("held", Deadline.after(30.0))
    with pytest.raises(ValueError, match="served badly"):
        async with leave.around(_held_exit(asyncio.Event(), exit_cancelled)) as client:
            assert client == "client"
            raise ValueError("served badly")
    assert exit_cancelled == ["cancelled"]


async def test_a_cancellation_during_a_leave_passes_through() -> None:
    exit_entered = asyncio.Event()
    exit_cancelled: list[str] = []
    leave = owner_module._ClientLeave("held", Deadline.after(30.0))

    async def _use() -> None:
        async with leave.around(_held_exit(exit_entered, exit_cancelled)):
            pass

    task = asyncio.create_task(_use())
    await asyncio.wait_for(exit_entered.wait(), timeout=2.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert exit_cancelled == ["cancelled"]


def _goes_away(request: httpx2.Request, _body: Any) -> httpx2.Response:
    raise httpx2.ConnectError("connection refused", request=request)


async def test_a_read_that_meets_a_dying_connection_is_answered_and_not_left_to_its_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uris = [f"maps://doc-{number}" for number in range(3)]

    def _lists(request: httpx2.Request, body: Any) -> httpx2.Response:
        resources = [{"uri": uri, "name": "doc", "mimeType": "text/plain"} for uri in uris]
        return json_reply(request, ok(body["id"], {"resources": resources}))

    # A batch reads one body after another; with one place, reads side by side wait for it.
    async def _batch(fs: AsyncVirtualFileSystem, paths: list[str]) -> list[Any]:
        return list((await fs.read(paths=paths, authority=Authority.system())).errors)

    async def _side_by_side(fs: AsyncVirtualFileSystem, paths: list[str]) -> list[Any]:
        reads = await asyncio.gather(*(fs.read(path, authority=Authority.system()) for path in paths))
        return [error for read in reads for error in read.errors]

    for read_all, places in ((_batch, MCP_IN_FLIGHT), (_side_by_side, 1)):
        server = RecordingServer()
        server.override["resources/list"] = _lists
        monkeypatch.setattr(transport_module, "build_http_transport", lambda server=server: server)
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("maps", "https://maps.example/mcp", in_flight=places)
            for rpc in ("resources/read", "server/discover", "initialize"):
                server.override[rpc] = _goes_away
            errors = await read_all(fs, [f"/mcp/maps/resources/{resource_id_of(uri)}" for uri in uris])
            assert [error.kind for error in errors] == [ErrorKind.backend_unavailable] * 3
        finally:
            await fs.close()


async def test_a_reconnect_whose_first_walk_fails_leaves_its_client_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    path = f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}"
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        server.override["resources/read"] = _goes_away
        assert not (await fs.read(path, authority=Authority.system())).success
        server.override["tools/list"] = lambda request, body: json_reply(request, error(body["id"], -32603, "no"))
        assert not (await fs.read(path, authority=Authority.system())).success
        assert len(server.rpc_seen("initialize")) == 2
        # No operation follows, so only the owner can end the session it opened and could not use.
        for _ in range(200):
            if sum(seen.method == "DELETE" for seen in server.seen) == 2:
                break
            await asyncio.sleep(0.01)
        assert sum(seen.method == "DELETE" for seen in server.seen) == 2
    finally:
        await fs.close()


async def test_a_first_walk_that_dies_in_the_transport_is_a_failed_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    path = f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}"
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        server.override["resources/read"] = server.override["tools/list"] = _goes_away
        # The clock stands still, so past the first reconnect every read is inside the wait it set.
        for _ in range(4):
            answer = await asyncio.wait_for(fs.read(path, authority=Authority.system()), timeout=5.0)
            assert [found.kind for found in answer.errors] == [ErrorKind.backend_unavailable]
        assert len(server.rpc_seen("initialize")) == 2, "one connect, and one reconnect that failed"
        with pytest.raises(ConnectionError, match="other: could not be reached"):
            await fs.add_mcp("other", "https://other.example/mcp")
    finally:
        await fs.close()


async def test_a_failed_reconnect_keeps_its_wait_when_leaving_its_client_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    opened = 0
    broken = False

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        if broken:
            raise MCPError(code=-32603, message="no")
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://r", name="r")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        raise MCPError(code=-32000, message="Connection closed")

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        nonlocal opened
        opened += 1
        srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client
        if broken:
            raise OSError("the close failed")

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    path = f"/mcp/maps/resources/{resource_id_of('maps://r')}"
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert not (await fs.read(path, authority=Authority.system())).success
        broken = True
        for _ in range(3):
            assert not (await fs.read(path, authority=Authority.system())).success
            await asyncio.sleep(0.01)
        assert opened == 2, "the wait after a failed reconnect stands, however its client was left"
        now[0] += 0.26
        assert not (await fs.read(path, authority=Authority.system())).success
        assert opened == 3
    finally:
        await fs.close()
