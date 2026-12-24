"""Tests for MCP tool execution via exec: admission, send-once, HTTP/stdio ends, policies, walks, and places."""

from __future__ import annotations

import asyncio
import base64
import collections
import json
import re
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import httpx2
import jsonschema
import mcp.types as types
import pytest
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import MCPError
from sqlalchemy import select

from mcp import Client
from tests.support.statements import recorded as recorded_statements
from vfs import AsyncVirtualFileSystem, Authority, Decision, ExecStep, Principal, SQLiteStorage, policy
from vfs import tool_input as tool_input_module
from vfs.mcp.verb_tool import VerbCall
from vfs.mcp_servers import call as call_module
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.directory import RungsRefusalError
from vfs.paths import Path
from vfs.results import ErrorKind, Severity, classified, refused

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable
    from pathlib import Path as FsPath

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANON = Authority.anonymous()
# A body nested past the stdlib JSON parser's recursion bound on every interpreter.
_DEEP_JSON = b"[" * 1_000_000 + b"]" * 1_000_000


def _tool(
    name: str,
    schema: dict[str, Any] | None = None,
    *,
    description: str | None = None,
    output_schema: dict[str, Any] | None = None,
) -> types.Tool:
    return types.Tool(
        name=name,
        description=description,
        input_schema=schema or {"type": "object", "properties": {"query": {"type": "string"}}},
        output_schema=output_schema,
    )


def _jsonrpc_ok(req_id: Any, result: dict[str, Any]) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result}).encode("utf-8")


def _jsonrpc_err(req_id: Any, code: int, message: str) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}).encode("utf-8")


def _patch_inproc(
    monkeypatch: pytest.MonkeyPatch,
    factory: Callable[[Any], Server[Any]],
    *,
    method_counts: collections.Counter[str] | None = None,
    seen_timeouts: list[float | None] | None = None,
    seen_requests: list[tuple[Any, Any]] | None = None,
) -> None:
    @asynccontextmanager
    async def _open(target: Any, *, frame_bytes: int) -> AsyncGenerator[Any, None]:
        async with Client(factory(target), cache=None, input_required_max_rounds=0) as client:
            orig_send = client.session.send_request
            orig_raw = client.session._dispatcher.send_raw_request

            async def _spy_send(request: Any, result_type: Any, *args: Any, **kwargs: Any) -> Any:
                if method_counts is not None:
                    method_counts[getattr(request, "method", type(request).__name__)] += 1
                if seen_timeouts is not None:
                    seen_timeouts.append(kwargs.get("request_read_timeout_seconds"))
                return await orig_send(request, result_type, *args, **kwargs)

            async def _spy_raw(method: str, params: Any, opts: Any = None, **kwargs: Any) -> Any:
                if seen_requests is not None and method == "tools/call":
                    seen_requests.append((dict(params) if params else {}, dict(opts) if opts else {}))
                return await orig_raw(method, params, opts, **kwargs)

            monkeypatch.setattr(client.session, "send_request", _spy_send)
            monkeypatch.setattr(client.session._dispatcher, "send_raw_request", _spy_raw)
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)


def _make_http_mock(
    on_tool_call: Callable[[Any, dict[str, Any], httpx2.Request], Any],
    *,
    tools: list[dict[str, Any]] | None = None,
    session_id: str | None = "sess-1",
    post_methods: list[str] | None = None,
    protocol_version: str = "2025-06-18",
) -> httpx2.AsyncBaseTransport:
    tool_list = tools if tools is not None else [{"name": "act", "inputSchema": {"type": "object"}}]

    class _MockTransport(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "GET":
                return httpx2.Response(405, request=request)
            if request.method == "DELETE":
                return httpx2.Response(204, request=request)
            body = json.loads(request.content.decode("utf-8"))
            method = body.get("method", "")
            req_id = body.get("id")
            if post_methods is not None:
                post_methods.append(method)
            if method == "server/discover":
                if protocol_version == "2026-07-28":
                    return httpx2.Response(
                        200,
                        headers={"content-type": "application/json"},
                        content=_jsonrpc_ok(
                            req_id,
                            {
                                "supportedVersions": ["2026-07-28"],
                                "capabilities": {"tools": {}},
                            },
                        ),
                        request=request,
                    )
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=_jsonrpc_err(req_id, -32601, "Method not found"),
                    request=request,
                )
            if method == "initialize":
                hdrs = {"content-type": "application/json"}
                if session_id is not None:
                    hdrs["mcp-session-id"] = session_id
                return httpx2.Response(
                    200,
                    headers=hdrs,
                    content=_jsonrpc_ok(
                        req_id,
                        {
                            "protocolVersion": protocol_version,
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "http-mock", "version": "1.0"},
                        },
                    ),
                    request=request,
                )
            if method == "notifications/initialized" or method == "notifications/cancelled":
                return httpx2.Response(202, request=request)
            if method == "tools/list":
                list_payload: dict[str, Any] = {"tools": tool_list}
                if protocol_version == "2026-07-28":
                    list_payload.update({"cacheScope": "private", "resultType": "complete", "ttlMs": 0})
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=_jsonrpc_ok(req_id, list_payload),
                    request=request,
                )
            if method == "tools/call":
                res = on_tool_call(req_id, body.get("params", {}), request)
                if asyncio.iscoroutine(res):
                    return await res
                return res
            return httpx2.Response(204, request=request)

    return _MockTransport()


async def _claims(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    if not fs._kernel_store.opened:
        return []
    claims = fs._kernel_store.tables.call_claims

    async def _read(tx: Any) -> list[dict[str, Any]]:
        res = await tx.execute(select(claims).order_by(claims.c.call_id))
        return [dict(row) for row in res.mappings().all()]

    return await fs._kernel_store.query(_read)


async def test_the_refusals_before_a_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every refusal before send sends zero tools/call, writes zero claims, and answers the exact kind and status."""
    counts: collections.Counter[str] = collections.Counter()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                _tool(
                    "geocode",
                    {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                )
            ]
        )

    async def on_list_prompts(ctx: Any, params: Any) -> types.ListPromptsResult:
        return types.ListPromptsResult(prompts=[types.Prompt(name="route")])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://legend", name="legend")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="should not run")])

    srv = Server(
        "maps",
        on_list_tools=on_list_tools,
        on_list_prompts=on_list_prompts,
        on_list_resources=on_list_resources,
        on_call_tool=on_call_tool,
    )
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        counts.clear()

        tool_path = "/mcp/maps/tools/geocode"

        # Anonymous below read -> unauthenticated (126).
        for p in ("/mcp", "/mcp/maps", "/mcp/maps/tools", tool_path, "/mcp/maps/tools/absent"):
            r = await fs.exec(p, authority=ANON)
            assert (r.success, r.exit_code, r.errors[0].kind) == (False, 126, ErrorKind.unauthenticated)

        # Named below list -> not_found (127).
        for p in ("/mcp", "/mcp/maps", "/mcp/maps/tools", tool_path, "/mcp/maps/tools/absent"):
            r = await fs.exec(p, authority=ANN)
            assert (r.success, r.exit_code, r.errors[0].kind) == (False, 127, ErrorKind.not_found)

        # Named at list -> permission_denied (126) on existing, not_found (127) on absent.
        await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)
        r_list = await fs.exec(tool_path, authority=ANN)
        assert (r_list.success, r_list.exit_code, r_list.errors[0].kind) == (False, 126, ErrorKind.permission_denied)
        r_abs = await fs.exec("/mcp/maps/tools/absent", authority=ANN)
        assert (r_abs.success, r_abs.exit_code, r_abs.errors[0].kind) == (False, 127, ErrorKind.not_found)

        # Named at read -> the call is admitted and its input checked: no required key answers invalid (2).
        await fs.grant("/mcp/maps", "ann", "read", authority=SYSTEM)
        r_read = await fs.exec(tool_path, authority=ANN)
        assert (r_read.success, r_read.exit_code, r_read.errors[0].kind) == (False, 2, ErrorKind.invalid)
        r_help = await fs.exec(tool_path, ["--help"], authority=ANN)
        assert (r_help.success, r_help.exit_code) == (True, 0)
        assert "geocode" in r_help.stdout and "runs on maps" in r_help.stdout

        # Named at contribute -> non-tools answer unsupported 126 "only a tool is run".
        await fs.grant("/mcp", "ann", "contribute", authority=SYSTEM)
        for non_tool in (
            "/mcp",
            "/mcp/maps",
            "/mcp/maps/tools",
            "/mcp/maps/prompts/route",
            "/mcp/maps/resources/index",
        ):
            for who in (ANN, SYSTEM):
                r_nt = await fs.exec(non_tool, authority=who)
                assert (r_nt.success, r_nt.exit_code, r_nt.errors[0].kind) == (False, 126, ErrorKind.unsupported)
                assert "only a tool is run" in r_nt.errors[0].message

        # Decision 5: missing required key -> invalid (2).
        r_inv = await fs.exec(tool_path, arguments={}, authority=ANN)
        assert (r_inv.success, r_inv.exit_code, r_inv.errors[0].kind) == (False, 2, ErrorKind.invalid)

        # Decision 10: disconnected & backoff blocks reconnect -> backend_unavailable (126).
        owner = fs._mcp.servers["maps"]
        owner._connected = False
        owner._next_reconnect_at = float("inf")
        r_disc = await fs.exec(tool_path, arguments={"query": "paris"}, authority=ANN)
        assert (r_disc.success, r_disc.exit_code, r_disc.errors[0].kind) == (False, 126, ErrorKind.backend_unavailable)

        assert counts.get("tools/call", 0) == 0
        assert await _claims(fs) == []
    finally:
        await fs.close()


async def test_a_server_tool_runs_at_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """A named caller holding read runs a server's tool; at list it is refused before any request is sent."""
    counts: collections.Counter[str] = collections.Counter()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("geocode")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="48.85,2.35")])

    srv = Server("maps", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)
        counts.clear()
        listed = await fs.exec("/mcp/maps/tools/geocode", arguments={"query": "paris"}, authority=ANN)
        assert (listed.success, listed.exit_code, listed.errors[0].kind) == (False, 126, ErrorKind.permission_denied)
        assert counts.get("tools/call", 0) == 0
        await fs.grant("/mcp/maps", "ann", "read", authority=SYSTEM)
        ran = await fs.exec("/mcp/maps/tools/geocode", arguments={"query": "paris"}, authority=ANN)
        assert ran.success, ran.errors
        assert "48.85,2.35" in ran.stdout and counts["tools/call"] == 1
    finally:
        await fs.close()


