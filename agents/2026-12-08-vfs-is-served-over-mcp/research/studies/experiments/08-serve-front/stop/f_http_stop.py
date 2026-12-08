"""Probe: what stops the HTTP server, what happens to a request in flight, and whether the caller's cleanup runs.

Each case starts f_http_server.py as a child, sends one slow request, and stops the server one way.
A child still running 15 seconds after its stop is killed and reported.

Run from the repository root: uv run --no-sync python <this file>
"""

from __future__ import annotations

import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

SERVER = str(Path(__file__).with_name("f_http_server.py"))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def fetch(port: int, seconds: float, into: list[str]) -> None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/slow?seconds={seconds}", timeout=20) as reply:
            into.append(f"{reply.status} {reply.read().decode()}")
    except (urllib.error.URLError, OSError) as exc:
        into.append(f"{type(exc).__name__}")


def listening(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def case(label: str, mode: str, stop: int | None, seconds: float, grace: float) -> None:
    port = free_port()
    child = subprocess.Popen([sys.executable, SERVER, mode, str(port), str(grace)], stderr=subprocess.PIPE, text=True)
    for _ in range(100):
        if listening(port):
            break
        time.sleep(0.05)
    answer: list[str] = []
    client = threading.Thread(target=fetch, args=(port, seconds, answer))
    client.start()
    time.sleep(0.5)
    if stop is not None:
        child.send_signal(stop)
    try:
        fate = f"exit code {child.wait(timeout=15)}"
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        fate = "still running 15 s after the stop, killed by the probe"
    client.join(timeout=25)
    lines = [line[:70] for line in (child.stderr.read() if child.stderr else "").splitlines() if line and not line.startswith(" ")]
    print(f"{label:58} {fate}; request={answer}; port open after={listening(port)}; stderr={lines[:6]}")


case("own handlers, SIGTERM, request shorter than the grace", "own", signal.SIGTERM, 2, 6)
case("own handlers, SIGINT, request shorter than the grace", "own", signal.SIGINT, 2, 6)
case("own handlers, SIGTERM, request longer than the grace", "own", signal.SIGTERM, 12, 2)
case("uvicorn's handlers alone, SIGTERM, short request", "bare", signal.SIGTERM, 2, 6)
case("the awaiting task is cancelled, short request", "cancel", None, 3, 6)
