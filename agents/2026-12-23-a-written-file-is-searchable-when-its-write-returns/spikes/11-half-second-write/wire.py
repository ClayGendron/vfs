"""A TCP proxy in a process of its own that holds every byte back for half the round trip, each way.

    async with delayed(1.0) as port: ...   # a server on *port* that stands 1 ms from the one on 15419
"""

from __future__ import annotations

import asyncio
import contextlib
import subprocess
import sys

UPSTREAM = 15419


@contextlib.asynccontextmanager
async def delayed(round_trip_ms: float):
    if not round_trip_ms:
        yield UPSTREAM
        return
    port = UPSTREAM + 300
    held = subprocess.Popen([sys.executable, __file__, str(port), str(round_trip_ms / 2_000)])
    try:
        await asyncio.sleep(1.0)
        yield port
    finally:
        held.terminate()
        held.wait(10)


async def pump(reader, writer, delay: float) -> None:
    """Bytes leave *delay* after they arrive, in order, without waiting for the ones before them to be answered."""
    loop, queue = asyncio.get_running_loop(), asyncio.Queue()

    async def send() -> None:
        while (item := await queue.get()) is not None:
            due, data = item
            while (left := due - loop.time()) > 0:
                await asyncio.sleep(left if left > 0.0015 else 0)
            writer.write(data)
            await writer.drain()
        writer.close()

    sender = asyncio.create_task(send())
    with contextlib.suppress(ConnectionError):
        while data := await reader.read(1 << 18):
            queue.put_nowait((loop.time() + delay, data))
    queue.put_nowait(None)
    with contextlib.suppress(ConnectionError):
        await sender


async def main(port: int, delay: float) -> None:
    async def joined(reader, writer) -> None:
        far_reader, far_writer = await asyncio.open_connection("localhost", UPSTREAM)
        await asyncio.gather(pump(reader, far_writer, delay), pump(far_reader, writer, delay))

    server = await asyncio.start_server(joined, "localhost", port)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]), float(sys.argv[2])))
