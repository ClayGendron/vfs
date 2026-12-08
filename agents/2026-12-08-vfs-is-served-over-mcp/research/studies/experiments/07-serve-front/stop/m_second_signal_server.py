"""An HTTP server stopped by two signals in a row, with uvicorn's own signal handlers on or off.

Mode `inside` is the shape of f_http_server.py: handlers of vfs's, and uvicorn's installed inside them.
Mode `alone` gives uvicorn no handler: a subclass whose `capture_signals` installs nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import sys
from collections.abc import Generator

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route


class QuietServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None, None, None]:
        yield


async def slow(request: Request) -> PlainTextResponse:
    print("handler: started", file=sys.stderr, flush=True)
    try:
        await asyncio.sleep(float(request.query_params["seconds"]))
    except BaseException as exc:
        print(f"handler: ended by {type(exc).__name__}", file=sys.stderr, flush=True)
        raise
    print("handler: finished", file=sys.stderr, flush=True)
    return PlainTextResponse("done")


async def run(mode: str, port: int) -> None:
    app = Starlette(routes=[Route("/slow", slow)])
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False, lifespan="on", timeout_graceful_shutdown=8)
    server = (QuietServer if mode == "alone" else uvicorn.Server)(config)
    stops = 0

    def stop(*_: object) -> None:
        nonlocal stops
        stops += 1
        server.should_exit = True

    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        await server.serve()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    print(f"run returned; vfs handler calls={stops}; force_exit={server.force_exit}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(run(sys.argv[1], int(sys.argv[2])))
    finally:
        print("released", file=sys.stderr, flush=True)
