"""The proxy's round trips, flights, largest flight, ramp and reset, against a scripted server."""

from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from ..latency_proxy import Proxy, query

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
