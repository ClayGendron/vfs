"""The proxy's round trips, flights, largest flight, ramp and reset, against a scripted server."""

from __future__ import annotations

import asyncio
import json
import pathlib
import struct
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from ..latency_proxy import Counters, Link, Proxy, query

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

SCRIPT = ((10, 20_000), (5, 100))
"""Each exchange: the client sends the first number of bytes, the server answers with the second."""


async def _scripted(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            for sent, answer in SCRIPT:
                await reader.readexactly(sent)
                writer.write(b"s" * answer)
                await writer.drain()
    except asyncio.IncompleteReadError:
        pass
    finally:
        writer.close()
        await writer.wait_closed()


@pytest.fixture
async def proxy() -> AsyncIterator[Proxy]:
    server = await asyncio.start_server(_scripted, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    running = Proxy("127.0.0.1", port)
    await running.start()
    try:
        yield running
    finally:
        await running.close()
        server.close()
        await server.wait_closed()


async def _converse(proxy: Proxy) -> None:
    reader, writer = await asyncio.open_connection("127.0.0.1", proxy.listen_port)
    for sent, answer in SCRIPT:
        writer.write(b"c" * sent)
        await writer.drain()
        await reader.readexactly(answer)
    writer.close()
    await writer.wait_closed()


async def test_counts_round_trips_bytes_and_flights(proxy: Proxy) -> None:
    await _converse(proxy)
    counts = proxy.counters.snapshot()
    assert counts == {
        "connections": 1,
        "round_trips": 2,
        "bytes_sent": 15,
        "bytes_received": 20_100,
        "largest_flight_sent": 10,
        "largest_flight_received": 20_000,
        "ramp_round_trips": 1,
    }


async def test_reset_zeroes_the_counters_and_the_windows(proxy: Proxy) -> None:
    await _converse(proxy)
    proxy.counters.reset()
    assert set(proxy.counters.snapshot().values()) == {0}
    await _converse(proxy)
    assert proxy.counters.snapshot()["ramp_round_trips"] == 1


async def test_the_stats_port_reads_and_resets(proxy: Proxy) -> None:
    await _converse(proxy)
    first = await asyncio.to_thread(query, proxy.stats_port, True)
    second = await asyncio.to_thread(query, proxy.stats_port, False)
    assert first["round_trips"] == 2
    assert second["round_trips"] == 0


# ---------------------------------------------------------------------------
# Round trips read from the server's ReadyForQuery messages
# ---------------------------------------------------------------------------

SSL_REQUEST = struct.pack("!II", 8, 80877103)


def _message(kind: bytes, body: bytes = b"") -> bytes:
    return kind + struct.pack("!I", len(body) + 4) + body


READY = _message(b"Z", b"I")
STARTED = _message(b"R", b"\0\0\0\0") + _message(b"S", b"a\0b\0") + READY


def _link() -> Link:
    return Link(Counters())


def test_startup_flights_then_one_round_trip_per_ready_for_query() -> None:
    link = _link()
    link.feed("sent", SSL_REQUEST)
    link.feed("received", b"N")
    link.feed("sent", b"startup")
    link.feed("received", STARTED)
    assert link.counters.totals["round_trips"] == 2
    pipelined = _message(b"D", b"x" * 300) + _message(b"C", b"INSERT\0") + READY
    link.feed("sent", b"p" * 50)
    link.feed("received", pipelined * 3)
    assert link.counters.totals["round_trips"] == 5


@pytest.mark.parametrize("cut", [1, 3, 5, 6, 300])
def test_a_message_header_split_across_chunks_is_still_framed(cut: int) -> None:
    link = _link()
    link.feed("sent", b"startup")
    link.feed("received", STARTED)
    reply = _message(b"D", b"y" * 400) + READY + _message(b"D", b"z" * 10) + READY
    link.feed("sent", b"q")
    for start in range(0, len(reply), cut):
        link.feed("received", reply[start : start + cut])
    assert link.counters.totals["round_trips"] == 3


def test_the_count_does_not_follow_how_the_driver_splits_its_flights() -> None:
    together, apart = _link(), _link()
    for link in (together, apart):
        link.feed("sent", b"startup")
        link.feed("received", STARTED)
    together.feed("sent", b"batch" * 3)
    together.feed("received", READY * 3)
    for _ in range(3):
        apart.feed("sent", b"batch")
        apart.feed("received", READY)
    assert together.counters.totals["round_trips"] == apart.counters.totals["round_trips"] == 4


def test_an_encrypted_stream_falls_back_to_counting_flights() -> None:
    link = _link()
    link.feed("sent", SSL_REQUEST)
    link.feed("received", b"S")
    for _ in range(3):
        link.feed("sent", b"tls")
        link.feed("received", b"Z\0\0\0\5I" * 2)
    assert link.counters.totals["round_trips"] == 4


async def _postgres_like(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    await reader.readexactly(7)
    writer.write(STARTED)
    await writer.drain()
    await reader.readexactly(15)
    for _ in range(3):
        writer.write(_message(b"C", b"SELECT 1\0") + READY)
        await writer.drain()
        await asyncio.sleep(0.01)
    writer.close()


async def test_a_pipelined_exchange_through_the_proxy_counts_each_ready_for_query() -> None:
    server = await asyncio.start_server(_postgres_like, "127.0.0.1", 0)
    running = Proxy("127.0.0.1", server.sockets[0].getsockname()[1])
    await running.start()
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", running.listen_port)
        writer.write(b"startup")
        await reader.readexactly(len(STARTED))
        writer.write(b"q" * 15)
        await reader.readexactly(3 * (len(_message(b"C", b"SELECT 1\0")) + len(READY)))
        writer.close()
        await writer.wait_closed()
        assert running.counters.snapshot()["round_trips"] == 4
    finally:
        await running.close()
        server.close()
        await server.wait_closed()


def test_a_child_proxy_exits_when_its_parent_goes_away() -> None:
    child = subprocess.Popen(
        [sys.executable, "-m", "bench.latency_proxy", "--upstream-port", "1", "--exit-on-stdin-eof"],
        cwd=pathlib.Path(__file__).resolve().parents[2],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert child.stdout is not None and child.stdin is not None
    assert "listen" in json.loads(child.stdout.readline())
    child.stdin.close()
    assert child.wait(timeout=10) == 0
    child.stdout.close()