async def test_a_hidden_tool_answers_as_an_absent_one(tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch) -> None:
    """Leak test: hidden tool below list answers identically in result, status, and SQL statements to an absent tool."""

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("secret")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="leaked")])

    srv = Server("srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    s_with = SQLiteStorage(path=tmp_path / "with.db")
    s_without = SQLiteStorage(path=tmp_path / "without.db")
    fs_with = AsyncVirtualFileSystem(storage=s_with)
    fs_without = AsyncVirtualFileSystem(storage=s_without)
    try:
        await fs_with.add_mcp("srv", "https://srv.example/mcp")
        await fs_with.set_posture("/mcp", "none", authority=SYSTEM)
        await fs_without.set_posture("/mcp", "none", authority=SYSTEM)

        # Warm caches identically.
        await fs_with.stat("/mcp", authority=ANN)
        await fs_without.stat("/mcp", authority=ANN)

        stmts_with = recorded_statements(s_with)
        stmts_without = recorded_statements(s_without)
        stmts_with.clear()
        stmts_without.clear()

        r_with = await fs_with.exec("/mcp/srv/tools/secret", ["--query", "x"], authority=ANN)
        r_without = await fs_without.exec("/mcp/srv/tools/secret", ["--query", "x"], authority=ANN)

        assert r_with == r_without
        assert (r_with.exit_code, r_with.errors[0].kind) == (127, ErrorKind.not_found)
        assert len(stmts_with) == len(stmts_without)
    finally:
        await fs_with.close()
        await fs_without.close()


async def test_a_hidden_disconnected_server_answers_as_an_absent_name(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Leak test: exec below list under a hidden, disconnected server answers as under a name no server has."""
    counts: collections.Counter[str] = collections.Counter()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("secret")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="leaked")])

    srv = Server("srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    s_with = SQLiteStorage(path=tmp_path / "with.db")
    s_without = SQLiteStorage(path=tmp_path / "without.db")
    fs_with = AsyncVirtualFileSystem(storage=s_with)
    fs_without = AsyncVirtualFileSystem(storage=s_without)
    try:
        await fs_with.add_mcp("srv", "https://srv.example/mcp")
        for fs in (fs_with, fs_without):
            await fs.set_posture("/mcp", "none", authority=SYSTEM)
            await fs.stat("/mcp", authority=ANN)
        # Down, with reconnection held off, so only a check that consults the connection could tell them apart.
        owner = fs_with._mcp.servers["srv"]
        owner._connected = False
        owner._next_reconnect_at = float("inf")
        assert not owner.is_connected
        counts.clear()

        stmts_with = recorded_statements(s_with)
        stmts_without = recorded_statements(s_without)
        for who, kind, status in ((ANN, ErrorKind.not_found, 127), (ANON, ErrorKind.unauthenticated, 126)):
            for path in ("/mcp/srv/tools/secret", "/mcp/srv/tools/absent"):
                stmts_with.clear()
                stmts_without.clear()
                r_with = await fs_with.exec(path, ["--query", "x"], authority=who)
                r_without = await fs_without.exec(path, ["--query", "x"], authority=who)

                assert r_with == r_without, (who, path)
                seen = (
                    r_with.exit_code,
                    r_with.stdout,
                    r_with.stderr,
                    [(e.kind, e.message, e.path) for e in r_with.errors],
                )
                assert seen == (
                    r_without.exit_code,
                    r_without.stdout,
                    r_without.stderr,
                    [(e.kind, e.message, e.path) for e in r_without.errors],
                ), (who, path)
                assert (r_with.success, r_with.exit_code, r_with.errors[0].kind) == (False, status, kind), (who, path)
                assert len(stmts_with) == len(stmts_without), (who, path)

        assert counts.get("tools/call", 0) == 0
        assert await _claims(fs_with) == []
    finally:
        await fs_with.close()
        await fs_without.close()


async def test_one_exec_is_one_tools_call_and_no_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """On a fresh snapshot, direct exec, served exec verb, and shell line each send 1 tools/call and 0 tools/list."""
    counts: collections.Counter[str] = collections.Counter()
    runs = 0

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("geocode")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        nonlocal runs
        runs += 1
        q = (params.arguments or {}).get("query", "")
        return types.CallToolResult(content=[types.TextContent(type="text", text=f"coords:{q}")])

    srv = Server("maps", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=600_000)
        await fs.grant("/mcp/maps/tools", "ann", "contribute", authority=SYSTEM)
        counts.clear()

        # 1. Direct exec (words)
        r1 = await fs.exec("/mcp/maps/tools/geocode", ["--query", "paris"], authority=ANN)
        assert (r1.success, r1.exit_code, r1.stdout) == (True, 0, "coords:paris\n")
        assert dict(counts) == {"tools/call": 1} and runs == 1

        # 2. Served verb handler (VerbCall for exec)
        counts.clear()
        parsed_verb = VerbCall.parse(
            "exec",
            {"path": "/mcp/maps/tools/geocode", "arguments": {"query": "lyon"}},
            authority=ANN,
        )
        assert isinstance(parsed_verb, VerbCall)
        r2 = await fs.exec(**parsed_verb.keywords)
        assert (r2.success, r2.exit_code, r2.stdout) == (True, 0, "coords:lyon\n")
        assert dict(counts) == {"tools/call": 1} and runs == 2

        # 3. Command of a shell line
        counts.clear()
        r3 = await fs.cli("/mcp/maps/tools/geocode --query nice", authority=ANN)
        assert (r3.success, r3.exit_code, r3.stdout) == (True, 0, "coords:nice\n")
        assert dict(counts) == {"tools/call": 1} and runs == 3
    finally:
        await fs.close()


async def test_nothing_is_sent_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deadline, cancellation, broken connection, and reconnect each send exactly one tools/call (inproc & HTTP)."""
    # Part A: in-process server
    inproc_calls = 0
    started = asyncio.Event()
    release = asyncio.Event()
    mode = ["stall"]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        nonlocal inproc_calls
        inproc_calls += 1
        started.set()
        if mode[0] == "stall":
            await release.wait()
        elif mode[0] == "close":
            raise MCPError(code=-32000, message="Connection closed")
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("once", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 80})
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        # 1. Deadline
        r_to = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_to.exit_code, r_to.errors[0].kind, inproc_calls) == (124, ErrorKind.timeout, 1)

        # 2. Cancellation
        started.clear()
        task = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert inproc_calls == 2

        # 3. Connection killed / -32000 + reconnect does not resend the previous call.
        mode[0] = "close"
        r_closed = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_closed.exit_code, r_closed.errors[0].kind, inproc_calls) == (1, ErrorKind.in_doubt, 3)

        # 4. Next explicit call reconnects and runs once.
        mode[0] = "ok"
        r_ok = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_ok.success, r_ok.exit_code, inproc_calls) == (True, 0, 4)
    finally:
        release.set()
        await fs.close()

    # Part B: HTTP transport (4 cases: deadline, cancel, dropped POST, reconnect)
    http_posts: list[str] = []
    http_mode = ["stall"]
    http_started = asyncio.Event()
    http_release = asyncio.Event()

    async def on_http_call(req_id: Any, _params: dict[str, Any], request: httpx2.Request) -> httpx2.Response:
        http_started.set()
        if http_mode[0] == "stall":
            await http_release.wait()
        elif http_mode[0] == "drop":
            raise httpx2.ReadError("connection reset", request=request)
        return httpx2.Response(
            200,
            headers={"content-type": "application/json"},
            content=_jsonrpc_ok(req_id, {"content": [{"type": "text", "text": "ok"}]}),
            request=request,
        )

    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _make_http_mock(on_http_call, post_methods=http_posts),
    )
    # Restore real open_mcp_client so Streamable HTTP path executes end-to-end.
    monkeypatch.setattr(owner_module, "open_mcp_client", transport_module.open_mcp_client)

    fs_http = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 120})
    try:
        await fs_http.add_mcp("srv", "https://srv.example/mcp")
        await fs_http.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        http_posts.clear()

        # 1. HTTP deadline
        r1 = await fs_http.exec("/mcp/srv/tools/act", authority=ANN)
        assert r1.exit_code == 124 and r1.errors[0].kind is ErrorKind.timeout
        assert http_posts.count("tools/call") == 1

        # 2. HTTP cancellation
        http_started.clear()
        t = asyncio.create_task(fs_http.exec("/mcp/srv/tools/act", authority=ANN))
        await http_started.wait()
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert http_posts.count("tools/call") == 2

        # 3. HTTP dropped POST (ReadError kills client context)
        http_mode[0] = "drop"
        r3 = await fs_http.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r3.exit_code, r3.errors[0].kind) == (1, ErrorKind.in_doubt)
        assert http_posts.count("tools/call") == 3

        # 4. Next explicit call reconnects cleanly and runs once
        http_mode[0] = "ok"
        r4 = await fs_http.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r4.success, r4.exit_code, r4.stdout) == (True, 0, "ok\n")
        assert http_posts.count("tools/call") == 4
    finally:
        http_release.set()
        await fs_http.close()


