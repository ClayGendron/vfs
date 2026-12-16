"""A TCP proxy between vfs and PostgreSQL that counts what crosses the wire.

A flight is the bytes one side sends between two flights of the other side; a round trip is a
client flight that follows a server flight. The proxy counts, since the last reset: connections
opened, round trips, bytes each way, the largest flight each way, and the extra round trips TCP
slow start would add to each flight (``network.Window``). With ``--delay-ms`` each direction is
also delayed for real; no counted figure depends on it.

    python -m bench.latency_proxy --upstream-port 5432       # prints {"listen": .., "stats": ..}
    python -m bench.latency_proxy --query <stats-port> --reset
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .network import Window

if TYPE_CHECKING:
    from collections.abc import Generator

DIRECTIONS = ("sent", "received")
"""``sent`` is client to server, ``received`` is server to client."""


class Counters:
    """Totals since the last reset, over every connection the proxy carries."""

    def __init__(self) -> None:
        self.links: set[Link] = set()
        self.totals: dict[str, int] = {}
        self.reset()

    def reset(self) -> None:
        """Zero every total and start every open connection's windows cold."""
        for link in self.links:
            link.flush()
            link.reset_windows()
        self.totals = {
            "connections": 0,
            "round_trips": 0,
            "bytes_sent": 0,
            "bytes_received": 0,
            "largest_flight_sent": 0,
            "largest_flight_received": 0,
            "ramp_round_trips": 0,
        }

    def snapshot(self) -> dict[str, int]:
        """The totals, with each flight still open closed first; read while the wire is quiet."""
        for link in self.links:
            link.flush()
        return dict(self.totals)


class Link:
    """One client connection: the flight in progress each way, and each way's window."""

    def __init__(self, counters: Counters) -> None:
        self.counters = counters
        self.last = "received"
        self.open = dict.fromkeys(DIRECTIONS, 0)
        self.windows = {d: Window() for d in DIRECTIONS}

    def feed(self, direction: str, size: int) -> None:
        """Count *size* bytes going *direction*, closing the other side's flight if one is open."""
        other = "received" if direction == "sent" else "sent"
        self._close(other)
        totals = self.counters.totals
        if direction == "sent" and self.last == "received":
            totals["round_trips"] += 1
        self.last = direction
        self.open[direction] += size
        totals[f"bytes_{direction}"] += size

    def flush(self) -> None:
        """Close both open flights."""
        for direction in DIRECTIONS:
            self._close(direction)

    def reset_windows(self) -> None:
        """Start both windows cold."""
        for window in self.windows.values():
            window.reset()

    def _close(self, direction: str) -> None:
        flight = self.open[direction]
        if not flight:
            return
        totals = self.counters.totals
        totals["ramp_round_trips"] += self.windows[direction].send(flight)
        key = f"largest_flight_{direction}"
        totals[key] = max(totals[key], flight)
        self.open[direction] = 0


