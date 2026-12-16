"""A TCP proxy that makes a local Postgres behave like a remote one, and counts what crosses the wire.

Each direction is delayed by ``--delay-ms`` (so the round-trip time is twice that), bytes keep their
order, and delays do not stack: a chunk is released at ``arrival + delay``. The proxy counts, per
direction, bytes and chunks, and counts *round trips*: a client flight that follows a server flight.
A round trip is the unit a remote database charges network time for, whatever the driver put in it
(BEGIN, Parse/Bind/Execute, a type lookup, COMMIT).

    python latency_proxy.py --listen 15601 --upstream 15416 --delay-ms 5 --stats-port 15701

    # read and reset the counters (one JSON line back):
    python latency_proxy.py --query 15701            # read
    python latency_proxy.py --query 15701 --reset    # read, then zero

Counters: connections, round_trips, c2s_bytes, s2c_bytes, c2s_chunks, s2c_chunks, and
``open_seconds``, the summed lifetime of closed connections.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import time

STATS = {
    "connections": 0,
    "round_trips": 0,
    "c2s_bytes": 0,
    "s2c_bytes": 0,
    "c2s_chunks": 0,
    "s2c_chunks": 0,
    "open_seconds": 0.0,
}


class _Link:
    """One client connection: which side spoke last, so a client flight after a server flight counts once."""

    def __init__(self) -> None:
        self.last = "s2c"


async def _pump(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    direction: str,
    delay: float,
    link: _Link,
) -> None:
    queue: asyncio.Queue[tuple[float, bytes] | None] = asyncio.Queue()

    async def release() -> None:
        loop = asyncio.get_running_loop()
        while (item := await queue.get()) is not None:
            due, data = item
            wait = due - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            writer.write(data)
            await writer.drain()

    releaser = asyncio.create_task(release())
    loop = asyncio.get_running_loop()
    try:
        while data := await reader.read(65536):
            STATS[f"{direction}_bytes"] += len(data)
            STATS[f"{direction}_chunks"] += 1
            if direction == "c2s" and link.last == "s2c":
                STATS["round_trips"] += 1
            link.last = direction
            queue.put_nowait((loop.time() + delay, data))
    except (ConnectionError, OSError):
        pass
    finally:
        queue.put_nowait(None)
        try:
            await releaser
        except (ConnectionError, OSError):
            pass
        try:
            writer.close()
        except (ConnectionError, OSError):
            pass


async def _serve(listen: int, upstream_host: str, upstream: int, delay: float, stats_port: int) -> None:
    async def handle(client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
        started = time.monotonic()
        STATS["connections"] += 1
        try:
            up_r, up_w = await asyncio.open_connection(upstream_host, upstream)
        except OSError:
            client_w.close()
            return
        for w in (client_w, up_w):
            sock = w.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        link = _Link()
        await asyncio.gather(
            _pump(client_r, up_w, "c2s", delay, link),
            _pump(up_r, client_w, "s2c", delay, link),
        )
        STATS["open_seconds"] += time.monotonic() - started

    async def stats(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        command = (await reader.readline()).decode().strip()
        writer.write((json.dumps(STATS) + "\n").encode())
        await writer.drain()
        if command == "reset":
            for key in STATS:
                STATS[key] = 0.0 if key == "open_seconds" else 0
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", listen)
    stat_server = await asyncio.start_server(stats, "127.0.0.1", stats_port)
    async with server, stat_server:
        await asyncio.gather(server.serve_forever(), stat_server.serve_forever())


def _query(stats_port: int, reset: bool) -> None:
    with socket.create_connection(("127.0.0.1", stats_port), timeout=5) as sock:
        sock.sendall(b"reset\n" if reset else b"get\n")
        print(sock.makefile().readline().strip())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen", type=int)
    parser.add_argument("--upstream", type=int, default=15416)
    parser.add_argument("--upstream-host", default="127.0.0.1")
    parser.add_argument("--delay-ms", type=float, default=5.0, help="one-way delay; round-trip time is twice this")
    parser.add_argument("--stats-port", type=int)
    parser.add_argument("--query", type=int, help="read the counters of a running proxy on this stats port")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    if args.query is not None:
        _query(args.query, args.reset)
        return
    asyncio.run(_serve(args.listen, args.upstream_host, args.upstream, args.delay_ms / 1000.0, args.stats_port))


if __name__ == "__main__":
    main()
