"""What the served handler sees of a client of an older MCP revision, and of each way to declare elicitation.

The app is the one ``http_app`` builds, with the SDK's sealing middleware
appended and the handler of ``tools/call`` replaced by a stand-in that records
what it was handed. The stand-in answers with ``input_required`` when told to.

Run: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

import httpx2
import mcp.server.request_state as rs
import mcp_types as t

import vfs.mcp.serve  # noqa: F401  (loads the module; the package binds the name to the function)
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.mcp.serve import HttpTransport, http_app

logging.disable(logging.CRITICAL)
serve_mod: Any = sys.modules["vfs.mcp.serve"]
real_build = serve_mod._build_server
SAW: list[tuple[str, Any, str | None]] = []


class Tokens:
    async def verify_token(self, token: str) -> dict[str, object]:
        return {"sub": token, "client_id": "desk"}


def build(fs: Any, **kw: Any) -> Any:
    server = real_build(fs, **kw)
    policy = rs.RequestStateSecurity(keys=[b"k" * 32], bind_principal=lambda _ctx: "ann")
    server.middleware.append(rs.RequestStateBoundary(policy, default_audience="vfs"))

    async def call(ctx: Any, params: t.CallToolRequestParams) -> Any:
        caps = ctx.session.client_capabilities
        SAW.append((ctx.protocol_version, None if caps is None else caps.elicitation, params.request_state))
        if (params.arguments or {}).get("path") == "/ask":
            return t.InputRequiredResult(request_state="plain")
        return t.CallToolResult(content=[t.TextContent(text="done")])

    server.add_request_handler("tools/call", t.CallToolRequestParams, call)
    return server


async def main() -> None:
    serve_mod._build_server = build
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    app = await http_app(fs, HttpTransport(token_verifier=Tokens(), allow_open=True))
    base = {"Accept": "application/json, text/event-stream", "Authorization": "Bearer ann"}

    async def rpc(hc: Any, method: str, params: dict[str, Any], headers: dict[str, str]) -> Any:
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        resp = await hc.post("/mcp/verbs", json=body, headers={**base, **headers})
        text = resp.text
        if not text.startswith("{"):
            text = next(line[6:] for line in text.splitlines() if line.startswith("data: {"))
        return resp, json.loads(text)

    def said(reply: Any) -> str:
        if "error" in reply:
            return f"error {reply['error']['code']} {reply['error']['message']!r}"
        return "result " + ", ".join(sorted(reply["result"]))

    async with (
        app.lifespan(),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as hc,
    ):
        modern = {"MCP-Protocol-Version": "2026-07-28", "MCP-Method": "tools/call", "MCP-Name": "stat"}
        minted = None
        for caps in ({}, {"elicitation": {}}, {"elicitation": {"form": {}}}, {"elicitation": {"url": {}}}):
            meta = {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": caps,
            }
            _, reply = await rpc(hc, "tools/call", {"name": "stat", "arguments": {"path": "/ask"}, "_meta": meta}, modern)
            minted = reply["result"]["requestState"]
            print("2026-07-28, declared", caps, "-> the handler reads", SAW[-1][1])
        for version in ("2025-11-25", "2025-06-18", "2025-03-26"):
            opened, _ = await rpc(
                hc,
                "initialize",
                {"protocolVersion": version, "capabilities": {"elicitation": {}}, "clientInfo": {"name": "old", "version": "1"}},
                {"MCP-Protocol-Version": version},
            )
            head = {"MCP-Protocol-Version": version, "Mcp-Session-Id": opened.headers["mcp-session-id"]}
            await hc.post("/mcp/verbs", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={**base, **head})
            _, asked = await rpc(hc, "tools/call", {"name": "stat", "arguments": {"path": "/ask"}}, head)
            print(version, "| protocol read:", SAW[-1][0], "| elicitation:", SAW[-1][1], "| an input_required answer:", said(asked))
            sent = {"name": "stat", "arguments": {"path": "/ask"}, "requestState": minted}
            before = len(SAW)
            _, carried = await rpc(hc, "tools/call", sent, head)
            print("   a state sealed for the same call:", said(carried), "| handler ran:", len(SAW) - before, "| state read:", SAW[-1][2])
            _, forged = await rpc(hc, "tools/call", {**sent, "requestState": "v1.forged"}, head)
            print("   a forged state:", said(forged))
    await fs.close()


asyncio.run(main())
