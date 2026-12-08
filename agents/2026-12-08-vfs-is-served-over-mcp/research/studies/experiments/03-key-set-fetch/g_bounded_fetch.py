"""Probe G for the token-verifier spec: the whole fetch of probe F is bounded by one deadline.

A loopback server sends a response slowly, in the status line, in the headers, in the body, and in the TLS
handshake. The fetch of probe F is given a deadline, and ends with a reason word when the deadline passes.
Lines 1 to 3 use the fake clock and do not wait: the server moves the clock once the fetch has come back
for more bytes, which it learns from a count of the fetch's socket operations. Lines 4 to 9 use the real clock with a deadline of one second
and a socket timeout of half a second, because they show a blocked read ending. Line 10 fetches one public
key set through the environment's proxy, to show the bounded connection classes still pass a proxy tunnel.

Run from this directory: uv run --no-sync python g_bounded_fetch.py
"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.request
from collections.abc import Callable

import f_kept_five_minutes as proto

HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 12\r\nConnection: close\r\n\r\n"
BODY = b'{"keys": []}'
DRIP_SECONDS = 0.2
DRIP_BYTES = 60


def serve(script: Callable[[socket.socket], None], read_request: bool = True) -> tuple[str, threading.Thread]:
    """A loopback server that takes one connection and runs *script* on it; its port and its thread."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def run() -> None:
        connection, _ = listener.accept()
        listener.close()
        try:
            if read_request:
                seen = b""
                while b"\r\n\r\n" not in seen:
                    seen += connection.recv(4096)
            script(connection)
        except OSError:
            pass
        finally:
            connection.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return f"127.0.0.1:{port}", thread


def drip(payload: bytes, then: bytes = b"") -> Callable[[socket.socket], None]:
    def script(connection: socket.socket) -> None:
        connection.sendall(then)
        for index in range(DRIP_BYTES):
            connection.sendall(payload[index % len(payload) : index % len(payload) + 1])
            time.sleep(DRIP_SECONDS)

    return script


class Operations:
    """A count of the socket operations the fetch has asked time for, which a server script can wait on."""

    seen = 0
    changed = threading.Condition()

    @classmethod
    def reset(cls) -> None:
        cls.seen = 0
        proto.TIMEOUTS_GIVEN.clear()

    @classmethod
    def wait_for(cls, count: int) -> None:
        with cls.changed:
            cls.changed.wait_for(lambda: cls.seen >= count, timeout=5)


_time_left = proto.time_left


def counted_time_left(deadline: float) -> float:
    with Operations.changed:
        Operations.seen += 1
        Operations.changed.notify_all()
    return _time_left(deadline)


def jump(first: bytes, seconds: float, second: bytes, rest: bytes | None = None) -> Callable[[socket.socket], None]:
    """Send *first*; once the fetch has come back for more, move the clock and send *second*, then *rest*.

    The fetch asks time for its connect (1), for the read that takes *first* (2) and for the read after it (3).
    """

    def script(connection: socket.socket) -> None:
        connection.sendall(first)
        Operations.wait_for(3)
        proto.Clock.now += seconds
        connection.sendall(second)
        if rest is not None:
            Operations.wait_for(4)
            connection.sendall(rest)

    return script


def outcome(url: str) -> tuple[str, float]:
    began = time.monotonic()
    try:
        body = proto.fetch_document(url, proto._monotonic() + proto.KEY_SET_FETCH_DEADLINE)
        word = f"{len(body)} bytes"
    except proto.FetchFailed as failed:
        word = f"FetchFailed({failed})"
    return word, time.monotonic() - began


def fake_clock() -> None:
    proto.time_left = counted_time_left
    Operations.reset()
    address, _ = serve(jump(HEAD[:9], 11, HEAD[9:12]))
    word, _ = outcome(f"http://{address}/keys")
    print(f" 1. part of a status line, the clock moved 11 s, three more bytes of it -> {word}")

    Operations.reset()
    address, _ = serve(jump(HEAD + BODY[:5], 11, BODY[5:8]))
    word, _ = outcome(f"http://{address}/keys")
    print(f" 2. the head and part of the body, the clock moved 11 s, three more bytes of it -> {word}")

    Operations.reset()
    address, _ = serve(jump(HEAD[:9], 7, HEAD[9:12], HEAD[12:] + BODY))
    word, _ = outcome(f"http://{address}/keys")
    print(
        f" 3. part of a status line, the clock moved 7 s, then the rest -> {word}; the seconds given to the "
        f"socket operations of this fetch, in order: {proto.TIMEOUTS_GIVEN}"
    )
    proto.time_left = _time_left


def real_clock() -> None:
    proto._monotonic = time.monotonic
    proto.KEY_SET_FETCH_DEADLINE, proto.KEY_SET_FETCH_TIMEOUT = 1.0, 0.5

    address, _ = serve(drip(HEAD))
    alive = threading.Thread(
        target=lambda: _swallow(lambda: urllib.request.urlopen(f"http://{address}/keys", timeout=0.5).read()),
        daemon=True,
    )
    alive.start()
    alive.join(2.0)
    print(
        f" 4. the standard library's own fetch, timeout 0.5 s, a status line sent one byte in 0.2 s -> "
        f"still reading after 2 s: {alive.is_alive()}"
    )

    cases = [
        (" 5. the bounded fetch, the same status line", drip(HEAD), "http"),
        (" 6. the bounded fetch, a header line sent one byte in 0.2 s", drip(b"X-Pad: aaaaaaaa", HEAD[:17]), "http"),
        (" 7. the bounded fetch, a body sent one byte in 0.2 s", drip(b" ", HEAD.replace(b"12", b"60000")), "http"),
        (" 8. the bounded fetch, a server that accepts and sends nothing", lambda connection: time.sleep(5), "http"),
    ]
    for name, script, scheme in cases:
        address, _ = serve(script)
        word, took = outcome(f"{scheme}://{address}/keys")
        print(f"{name} -> {word}, ended inside 1.5 s: {took < 1.5}")

    record = b"\x16\x03\x03\x40\x00"
    address, _ = serve(drip(b"\x02", record), read_request=False)
    word, took = outcome(f"https://{address}/keys")
    print(
        f" 9. the bounded fetch over https, a TLS handshake record sent one byte in 0.2 s -> {word}, "
        f"ended after the 0.5 s timeout: {took >= 0.5}, and inside 1.5 s: {took < 1.5}"
    )


def through_the_proxy() -> None:
    proto.KEY_SET_FETCH_DEADLINE, proto.KEY_SET_FETCH_TIMEOUT = 10.0, 5.0
    proxied = bool(urllib.request.getproxies().get("https"))
    try:
        body = proto.fetch_document(
            "https://www.googleapis.com/oauth2/v3/certs", proto._monotonic() + proto.KEY_SET_FETCH_DEADLINE
        )
        keys = proto.parse_key_set(json.loads(body))
        word = f"{keys.usable} usable keys, each with a kid: {len(keys.by_kid) == keys.usable}"
    except proto.FetchFailed as failed:
        word = f"FetchFailed({failed})"
    print(f"10. the bounded fetch of one public key set, https proxy set in the environment: {proxied} -> {word}")


def _swallow(call: Callable[[], object]) -> None:
    try:
        call()
    except OSError:
        return


if __name__ == "__main__":
    fake_clock()
    real_clock()
    through_the_proxy()
