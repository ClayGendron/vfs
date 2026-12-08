"""Throwaway spike: vfs served over MCP on the SDK's low-level server, both transports.

Nothing here is the design. It exists to learn what the SDK asks of a server
that owns its own tool table and names a caller for each request.

    python serve_spike.py stdio          # the cli list over stdio, as service:mcp for "alice"
    python serve_spike.py http 8765      # /mcp (cli) and /mcp/verbs over HTTP, tokens checked
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from typing import TYPE_CHECKING, Any, Literal

import mcp.types as types
import uvicorn
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from vfs import AsyncVirtualFileSystem, Authority, Principal, authority_from_token
from vfs.mcp import PyJWTVerifier
from vfs.mcp.adapter import to_call_tool_result
from vfs.result_errors import ResultError

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

SCOPE_KEY = "vfs.authority"
MCP_ACTOR = Principal("service:mcp", kind="service")

CLI_TOOL = types.Tool(
    name="cli",
    description="Run one line of bash in the file system and return what it prints.",
    input_schema={
        "type": "object",
        "properties": {
            "line": {"type": "string"},
            "cwd": {"type": "string", "default": "/"},
            "timeout_ms": {"type": "integer", "minimum": 1},
        },
        "required": ["line"],
        "additionalProperties": False,
    },
)

VERB_TOOLS = [
    types.Tool(
        name="read",
        description="Read one file.",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    ),
    types.Tool(
        name="ls",
        description="List a directory.",
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    ),
]


# ---------------------------------------------------------------------------
# One server per tool list
# ---------------------------------------------------------------------------


def make_server(
    fs: AsyncVirtualFileSystem, which: Literal["cli", "verbs"], fixed: Authority | None, seen: list[dict[str, Any]]
) -> Server:
    """A low-level server offering the ``cli`` list or the verbs list; *fixed* is the stdio caller."""
    tools = [CLI_TOOL] if which == "cli" else VERB_TOOLS
    names = {tool.name for tool in tools}

    def caller(ctx: ServerRequestContext) -> Authority:
        if fixed is not None:
            return fixed
        return ctx.request.scope[SCOPE_KEY]

    async def on_list_tools(ctx: ServerRequestContext, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def on_call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        if params.name not in names:
            raise ValueError(f"unknown tool: {params.name}")
        who = caller(ctx)
        args = dict(params.arguments or {})
        seen.append(
            {
                "tool": params.name,
                "revision": ctx.protocol_version,
                "subjects": who.subject_names,
                "actor": who.actor.sub,
                "meta": None if ctx.meta is None else dict(ctx.meta),
                "client": _client_info(ctx),
            }
        )
        if params.name == "cli":
            answer = await fs.cli(args["line"], cwd=args.get("cwd", "/"), authority=who)
        else:
            answer = await getattr(fs, params.name)(**args, authority=who)
        return to_call_tool_result(answer, revision=ctx.protocol_version)

    return Server(f"vfs-{which}", on_list_tools=on_list_tools, on_call_tool=on_call_tool)


def _client_info(ctx: ServerRequestContext) -> object:
    params = getattr(ctx.session, "client_params", None)
    info = getattr(params, "client_info", None)
    return None if info is None else info.model_dump(exclude_none=True)


# ---------------------------------------------------------------------------
# stdio
# ---------------------------------------------------------------------------


async def serve_stdio(fs: AsyncVirtualFileSystem, subject: Principal) -> None:
    """Serve the cli list on stdin and stdout as the MCP actor working for *subject*."""
    authority = Authority.on_behalf_of({subject}, actor=MCP_ACTOR)
    server = make_server(fs, "cli", authority, [])
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


# ---------------------------------------------------------------------------
# HTTP: one gate names the caller of each request, two addresses, no session
# ---------------------------------------------------------------------------


class Gate:
    """Names the caller of one HTTP request before the MCP app sees it, or answers 401 or 400."""

    def __init__(self, app: ASGIApp, verifier: PyJWTVerifier, *, allow_anonymous: bool, metadata_url: str) -> None:
        self.app = app
        self.verifier = verifier
        self.allow_anonymous = allow_anonymous
        self.metadata_url = metadata_url

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = [value for key, value in scope["headers"] if key == b"authorization"]
        if not headers:
            if not self.allow_anonymous:
                await self._refuse(scope, receive, send)
                return
            authority = Authority.anonymous()
        else:
            authority = await self._proven(headers)
            if authority is None:
                await self._refuse(scope, receive, send)
                return
            if isinstance(authority, ResultError):
                await JSONResponse({"error": "vfs.invalid"}, status_code=400)(scope, receive, send)
                return
        scope[SCOPE_KEY] = authority
        await self.app(scope, receive, send)

    async def _proven(self, headers: list[bytes]) -> Authority | ResultError | None:
        if len(headers) != 1:
            return None
        scheme, _, token = headers[0].decode("latin-1").partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None
        claims = await self.verifier.verify_token(token)
        if isinstance(claims, ResultError):
            return None
        return on_behalf(claims)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        challenge = f'Bearer resource_metadata="{self.metadata_url}"'
        response = JSONResponse(
            {"error": "vfs.unauthenticated"}, status_code=401, headers={"WWW-Authenticate": challenge}
        )
        await response(scope, receive, send)


def on_behalf(claims: dict[str, object]) -> Authority | ResultError:
    """The token's subject, with the actor from ``act``, else ``client_id``, else the fixed MCP actor."""
    proven = authority_from_token(claims)
    if isinstance(proven, ResultError):
        return proven
    if "act" in claims:
        return Authority.on_behalf_of(proven.subjects, actor=proven.actor, source_identity=proven.source_identity)
    client_id = claims.get("client_id")
    actor = Principal(client_id, kind="service") if isinstance(client_id, str) and client_id else MCP_ACTOR
    return Authority.on_behalf_of(proven.subjects, actor=actor, source_identity=proven.source_identity)