async def test_a_tool_that_asks_a_question_is_unsupported_and_sent_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An InputRequiredResult on 2026-07-28 answers vfs.unsupported 126, settled, sent once."""
    posts: list[str] = []

    def on_http_call(req_id: Any, _params: dict[str, Any], request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            headers={"content-type": "application/json"},
            content=_jsonrpc_ok(
                req_id,
                {
                    "resultType": "input_required",
                    "requestState": "state-1",
                    "inputRequests": {
                        "q1": {
                            "method": "elicitation/create",
                            "params": {
                                "message": "proceed?",
                                "requestedSchema": {"type": "object", "properties": {}},
                            },
                        }
                    },
                },
            ),
            request=request,
        )

    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _make_http_mock(on_http_call, post_methods=posts, protocol_version="2026-07-28"),
    )

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        posts.clear()

        run = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (run.success, run.exit_code) == (False, 126)
        assert run.errors[0].kind is ErrorKind.unsupported
        assert "the tool asked a question, and no answer can be carried yet" in run.errors[0].message
        assert posts.count("tools/call") == 1
        rows = await _claims(fs)
        assert len(rows) == 1 and rows[0]["answered_at"] is not None and rows[0]["exit_code"] == 126
    finally:
        await fs.close()


async def test_each_end_has_one_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every row of decision 20 (HTTP ends, server codes, malformed replies, and before-entered ends)."""
    posts: list[str] = []
    scenario = ["ok"]

    def on_http_call(req_id: Any, _params: dict[str, Any], request: httpx2.Request) -> httpx2.Response:
        sc = scenario[0]
        if sc == "ok":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_ok(req_id, {"content": [{"type": "text", "text": "fine"}]}),
                request=request,
            )
        if sc == "is_error":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_ok(req_id, {"content": [{"type": "text", "text": "tool boom"}], "isError": True}),
                request=request,
            )
        if sc == "-32602":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_err(req_id, -32602, "bad param"),
                request=request,
            )
        if sc == "-32601":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_err(req_id, -32601, "unknown tool"),
                request=request,
            )
        if sc == "-32000":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_err(req_id, -32000, "closed"),
                request=request,
            )
        if sc == "-32001":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_err(req_id, -32001, "server timeout\x1b[31m" + "x" * 250),
                request=request,
            )
        if sc == "502":
            return httpx2.Response(502, headers={"content-type": "text/html"}, text="bad gateway", request=request)
        if sc == "202":
            return httpx2.Response(202, request=request)
        if sc == "200_html":
            return httpx2.Response(200, headers={"content-type": "text/html"}, text="<html>", request=request)
        if sc == "truncated_json":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=b'{"jsonrpc":"2.0","id":1,"res',
                request=request,
            )
        if sc == "404":
            return httpx2.Response(404, headers={"content-type": "text/plain"}, text="gone", request=request)
        if sc == "400_deep_json":
            return httpx2.Response(
                400, headers={"content-type": "application/json"}, content=_DEEP_JSON, request=request
            )
        if sc == "malformed_block":
            return httpx2.Response(
                200,
                headers={"content-type": "application/json"},
                content=_jsonrpc_ok(req_id, {"content": [{"type": "video", "data": "AA=="}]}),
                request=request,
            )
        if sc == "lost_post":
            raise httpx2.ReadError("socket lost", request=request)
        return httpx2.Response(204, request=request)

    monkeypatch.setattr(
        transport_module,
        "build_http_transport",
        lambda: _make_http_mock(on_http_call, post_methods=posts),
    )

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        cases: list[tuple[str, bool, int, ErrorKind | None, bool, str | None]] = [
            # (scenario, success, exit_code, error_kind, settled, msg_substr)
            ("ok", True, 0, None, True, None),
            ("is_error", True, 1, None, True, None),
            ("-32602", False, 2, ErrorKind.invalid, True, None),
            ("-32601", False, 127, ErrorKind.not_found, True, None),
            (
                "-32000",
                False,
                1,
                ErrorKind.in_doubt,
                False,
                "the call was sent and no reply was read; the tool may have run",
            ),
            ("-32001", False, 1, ErrorKind.backend_unavailable, True, "server timeout"),
            (
                "502",
                False,
                1,
                ErrorKind.in_doubt,
                False,
                "the call was sent and no reply was read; the tool may have run",
            ),
            (
                "202",
                False,
                1,
                ErrorKind.in_doubt,
                False,
                "the call was sent and no reply was read; the tool may have run",
            ),
            (
                "200_html",
                False,
                1,
                ErrorKind.in_doubt,
                False,
                "the call was sent and no reply was read; the tool may have run",
            ),
            (
                "truncated_json",
                False,
                1,
                ErrorKind.in_doubt,
                False,
                "the call was sent and no reply was read; the tool may have run",
            ),
            ("404", False, 1, ErrorKind.backend_unavailable, True, "the server refused the request"),
            ("400_deep_json", False, 1, ErrorKind.backend_unavailable, True, "the server refused the request"),
            ("malformed_block", False, 1, ErrorKind.backend_unavailable, True, "the server's reply could not be read"),
            (
                "lost_post",
                False,
                1,
                ErrorKind.in_doubt,
                False,
                "the call was sent and no reply was read; the tool may have run",
            ),
        ]

        for sc, exp_ok, exp_code, exp_kind, exp_settled, exp_substr in cases:
            scenario[0] = sc
            posts.clear()
            before_count = len(await _claims(fs))
            run = await fs.exec("/mcp/srv/tools/act", authority=ANN)
            assert posts.count("tools/call") == 1, f"{sc}: expected 1 POST"
            assert (run.success, run.exit_code) == (exp_ok, exp_code), f"{sc}: {run}"
            if exp_kind is None:
                assert run.errors == [], f"{sc}: {run.errors}"
                if sc == "is_error":
                    assert run.stderr == "tool boom\n" and run.stdout == ""
            else:
                assert run.errors[0].kind is exp_kind, f"{sc}: {run.errors}"
                if exp_substr is not None:
                    assert exp_substr in run.errors[0].message, f"{sc}: {run.errors[0].message}"
                if sc == "-32001":
                    assert "\x1b" not in run.errors[0].message
                    assert len(run.errors[0].message) <= 260
            all_claims = await _claims(fs)
            assert len(all_claims) == before_count + 1
            latest = all_claims[-1]
            if exp_settled:
                assert latest["answered_at"] is not None, f"{sc}: expected settled claim"
            else:
                assert latest["answered_at"] is None, f"{sc}: expected unsettled claim"

        # Before-entered ends: deadline, cancellation, and connection broken after commit and before send_request.
        owner = fs._mcp.servers["srv"]
        # Re-establish connection cleanly first.
        scenario[0] = "ok"
        assert (await fs.exec("/mcp/srv/tools/act", authority=ANN)).success

        # 1. Connection found broken after commit and before send_request is entered.
        posts.clear()
        orig_commit = fs._kernel_store.commit

        async def break_after_commit(fn: Any, **kw: Any) -> Any:
            res = await orig_commit(fn, **kw)
            owner._request_break(owner._generation)
            return res

        monkeypatch.setattr(fs._kernel_store, "commit", break_after_commit)
        r_pre_broken = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_pre_broken.success, r_pre_broken.exit_code) == (False, 126)
        assert r_pre_broken.errors[0].kind is ErrorKind.backend_unavailable
        assert "the call was not sent" in r_pre_broken.errors[0].message
        assert posts.count("tools/call") == 0
        assert (await _claims(fs))[-1]["answered_at"] is None

        # 2. Deadline passed after commit and before send_request is entered.
        monkeypatch.setattr(fs._kernel_store, "commit", orig_commit)
        assert (await fs.exec("/mcp/srv/tools/act", authority=ANN)).success
        now = [1000.0]
        monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

        async def expire_after_commit(fn: Any, **kw: Any) -> Any:
            res = await orig_commit(fn, **kw)
            now[0] += 100.0
            return res

        monkeypatch.setattr(fs._kernel_store, "commit", expire_after_commit)
        posts.clear()
        r_pre_to = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_pre_to.success, r_pre_to.exit_code) == (False, 124)
        assert r_pre_to.errors[0].kind is ErrorKind.timeout
        assert "the call was not sent" in r_pre_to.errors[0].message
        assert posts.count("tools/call") == 0
        assert (await _claims(fs))[-1]["answered_at"] is None

        # 3. Caller cancelled after commit and before send_request is entered.
        monkeypatch.setattr(fs._kernel_store, "commit", orig_commit)
        task_ref: list[asyncio.Task[Any]] = []

        async def cancel_after_commit(fn: Any, **kw: Any) -> Any:
            res = await orig_commit(fn, **kw)
            task_ref[0].cancel()
            return res

        monkeypatch.setattr(fs._kernel_store, "commit", cancel_after_commit)
        posts.clear()
        task = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        task_ref.append(task)
        with pytest.raises(asyncio.CancelledError):
            await task
        assert posts.count("tools/call") == 0
        assert (await _claims(fs))[-1]["answered_at"] is None
    finally:
        await fs.close()


async def test_a_call_still_queued_when_the_connection_drops_was_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A call queued behind one in flight when the connection drops answers 126 unsent; the one in flight, in doubt."""
    sent = collections.Counter[str]()
    started = asyncio.Event()
    release = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        started.set()
        await release.wait()
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("queued", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=sent)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        owner = fs._mcp.servers["srv"]
        first = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await started.wait()
        orig_commit = fs._kernel_store.commit

        async def drop_once_queued(fn: Any, **kw: Any) -> Any:
            res = await orig_commit(fn, **kw)
            # Runs after the call is queued and before the owner's loop can take it.
            asyncio.get_running_loop().call_soon(owner._request_break, owner._generation)
            return res

        monkeypatch.setattr(fs._kernel_store, "commit", drop_once_queued)
        queued = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        in_flight = await first

        assert (queued.success, queued.exit_code) == (False, 126)
        assert queued.errors[0].kind is ErrorKind.backend_unavailable
        assert "the call was not sent" in queued.errors[0].message
        assert (in_flight.exit_code, in_flight.errors[0].kind) == (1, ErrorKind.in_doubt)
        assert sent["tools/call"] == 1
        claims = await _claims(fs)
        assert len(claims) == 2
        assert [c["answered_at"] for c in claims] == [None, None]
    finally:
        release.set()
        await fs.close()


async def test_a_tool_that_changed_under_a_policy_is_a_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a walk publishes a changed descriptor while a policy awaits, exec answers vfs.conflict 126 with 0 calls."""
    counts: collections.Counter[str] = collections.Counter()
    desc_version = ["v1"]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act", description=f"version {desc_version[0]}")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="ran")])

    srv = Server("chg", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    fs_box: list[AsyncVirtualFileSystem] = []

    @policy
    async def wait_for_walk(step: ExecStep) -> Decision:
        desc_version[0] = "v2"
        assert await fs_box[0]._mcp.servers["srv"].walk_now()
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=(wait_for_walk,))
    fs_box.append(fs)
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        counts.clear()

        run = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (run.success, run.exit_code) == (False, 126)
        assert run.errors[0].kind is ErrorKind.conflict
        assert "the tool changed while the call was prepared; read its manual again" in run.errors[0].message
        assert counts.get("tools/call", 0) == 0
        assert await _claims(fs) == []
    finally:
        await fs.close()


