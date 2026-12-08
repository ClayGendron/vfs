"""Probe: drive the spike's HTTP server with raw requests and with the SDK's client.

Run: uv run --no-sync python probe_http.py   (starts the server itself, in this process)
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx
import httpx2
import jwt
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from serve_spike import demo_fs, http_app

from vfs import Authority
from vfs.mcp import PyJWTVerifier

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
ISSUER = "https://issuer.test"

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(sub: str, key: rsa.RSAPrivateKey = KEY, **extra: object) -> str:
    claims = {"iss": ISSUER, "aud": "vfs", "sub": sub, "exp": int(time.time()) + 600, **extra}
    return jwt.encode(claims, key, algorithm="RS256")


def rpc(method: str, params: dict[str, Any] | None = None, id: int = 1) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}


HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


async def raw(client: httpx.AsyncClient, path: str, body: dict[str, Any], **headers: str) -> httpx.Response:
    return await client.post(f"{BASE}{path}", json=body, headers={**HEADERS, **headers})


def brief(response: httpx.Response) -> str:
    challenge = response.headers.get("www-authenticate")
    session = response.headers.get("mcp-session-id")
    text = response.text[:160].replace("\n", " ")
    return f"{response.status_code} ct={response.headers.get('content-type')} session={session} challenge={challenge} body={text}"


async def run_server(app: object) -> tuple[uvicorn.Server, asyncio.Task[None]]:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    return server, task


async def sdk_call(path: str, bearer: str, tool: str, arguments: dict[str, Any]) -> tuple[list[str], str, bool, Any]:
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {bearer}"}) as http:
        async with streamable_http_client(f"{BASE}{path}", http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                tools = [tool.name for tool in (await session.list_tools()).tools]
                reply = await session.call_tool(tool, arguments)
                text = reply.content[0].text if reply.content else ""
                return tools, text, bool(reply.is_error), (init.protocol_version, reply.structured_content)


async def main() -> None:
    fs = await demo_fs()
    system = Authority.system()
    await fs.set_posture("/", "none", authority=system)
    await fs.grant("/notes", "alice", "read_write", authority=system)
    await fs.grant("/notes/b.md", "bob", "read", authority=system)
    verifier = PyJWTVerifier(issuer=ISSUER, audience="vfs", public_key=PEM)
    seen: list[dict[str, Any]] = []

    app = http_app(fs, verifier, allow_anonymous=False, base_url=BASE, issuer=ISSUER, seen=seen)
    server, task = await run_server(app)
    try:
        async with httpx.AsyncClient() as client:
            listing = rpc("tools/list")
            print("no header        :", brief(await raw(client, "/mcp", listing)))
            print("malformed header :", brief(await raw(client, "/mcp", listing, Authorization="Basic abc")))
            print("wrong key        :", brief(await raw(client, "/mcp", listing, Authorization=f"Bearer {token('alice', OTHER)}")))
            expired = token("alice", exp=int(time.time()) - 5)
            print("expired          :", brief(await raw(client, "/mcp", listing, Authorization=f"Bearer {expired}")))
            reserved = token("system")
            print("reserved subject :", brief(await raw(client, "/mcp", listing, Authorization=f"Bearer {reserved}")))
            good = {"Authorization": f"Bearer {token('alice')}"}
            print("good, no init    :", brief(await raw(client, "/mcp", listing, **good)))
            versioned = {**good, "MCP-Protocol-Version": "2025-11-25"}
            print("good, versioned  :", brief(await raw(client, "/mcp", listing, **versioned)))
            print("verbs list       :", brief(await raw(client, "/mcp/verbs", listing, **versioned)))
            call = rpc("tools/call", {"name": "cli", "arguments": {"line": "grep -c needle /notes/a.md"}})
            print("call, no init    :", brief(await raw(client, "/mcp", call, **versioned)))
            try:
                async with client.stream("GET", f"{BASE}/mcp", headers={**HEADERS, **good}, timeout=2.0) as held:
                    print("GET /mcp         :", held.status_code, "ct=" + str(held.headers.get("content-type")), end=" ")
                    await held.aread()
                    print("body=" + held.text[:120])
            except httpx.ReadTimeout:
                print("(stream held open; no body within 2 s)")
            hostile = {**versioned, "Origin": "http://evil.example"}
            print("foreign origin   :", brief(await raw(client, "/mcp", listing, **hostile)))
            meta = await client.get(f"{BASE}/.well-known/oauth-protected-resource/mcp")
            print("metadata         :", meta.status_code, meta.text)

        print("-- the SDK's own client, two callers at once on two addresses")
        results = await asyncio.gather(
            sdk_call("/mcp", token("alice"), "cli", {"line": "cat /notes/a.md /notes/b.md | wc -l"}),
            sdk_call("/mcp", token("bob", client_id="claude-code"), "cli", {"line": "cat /notes/a.md; cat /notes/b.md"}),
            sdk_call("/mcp/verbs", token("bob", act={"sub": "agent-7"}), "read", {"path": "/notes/b.md"}),
            sdk_call("/mcp/verbs", token("carol"), "ls", {"path": "/notes"}),
        )
        for who, (tools, text, is_error, extra) in zip(("alice", "bob", "bob/verbs", "carol/verbs"), results, strict=True):
            print(f"{who:12} tools={tools} is_error={is_error} extra={extra} text={text!r}")
        print("-- what each call ran as")
        for row in seen:
            print(json.dumps(row))
    finally:
        server.should_exit = True
        await task

    print("-- allow_anonymous=True")
    seen.clear()
    await fs.set_posture("/", "read", authority=system)
    app = http_app(fs, verifier, allow_anonymous=True, base_url=BASE, issuer=ISSUER, seen=seen)
    server, task = await run_server(app)
    try:
        async with httpx.AsyncClient() as client:
            versioned = {"MCP-Protocol-Version": "2025-11-25"}
            read = rpc("tools/call", {"name": "cli", "arguments": {"line": "cat /notes/a.md"}})
            write = rpc("tools/call", {"name": "cli", "arguments": {"line": "echo x > /notes/new.md"}})
            print("anon read        :", brief(await raw(client, "/mcp", read, **versioned)))
            print("anon write       :", brief(await raw(client, "/mcp", write, **versioned)))
            bad = {**versioned, "Authorization": f"Bearer {token('alice', OTHER)}"}
            print("bad token + anon :", brief(await raw(client, "/mcp", read, **bad)))
        for row in seen:
            print(json.dumps(row))
    finally:
        server.should_exit = True
        await task
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