def http_app(
    fs: AsyncVirtualFileSystem,
    verifier: PyJWTVerifier,
    *,
    allow_anonymous: bool,
    base_url: str,
    issuer: str,
    seen: list[dict[str, Any]],
    security: Any = None,
) -> Starlette:
    """One app answering the cli list at ``/mcp`` and the verbs list at ``/mcp/verbs``, with no session."""
    metadata_url = f"{base_url}/.well-known/oauth-protected-resource/mcp"
    managers = [
        StreamableHTTPSessionManager(
            make_server(fs, which, None, seen), stateless=True, json_response=True, security_settings=security
        )
        for which in ("cli", "verbs")
    ]

    def gated(manager: StreamableHTTPSessionManager) -> Gate:
        return Gate(
            StreamableHTTPASGIApp(manager), verifier, allow_anonymous=allow_anonymous, metadata_url=metadata_url
        )

    async def metadata(request: object) -> JSONResponse:
        return JSONResponse({"resource": f"{base_url}/mcp", "authorization_servers": [issuer]})

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette):  # noqa: ANN202
        async with contextlib.AsyncExitStack() as stack:
            for manager in managers:
                await stack.enter_async_context(manager.run())
            yield

    return Starlette(
        routes=[
            Route("/mcp", endpoint=gated(managers[0])),
            Route("/mcp/verbs", endpoint=gated(managers[1])),
            Route("/.well-known/oauth-protected-resource/mcp", endpoint=metadata),
        ],
        lifespan=lifespan,
    )


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------


async def demo_fs() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    await fs.write(path="/notes/a.md", content="needle in a\n", parents=True, authority=system)
    await fs.write(path="/notes/b.md", content="hay in b\n", parents=True, authority=system)
    return fs


async def main() -> None:
    fs = await demo_fs()
    if sys.argv[1] == "stdio":
        await fs.grant("/", Principal("alice"), "read_write", authority=Authority.system())
        await serve_stdio(fs, Principal("alice"))
        return
    port = int(sys.argv[2])
    pem = open(sys.argv[3], "rb").read()
    verifier = PyJWTVerifier(issuer="https://issuer.test", audience="vfs", public_key=pem)
    seen: list[dict[str, Any]] = []
    app = http_app(
        fs,
        verifier,
        allow_anonymous="--anon" in sys.argv,
        base_url=f"http://127.0.0.1:{port}",
        issuer="https://issuer.test",
        seen=seen,
    )
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    try:
        await uvicorn.Server(config).serve()
    finally:
        print(json.dumps(seen), file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main())
