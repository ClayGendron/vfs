"""F1 and decisions 2 and 3 re-review: the served HTTP app answers no resource method, advertises no resources capability, and a binary over the inline budget leaves as a placeholder with no link.

Drives the public builder `vfs.mcp.http_app` with the MCP SDK client on both endpoints, then with raw JSON-RPC.
Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.getcwd())

import httpx2
import mcp_types
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, ReadStep, policy
from vfs.authority import Authority
from vfs.mcp import HttpTransport, http_app

SYSTEM = Authority.system()
BASE = "http://127.0.0.1:8000"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * ((1 << 20) + 4096)
SMALL_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
bad = 0


def say(ok: bool, tag: str, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"F1 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


@policy
async def no_secret_reads(step: ReadStep) -> Decision:
    return Decision.deny("secret is closed") if step.touches("/secret") else Decision.allow()


def rpc(resp) -> dict:
    if "event-stream" in resp.headers.get("content-type", ""):
        for line in resp.text.splitlines():
            if line.startswith("data:") and line[5:].strip():
                return json.loads(line[5:])
    try:
        return resp.json()
    except Exception:
        return {"_raw": resp.text[:200], "_status": resp.status_code}


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[no_secret_reads])
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.mkdir("/secret", authority=SYSTEM)
    await fs.write(path="/secret/plan.txt", content="SECRET-BODY", authority=SYSTEM)
    await fs.write(path="/hello.txt", content="hi", authority=SYSTEM)
    for path, body in (("/big.png", PNG), ("/small.png", SMALL_PNG), ("/clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048)):
        wrote = await fs.write(path=path, data=body, authority=SYSTEM)
        assert wrote.success, (path, wrote.errors)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    app = await http_app(fs, HttpTransport(token_verifier=verifier()))
    token = sign(lawful_claims(sub="alice"))
    headers = {"Authorization": f"Bearer {token}"}

    async with app.lifespan():
        for endpoint in ("/mcp", "/mcp/verbs"):
            transport = httpx2.ASGITransport(app=app)
            async with (
                httpx2.AsyncClient(transport=transport, base_url=BASE, headers=headers) as hc,
                streamable_http_client(f"{BASE}{endpoint}", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                init = await sess.initialize()
                say(init.capabilities.resources is None, f"{endpoint} initialize", f"capabilities.resources={init.capabilities.resources!r} tools={init.capabilities.tools is not None}")
                for name, call in (
                    ("resources/list", sess.list_resources),
                    ("resources/templates/list", sess.list_resource_templates),
                    ("resources/read vfs:///secret/plan.txt", lambda: sess.read_resource("vfs:///secret/plan.txt")),
                    ("resources/read vfs:///hello.txt", lambda: sess.read_resource("vfs:///hello.txt")),
                ):
                    try:
                        got = await call()
                        say(False, f"{endpoint} {name}", f"ANSWERED {str(got)[:120]}")
                    except MCPError as exc:
                        say(exc.code == -32601, f"{endpoint} {name}", f"refused code={exc.code} message={exc.message!r}")

                # A binary over the inline budget, and one a block can carry, through the endpoint's own tool.
                for path in ("/big.png", "/clip.mp4", "/small.png"):
                    if endpoint == "/mcp":
                        reply = await sess.call_tool("cli", {"line": f"cat {path}"})
                    else:
                        reply = await sess.call_tool("read", {"path": path, "columns": ["path", "data"]})
                    kinds = [type(block).__name__ for block in reply.content]
                    links = [block for block in reply.content if isinstance(block, (mcp_types.ResourceLink, mcp_types.EmbeddedResource))]
                    text = "".join(block.text for block in reply.content if isinstance(block, mcp_types.TextContent))
                    dumped = json.dumps(reply.model_dump(mode="json", by_alias=True))
                    has_placeholder = f"[binary {path} " in text
                    no_link = not links and "resource_link" not in dumped and "vfs:///" not in dumped
                    if path == "/small.png":
                        say(no_link and "ImageContent" in kinds, f"{endpoint} {path} (small, inline)", f"blocks={kinds}")
                    else:
                        say(no_link and has_placeholder and "ImageContent" not in kinds, f"{endpoint} {path} (over the inline budget or not an image)", f"blocks={kinds} placeholder={has_placeholder} link_blocks={len(links)} reply_bytes={len(dumped)}")

                # The policy that the removed second door skipped still refuses the only doors left.
                if endpoint == "/mcp":
                    reply = await sess.call_tool("cli", {"line": "cat /secret/plan.txt"})
                else:
                    reply = await sess.call_tool("read", {"path": "/secret/plan.txt"})
                leaked = "SECRET-BODY" in json.dumps(reply.model_dump(mode="json", by_alias=True))
                say(not leaked, f"{endpoint} policy-closed body through the remaining tool", f"is_error={reply.is_error} leaked={leaked}")

        # Raw JSON-RPC, session and stateless revisions, every resource method name.
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url=BASE) as hc:
            for endpoint in ("/mcp", "/mcp/verbs"):
                for revision in ("2025-11-25", "2025-06-18", "2026-07-28"):
                    hdr = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "MCP-Protocol-Version": revision, **headers}
                    if revision != "2026-07-28":
                        init = await hc.post(endpoint, headers=hdr, json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": revision, "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}})
                        caps = rpc(init).get("result", {}).get("capabilities", {})
                        if "mcp-session-id" in init.headers:
                            hdr["Mcp-Session-Id"] = init.headers["mcp-session-id"]
                            await hc.post(endpoint, headers=hdr, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
                        say("resources" not in caps, f"{endpoint} raw initialize {revision}", f"capability keys={sorted(caps)}")
                    outcomes = []
                    for method, params in (
                        ("resources/read", {"uri": "vfs:///secret/plan.txt"}),
                        ("resources/list", {}),
                        ("resources/templates/list", {}),
                        ("resources/subscribe", {"uri": "vfs:///hello.txt"}),
                    ):
                        answer = rpc(await hc.post(endpoint, headers=hdr, json={"jsonrpc": "2.0", "id": 7, "method": method, "params": params}))
                        code = answer.get("error", {}).get("code") if isinstance(answer.get("error"), dict) else None
                        outcomes.append((method, code, "result" in answer))
                    ok = all(code is not None and not has_result for _, code, has_result in outcomes)
                    say(ok, f"{endpoint} raw resource methods {revision}", str([(m, c) for m, c, _ in outcomes]))
    await fs.close()
    print(f"F1 SUMMARY: {bad} broken case(s)")


asyncio.run(main())
