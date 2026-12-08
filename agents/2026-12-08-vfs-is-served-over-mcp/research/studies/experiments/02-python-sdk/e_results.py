"""Experiment (e): what a low-level `on_call_tool` handler may return, what happens when it raises,
and what each revision's surface keeps of a tool and of a result.

Served stateless with JSON responses and no auth; every case is sent on both protocol eras.
"""

from __future__ import annotations

import asyncio
import json
import logging

import httpx2
import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.shared.exceptions import MCPError
from mcp_types import methods

from harness import ACCEPT, free_port, legacy_call, modern_body, modern_headers, serving

OUTPUT = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
INPUT = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
RICH = types.Tool(
    name="rich",
    title="Rich tool",
    description="Every optional field set.",
    input_schema=INPUT,
    output_schema=OUTPUT,
    annotations=types.ToolAnnotations(read_only_hint=True),
)
CASES = ["model", "dict", "dict_extra", "is_error", "none", "list", "structured_bad", "structured_list", "raise", "mcp_error"]


async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[RICH])


async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams):
    text = [types.TextContent(text="ok")]
    match params.name:
        case "model":
            return types.CallToolResult(content=text, structured_content={"n": 1})
        case "dict":
            return {"content": [{"type": "text", "text": "ok"}]}
        case "dict_extra":
            return {"content": [{"type": "text", "text": "ok"}], "structuredContent": {"n": 1}, "bogus": 1}
        case "is_error":
            return types.CallToolResult(content=text, is_error=True)
        case "none":
            return None
        case "list":
            return text
        case "structured_bad":
            return types.CallToolResult(content=text, structured_content={"n": "not an integer"})
        case "structured_list":
            return types.CallToolResult(content=text, structured_content=[1, 2])
        case "raise":
            raise RuntimeError("secret detail: /srv/data/key.pem")
        case "mcp_error":
            raise MCPError(code=types.INVALID_PARAMS, message="unknown tool")
    return types.CallToolResult(content=[types.TextContent(text=f"handler saw arguments {params.arguments}")])


async def main() -> None:
    logging.disable(logging.CRITICAL)
    port = free_port()
    server = Server("probe", version="0.0.1", on_list_tools=list_tools, on_call_tool=call_tool)
    app = server.streamable_http_app(json_response=True, stateless_http=True)
    async with serving(app, port), httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
        for name in CASES:
            old = await http.post("/mcp", json=legacy_call(name), headers={**ACCEPT, "mcp-protocol-version": "2025-11-25"})
            new = await http.post(
                "/mcp", json=modern_body("tools/call", {"name": name, "arguments": {}}), headers=modern_headers("tools/call", name)
            )
            new_body = new.json()
            new_body.get("result", {}).pop("_meta", None)
            print(f"{name}\n  2025-11-25 -> {old.status_code} {old.text}\n  2026-07-28 -> {new.status_code} {json.dumps(new_body, separators=(',', ':'))}")
        bad_args = await http.post("/mcp", json=legacy_call("rich", {"text": 5, "extra": True}), headers=ACCEPT)
        print(f"arguments that break inputSchema -> {bad_args.status_code} {bad_args.text}")
        unknown = await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "resources/list"}, headers=ACCEPT)
        print(f"a method with no handler -> {unknown.status_code} {unknown.text}")
        for revision in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
            listed = await http.post(
                "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={**ACCEPT, "mcp-protocol-version": revision}
            )
            called = await http.post("/mcp", json=legacy_call("model"), headers={**ACCEPT, "mcp-protocol-version": revision})
            print(f"{revision}\n  tool keys   {sorted(listed.json()['result']['tools'][0])}\n  result keys {sorted(called.json()['result'])}")
        listed = await http.post("/mcp", json=modern_body("tools/list"), headers=modern_headers("tools/list"))
        called = await http.post(
            "/mcp", json=modern_body("tools/call", {"name": "model", "arguments": {}}), headers=modern_headers("tools/call", "model")
        )
        print(f"2026-07-28\n  tool keys   {sorted(listed.json()['result']['tools'][0])}\n  result keys {sorted(called.json()['result'])}")
        bogus = await http.post("/mcp", json=legacy_call("model"), headers={**ACCEPT, "mcp-protocol-version": "2099-01-01"})
        print(f"an unknown MCP-Protocol-Version header -> {bogus.status_code} {bogus.text}")
    full = {"content": [{"type": "text", "text": "ok"}], "structuredContent": {"n": 1}, "isError": False, "resultType": "complete", "bogus": 1}
    for revision in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"):
        kept = methods.serialize_server_result("tools/call", revision, full)
        print(f"serialize_server_result('tools/call', {revision!r}) keeps {sorted(kept)}")
    print("same surface model for the four handshake revisions:", len({id(methods.SERVER_RESULTS[("tools/call", r)]) for r in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")}) == 1)


if __name__ == "__main__":
    asyncio.run(main())
