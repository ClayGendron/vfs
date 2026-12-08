"""Probe: what a second SIGINT does to a request in flight, with uvicorn's handlers installed and without.

Each case starts m_second_signal_server.py as a child, sends one request of 3 seconds, and sends SIGINT twice,
half a second apart. A child still running 15 seconds after the second signal is killed and reported.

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

SERVER = str(Path(__file__).with_name("m_second_signal_server.py"))


def fetch(port: int, into: list[str]) -> None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/slow?seconds=3", timeout=20) as reply:
            into.append(f"{reply.status} {reply.read().decode()}")
    except (urllib.error.URLError, OSError) as exc:
        into.append(type(exc).__name__)


def listening(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def case(label: str, mode: str) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    child = subprocess.Popen([sys.executable, SERVER, mode, str(port)], stderr=subprocess.PIPE, text=True)
    for _ in range(100):
        if listening(port):
            break
        time.sleep(0.05)
    answer: list[str] = []
    client = threading.Thread(target=fetch, args=(port, answer))
    client.start()
    time.sleep(0.5)
    child.send_signal(signal.SIGINT)
    time.sleep(0.5)
    child.send_signal(signal.SIGINT)
    try:
        fate = f"exit code {child.wait(timeout=15)}"
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        fate = "still running 15 s after the second signal, killed by the probe"
    client.join(timeout=25)
    lines = [line[:80] for line in (child.stderr.read() if child.stderr else "").splitlines() if line and not line.startswith(" ")]
    print(f"{label:44} {fate}; request={answer}; stderr={lines[:8]}")


case("uvicorn's handlers inside vfs's, SIGINT twice", "inside")
case("no handler of uvicorn's, SIGINT twice", "alone")
