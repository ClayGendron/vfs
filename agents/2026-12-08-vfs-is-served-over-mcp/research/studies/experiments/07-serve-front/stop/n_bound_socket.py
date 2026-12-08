"""Probe: uvicorn serves on a socket that was bound before it started, so a record can follow the bind.

Run from the repository root: uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import socket
import urllib.request

import uvicorn
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route


async def main() -> None:
    app = Starlette(routes=[Route("/", lambda request: PlainTextResponse("ok"))])
    sock = socket.create_server(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    print("bound before uvicorn exists: port is nonzero:", port != 0)
    try:
        socket.create_server(("127.0.0.1", port)).close()
        print("a second bind of the same port: admitted")
    except OSError as exc:
        print("a second bind of the same port:", type(exc).__name__)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, http="h11", ws="none", lifespan="on"))
    serving = asyncio.ensure_future(server.serve(sockets=[sock]))
    reply = await asyncio.to_thread(lambda: urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read())
    print("a request sent with no wait for uvicorn's start:", reply.decode(), "| started flag when answered:", server.started)
    server.should_exit = True
    await serving
    print("after the stop the socket is closed:", sock.fileno() == -1)


asyncio.run(main())