async def test_the_three_checks_of_an_object(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing required key, additionalProperties:false/allowed, non-JSON value; key named not value."""
    calls: list[dict[str, Any]] = []
    compiled_patterns: list[str] = []
    real_compile = re.compile

    def spy_compile(pattern: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(pattern, str) and "(a+)+$" in pattern:
            compiled_patterns.append(pattern)
        return real_compile(pattern, *args, **kwargs)

    strict_schema = {
        "type": "object",
        "properties": {"req": {"type": "string", "pattern": "^(a+)+$"}},
        "required": ["req"],
        "additionalProperties": False,
    }
    loose_schema = {
        "type": "object",
        "properties": {"req": {"type": "string", "pattern": "^(a+)+$"}},
        "required": ["req"],
    }

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("strict", strict_schema), _tool("loose", loose_schema)])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        calls.append(dict(params.arguments or {}))
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("checks", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        monkeypatch.setattr(re, "compile", spy_compile)

        # 1. Missing required key
        r_miss = await fs.exec("/mcp/srv/tools/strict", arguments={}, authority=ANN)
        assert (r_miss.success, r_miss.exit_code, r_miss.errors[0].kind) == (False, 2, ErrorKind.invalid)
        assert "req" in r_miss.errors[0].message

        # 2. Undeclared key where additionalProperties is False (names key, never value!)
        r_extra = await fs.exec(
            "/mcp/srv/tools/strict", arguments={"req": "b", "secret_key": "SUPER_SECRET_VAL"}, authority=ANN
        )
        assert (r_extra.success, r_extra.exit_code, r_extra.errors[0].kind) == (False, 2, ErrorKind.invalid)
        assert "secret_key" in r_extra.errors[0].message and "SUPER_SECRET_VAL" not in r_extra.errors[0].message
        assert "SUPER_SECRET_VAL" not in r_extra.stderr

        # 3. Undeclared key where additionalProperties is not False -> allowed and sent!
        r_loose = await fs.exec(
            "/mcp/srv/tools/loose", arguments={"req": "does-not-match-pattern", "extra": 42}, authority=ANN
        )
        assert (r_loose.success, r_loose.exit_code) == (True, 0)
        assert calls == [{"req": "does-not-match-pattern", "extra": 42}]

        # 4. Value JSON cannot hold (NaN and non-JSON object) -> invalid 2, names key, never value!
        r_nan = await fs.exec("/mcp/srv/tools/strict", arguments={"req": float("nan")}, authority=ANN)
        assert (r_nan.success, r_nan.exit_code, r_nan.errors[0].kind) == (False, 2, ErrorKind.invalid)
        assert "req" in r_nan.errors[0].message

        class _SecretObj:
            def __repr__(self) -> str:
                return "NEVER_SHOW_ME"

        r_obj = await fs.exec("/mcp/srv/tools/strict", arguments={"req": _SecretObj()}, authority=ANN)
        assert (r_obj.success, r_obj.exit_code, r_obj.errors[0].kind) == (False, 2, ErrorKind.invalid)
        assert "req" in r_obj.errors[0].message and "NEVER_SHOW_ME" not in r_obj.errors[0].message
        assert "NEVER_SHOW_ME" not in r_obj.stderr

        assert compiled_patterns == []
    finally:
        await fs.close()


async def test_an_output_schema_is_never_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Output schema with catastrophic pattern is never compiled or validated; mismatched reply still exits 0."""
    validators_built = 0

    def spy_validator(*_a: Any, **_kw: Any) -> Any:
        nonlocal validators_built
        validators_built += 1
        raise AssertionError("jsonschema must never be invoked")

    monkeypatch.setattr(jsonschema, "validate", spy_validator)
    monkeypatch.setattr(jsonschema.validators, "validator_for", spy_validator)

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                _tool(
                    "out",
                    output_schema={
                        "type": "object",
                        "properties": {"v": {"type": "string", "pattern": "^(a+)+$"}},
                        "required": ["v"],
                    },
                )
            ]
        )

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="kept")],
            structured_content={"v": "a" * 30 + "b"},
        )

    srv = Server("out-srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        run = await fs.exec("/mcp/srv/tools/out", authority=ANN)
        assert (run.success, run.exit_code, run.stdout) == (True, 0, "kept\n")
        assert validators_built == 0
    finally:
        await fs.close()


async def test_a_call_beside_a_walk_sends_no_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """A walk that drops the tool from the session while a call is in flight causes zero extra tools/list."""
    counts: collections.Counter[str] = collections.Counter()
    entered = asyncio.Event()
    proceed = asyncio.Event()
    listed_tools = [_tool("alpha")]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=list(listed_tools))

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        entered.set()
        await proceed.wait()
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("walk-call", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp", list_floor_ms=600_000)
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        counts.clear()

        call_task = asyncio.create_task(fs.exec("/mcp/srv/tools/alpha", authority=ANN))
        await entered.wait()

        # Walk drops alpha while call is in flight.
        listed_tools.clear()
        assert await fs._mcp.servers["srv"].walk_now()
        proceed.set()
        run = await call_task
        assert (run.success, run.exit_code, run.stdout) == (True, 0, "ok\n")
        # Exactly 1 tools/list (the walk's) and 1 tools/call.
        assert dict(counts) == {"tools/list": 1, "tools/call": 1}
    finally:
        await fs.close()


async def test_the_code_minus_32000_is_in_doubt_whoever_sent_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both a server returning -32000 and a killed connection answer vfs.unavailable.in_doubt (1), unsettled."""
    entered = asyncio.Event()
    mode = ["server"]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("fail")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        if mode[0] == "server":
            raise MCPError(code=-32000, message="custom server -32000")
        entered.set()
        await asyncio.Event().wait()
        return types.CallToolResult(content=[])

    srv = Server("m32000", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        run1 = await fs.exec("/mcp/srv/tools/fail", authority=ANN)
        assert (run1.success, run1.exit_code) == (False, 1)
        assert run1.errors[0].kind is ErrorKind.in_doubt

        # Second half: connection killed mid-call (SDK surfaces -32000 connection closed).
        mode[0] = "kill"
        task = asyncio.create_task(fs.exec("/mcp/srv/tools/fail", authority=ANN))
        await asyncio.wait_for(entered.wait(), timeout=2.0)
        owner = fs._mcp.servers["srv"]
        owner._request_break(owner._generation)
        run2 = await task
        assert (run2.success, run2.exit_code) == (False, 1)
        assert run2.errors[0].kind is ErrorKind.in_doubt

        rows = await _claims(fs)
        assert len(rows) == 2 and all(row["answered_at"] is None for row in rows)
    finally:
        await fs.close()


async def test_a_due_snapshot_is_walked_before_the_digest_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """3 calls share 1 due walk; walk during place wait conflicts; failed walk & floor block refuse unsent until ok."""
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

    counts: collections.Counter[str] = collections.Counter()
    walk_started = asyncio.Event()
    walk_release = asyncio.Event()
    walk_mode = ["ok"]
    desc_ver = ["v1"]
    call_entered = asyncio.Event()
    call_release = asyncio.Event()
    hold_call = [False]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        if walk_mode[0] == "gate":
            walk_started.set()
            await walk_release.wait()
        if walk_mode[0] == "fail":
            raise MCPError(code=-32603, message="list down")
        return types.ListToolsResult(tools=[_tool("act", description=desc_ver[0])])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        if hold_call[0]:
            call_entered.set()
            await call_release.wait()
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("due", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp", list_floor_ms=10_000, in_flight=1)
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        counts.clear()

        # 1. Snapshot becomes due -> 3 concurrent calls share ONE walk!
        now[0] += 15.0
        walk_mode[0] = "gate"
        t1 = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        t2 = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        t3 = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await walk_started.wait()
        walk_release.set()
        r1, r2, r3 = await asyncio.gather(t1, t2, t3)
        assert all(r.success and r.exit_code == 0 for r in (r1, r2, r3))
        assert counts["tools/list"] == 1 and counts["tools/call"] == 3

        # 2. Walk publishes a new descriptor while a call waits for the 1 place -> vfs.conflict (126).
        walk_mode[0] = "ok"
        counts.clear()
        hold_call[0] = True
        first = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await call_entered.wait()
        waiting = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        desc_ver[0] = "v2"
        assert await fs._mcp.servers["srv"].walk_now()
        call_release.set()
        r_first, r_wait = await asyncio.gather(first, waiting)
        assert r_first.success
        assert (r_wait.success, r_wait.exit_code, r_wait.errors[0].kind) == (False, 126, ErrorKind.conflict)
        assert counts["tools/call"] == 1

        # 3. Snapshot due and walk fails -> refused unsent; second call within floor refused unsent with fixed words;
        # after floor passes and walk succeeds -> call runs!
        hold_call[0] = False
        counts.clear()
        now[0] += 15.0
        walk_mode[0] = "fail"
        r_fail = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_fail.success, r_fail.exit_code, r_fail.errors[0].kind) == (False, 126, ErrorKind.backend_unavailable)
        assert counts["tools/list"] == 1 and counts.get("tools/call", 0) == 0

        # Within list_floor_ms: no walk may start yet -> refused unsent with decision 7 exact words, 0 list requests!
        now[0] += 2.0
        r_blocked = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_blocked.success, r_blocked.exit_code, r_blocked.errors[0].kind) == (
            False,
            126,
            ErrorKind.backend_unavailable,
        )
        assert "the server's list could not be read again; the call was not sent" in r_blocked.errors[0].message
        assert counts["tools/list"] == 1 and counts.get("tools/call", 0) == 0

        # Floor passes, list succeeds -> call goes through!
        now[0] += 12.0
        walk_mode[0] = "ok"
        r_recovered = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_recovered.success, r_recovered.exit_code) == (True, 0)
        assert counts["tools/list"] == 2 and counts["tools/call"] == 1
    finally:
        await fs.close()


async def test_the_deadline_starts_at_admission_and_ends_at_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SDK read timeout is never set (None), and a slow settle after reply never turns a reply into a timeout."""
    seen_timeouts: list[float | None] = []
    now = [500.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="replied")])

    srv = Server("dl", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, seen_timeouts=seen_timeouts)

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 1_000})
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        seen_timeouts.clear()

        real_record_after = fs._kernel_store.record_after

        async def slow_settle(fn: Any) -> Any:
            # Advance clock way past the 1s call deadline during settle!
            now[0] += 60.0
            return await real_record_after(fn)

        monkeypatch.setattr(fs._kernel_store, "record_after", slow_settle)
        run = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (run.success, run.exit_code, run.stdout) == (True, 0, "replied\n")
        assert seen_timeouts == [None]
    finally:
        await fs.close()


