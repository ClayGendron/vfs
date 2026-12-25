"""What a process forked after a first call gets from the file system it was handed, on Postgres.

    timeout 110 uv run python what_a_worker_forked_after_a_call_gets_on_postgres.py

The parent makes one call, forks, and the child makes one read on a loop of its own, with an alarm that ends it. Then the
parent reads again. The child leaves through ``os._exit``. Prints answers and exit states.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal

from places import place

from vfs import AsyncVirtualFileSystem


def said(answer) -> str:
    return "served" if answer.success else str([(str(e.kind), e.retryable, e.message[:110]) for e in answer.errors])


async def one(fs) -> str:
    try:
        return said(await fs.read("/a"))
    except Exception as exc:
        return f"RAISED {type(exc).__name__}: {str(exc)[:110]}"


def child(fs, out) -> None:
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(8)
    loop = asyncio.new_event_loop()
    for _ in range(2):
        os.write(out, f"{loop.run_until_complete(one(fs))}\n".encode())
    os._exit(0)


async def run(engine) -> None:
    async with place(engine) as make:
        fs = AsyncVirtualFileSystem(storage=make())
        await fs.write(path="/a", content="x")
        await fs._kernel_store.drain()
        taken, out = os.pipe()
        if (pid := os.fork()) == 0:
            # The child is no part of the parent's loop: it leaves it as a forked server's worker does.
            asyncio._set_running_loop(None)
            child(fs, out)
        os.close(out)
        _, status = await asyncio.to_thread(os.waitpid, pid, 0)
        told = os.read(taken, 4096).decode().splitlines()
        print(f"## {engine}\nchild calls: {told}\nchild ended by signal: {os.WTERMSIG(status)}\nparent afterwards: {await one(fs)}, {await one(fs)}")
        try:
            await asyncio.wait_for(fs.close(), 10)
            print("parent close: returned")
        except Exception as exc:
            print("parent close:", type(exc).__name__)


async def main() -> None:
    logging.disable(logging.CRITICAL)
    for engine in ("asyncpg", "psycopg"):
        await run(engine)


asyncio.run(main())
