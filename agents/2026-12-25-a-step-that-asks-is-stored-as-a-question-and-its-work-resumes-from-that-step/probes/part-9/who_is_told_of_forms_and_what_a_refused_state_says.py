"""Whether one connection can tell a server of form questions call by call, and what tells a refused state from another -32602.

Run with: uv run --no-sync python <this file>. The servers are in this process; nothing is sent over a network. It
uses the SDK's client with the options vfs connects with, and prints capabilities, answers and counts, never a time.
"""

import asyncio
import logging
from contextvars import ContextVar

import mcp_types as types
from mcp import Client
from mcp.server.lowlevel import Server
from mcp.server.request_state import RequestStateBoundary, RequestStateSecurity
from mcp.shared.exceptions import MCPError
from pydantic import TypeAdapter

logging.disable(logging.CRITICAL)
ADAPTER = TypeAdapter(types.CallToolResult | types.InputRequiredResult)
CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
OPTIONS = {"cache": None, "input_required_max_rounds": 0}
FORM = {"type": "object", "properties": {"language": {"type": "string"}}, "required": ["language"]}
ANSWER = {"q1": types.ElicitResult(action="accept", content={"language": "french"})}
CARRIES: ContextVar[bool] = ContextVar("carries_forms", default=False)


def carry_forms(client) -> None:
    """The candidate: the session's stamp is wrapped, and adds the capability to the one request that carries forms."""
    session = client.session
    if session.discover_result is None:
        return
    stamp = session._stamp

    def with_forms(data, opts):
        stamp(data, opts)
        if CARRIES.get():
            meta = data["params"]["_meta"]
            meta[CAPABILITIES] = {**meta[CAPABILITIES], "elicitation": {"form": {}}}

    session._stamp = with_forms


async def send(client, arguments, *, asks=False, answers=None, state=None):
    CARRIES.set(asks)
    params = types.CallToolRequestParams(name="act", arguments=arguments, input_responses=answers, request_state=state)
    try:
        return await client.session.send_request(types.CallToolRequest(params=params), ADAPTER)
    except MCPError as exc:
        return exc.error


def question():
    request = types.ElicitRequest(params=types.ElicitRequestFormParams(message="Which?", requested_schema=FORM))
    return types.InputRequiredResult(input_requests={"q1": request}, request_state="round-1")


def text(words):
    return types.CallToolResult(content=[types.TextContent(type="text", text=words)])


async def on_list_tools(ctx, params):
    return types.ListToolsResult(tools=[types.Tool(name="act", input_schema={"type": "object"})])


def shown(got):
    if isinstance(got, types.ErrorData):
        return f"error {got.code}, data {got.data}"
    return "a question" if isinstance(got, types.InputRequiredResult) else got.content[0].text


async def told() -> None:
    seen = {}

    async def on_call_tool(ctx, params):
        caps = ctx.session.client_capabilities
        may = caps is not None and caps.elicitation is not None and caps.elicitation.form is not None
        seen[params.arguments["n"]] = (may, None if caps is None or caps.elicitation is None else caps.elicitation.url)
        for _ in range(6 - params.arguments["n"]):
            await asyncio.sleep(0)
        return question() if may else text("the default")

    print("== a server that asks where it may, and otherwise goes on with a default")
    for mode in ("legacy", "auto"):
        seen.clear()
        async with Client(Server("srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool), mode=mode, **OPTIONS) as client:
            carry_forms(client)
            calls = [asyncio.create_task(send(client, {"n": n}, asks=n % 2 == 0)) for n in range(6)]
            got = [shown(one) for one in await asyncio.gather(*calls)]
            print(f"  {client.protocol_version}: six calls at once, the even ones may be stopped: {got}")
            print(f"    forms seen by the server: {[seen[n][0] for n in range(6)]}; web addresses: {[seen[n][1] for n in range(6)]}")


async def refused() -> None:
    print("== a tool that acts in its second round and answers -32602, and a state the server refuses")
    for title, own_error, security in (
        ("the tool's own error, after it acted", True, None),
        ("a sealed state past its life", False, RequestStateSecurity.ephemeral(ttl=1e-9)),
    ):
        for by in ("the code alone", "the code and its data"):
            acted = []

            async def on_call_tool(ctx, params, own_error=own_error, acted=acted):
                if params.request_state is None:
                    return question()
                acted.append(1)
                if own_error:
                    raise MCPError(code=types.INVALID_PARAMS, message="that language is not sold here")
                return text("done")

            server = Server("srv", on_list_tools=on_list_tools, on_call_tool=on_call_tool)
            if security is not None:
                server.middleware.append(RequestStateBoundary(security, default_audience="srv"))
            async with Client(server, **OPTIONS) as client:
                carry_forms(client)
                first, rounds, again = await send(client, {}, asks=True), 1, False
                while True:
                    got = await send(client, {}, asks=True, answers=ANSWER, state=first.request_state)
                    rounds += 1
                    data = got.data if isinstance(got, types.ErrorData) else None
                    marked = isinstance(data, dict) and data.get("reason") == "invalid_request_state"
                    is_code = isinstance(got, types.ErrorData) and got.code == types.INVALID_PARAMS
                    if again or not is_code or (by != "the code alone" and not marked):
                        break
                    first, rounds, again = await send(client, {}, asks=True), rounds + 1, True
            print(f"  {title}; started again by {by}: {rounds} rounds, the tool acted {len(acted)} times; {shown(got)}")


async def main() -> None:
    await told()
    await refused()


asyncio.run(main())