async def test_a_read_of_a_body_is_answered_while_sixteen_calls_are_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sixteen held tool calls occupy only the call count; a resource read answers immediately."""
    calls_in_flight = 0
    all_held = asyncio.Event()
    release = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("slow")])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="srv://doc", name="doc")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="readable")]
        )

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        nonlocal calls_in_flight
        calls_in_flight += 1
        if calls_in_flight == 16:
            all_held.set()
        await release.wait()
        return types.CallToolResult(content=[types.TextContent(type="text", text="done")])

    srv = Server(
        "places",
        on_list_tools=on_list_tools,
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
        on_call_tool=on_call_tool,
    )
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp", in_flight=16)
        await fs.grant("/mcp/srv", "ann", "contribute", authority=SYSTEM)

        tasks = [asyncio.create_task(fs.exec("/mcp/srv/tools/slow", authority=ANN)) for _ in range(16)]
        await all_held.wait()

        # Resource read succeeds while all 16 tool call places are occupied!
        rid = fs._mcp.servers["srv"].snapshot.resource_ids[0]
        read_res = await fs.read(f"/mcp/srv/resources/{rid}", authority=ANN)
        assert read_res.success and read_res.one().content == "readable"

        release.set()
        results = await asyncio.gather(*tasks)
        assert all(r.success and r.exit_code == 0 for r in results)
    finally:
        release.set()
        await fs.close()


async def test_a_mask_beneath_the_head_and_a_policys_denial_send_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Root deny_ops={'exec'} and a policy denial each send zero requests and write zero claims."""
    counts: collections.Counter[str] = collections.Counter()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="no")])

    srv = Server("masked", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    # 1. Root masks exec
    fs_masked = AsyncVirtualFileSystem(deny_ops={"exec"})
    try:
        await fs_masked.add_mcp("srv", "https://srv.example/mcp")
        counts.clear()
        for p in ("/mcp", "/mcp/srv", "/mcp/srv/tools/act"):
            for who in (SYSTEM, ANN, ANON):
                r = await fs_masked.exec(p, authority=who)
                assert (r.success, r.exit_code, r.errors[0].kind) == (False, 126, ErrorKind.unsupported)
        assert counts.get("tools/call", 0) == 0
        assert await _claims(fs_masked) == []
    finally:
        await fs_masked.close()

    # 2. Policy denies exec
    @policy
    async def deny_mcp(step: ExecStep) -> Decision:
        return Decision.deny("blocked by policy")

    fs_pol = AsyncVirtualFileSystem(policies=(deny_mcp,))
    try:
        await fs_pol.add_mcp("srv", "https://srv.example/mcp")
        await fs_pol.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        counts.clear()
        r_den = await fs_pol.exec("/mcp/srv/tools/act", ["--query", "hi"], authority=ANN)
        assert (r_den.success, r_den.exit_code, r_den.errors[0].kind) == (False, 126, ErrorKind.policy_denied)
        assert counts.get("tools/call", 0) == 0
        assert await _claims(fs_pol) == []
    finally:
        await fs_pol.close()


async def test_what_the_request_carries(monkeypatch: pytest.MonkeyPatch) -> None:
    """The outbound tools/call carries the arguments and nothing of the caller in _meta or headers."""
    seen: list[tuple[Any, Any]] = []

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("carry", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, seen_requests=seen)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        r = await fs.exec("/mcp/srv/tools/act", ["--query", "paris"], authority=ANN)
        assert r.success and len(seen) == 1
        params, opts = seen[0]
        assert params.get("name") == "act" and params.get("arguments") == {"query": "paris"}
        assert "ann" not in repr(params) and "ann" not in repr(opts)
        meta = params.get("_meta") or {}
        assert all(key.startswith("io.modelcontextprotocol/") for key in meta)
        assert "traceparent" not in meta and "user" not in repr(meta)
        headers = opts.get("headers") or {}
        assert "authorization" not in {k.lower() for k in headers}
    finally:
        await fs.close()


async def test_the_step_a_policy_is_shown_holds_the_object_and_no_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ExecStep shown to a policy carries the checked argument dict and empty args tuple (no raw words)."""
    steps: list[ExecStep] = []

    @policy
    async def capture(step: ExecStep) -> Decision:
        steps.append(step)
        return Decision.allow()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("step-srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem(policies=(capture,))
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        r = await fs.exec("/mcp/srv/tools/act", ["--query", "paris"], authority=ANN)
        assert r.success and len(steps) == 1
        assert steps[0].args == ()
        assert steps[0].arguments == {"query": "paris"}
        assert str(steps[0].path) == "/mcp/srv/tools/act"
    finally:
        await fs.close()


async def test_a_policy_judges_an_object_checked_off_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: skip the policies when the check of a large object runs on a tool thread, in any input shape."""
    counts: collections.Counter[str] = collections.Counter()
    checks_off_loop = 0
    real_run_in_thread = call_module.run_in_tool_thread

    async def _spy_run_in_thread(places: Any, work: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal checks_off_loop
        if getattr(work, "__name__", "") in {"_parse_and_check", "_validate_dict"}:
            checks_off_loop += 1
        return await real_run_in_thread(places, work, *args, **kwargs)

    monkeypatch.setattr(call_module, "run_in_tool_thread", _spy_run_in_thread)
    steps: list[ExecStep] = []
    verdict = Decision.deny("large objects are judged too")

    @policy
    async def judge(step: ExecStep) -> Decision:
        steps.append(step)
        return verdict

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act", schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="ran")])

    srv = Server("large-srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv, method_counts=counts)

    big = "a" * call_module.TOOL_CHECK_OFFLOAD_BYTES
    big_json = json.dumps({"text": big})
    values = list(range(call_module.TOOL_CHECK_OFFLOAD_VALUES))
    shapes: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
        ("arguments= values", {"arguments": {"items": values}}, {"items": values}),
        ("arguments= text", {"arguments": {"text": big}}, {"text": big}),
        ("--json text", {"args": ["--json", big_json]}, {"text": big}),
        ("--json -", {"args": ["--json", "-"], "stdin": big_json.encode()}, {"text": big}),
    ]
    fs = AsyncVirtualFileSystem(policies=(judge,))
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        for label, call, shown in shapes:
            steps.clear()
            counts.clear()
            checks_off_loop = 0
            verdict = Decision.deny("large objects are judged too")
            denied = await fs.exec("/mcp/srv/tools/act", authority=ANN, **call)
            assert checks_off_loop == 1, label
            assert (denied.exit_code, [e.kind for e in denied.errors]) == (126, [ErrorKind.policy_denied]), label
            assert len(steps) == 1 and counts.get("tools/call", 0) == 0, label

            steps.clear()
            counts.clear()
            checks_off_loop = 0
            verdict = Decision.allow()
            allowed = await fs.exec("/mcp/srv/tools/act", authority=ANN, **call)
            assert checks_off_loop == 1, label
            assert allowed.success and counts.get("tools/call", 0) == 1, label
            assert len(steps) == 1 and steps[0].args == () and steps[0].arguments == shown, label
    finally:
        await fs.close()


async def test_a_lines_sooner_deadline_ends_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """When called inside a shell line whose deadline is sooner than shell_deadline_ms, the line's deadline wins."""
    seen_deadlines: list[float | None] = []
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("line-dl", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 30_000})
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        owner = fs._mcp.servers["srv"]
        orig_call = owner.call_tool

        async def spy_call(*args: Any, **kwargs: Any) -> Any:
            seen_deadlines.append(kwargs["deadline"].at)
            return await orig_call(*args, **kwargs)

        monkeypatch.setattr(owner, "call_tool", spy_call)

        r = await fs.cli("/mcp/srv/tools/act", limits={"deadline_ms": 15_000}, authority=ANN)
        assert r.success and len(seen_deadlines) == 1
        # Line's 15s deadline (1015.0) wins over default 30s deadline (1030.0).
        assert seen_deadlines[0] == pytest.approx(1015.0)
    finally:
        await fs.close()


async def test_a_place_is_given_back_at_the_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    """With in_flight=1 and the first call's settle held, a second call is sent while the first is still settling."""
    settle_started = asyncio.Event()
    settle_release = asyncio.Event()
    calls = 0

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        nonlocal calls
        calls += 1
        return types.CallToolResult(content=[types.TextContent(type="text", text=f"call-{calls}")])

    srv = Server("place-release", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp", in_flight=1)
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        real_record_after = fs._kernel_store.record_after
        first_settle = [True]

        async def gated_record_after(fn: Any) -> Any:
            if first_settle[0]:
                first_settle[0] = False
                settle_started.set()
                await settle_release.wait()
            return await real_record_after(fn)

        monkeypatch.setattr(fs._kernel_store, "record_after", gated_record_after)

        t1 = asyncio.create_task(fs.exec("/mcp/srv/tools/act", authority=ANN))
        await settle_started.wait()

        # First call is blocked in settle; place was already released so second call succeeds right away!
        r2 = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r2.success, r2.exit_code, r2.stdout) == (True, 0, "call-2\n")

        settle_release.set()
        r1 = await t1
        assert (r1.success, r1.exit_code, r1.stdout) == (True, 0, "call-1\n")
    finally:
        settle_release.set()
        await fs.close()


async def test_takes_stdin_edges_and_offload(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover answer_mcp_takes_stdin guards, RungsRefusalError, size caps, and thread offload/timeout."""

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    srv = Server("stdin-edges", on_list_tools=on_list_tools)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        mount = fs._mounts[Path("/")]
        servers = fs._mcp.servers

        assert (
            await call_module.answer_mcp_takes_stdin(servers, mount, Path("/mcp"), who=ANN, words=("--json", "-"))
            is False
        )
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers, mount, Path("/mcp/srv/prompts/p"), who=ANN, words=("--json", "-")
            )
            is False
        )
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers, mount, Path("/mcp/srv/tools/missing"), who=ANN, words=("--json", "-")
            )
            is False
        )
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers, mount, Path("/mcp/nope/tools/act"), who=ANN, words=("--json", "-")
            )
            is False
        )
        # Below read -> False.
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/srv/tools", "bob", "list", authority=SYSTEM)
        bob = Authority.of(Principal("bob"))
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers, mount, Path("/mcp/srv/tools/act"), who=bob, words=("--json", "-")
            )
            is False
        )
        # Words past TOOL_INPUT_BYTES -> False.
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers,
                mount,
                Path("/mcp/srv/tools/act"),
                who=ANN,
                words=("x" * (call_module.TOOL_INPUT_BYTES + 1),),
            )
            is False
        )

        # RungsRefusalError -> False.
        async def _rungs_boom(*_a: Any, **_kw: Any) -> Any:
            raise RungsRefusalError([classified(ErrorKind.backend_unavailable, Path("/mcp"))])

        monkeypatch.setattr(call_module, "ask_mcp_rungs", _rungs_boom)
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers, mount, Path("/mcp/srv/tools/act"), who=ANN, words=("--json", "-")
            )
            is False
        )
        monkeypatch.undo()

        # Non-offloaded fast path returns True for --json -.
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers, mount, Path("/mcp/srv/tools/act"), who=ANN, words=("--json", "-")
            )
            is True
        )

        # Thread offload path (normal and TimeoutError).
        monkeypatch.setattr(call_module, "_CHECK_OFFLOAD_VALUES", 2)
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers,
                mount,
                Path("/mcp/srv/tools/act"),
                who=ANN,
                words=("--json", "-"),
                places=fs._tool_places,
            )
            is True
        )

        async def _timeout_thread(*_a: Any, **_kw: Any) -> Any:
            raise TimeoutError

        monkeypatch.setattr(tool_input_module, "run_in_tool_thread", _timeout_thread)
        assert (
            await call_module.answer_mcp_takes_stdin(
                servers,
                mount,
                Path("/mcp/srv/tools/act"),
                who=ANN,
                words=("--json", "-"),
                places=fs._tool_places,
            )
            is False
        )
    finally:
        await fs.close()


async def test_exec_admission_help_policy_and_hop_budget_edges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover RungsRefusalError, bad subdir, --help stdin/policy, hop budget, freshness, settle warnings, output cap."""
    mode = ["ok"]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act")])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        if mode[0] == "err":
            raise MCPError(-32602, "bad")
        if mode[0] == "bad_b64":
            return types.CallToolResult(content=[types.ImageContent(type="image", data="!!!", mime_type="image/png")])
        if mode[0] == "img":
            return types.CallToolResult(
                content=[
                    types.ImageContent(type="image", data=base64.b64encode(b"abcd").decode(), mime_type="image/png")
                ]
            )
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("adm-edges", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    seen_help: list[ExecStep] = []
    deny_help = [False]

    @policy
    async def help_policy(step: ExecStep) -> Decision:
        seen_help.append(step)
        return Decision.deny("no help") if deny_help[0] else Decision.allow()

    fs = AsyncVirtualFileSystem(policies=(help_policy,))
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/srv", "ann", "contribute", authority=SYSTEM)
        await fs.grant("/mcp/srv", "bob", "read", authority=SYSTEM)
        bob = Authority.of(Principal("bob"))

        # Unknown server, deeper path, invalid subdir, and non-tool at read rung.
        assert (await fs.exec("/mcp/ghost/tools/act", authority=SYSTEM)).errors[0].kind is ErrorKind.not_found
        assert (await fs.exec("/mcp/srv/tools/act/extra", authority=ANN)).errors[0].kind is ErrorKind.not_found
        assert (await fs.exec("/mcp/srv/bogus", authority=ANN)).errors[0].kind is ErrorKind.not_found
        r_read_dir = await fs.exec("/mcp/srv", authority=bob)
        assert (r_read_dir.exit_code, r_read_dir.errors[0].kind) == (126, ErrorKind.unsupported)
        # A named caller below list at the head is told nothing stands there.
        cy = Authority.of(Principal("cy"))
        assert (await fs.exec("/mcp", authority=cy)).errors[0].kind is ErrorKind.not_found
        # A named caller who may list a server and not read it is refused at a path that is no tool.
        await fs.grant("/mcp/srv", "dee", "list", authority=SYSTEM)
        r_listed = await fs.exec("/mcp/srv", authority=Authority.of(Principal("dee")))
        assert (r_listed.exit_code, r_listed.errors[0].kind) == (126, ErrorKind.permission_denied)

        # --help with stdin refused, --help with policy allowed and denied.
        r_help_stdin = await fs.exec("/mcp/srv/tools/act", ["--help"], stdin=b"x", authority=bob)
        assert (r_help_stdin.success, r_help_stdin.exit_code) == (False, 2)
        r_help_ok = await fs.exec("/mcp/srv/tools/act", ["--help"], authority=bob)
        assert r_help_ok.success and len(seen_help) == 1 and seen_help[0].args == ("--help",)
        deny_help[0] = True
        r_help_deny = await fs.exec("/mcp/srv/tools/act", ["--help"], authority=bob)
        assert (r_help_deny.success, r_help_deny.errors[0].kind) == (False, ErrorKind.policy_denied)
        deny_help[0] = False

        # Bad word option -> prepare_call_input refusal.
        r_bad_opt = await fs.exec("/mcp/srv/tools/act", ["--unknown-flag"], authority=ANN)
        assert (r_bad_opt.success, r_bad_opt.exit_code) == (False, 2)

        # hop_budget exhausted.
        monkeypatch.setattr(call_module, "current_exec_depth", lambda: 10_000)
        r_hop = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_hop.exit_code, r_hop.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        monkeypatch.setattr(call_module, "current_exec_depth", lambda: 0)

        # RungsRefusalError on /mcp and on /mcp/srv/tools/act.
        orig_rungs = call_module.ask_mcp_rungs

        async def _rungs_fail(*_a: Any, **_kw: Any) -> Any:
            raise RungsRefusalError([classified(ErrorKind.backend_unavailable, Path("/mcp"))])

        monkeypatch.setattr(call_module, "ask_mcp_rungs", _rungs_fail)
        assert (await fs.exec("/mcp", authority=ANN)).errors[0].kind is ErrorKind.backend_unavailable
        assert (await fs.exec("/mcp/srv/tools/act", authority=ANN)).errors[0].kind is ErrorKind.backend_unavailable
        monkeypatch.setattr(call_module, "ask_mcp_rungs", orig_rungs)

        # Freshness disconnected and timeout.
        owner = fs._mcp.servers["srv"]
        orig_fresh = owner.ensure_fresh_snapshot

        async def _fresh_disc(_dl: Any) -> Any:
            return "disconnected"

        monkeypatch.setattr(owner, "ensure_fresh_snapshot", _fresh_disc)
        assert (await fs.exec("/mcp/srv/tools/act", authority=ANN)).errors[0].kind is ErrorKind.backend_unavailable

        async def _fresh_to(_dl: Any) -> Any:
            return "timeout"

        monkeypatch.setattr(owner, "ensure_fresh_snapshot", _fresh_to)
        r_fto = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_fto.exit_code, r_fto.errors[0].kind) == (124, ErrorKind.timeout)
        monkeypatch.setattr(owner, "ensure_fresh_snapshot", orig_fresh)

        # settle_claim returning a warning on outcome error and on ReplyRefusal.
        orig_settle = call_module.settle_claim

        async def _warn_settle(*_a: Any, **_kw: Any) -> Any:
            return classified(ErrorKind.unavailable, detail="settle warn", severity=Severity.warning)

        monkeypatch.setattr(call_module, "settle_claim", _warn_settle)
        mode[0] = "err"
        r_err_w = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert len(r_err_w.errors) == 2 and r_err_w.errors[1].severity is Severity.warning
        mode[0] = "bad_b64"
        r_ref_w = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert len(r_ref_w.errors) == 2 and r_ref_w.errors[1].severity is Severity.warning
        monkeypatch.setattr(call_module, "settle_claim", orig_settle)

        # render_reply_stream over output limit with and without session folder.
        mode[0] = "img"
        session = await fs.session("s1", principal="ann")
        orig_render = call_module.render_reply_stream
        monkeypatch.setattr(
            call_module,
            "render_reply_stream",
            lambda parsed, **kw: orig_render(parsed, **kw, output_limit=10),
        )
        r_over_sess = await session.exec("/mcp/srv/tools/act")
        assert (r_over_sess.exit_code, r_over_sess.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        r_over_nosess = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_over_nosess.exit_code, r_over_nosess.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        monkeypatch.setattr(call_module, "render_reply_stream", orig_render)
    finally:
        await fs.close()


async def test_a_number_json_cannot_hold_is_refused_unsent(monkeypatch: pytest.MonkeyPatch) -> None:
    """JSON text may write a number past a float's range; it reads as infinity, and would be sent as ``null``."""
    received: list[Any] = []

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act", schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        received.append(params.arguments)
        return types.CallToolResult(content=[])

    srv = Server("json-range", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "read", authority=SYSTEM)
        for text in ('{"x": 1e400}', '{"x": {"deep": [1, -1e999]}}'):
            for args, stdin in ((["--json", text], None), (["--json", "-"], text.encode())):
                run = await fs.exec("/mcp/srv/tools/act", args, stdin=stdin, authority=ANN)
                assert (run.exit_code, [error.kind for error in run.errors]) == (2, [ErrorKind.invalid]), text
                assert "'x" in run.errors[0].message and "inf" not in run.errors[0].message
        assert received == []
        largest = await fs.exec("/mcp/srv/tools/act", ["--json", '{"x": 1.7976931348623157e308}'], authority=ANN)
        assert largest.success and received == [{"x": 1.7976931348623157e308}]
    finally:
        await fs.close()


async def test_json_text_and_three_checks_edges_and_offload(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cover --json UTF-8/budget/syntax/NaN/non-object/offload and dict cycle/key/list/surrogate/budget checks."""

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act", schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(params.arguments or {}))])

    srv = Server("json-edges", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        # --json edge errors: invalid UTF-8 surrogate, over TOOL_INPUT_BYTES, bad JSON, NaN constant, non-object.
        r_sur = await fs.exec("/mcp/srv/tools/act", ["--json", '{"a":"\ud800"}'], authority=ANN)
        assert (r_sur.exit_code, r_sur.errors[0].kind) == (2, ErrorKind.invalid)
        r_big_txt = await fs.exec(
            "/mcp/srv/tools/act", ["--json", '{"a":"' + "x" * call_module.TOOL_INPUT_BYTES + '"}'], authority=ANN
        )
        assert (r_big_txt.exit_code, r_big_txt.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        r_bad_json = await fs.exec("/mcp/srv/tools/act", ["--json", "{broken"], authority=ANN)
        assert (r_bad_json.exit_code, r_bad_json.errors[0].kind) == (2, ErrorKind.invalid)
        r_nan = await fs.exec("/mcp/srv/tools/act", ["--json", '{"a":NaN}'], authority=ANN)
        assert (r_nan.exit_code, r_nan.errors[0].kind) == (2, ErrorKind.invalid)
        r_arr = await fs.exec("/mcp/srv/tools/act", ["--json", "[1,2]"], authority=ANN)
        assert (r_arr.exit_code, r_arr.errors[0].kind) == (2, ErrorKind.invalid)

        # Valid finite float and list values via arguments=.
        r_ok = await fs.exec("/mcp/srv/tools/act", arguments={"n": 1.5, "xs": [1, 2.5]}, authority=ANN)
        assert r_ok.success and json.loads(r_ok.stdout) == {"n": 1.5, "xs": [1, 2.5]}

        # Dict cycle, list cycle, non-str dict key, lone surrogate in dict, and encoded bytes over TOOL_INPUT_BYTES.
        cyc_d: dict[str, Any] = {}
        cyc_d["self"] = cyc_d
        assert (await fs.exec("/mcp/srv/tools/act", arguments=cyc_d, authority=ANN)).errors[0].kind is ErrorKind.invalid

        cyc_l: list[Any] = []
        cyc_l.append(cyc_l)
        assert (await fs.exec("/mcp/srv/tools/act", arguments={"xs": cyc_l}, authority=ANN)).errors[
            0
        ].kind is ErrorKind.invalid

        bad_key: dict[Any, Any] = {"nested": {1: "v"}}
        assert (await fs.exec("/mcp/srv/tools/act", arguments=bad_key, authority=ANN)).errors[
            0
        ].kind is ErrorKind.invalid

        r_dict_sur = await fs.exec("/mcp/srv/tools/act", arguments={"s": "\ud800"}, authority=ANN)
        assert (r_dict_sur.exit_code, r_dict_sur.errors[0].kind) == (2, ErrorKind.invalid)

        r_dict_big = await fs.exec(
            "/mcp/srv/tools/act", arguments={"s": "x" * call_module.TOOL_INPUT_BYTES}, authority=ANN
        )
        assert (r_dict_big.exit_code, r_dict_big.errors[0].kind) == (137, ErrorKind.budget_exhausted)

        # Offloaded json_text and offloaded arguments (both success and TimeoutError).
        monkeypatch.setattr(call_module, "_CHECK_OFFLOAD_BYTES", 2)
        monkeypatch.setattr(call_module, "_CHECK_OFFLOAD_VALUES", 2)
        assert (await fs.exec("/mcp/srv/tools/act", ["--json", '{"k":"v"}'], authority=ANN)).success
        assert (await fs.exec("/mcp/srv/tools/act", arguments={"a": 1, "b": 2}, authority=ANN)).success

        async def _timeout_offload(*_a: Any, **_kw: Any) -> Any:
            raise TimeoutError

        monkeypatch.setattr(call_module, "run_in_tool_thread", _timeout_offload)
        r_to1 = await fs.exec("/mcp/srv/tools/act", ["--json", '{"k":"v"}'], authority=ANN)
        assert (r_to1.exit_code, r_to1.errors[0].kind) == (124, ErrorKind.timeout)
        r_to2 = await fs.exec("/mcp/srv/tools/act", arguments={"a": 1, "b": 2}, authority=ANN)
        assert (r_to2.exit_code, r_to2.errors[0].kind) == (124, ErrorKind.timeout)
    finally:
        await fs.close()


async def test_http_sse_replies_ping_resumption_and_stateful_404_regression(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cover HTTP SSE truncated/unreadable/EOF, ping response POST, Last-Event-ID resumption, and stateful 404 RPC."""
    mode = ["ok"]
    init_count = [0]

    class _Stream(httpx2.AsyncByteStream):
        def __init__(self, chunks: list[bytes], *, drop: bool = False) -> None:
            self._chunks = chunks
            self._drop = drop

        async def __aiter__(self) -> AsyncGenerator[bytes, None]:
            for item in self._chunks:
                yield item
            if self._drop:
                raise httpx2.ReadError("sse drop")

        async def aclose(self) -> None:
            return None

    class _MockHttp(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "GET":
                if request.headers.get("last-event-id") == "ev-ok":
                    payload = (
                        b'event: message\ndata: {"jsonrpc":"2.0","id":'
                        + str(last_call_id[0]).encode()
                        + b',"error":{"code":-32602,"message":"resumed invalid"}}\n\n'
                    )
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([payload]),
                        request=request,
                    )
                if request.headers.get("last-event-id") == "ev-500":
                    return httpx2.Response(500, request=request)
                return httpx2.Response(405, request=request)
            if request.method == "DELETE":
                return httpx2.Response(204, request=request)
            body = json.loads(request.content.decode("utf-8"))
            method = body.get("method")
            req_id = body.get("id")
            if method is None:
                # Server-to-client ping response POST answered with 202 Accepted.
                return httpx2.Response(202, request=request)
            if method == "server/discover":
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=_jsonrpc_err(req_id, -32601, "Method not found"),
                    request=request,
                )
            if method == "initialize":
                init_count[0] += 1
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json", "mcp-session-id": f"sess-{init_count[0]}"},
                    content=_jsonrpc_ok(
                        req_id,
                        {
                            "protocolVersion": "2025-06-18",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "sse-mock", "version": "1.0"},
                        },
                    ),
                    request=request,
                )
            if method in ("notifications/initialized", "notifications/cancelled"):
                return httpx2.Response(202, request=request)
            if method == "tools/list":
                return httpx2.Response(
                    200,
                    headers={"content-type": "application/json"},
                    content=_jsonrpc_ok(req_id, {"tools": [{"name": "act", "inputSchema": {"type": "object"}}]}),
                    request=request,
                )
            if method == "tools/call":
                last_call_id[0] = req_id
                m = mode[0]
                if m == "ok":
                    return httpx2.Response(
                        200,
                        headers={"content-type": "application/json"},
                        content=_jsonrpc_ok(req_id, {"content": [{"type": "text", "text": "ok"}]}),
                        request=request,
                    )
                if m == "sse_truncated":
                    trunc_line = b'event: message\ndata: {"jsonrpc":"2.0","id":' + str(req_id).encode() + b',"res\n\n'
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([trunc_line]),
                        request=request,
                    )
                if m == "sse_non_rpc_json":
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([b'event: message\ndata: {"foo":1}\n\n']),
                        request=request,
                    )
                if m == "sse_bad_block":
                    bad = json.dumps(
                        {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "bogus"}]}}
                    ).encode()
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([b"event: message\ndata: " + bad + b"\n\n"]),
                        request=request,
                    )
                if m == "sse_eof":
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([b": keepalive\n\n"]),
                        request=request,
                    )
                if m == "404_rpc":
                    return httpx2.Response(
                        404,
                        headers={"content-type": "application/json"},
                        content=_jsonrpc_err(req_id, -32601, "missing on server"),
                        request=request,
                    )
                if m == "sse_ping_then_err":
                    ping = b'event: message\ndata: {"jsonrpc":"2.0","id":77,"method":"ping"}\n\n'
                    err = (
                        b'event: message\ndata: {"jsonrpc":"2.0","id":'
                        + str(req_id).encode()
                        + b',"error":{"code":-32602,"message":"bad after ping"}}\n\n'
                    )
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([ping, err]),
                        request=request,
                    )
                if m == "sse_resume_ok":
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([b"id: ev-ok\nretry: 1\n\n"], drop=True),
                        request=request,
                    )
                if m == "sse_resume_500":
                    return httpx2.Response(
                        200,
                        headers={"content-type": "text/event-stream"},
                        stream=_Stream([b"id: ev-500\nretry: 1\n\n"], drop=True),
                        request=request,
                    )
            return httpx2.Response(204, request=request)

    last_call_id: list[Any] = [0]
    monkeypatch.setattr(transport_module, "build_http_transport", _MockHttp)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://sse-reg.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        owner = fs._mcp.servers["srv"]
        assert init_count[0] == 1

        # 1. Stateful HTTP 404 carrying JSON-RPC -32601 -> not_found (127), settled, keeps session healthy!
        mode[0] = "404_rpc"
        r_404 = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_404.exit_code, r_404.errors[0].kind) == (127, ErrorKind.not_found)
        assert owner.is_connected is True
        mode[0] = "ok"
        r_after_404 = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert r_after_404.success and init_count[0] == 1

        # 2. HTTP 200 text/event-stream truncated JSON -> in_doubt (1), unsettled, no SDK/Pydantic leak.
        mode[0] = "sse_truncated"
        r_trunc = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_trunc.exit_code, r_trunc.errors[0].kind) == (1, ErrorKind.in_doubt)
        assert transport_module.IN_DOUBT_DETAIL in r_trunc.errors[0].message
        assert "Pydantic" not in r_trunc.errors[0].message and "parse" not in r_trunc.errors[0].message.lower()

        # 3. HTTP 200 text/event-stream valid non-JSON-RPC JSON -> backend_unavailable (1), settled.
        mode[0] = "sse_non_rpc_json"
        r_nonrpc = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_nonrpc.exit_code, r_nonrpc.errors[0].kind) == (1, ErrorKind.backend_unavailable)
        assert transport_module.UNREADABLE_REPLY_DETAIL in r_nonrpc.errors[0].message

        # 4. HTTP 200 text/event-stream valid result with bad content block -> backend_unavailable (1), settled.
        mode[0] = "sse_bad_block"
        r_badblk = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_badblk.exit_code, r_badblk.errors[0].kind) == (1, ErrorKind.backend_unavailable)
        assert transport_module.UNREADABLE_REPLY_DETAIL in r_badblk.errors[0].message

        # 5. Server-to-client ping on POST SSE followed by -32602 -> invalid (2), settled (not 202 in_doubt).
        mode[0] = "sse_ping_then_err"
        r_ping = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_ping.exit_code, r_ping.errors[0].kind) == (2, ErrorKind.invalid)
        assert "bad after ping" in r_ping.errors[0].message

        # 6. Last-Event-ID resumption succeeding with -32602 -> invalid (2), settled.
        mode[0] = "sse_resume_ok"
        r_res_ok = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_res_ok.exit_code, r_res_ok.errors[0].kind) == (2, ErrorKind.invalid)
        assert "resumed invalid" in r_res_ok.errors[0].message

        # 7. Last-Event-ID resumption failing (500) -> in_doubt (1), unsettled.
        mode[0] = "sse_resume_500"
        r_res_500 = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_res_500.exit_code, r_res_500.errors[0].kind) == (1, ErrorKind.in_doubt)

        # 8. HTTP 200 text/event-stream clean EOF with no reply -> in_doubt (1), unsettled, breaks connection.
        mode[0] = "sse_eof"
        r_eof = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert (r_eof.exit_code, r_eof.errors[0].kind) == (1, ErrorKind.in_doubt)

        claims = await _claims(fs)
        settled_flags = [row["answered_at"] is not None for row in claims]
        # Calls: 404_rpc(T), ok(T), sse_trunc(F), non_rpc(T), bad_block(T), ping(T), res_ok(T), res_500(F), eof(F).
        assert settled_flags == [True, True, False, True, True, True, True, False, False]
    finally:
        await fs.close()


