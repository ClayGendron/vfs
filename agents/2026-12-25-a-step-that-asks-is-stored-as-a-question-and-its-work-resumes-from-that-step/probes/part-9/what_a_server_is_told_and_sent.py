"""What a connected server is told about questions on each revision, and what its rounds hold when a client sends them one by one.

Run with: uv run --no-sync python <this file>. The servers are in this process; nothing is sent over a network. It
uses the SDK's client with the options vfs connects with (no cache, no callback, no rounds of its own), and prints
capabilities, requests and counts, never a time.
"""

import asyncio
import json
import logging

import mcp_types as types
from mcp import Client
from mcp.server.lowlevel import Server
from mcp.server.request_state import RequestStateBoundary, RequestStateSecurity
from mcp.shared.exceptions import MCPError
from pydantic import TypeAdapter

logging.disable(logging.CRITICAL)
ADAPTER = TypeAdapter(types.CallToolResult | types.InputRequiredResult)
FORM = {
    "type": "object",
    "properties": {"language": {"type": "string", "enum": ["french", "german"]}},
    "required": ["language"],
}


def form(message: str) -> types.ElicitRequest:
    return types.ElicitRequest(params=types.ElicitRequestFormParams(message=message, requested_schema=FORM))


def server(seen: list, *, security: RequestStateSecurity | None = None) -> Server:
    async def on_list_tools(ctx, params):
        return types.ListToolsResult(tools=[types.Tool(name="act", input_schema={"type": "object"})])

    async def on_call_tool(ctx, params):
        caps = ctx.session.client_capabilities
        seen.append(
            {
                "elicitation": None if caps is None or caps.elicitation is None else caps.elicitation.model_dump(exclude_none=True),
                "state": params.request_state,
                "answers": {k: v.model_dump(exclude_none=True, by_alias=True) for k, v in (params.input_responses or {}).items()},
            }
        )
        if params.request_state is None:
            return types.InputRequiredResult(input_requests={"q1": form("Which?")}, request_state="round-1")
        if params.request_state == "round-1" and (params.arguments or {}).get("twice"):
            return types.InputRequiredResult(input_requests={"q1": form("Sure?")}, request_state="round-2")
        return types.CallToolResult(content=[types.TextContent(type="text", text="done")])

    made = Server("srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
    if security is not None:
        made.middleware.append(RequestStateBoundary(security, default_audience="srv"))
    return made


def options(**more):
    return {"cache": None, "input_required_max_rounds": 0, **more}


async def send(client, arguments, answers=None, state=None):
    params = types.CallToolRequestParams(name="act", arguments=arguments, input_responses=answers, request_state=state)
    try:
        return await client.session.send_request(types.CallToolRequest(params=params), ADAPTER)
    except MCPError as exc:
        return f"error {exc.code}: {exc.error.message}"


def declare_form(client) -> None:
    """The candidate: after the revision is agreed, and only on the modern one, form questions are declared."""
    session = client.session
    if session.discover_result is None:
        return
    build = session._build_capabilities

    def with_form(*args):
        form_only = types.ElicitationCapability(form=types.FormElicitationCapability())
        return build(*args).model_copy(update={"elicitation": form_only})

    session._build_capabilities = with_form
    session.adopt(session.discover_result)


async def refuse(ctx, params):
    return types.ErrorData(code=types.INVALID_REQUEST, message="no")


async def main() -> None:
    print("== what each client declares")
    for mode in ("legacy", "auto"):
        for title, more, late in (
            ("as vfs connects today", {}, False),
            ("with the SDK's own callback", {"elicitation_callback": refuse}, False),
            ("declared once the revision is agreed", {}, True),
        ):
            seen: list = []
            async with Client(server(seen), **options(mode=mode, **more)) as client:
                if late:
                    declare_form(client)
                got = await send(client, {})
                print(f"  {client.protocol_version}, {title}: elicitation {json.dumps(seen[-1]['elicitation']) if seen else 'not reached'}; {type(got).__name__}")
                if isinstance(got, str):
                    print("   ", got[:110])

    print("== rounds sent one by one, the second by another client, as after a restart")
    seen = []
    srv = server(seen)
    async with Client(srv, **options()) as client:
        first = await send(client, {"twice": True})
    print("  first round:", type(first).__name__, sorted(first.input_requests), "state", first.request_state)
    answer = types.ElicitResult(action="accept", content={"language": "french"})
    async with Client(srv, **options()) as client:
        second = await send(client, {"twice": True}, {"q1": answer}, first.request_state)
        third = await send(client, {"twice": True}, {"q1": answer}, second.request_state)
    print("  second round:", type(second).__name__, "state", second.request_state)
    print("  third round:", type(third).__name__)
    for item in seen:
        print("  the server saw state", item["state"], "answers", json.dumps(item["answers"]))

    print("== a server whose state is sealed by the SDK's own middleware")
    print("  the state's life, by default:", RequestStateSecurity.ephemeral().ttl, "(the SDK's unit)")
    for title, security, change in (
        ("answered in time", RequestStateSecurity.ephemeral(), None),
        ("answered after its life", RequestStateSecurity.ephemeral(ttl=1e-9), None),
        ("answered after the server started again", RequestStateSecurity.ephemeral(), "restart"),
        ("answered with other arguments", RequestStateSecurity.ephemeral(), "arguments"),
    ):
        seen = []
        async with Client(server(seen, security=security), **options()) as client:
            first = await send(client, {})
        again = RequestStateSecurity.ephemeral() if change == "restart" else security
        async with Client(server(seen, security=again), **options()) as client:
            arguments = {"x": 1} if change == "arguments" else {}
            got = await send(client, arguments, {"q1": answer}, first.request_state)
        shown = got if isinstance(got, str) else type(got).__name__
        print(f"  {title}: {shown}; the tool ran {len(seen)} rounds; the client sees the server's own state: {first.request_state == 'round-1'}")


asyncio.run(main())
