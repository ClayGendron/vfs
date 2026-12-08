"""Probe: what stops a stdio server, with the SDK's reader and with a reader of vfs's own.

Each case starts c_stdio_server.py as a child, speaks the handshake, and ends it one way. A child
still running 8 seconds after its stop is killed and reported, so the probe carries its own deadline.

Run from the repository root: uv run --no-sync python <this file>
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import time
from pathlib import Path

SERVER = str(Path(__file__).with_name("c_stdio_server.py"))
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "probe-client", "version": "3"}}}
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}
CALL = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "wait", "arguments": {"seconds": 30}}}
CANCEL = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}}
QUICK = {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "wait", "arguments": {"seconds": 0}}}


def send(child: subprocess.Popen[str], message: dict) -> None:
    assert child.stdin is not None
    child.stdin.write(json.dumps(message) + "\n")
    child.stdin.flush()


def case(label: str, reader: str, stop: str) -> None:
    child = subprocess.Popen(
        [sys.executable, SERVER, reader], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    assert child.stdout is not None and child.stdin is not None
    send(child, INIT)
    child.stdout.readline()
    send(child, READY)
    replies: list[str] = []
    if stop == "cancel":
        send(child, CALL)
        time.sleep(0.5)
        send(child, CANCEL)
        send(child, QUICK)
        replies.append(child.stdout.readline().strip()[:90])
        child.stdin.close()
    else:
        send(child, CALL)
        time.sleep(0.5)
        if stop == "eof":
            child.stdin.close()
        else:
            child.send_signal(signal.SIGTERM if stop == "sigterm" else signal.SIGINT)
    try:
        code = child.wait(timeout=8)
        fate = f"exit code {code}"
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        fate = "still running 8 s after the stop, killed by the probe"
    stderr = [line for line in (child.stderr.read() if child.stderr else "").splitlines() if not line.startswith(" ")]
    print(f"{label:52} {fate}; replies={replies}; stderr={[line[:110] for line in stderr if line][:5]}")


for reader in ("sdk", "own-buffered", "own-descriptor"):
    case(f"reader={reader}, end of input mid-call", reader, "eof")
    case(f"reader={reader}, SIGTERM with input open", reader, "sigterm")
    case(f"reader={reader}, SIGINT with input open", reader, "sigint")
    case(f"reader={reader}, cancel notice mid-call", reader, "cancel")
