"""Probe: each host form `serve` could be given is bound by the decided rule, and uvicorn answers on it.

The decided rule: family AF_INET6 when the host holds ':', else AF_INET, dualstack_ipv6 left false.
Run from the repository root: uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import http.client
import socket

import uvicorn
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

ADMITTED = ["127.0.0.1", "localhost", "", "0.0.0.0", "::1", "::"]
OTHER = ["[::1]", "::1%lo", "fe80::1%lo", "no-such-host.invalid"]


def decided_bind(host: str) -> socket.socket:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    return socket.create_server((host, 0), family=family)


def connects(address: str, port: int) -> str:
    try:
        with socket.create_connection((address, port), timeout=2):
            return "connects"
    except OSError as exc:
        return f"{type(exc).__name__} errno {exc.errno}"


async def answered(sock: socket.socket, client_host: str) -> str:
    app = Starlette(routes=[Route("/", lambda request: PlainTextResponse("ok"))])
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, http="h11", ws="none", lifespan="on"))
    port = sock.getsockname()[1]
    serving = asyncio.ensure_future(server.serve(sockets=[sock]))

    def get() -> str:
        conn = http.client.HTTPConnection(client_host, port, timeout=5)
        conn.request("GET", "/")
        response = conn.getresponse()
        return f"{response.status} {response.read().decode()}"

    try:
        return await asyncio.wait_for(asyncio.to_thread(get), timeout=10)
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, timeout=10)


async def main() -> None:
    print("socket.has_ipv6:", socket.has_ipv6, "| has_dualstack_ipv6:", socket.has_dualstack_ipv6())
    try:
        socket.socket(socket.AF_INET6, socket.SOCK_STREAM).close()
        print("an AF_INET6 socket can be opened on this machine")
    except OSError as exc:
        print("an AF_INET6 socket cannot be opened on this machine:", type(exc).__name__, "errno", exc.errno, exc.strerror)
    print("-- the bind of the spec as it stood: create_server((host, 0)), family left at AF_INET")
    for host in ADMITTED:
        try:
            socket.create_server((host, 0)).close()
            print(f"  {host!r}: binds")
        except OSError as exc:
            print(f"  {host!r}: {type(exc).__name__} {exc}")
    print("-- the decided bind, each admitted form, then a GET through uvicorn on that socket")
    for host in ADMITTED:
        try:
            sock = decided_bind(host)
        except OSError as exc:
            print(f"  {host!r}: {type(exc).__name__} errno {exc.errno}: {exc.strerror}")
            continue
        name = sock.getsockname()
        v6only = sock.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) if sock.family == socket.AF_INET6 else "-"
        client = "::1" if sock.family == socket.AF_INET6 else "127.0.0.1"
        other = "127.0.0.1" if sock.family == socket.AF_INET6 else "::1"
        port = name[1]
        reach_other = connects(other, port)
        reply = await answered(sock, client)
        print(f"  {host!r}: family={sock.family.name} bound={name[0]!r} v6only={v6only} GET via {client}: {reply} | {other}: {reach_other}")
    print("-- forms the decided bind does not take")
    for host in OTHER:
        try:
            sock = decided_bind(host)
            print(f"  {host!r}: binds at {sock.getsockname()!r}")
            sock.close()
        except OSError as exc:
            print(f"  {host!r}: {type(exc).__name__} {exc}")


asyncio.run(main())