async def test_a_successful_sse_reply_is_parsed_only_by_the_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    """vfs's observer parses no byte of an SSE reply that answers the call; the SDK's parse is the only one."""
    text = "x" * 200_000

    def on_call(req_id: Any, _params: dict[str, Any], request: httpx2.Request) -> httpx2.Response:
        note = {"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": "hi"}}
        ping = b"event: message\ndata: " + json.dumps(note).encode() + b"\n\n"
        reply = b"event: message\ndata: " + _jsonrpc_ok(req_id, {"content": [{"type": "text", "text": text}]})
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=ping + reply + b"\n\n", request=request
        )

    monkeypatch.setattr(transport_module, "build_http_transport", lambda: _make_http_mock(on_call))
    parsed_sizes: list[int] = []

    class _CountingJson:
        @staticmethod
        def loads(data: Any) -> Any:
            parsed_sizes.append(len(data))
            return json.loads(data)

    monkeypatch.setattr(transport_module, "json", _CountingJson)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://sse-ok.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        parsed_sizes.clear()
        r = await fs.exec("/mcp/srv/tools/act", authority=ANN)
        assert r.success and r.stdout == text + "\n"
        assert parsed_sizes and max(parsed_sizes) < 1_000
    finally:
        await fs.close()


async def test_every_spelling_refuses_the_same_nesting_depths(monkeypatch: pytest.MonkeyPatch) -> None:
    """``arguments=``, ``--json`` text and connected input share the parser's nesting limit and its one refusal."""
    sent = [0]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act", schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        sent[0] += 1
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("depth", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
        # 200 is the parser's last depth; 10,000 is past what json.dumps itself can write.
        for depth, sends in ((129, True), (200, True), (201, False), (10_000, False)):
            obj: Any = 1
            for _ in range(depth):
                obj = {"k": obj}
            text = '{"k":' * depth + "1" + "}" * depth
            before = sent[0]
            runs = [
                await fs.exec("/mcp/srv/tools/act", arguments=obj, authority=ANN),
                await fs.exec("/mcp/srv/tools/act", ["--json", text], authority=ANN),
                await fs.exec("/mcp/srv/tools/act", ["--json", "-"], stdin=text.encode(), authority=ANN),
            ]
            answers = [(r.exit_code, [(e.kind, e.message) for e in r.errors]) for r in runs]
            assert answers[0] == answers[1] == answers[2], (depth, answers)
            if sends:
                assert answers[0] == (0, []) and sent[0] == before + 3, depth
            else:
                assert answers[0] == (2, [(ErrorKind.invalid, "Invalid: arguments must be valid JSON")]), depth
                assert sent[0] == before, depth
    finally:
        await fs.close()


async def test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cover depth-300 refusal, shared-ref DAG offload/budget, key-naming, unsent prep timeout, and failed-save cap."""
    sent = [0]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("act", schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        sent[0] += 1
        if (params.arguments or {}).get("mode") == "img":
            img_b64 = base64.b64encode(b"img").decode()
            return types.CallToolResult(content=[types.ImageContent(type="image", data=img_b64, mime_type="image/png")])
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    srv = Server("input-reg", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    _patch_inproc(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("srv", "https://srv.example/mcp")
        await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)

        # 1. Depth-300 JSON via arguments= and --json refused before claim commit; connection stays healthy.
        deep: dict[str, Any] = {"leaf": 1}
        for _ in range(300):
            deep = {"k": deep}
        r_deep_dict = await fs.exec("/mcp/srv/tools/act", arguments=deep, authority=ANN)
        assert (r_deep_dict.exit_code, r_deep_dict.errors[0].kind) == (2, ErrorKind.invalid)
        deep_str = '{"k":' * 300 + "1" + "}" * 300
        r_deep_json = await fs.exec("/mcp/srv/tools/act", ["--json", deep_str], authority=ANN)
        assert (r_deep_json.exit_code, r_deep_json.errors[0].kind) == (2, ErrorKind.invalid)
        assert r_deep_dict.errors[0].message == r_deep_json.errors[0].message
        assert sent[0] == 0 and await _claims(fs) == []

        # Bystander succeeds immediately on the same healthy connection.
        r_bystander = await fs.exec("/mcp/srv/tools/act", arguments={"t": (1, 2)}, authority=ANN)
        assert r_bystander.success and sent[0] == 1

        # 2. Single-key huge string and 30-level shared-ref DAG offload to tool thread; DAG hits budget_exhausted (137).
        offloads = [0]
        orig_run_thread = call_module.run_in_tool_thread

        async def _spy_thread(*args: Any, **kwargs: Any) -> Any:
            offloads[0] += 1
            return await orig_run_thread(*args, **kwargs)

        monkeypatch.setattr(call_module, "run_in_tool_thread", _spy_thread)
        r_big_str = await fs.exec("/mcp/srv/tools/act", arguments={"blob": "x" * 300_000}, authority=ANN)
        assert r_big_str.success and offloads[0] == 1

        dag: dict[str, Any] = {"x": "a" * 1024}
        for _ in range(30):
            dag = {"a": dag, "b": dag}
        r_dag = await fs.exec("/mcp/srv/tools/act", arguments=dag, authority=ANN)
        assert (r_dag.exit_code, r_dag.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        assert offloads[0] == 2

        # Escaped control bytes pass lower-bound walk_arguments and hit post-dumps TOOL_INPUT_BYTES check;
        # container and dict-key boundaries hit walk_arguments max_bytes directly.
        r_escaped = await fs.exec(
            "/mcp/srv/tools/act",
            arguments={"s": "\x01" * (call_module.TOOL_INPUT_BYTES // 5 + 1)},
            authority=ANN,
        )
        assert (r_escaped.exit_code, r_escaped.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        container_issue = tool_input_module.walk_arguments({"a": {}}, value_cap=None, char_cap=None, max_bytes=6)
        assert container_issue == tool_input_module.ArgumentIssue((), "input_budget")
        key_issue = tool_input_module.walk_arguments({"abcdef": 1}, value_cap=None, char_cap=None, max_bytes=5)
        assert key_issue == tool_input_module.ArgumentIssue((), "input_budget")
        monkeypatch.setattr(call_module, "run_in_tool_thread", orig_run_thread)

        # 3. Key-naming on --json NaN, surrogate value, surrogate key (no value leak), and >4300-digit int.
        r_nan = await fs.exec("/mcp/srv/tools/act", ["--json", '{"bad_key": NaN}'], authority=ANN)
        assert (r_nan.exit_code, r_nan.errors[0].kind) == (2, ErrorKind.invalid)
        assert "'bad_key'" in r_nan.errors[0].message and "NaN" not in r_nan.errors[0].message

        r_sur_val = await fs.exec("/mcp/srv/tools/act", arguments={"bad_key": "\ud800"}, authority=ANN)
        assert (r_sur_val.exit_code, r_sur_val.errors[0].kind) == (2, ErrorKind.invalid)
        assert "'bad_key'" in r_sur_val.errors[0].message

        r_sur_key = await fs.exec("/mcp/srv/tools/act", arguments={"\ud800": "top-secret"}, authority=ANN)
        assert (r_sur_key.exit_code, r_sur_key.errors[0].kind) == (2, ErrorKind.invalid)
        assert "top-secret" not in r_sur_key.errors[0].message

        r_big_int = await fs.exec("/mcp/srv/tools/act", arguments={"huge_key": 10**5000}, authority=ANN)
        assert (r_big_int.exit_code, r_big_int.errors[0].kind) == (2, ErrorKind.invalid)
        assert "'huge_key'" in r_big_int.errors[0].message

        # 4. Pre-send offload timeout in prepare_call_input says "the call was not sent" (never "may still be running").
        async def _timeout_prep(*_a: Any, **_kw: Any) -> Any:
            raise TimeoutError

        monkeypatch.setattr(tool_input_module, "run_in_tool_thread", _timeout_prep)
        r_prep_to = await fs.exec(
            "/mcp/srv/tools/act",
            ["--json", "-"],
            stdin=b'{"x":"' + b"a" * 300_000 + b'"}',
            authority=ANN,
        )
        assert (r_prep_to.exit_code, r_prep_to.errors[0].kind) == (124, ErrorKind.timeout)
        assert "the call was not sent" in r_prep_to.errors[0].message
        monkeypatch.undo()
        _patch_inproc(monkeypatch, lambda _t: srv)

        # 5. Failed block save whose save_failed fallback exceeds output limit settles claim and returns 137.
        session = await fs.session("s-fail-cap", principal="ann")

        async def _fail_write(*_a: Any, **_kw: Any) -> Any:
            return refused("write", classified(ErrorKind.unavailable, detail="disk full"))

        orig_render = call_module.render_reply_stream

        def _cap_on_fail(parsed: Any, **kw: Any) -> Any:
            if kw.get("save_failed"):
                return orig_render(parsed, **kw, output_limit=5)
            return orig_render(parsed, **kw)

        monkeypatch.setattr(fs, "write", _fail_write)
        monkeypatch.setattr(call_module, "render_reply_stream", _cap_on_fail)
        r_fail_cap = await session.exec("/mcp/srv/tools/act", arguments={"mode": "img"})
        assert (r_fail_cap.exit_code, r_fail_cap.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        claims = await _claims(fs)
        assert claims[-1]["answered_at"] is not None and claims[-1]["exit_code"] == 137
    finally:
        await fs.close()
