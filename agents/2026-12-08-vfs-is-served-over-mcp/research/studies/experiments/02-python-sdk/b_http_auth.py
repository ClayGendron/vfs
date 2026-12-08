"""Experiment (b): one low-level server over Streamable HTTP, stateless, JSON responses, behind a token verifier.

Shows the status and headers the SDK's own auth stack answers with for no header, a malformed header,
a rejected token, an expired token, a token without the required scope and a good token, on both
protocol eras; then the RFC 9728 metadata route, the Host and Origin checks, and the SDK client.
"""

from __future__ import annotations

import asyncio
import warnings

import httpx2
import mcp_types as types
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from harness import ACCEPT, free_port, legacy_call, modern_body, modern_headers, serving

WHOAMI = types.Tool(name="whoami", description="Name the caller.", input_schema={"type": "object"})


class StaticVerifier:
    """Satisfies `mcp.server.auth.provider.TokenVerifier` structurally: one async method."""

    def __init__(self, resource: str) -> None:
        self.resource = resource

    async def verify_token(self, token: str) -> AccessToken | None:
        if token == "boom":
            raise RuntimeError("verifier backend down")
        scopes = {"good": ["vfs"], "noscope": [], "expired": ["vfs"]}.get(token)
        if scopes is None:
            return None
        return AccessToken(
            token=token,
            client_id="client-1",
            scopes=scopes,
            expires_at=1 if token == "expired" else None,
            resource=self.resource,
            subject="alice",
            claims={"iss": "https://idp.example", "act": {"sub": "agent-7"}},
        )


async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[WHOAMI])


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
    by_contextvar = get_access_token()
    by_request = ctx.request.user.access_token if ctx.request is not None else None
    text = (
        f"contextvar subject={by_contextvar.subject if by_contextvar else None} "
        f"request.user subject={by_request.subject if by_request else None} "
        f"act={by_contextvar.claims['act'] if by_contextvar and by_contextvar.claims else None} "
        f"revision={ctx.protocol_version}"
    )
    return types.CallToolResult(content=[types.TextContent(text=text)])


def show(label: str, response: httpx2.Response) -> None:
    wanted = ("www-authenticate", "content-type", "mcp-session-id", "allow")
    headers = {k: v for k, v in response.headers.items() if k in wanted}
    print(f"{label}\n    -> {response.status_code} {headers}\n       {response.text[:230]!r}")


async def main() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    server = Server("probe", version="0.0.1", on_list_tools=list_tools, on_call_tool=call_tool)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        unset = AuthSettings(issuer_url="https://idp.example", resource_server_url=f"{base}/mcp")
    print("AuthSettings with validate_token_resource unset warns:", [type(w.message).__name__ for w in caught])
    del unset
    auth = AuthSettings(
        issuer_url="https://idp.example",
        resource_server_url=f"{base}/mcp",
        required_scopes=["vfs"],
        validate_token_resource=True,
    )
    app = server.streamable_http_app(
        json_response=True, stateless_http=True, auth=auth, token_verifier=StaticVerifier(f"{base}/mcp")
    )
    print("routes:", [getattr(r, "path", r) for r in app.routes])
    cases = [
        ("no Authorization header", {}),
        ("Authorization: Basic abc", {"authorization": "Basic abc"}),
        ("Authorization: Bearer (no token after the scheme)", {"authorization": "Bearer"}),
        ("Authorization: Bearer nonsense", {"authorization": "Bearer nonsense"}),
        ("Authorization: Bearer expired", {"authorization": "Bearer expired"}),
        ("Authorization: Bearer noscope", {"authorization": "Bearer noscope"}),
        ("Authorization: Bearer boom (verifier raises)", {"authorization": "Bearer boom"}),
        ("Authorization: Bearer good", {"authorization": "Bearer good"}),
    ]
    async with serving(app, port), httpx2.AsyncClient(base_url=base) as http:
        for label, extra in cases:
            show(f"[handshake era] {label}", await http.post("/mcp", json=legacy_call("whoami"), headers={**ACCEPT, **extra}))
        for label, extra in cases:
            body = modern_body("tools/call", {"name": "whoami", "arguments": {}})
            headers = {**modern_headers("tools/call", "whoami"), **extra}
            show(f"[2026-07-28] {label}", await http.post("/mcp", json=body, headers=headers))
        good = {"authorization": "Bearer good"}
        show("GET /.well-known/oauth-protected-resource/mcp, no token", await http.get("/.well-known/oauth-protected-resource/mcp"))
        show("GET /.well-known/oauth-protected-resource (no path suffix)", await http.get("/.well-known/oauth-protected-resource"))
        async with http.stream("GET", "/mcp", headers={**ACCEPT, **good}) as stream:
            kept = {k: v for k, v in stream.headers.items() if k in ("content-type", "mcp-session-id")}
            print(f"GET /mcp with a good token, handshake era (headers only; the body is an open stream)\n    -> {stream.status_code} {kept}")
        show("GET /mcp with a good token, 2026-07-28", await http.get("/mcp", headers={**modern_headers("tools/list"), **good}))
        show("DELETE /mcp with a good token", await http.delete("/mcp", headers={**ACCEPT, **good}))
        show("good token, Host: evil.example", await http.post("/mcp", json=legacy_call("whoami"), headers={**ACCEPT, **good, "host": "evil.example"}))
        show("good token, Origin: http://evil.example", await http.post("/mcp", json=legacy_call("whoami"), headers={**ACCEPT, **good, "origin": "http://evil.example"}))
        show("no token, Host: evil.example (which check runs first)", await http.post("/mcp", json=legacy_call("whoami"), headers={**ACCEPT, "host": "evil.example"}))
        show("good token, initialize (handshake)", await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "raw", "version": "0"}}}, headers={**ACCEPT, **good}))
        show("good token, server/discover (2026-07-28)", await http.post("/mcp", json=modern_body("server/discover"), headers={**modern_headers("server/discover"), **good}))
        for mode in ("auto", "legacy"):
            async with httpx2.AsyncClient(headers=good) as authed:
                async with Client(streamable_http_client(f"{base}/mcp", http_client=authed), mode=mode) as client:
                    result = await client.call_tool("whoami", {})
                    print(f"SDK Client mode={mode!r}: negotiated={client.protocol_version} text={result.content[0].text!r}")


if __name__ == "__main__":
    asyncio.run(main())
