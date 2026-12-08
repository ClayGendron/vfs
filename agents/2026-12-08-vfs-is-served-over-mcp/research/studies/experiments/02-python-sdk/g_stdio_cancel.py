"""Experiment (g), client half: over stdio, send `notifications/cancelled` or close stdin 0.2s into a 1s call."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

SERVER = str(Path(__file__).with_name("g_stdio_cancel_server.py"))
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 0,
    "method": "initialize",
    "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "raw", "version": "0"}},
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
CANCEL = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7, "reason": "probe"}}


def run(name: str, action: str) -> None:
    proc = subprocess.Popen(
        [sys.executable, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    assert proc.stdin is not None
    call = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": {}}}
    for message in (INITIALIZE, INITIALIZED, call):
        proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()
    time.sleep(0.2)
    if action == "cancel":
        proc.stdin.write(json.dumps(CANCEL) + "\n")
        proc.stdin.flush()
        time.sleep(1.3)
    started = time.monotonic()
    proc.stdin.close()
    try:
        out, err = proc.communicate(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        err += "\n(killed after 8s)"
    replies = [line[:140] for line in out.splitlines()[1:]]
    handler = [line for line in err.splitlines() if line.startswith(("handler:", "("))]
    print(f"{name:8} {action:6}: replies after initialize={replies} {handler} exit={proc.returncode} {time.monotonic() - started:.1f}s after stdin closed")


if __name__ == "__main__":
    for tool in ("slow", "shielded"):
        for act in ("cancel", "eof"):
            run(tool, act)
