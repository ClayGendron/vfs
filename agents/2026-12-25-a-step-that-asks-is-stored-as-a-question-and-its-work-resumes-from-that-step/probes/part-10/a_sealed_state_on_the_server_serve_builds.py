"""What the SDK's sealing middleware does on the low-level server ``serve`` builds.

The app is the one ``http_app`` builds. ``_build_server`` is wrapped: the
SDK's ``RequestStateBoundary`` is appended to the server's middleware, bound to
the owner key of the request's authority, and the handler of ``tools/call`` is a
stand-in that asks when it is handed no state and answers with what it was
handed otherwise. Nothing of a job is here.

Run: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from typing import Any

import httpx2
import mcp.server.request_state as rs
import mcp_types as t
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import owner_key
from vfs.mcp.serve import HttpTransport, http_app

logging.disable(logging.CRITICAL)
WEEK = 7 * 86_400
SHARED = [b"k" * 32]
PLAIN = json.dumps({"job": "0" * 32, "question": "1" * 32}, separators=(",", ":"))
HANDED: list[tuple[str | None, Any]] = []
CAPS: list[Any] = []
serve_mod: Any = sys.modules["vfs.mcp.serve"]
real_build = serve_mod._build_server


class Tokens:
    async def verify_token(self, token: str) -> dict[str, object]:
        return json.loads(bytes.fromhex(token))


def bearer(**claims: object) -> str:
    return json.dumps(claims).encode().hex()


async def make_app(keys: list[bytes] | None) -> Any:
    codec = rs.AESGCMRequestStateCodec(keys or [os.urandom(32)])

    def build(fs: Any, **kw: Any) -> Any:
        server = real_build(fs, **kw)

        def bind(ctx: Any) -> str:
            auth = serve_mod._request_auth_for(ctx, stdio_auth=kw["stdio_auth"])
            return owner_key(serve_mod._effective_authority(ctx, auth, transport=kw["transport"]))

        server.middleware.append(
            rs.RequestStateBoundary(rs.RequestStateSecurity(codec=codec, ttl=WEEK, bind_principal=bind), default_audience="vfs")
        )

        async def call(ctx: Any, params: t.CallToolRequestParams) -> Any:
            HANDED.append((params.request_state, params.input_responses))
            caps = ctx.session.client_capabilities
            CAPS.append(None if caps is None else caps.elicitation)
            can = caps is not None and caps.elicitation is not None
            if params.request_state is None:
                ask = t.ElicitRequest(
                    params=t.ElicitRequestFormParams(
                        message="Change it?\n\n  - 30 days\n  + 45 days",
                        requested_schema={
                            "type": "object",
                            "properties": {"approved": {"type": "boolean", "title": "Approve"}},
                            "required": ["approved"],
                        },
                    )
                )
                return t.InputRequiredResult(input_requests={"answer": ask}, request_state=PLAIN)
            text = f"handed={params.request_state == PLAIN} can_ask={can} answers={params.input_responses}"
            return t.CallToolResult(content=[t.TextContent(text=text)])

        server.add_request_handler("tools/call", t.CallToolRequestParams, call)
        return server

    serve_mod._build_server = build
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    return await http_app(fs, HttpTransport(token_verifier=Tokens(), allow_open=True, allow_anonymous=True))


async def post(app: Any, token: str, args: dict[str, Any], *, tool: str = "edit", endpoint: str = "/mcp/verbs",
               state: str | None = None, answers: Any = None, meta: dict[str, Any] | None = None,
               caps: dict[str, Any] | None = None) -> Any:
    params: dict[str, Any] = {
        "name": tool,
        "arguments": args,
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}} if caps is None else caps,
            **(meta or {}),
        },
    }
    if state is not None:
        params["requestState"] = state
    if answers is not None:
        params["inputResponses"] = answers
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as hc:
        resp = await hc.post(
            endpoint,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params},
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2026-07-28",
                "MCP-Method": "tools/call",
                "MCP-Name": tool,
                "Authorization": f"Bearer {token}",
            },
        )
    text = resp.text
    if not text.startswith("{"):
        text = next(line[6:] for line in text.splitlines() if line.startswith("data: {"))
    return json.loads(text)


def short(reply: Any) -> str:
    if "error" in reply:
        return f"error {reply['error']['code']} {reply['error']['message']!r}"
    return reply["result"]["resultType"] + " " + reply["result"].get("content", [{}])[0].get("text", "")


async def main() -> None:
    ann = bearer(sub="ann", client_id="desk")
    args = {"path": "/a.md", "old": "30", "new": "45"}
    yes = {"answer": {"action": "accept", "content": {"approved": True}}}
    app = await make_app(None)
    async with app.lifespan():
        first = await post(app, ann, args)
        result = first["result"]
        state = result["requestState"]
        print("first reply:", sorted(result), "| resultType:", result["resultType"])
        print("  the question on the wire:", json.dumps(result["inputRequests"]["answer"]["params"]["requestedSchema"]))
        print("  bytes of the plaintext:", len(PLAIN), "| of the sealed state:", len(state), "| job id readable:", "0" * 32 in state)
        print("sent again, same caller:", short(await post(app, ann, args, state=state, answers=yes)))
        print("sent again twice:", short(await post(app, ann, args, state=state, answers=yes)))
        print("a state and no answer:", short(await post(app, ann, args, state=state)))
        print("a state from a client that cannot ask:", short(await post(app, ann, args, state=state, caps={})))
        before = len(HANDED)
        print("other arguments:", short(await post(app, ann, {**args, "new": "90"}, state=state, answers=yes)))
        print("another tool:", short(await post(app, ann, args, tool="write", state=state, answers=yes)))
        print("the other endpoint:", short(await post(app, ann, args, tool="edit", endpoint="/mcp", state=state, answers=yes)))
        print("another person:", short(await post(app, bearer(sub="bob", client_id="desk"), args, state=state, answers=yes)))
        print("the same person, another client:", short(await post(app, bearer(sub="ann", client_id="other"), args, state=state, answers=yes)))
        print("a renewed token with other scopes:", short(await post(app, bearer(sub="ann", client_id="desk", scope="x"), args, state=state, answers=yes)))
        print("one character changed:", short(await post(app, ann, args, state=state[:-2] + ("A" if state[-2] != "A" else "B") + state[-1], answers=yes)))
        print("  of these seven, the handler ran:", len(HANDED) - before)
        now = rs.time.time
        rs.time.time = lambda: now() + WEEK + 1
        print("a week and a second later:", short(await post(app, ann, args, state=state, answers=yes)))
        rs.time.time = now
        print("an answer of no known shape:", short(await post(app, ann, args, state=state, answers={"answer": {"action": "maybe"}})))
        print("an answer under another key:", short(await post(app, ann, args, state=state, answers={"other": yes["answer"]})))
        print("an accept with no content:", short(await post(app, ann, args, state=state, answers={"answer": {"action": "accept"}})))

        # A room of one, attested by a service.
        svc = bearer(sub="svc:slack", kind="service", scope="vfs:attest-members")
        room = {"dev.vfs/members": ["ann"]}
        asked = await post(app, svc, args, meta=room)
        room_state = asked["result"]["requestState"]
        print("a room, sent again with its members:", short(await post(app, svc, args, state=room_state, meta=room, answers=yes)))
        print("a room, sent again without them:", short(await post(app, svc, args, state=room_state, answers=yes)))
        print("a room, sent again with another:", short(await post(app, svc, args, state=room_state, meta={"dev.vfs/members": ["bob"]}, answers=yes)))
        print("a room, sent again with a malformed list:", short(await post(app, svc, args, state=room_state, meta={"dev.vfs/members": None}, answers=yes)))

    other = await make_app(None)
    async with other.lifespan():
        print("another process, its own key:", short(await post(other, ann, args, state=state, answers=yes)))
    one, two = await make_app(SHARED), await make_app([b"n" * 32, *SHARED])
    async with one.lifespan(), two.lifespan():
        shared = (await post(one, ann, args))["result"]["requestState"]
        print("another process, a shared key second in its list:", short(await post(two, ann, args, state=shared, answers=yes)))

    # The SDK's own client drives the exchange.
    seen: list[str] = []

    async def shown(_ctx: Any, params: Any) -> t.ElicitResult:
        seen.append(params.message)
        return t.ElicitResult(action="accept", content={"approved": True})

    for label, callback in (("a client that asks", shown), ("a client with no callback", None)):
        app = await make_app(None)
        async with (
            app.lifespan(),
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8000",
                headers={"Authorization": f"Bearer {ann}"},
            ) as hc,
            Client(
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc),
                cache=None,
                elicitation_callback=callback,
            ) as client,
        ):
            try:
                got = (await client.call_tool("edit", args)).content[0].text
            except Exception as exc:  # what a client that cannot ask meets when it is asked all the same
                got = f"{type(exc).__name__}: {exc}"
            print(f"the SDK's client, {label}: protocol {client.protocol_version}, declares {CAPS[-1]}")
            print("  call_tool:", got, "| questions shown:", len(seen))


asyncio.run(main())