class Proxy:
    """The listening proxy and its stats port, run in the current event loop."""

    def __init__(self, upstream_host: str, upstream_port: int, delay_ms: float = 0.0) -> None:
        self.upstream = (upstream_host, upstream_port)
        self.delay = delay_ms / 1000.0
        self.counters = Counters()
        self.listen_port = 0
        self.stats_port = 0
        self._servers: list[asyncio.Server] = []

    async def start(self, listen_port: int = 0, stats_port: int = 0) -> None:
        """Bind both ports on 127.0.0.1; a port of 0 lets the system choose."""
        proxy = await asyncio.start_server(self._handle, "127.0.0.1", listen_port)
        stats = await asyncio.start_server(self._stats, "127.0.0.1", stats_port)
        self._servers = [proxy, stats]
        self.listen_port = proxy.sockets[0].getsockname()[1]
        self.stats_port = stats.sockets[0].getsockname()[1]

    async def close(self) -> None:
        """Stop listening and wait for both servers to close."""
        for server in self._servers:
            server.close()
        for server in self._servers:
            await server.wait_closed()

    async def _handle(self, client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
        self.counters.totals["connections"] += 1
        try:
            up_r, up_w = await asyncio.open_connection(*self.upstream)
        except OSError:
            client_w.close()
            return
        for writer in (client_w, up_w):
            sock = writer.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        link = Link(self.counters)
        self.counters.links.add(link)
        try:
            await asyncio.gather(
                self._pump(client_r, up_w, "sent", link),
                self._pump(up_r, client_w, "received", link),
            )
        finally:
            link.flush()
            self.counters.links.discard(link)

    async def _pump(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, direction: str, link: Link
    ) -> None:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[float, bytes] | None] = asyncio.Queue()
        releaser = asyncio.create_task(self._release(queue, writer))
        try:
            while data := await reader.read(65536):
                link.feed(direction, len(data))
                queue.put_nowait((loop.time() + self.delay, data))
        except (ConnectionError, OSError):
            pass
        finally:
            queue.put_nowait(None)
            await releaser
            writer.close()

    @staticmethod
    async def _release(queue: asyncio.Queue[tuple[float, bytes] | None], writer: asyncio.StreamWriter) -> None:
        # Each chunk leaves at its arrival plus the delay, so delays never stack within a flight.
        loop = asyncio.get_running_loop()
        try:
            while (item := await queue.get()) is not None:
                due, data = item
                if (wait := due - loop.time()) > 0:
                    await asyncio.sleep(wait)
                writer.write(data)
                await writer.drain()
        except (ConnectionError, OSError):
            pass

    async def _stats(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        command = (await reader.readline()).decode().strip()
        writer.write((json.dumps(self.counters.snapshot()) + "\n").encode())
        if command == "reset":
            self.counters.reset()
        await writer.drain()
        writer.close()
        await writer.wait_closed()


# ---------------------------------------------------------------------------
# The proxy as a child process of a run, and the client of its stats port
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunningProxy:
    """The proxy child of one run: its process id and its two ports."""

    pid: int
    listen: int
    stats: int


@contextmanager
def proxy_for(host: str, port: int) -> Generator[RunningProxy, None, None]:
    """Start the proxy as a child process in front of *host*:*port*; stop it by process id however the run ends."""
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "bench.latency_proxy",
            "--upstream-host",
            host,
            "--upstream-port",
            str(port),
            "--exit-on-stdin-eof",
        ],
        cwd=pathlib.Path(__file__).resolve().parent.parent,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        ports = json.loads(child.stdout.readline() or "{}")
        if "listen" not in ports:
            raise RuntimeError("the latency proxy did not start; run `python -m bench.latency_proxy` to see why")
        yield RunningProxy(child.pid, ports["listen"], ports["stats"])
    finally:
        _stop(child)


def query(stats_port: int, reset: bool = False) -> dict[str, int]:
    """Read a running proxy's counters, and zero them after the read when *reset*."""
    with socket.create_connection(("127.0.0.1", stats_port), timeout=10) as sock:
        sock.sendall(b"reset\n" if reset else b"get\n")
        with sock.makefile() as answer:
            return json.loads(answer.readline())


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Serve until killed, after printing the two ports on one JSON line; or query a running proxy."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--upstream-host", default="127.0.0.1")
    parser.add_argument("--upstream-port", type=int, default=5432)
    parser.add_argument("--listen", type=int, default=0)
    parser.add_argument("--stats-port", type=int, default=0)
    parser.add_argument("--delay-ms", type=float, default=0.0, help="one-way delay; the round trip is twice it")
    parser.add_argument("--query", type=int, help="print the counters of the proxy on this stats port")
    parser.add_argument("--reset", action="store_true", help="with --query, zero the counters after the read")
    parser.add_argument("--exit-on-stdin-eof", action="store_true", help="exit when standard input closes")
    args = parser.parse_args()
    if args.query is not None:
        print(json.dumps(query(args.query, args.reset)))
        return
    asyncio.run(_serve(args))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _serve(args: argparse.Namespace) -> None:
    proxy = Proxy(args.upstream_host, args.upstream_port, args.delay_ms)
    await proxy.start(args.listen, args.stats_port)
    sys.stdout.write(json.dumps({"listen": proxy.listen_port, "stats": proxy.stats_port}) + "\n")
    sys.stdout.flush()
    if args.exit_on_stdin_eof:
        # A parent that dies, however it dies, closes this pipe; the proxy then ends with it.
        await asyncio.get_running_loop().run_in_executor(None, sys.stdin.buffer.read)
        await proxy.close()
        return
    await asyncio.Event().wait()


def _stop(child: subprocess.Popen[str]) -> None:
    if child.poll() is None:
        os.kill(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.kill(child.pid, signal.SIGKILL)
            child.wait(timeout=10)
    for pipe in (child.stdin, child.stdout):
        if pipe is not None:
            pipe.close()


if __name__ == "__main__":
    main()
