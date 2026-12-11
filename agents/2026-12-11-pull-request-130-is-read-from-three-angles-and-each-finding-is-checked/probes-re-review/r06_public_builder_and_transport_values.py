"""F6 re-review: the public builder carries the open-mount refusal, transport values refuse unlawful settings, the core command line loads no vfs.mcp, and serve() with a transport value.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio
import contextlib
import dataclasses
import json
import os
import socket
import subprocess
import sys

sys.path.insert(0, os.getcwd())

import httpx2

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority, Principal
from vfs.mcp import HttpTransport, StdioTransport, http_app, serve

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "MCP-Protocol-Version": "2025-11-25"}


def say(ok: bool, tag: str, detail: str) -> None:
    print(f"F6 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


async def raised(awaitable) -> str:
    try:
        await awaitable
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return "NO ERROR"


def built(factory) -> str:
    try:
        factory()
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return "NO ERROR"


def rpc(resp) -> dict:
    if "event-stream" in resp.headers.get("content-type", ""):
        for line in resp.text.splitlines():
            if line.startswith("data:") and line[5:].strip():
                return json.loads(line[5:])
    return resp.json()


async def main() -> None:
    # 1. The builder and serve() refuse the same open mounts with the same words.
    for label, prepare in (
        ("default open root", None),
        ("root read, nested /inbox add", "nested"),
        ("second grantless-open mount at /w", "mount"),
    ):
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
        if prepare == "nested":
            await fs.set_posture("/", "read", authority=SYSTEM)
            await fs.mkdir("/inbox", authority=SYSTEM)
            await fs.set_posture("/inbox", "add", authority=SYSTEM)
        if prepare == "mount":
            await fs.set_posture("/", "read", authority=SYSTEM)
            await fs.add_mount(InMemoryStorage(), "/w", authority=SYSTEM)
        from_builder = await raised(http_app(fs, HttpTransport(token_verifier=verifier())))
        from_serve = await raised(serve(fs, transport="http", token_verifier=verifier(), port=1))
        from_value = await raised(serve(fs, transport=HttpTransport(token_verifier=verifier(), port=1)))
        same = from_builder == from_serve == from_value and from_builder.startswith("ValueError: refusing to serve anonymously writable")
        say(same, f"open-mount refusal, {label}", from_builder[:110] + (" [all three equal]" if same else f" | serve: {from_serve[:80]} | value: {from_value[:80]}"))
        await fs.close()

    closed = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await closed.set_posture("/", "read", authority=SYSTEM)
    say((await raised(http_app(closed, "http"))).startswith("ValueError"), "http_app refuses a non-HttpTransport", await raised(http_app(closed, "http")))
    say((await raised(http_app("nope", HttpTransport(token_verifier=verifier())))).startswith("ValueError"), "http_app refuses a non-fs", await raised(http_app("nope", HttpTransport(token_verifier=verifier()))))
    sysfs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM)
    say("default_authority" in await raised(http_app(sysfs, HttpTransport(token_verifier=verifier(), allow_open=True))), "http_app refuses a system default authority", await raised(http_app(sysfs, HttpTransport(token_verifier=verifier(), allow_open=True))))
    await sysfs.close()

    # 2. Unlawful settings raise at construction.
    cases = {
        "HttpTransport without a verifier": lambda: HttpTransport(token_verifier=None),
        "HttpTransport verifier of the wrong type": lambda: HttpTransport(token_verifier=object()),
        "HttpTransport blank host": lambda: HttpTransport(token_verifier=verifier(), host="  "),
        "HttpTransport port 70000": lambda: HttpTransport(token_verifier=verifier(), port=70000),
        "HttpTransport port True": lambda: HttpTransport(token_verifier=verifier(), port=True),
        "HttpTransport allow_anonymous=1": lambda: HttpTransport(token_verifier=verifier(), allow_anonymous=1),
        "HttpTransport allow_open='yes'": lambda: HttpTransport(token_verifier=verifier(), allow_open="yes"),
        "HttpTransport actor_for_client not callable": lambda: HttpTransport(token_verifier=verifier(), actor_for_client="x"),
        "HttpTransport tools='everything'": lambda: HttpTransport(token_verifier=verifier(), tools="everything"),
        "HttpTransport budgets not WireBudgets": lambda: HttpTransport(token_verifier=verifier(), budgets={}),
        "HttpTransport has no authority field": lambda: HttpTransport(token_verifier=verifier(), authority=ALICE),
        "StdioTransport without an authority": lambda: StdioTransport(authority=None),
        "StdioTransport system authority": lambda: StdioTransport(authority=SYSTEM),
        "StdioTransport user actor distinct from subject": lambda: StdioTransport(authority=Authority.on_behalf_of({Principal("alice")}, actor=Principal("bob"))),
        "StdioTransport cli combined with verbs": lambda: StdioTransport(authority=ALICE, tools={"cli", "read"}),
        "StdioTransport has no token_verifier field": lambda: StdioTransport(authority=ALICE, token_verifier=verifier()),
        "StdioTransport has no allow_anonymous field": lambda: StdioTransport(authority=ALICE, allow_anonymous=True),
        "replace(HttpTransport, port=-1) re-validates": lambda: dataclasses.replace(HttpTransport(token_verifier=verifier()), port=-1),
    }
    for label, factory in cases.items():
        outcome = built(factory)
        say(outcome != "NO ERROR", label, outcome[:120])
    frozen = HttpTransport(token_verifier=verifier())
    say(built(lambda: setattr(frozen, "allow_open", True)).startswith("FrozenInstanceError"), "HttpTransport is frozen", built(lambda: setattr(frozen, "allow_open", True))[:80])
    for label, kwargs in {
        "serve('stdio') with a token_verifier": dict(transport="stdio", authority=ALICE, token_verifier=verifier()),
        "serve('stdio') with allow_anonymous": dict(transport="stdio", authority=ALICE, allow_anonymous=True),
        "serve('stdio') with actor_for_client": dict(transport="stdio", authority=ALICE, actor_for_client=str),
        "serve('http') with an authority": dict(transport="http", authority=ALICE, token_verifier=verifier()),
        "serve('pipe')": dict(transport="pipe", authority=ALICE),
    }.items():
        outcome = await raised(serve(closed, **kwargs))
        say(outcome.startswith("ValueError"), label, outcome[:110])

    # 3. serve() given a transport value together with keyword settings that contradict it.
    for label, kwargs in {
        "serve(HttpTransport, authority=...)": dict(transport=HttpTransport(token_verifier=verifier(), port=1), authority=ALICE),
    }.items():
        try:
            outcome = await asyncio.wait_for(raised(serve(closed, **kwargs)), timeout=3)
        except TimeoutError:
            outcome = "NO ERROR (served until cancelled)"
        say(outcome.startswith("ValueError"), label, outcome[:110])

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    await closed.grant("/", "alice", "read_write", authority=SYSTEM)
    task = asyncio.create_task(serve(closed, transport=HttpTransport(token_verifier=verifier(), port=port), tools={"read"}, allow_anonymous=False))
    token = sign(lawful_claims(sub="alice"))
    try:
        async with httpx2.AsyncClient(timeout=10) as hc:
            for _ in range(200):
                if task.done():
                    task.result()
                with contextlib.suppress(httpx2.ConnectError):
                    await hc.get(f"http://127.0.0.1:{port}/nope")
                    break
                await asyncio.sleep(0.02)
            names = {}
            for endpoint in ("/mcp", "/mcp/verbs"):
                hdr = dict(H, Authorization=f"Bearer {token}")
                init = await hc.post(f"http://127.0.0.1:{port}{endpoint}", headers=hdr, json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}})
                hdr["Mcp-Session-Id"] = init.headers["mcp-session-id"]
                await hc.post(f"http://127.0.0.1:{port}{endpoint}", headers=hdr, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
                listed = rpc(await hc.post(f"http://127.0.0.1:{port}{endpoint}", headers=hdr, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}))
                names[endpoint] = sorted(tool["name"] for tool in listed["result"]["tools"])
        served = names["/mcp"] + names["/mcp/verbs"]
        say(served == ["read"], "serve(HttpTransport(...), tools={'read'}) narrows the served tools", f"/mcp lists {names['/mcp']}, /mcp/verbs lists {len(names['/mcp/verbs'])} tools: the keyword is {'honoured' if served == ['read'] else 'silently ignored'}")
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    await closed.close()

    # 4. The core command line loads no vfs.mcp, and an over-limit leeway carries the verifier's message.
    code = "import sys, vfs.cli; vfs.cli.main(['--version']); print(sorted(m for m in sys.modules if m in ('vfs.mcp','mcp','mcp_types','jwt','starlette','uvicorn') or m.startswith('vfs.mcp.')))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    loaded = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else out.stderr[-200:]
    say(loaded == "[]", "import vfs.cli and run --version loads no MCP module", loaded)
    key = "/tmp/claude-0/s/426957257020/scratchpad/rereview/r06_key.pem"
    os.makedirs(os.path.dirname(key), exist_ok=True)
    from tests.support.tokens import public_pem

    with open(key, "wb") as handle:
        handle.write(public_pem())
    for label, extra in {"leeway 301": ["--leeway", "301"], "leeway nan": ["--leeway", "nan"], "nine keys": [arg for i in range(9) for arg in ("--public-key", f"k{i}={key}")]}.items():
        args = ["serve", "--url", "sqlite+aiosqlite:///:memory:", "--transport", "http", "--issuer", "i", "--audience", "a"]
        args += extra if label == "nine keys" else ["--public-key", key, *extra]
        argv = [sys.executable, "-c", f"import sys, vfs.cli; sys.exit(vfs.cli.main({args!r}))"]
        run = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        last = run.stderr.strip().splitlines()[-1] if run.stderr.strip() else ""
        say(run.returncode in (64, 78) and "Traceback" not in run.stderr and "token verifier" in last, f"vfs serve, {label}: verifier message, declared exit code", f"exit={run.returncode} stderr={last[:120]}")


asyncio.run(main())
