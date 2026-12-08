"""An HTTP server that a signal or a cancel stops, and whose caller's cleanup still runs: the shape spec 1 decides.

`run` installs handlers of its own for SIGINT and SIGTERM before uvicorn installs its own, so the
signal uvicorn raises again when it has shut down lands in a handler that only repeats the stop.
A cancel of the task that awaits `run` asks for the same stop and is raised again once it is done.
Argument `bare` runs uvicorn with no handler of vfs's, for comparison.
"""

from __future__ import annotations

import asyncio
import signal
import sys

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route


async def slow(request: Request) -> PlainTextResponse:
    seconds = float(request.query_params.get("seconds", "0"))
    print(f"handler: started for {seconds}", file=sys.stderr, flush=True)
    try:
        await asyncio.sleep(seconds)
    except BaseException as exc:
        print(f"handler: ended by {type(exc).__name__}", file=sys.stderr, flush=True)
        raise
    print("handler: finished", file=sys.stderr, flush=True)
    return PlainTextResponse("done")


async def run(port: int, *, grace: float, own_handlers: bool) -> None:
    app = Starlette(routes=[Route("/slow", slow)])
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_config=None, access_log=False, lifespan="on", timeout_graceful_shutdown=grace
    )
    server = uvicorn.Server(config)

    def stop(*_: object) -> None:
        server.should_exit = True

    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)} if own_handlers else {}
    serving = asyncio.ensure_future(server.serve())
    try:
        await asyncio.shield(serving)
    except asyncio.CancelledError:
        stop()
        await asyncio.wait([serving])
        raise
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


async def main(mode: str, port: int, grace: float) -> None:
    try:
        if mode == "cancel":
            task = asyncio.ensure_future(run(port, grace=grace, own_handlers=True))
            await asyncio.sleep(1.5)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                print("run raised CancelledError after its stop", file=sys.stderr, flush=True)
        else:
            await run(port, grace=grace, own_handlers=mode == "own")
            print("run returned", file=sys.stderr, flush=True)
    finally:
        print("released", file=sys.stderr, flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], int(sys.argv[2]), float(sys.argv[3])))
