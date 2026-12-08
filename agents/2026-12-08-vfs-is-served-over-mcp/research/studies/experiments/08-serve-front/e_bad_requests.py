"""Probe: what the SDK answers, before any handler of vfs runs, to a tools/call that is not well formed.

Each request goes to c_stdio_server.py over stdio after a handshake. The handler prints to standard
error when it is entered, so a request the SDK refuses alone shows no such line.

Run from the repository root: uv run --no-sync python <this file>
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SERVER = str(Path(__file__).parent / "stop" / "c_stdio_server.py")
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "probe-client", "version": "3"}}}
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}
CASES = {
    "arguments is a string": {"name": "wait", "arguments": "x"},
    "arguments is a list": {"name": "wait", "arguments": [1]},
    "arguments is null": {"name": "wait", "arguments": None},
    "arguments left out": {"name": "wait"},
    "name left out": {"arguments": {}},
    "name is a number": {"name": 7, "arguments": {}},
    "a key beside name and arguments": {"name": "wait", "arguments": {}, "extra": 1},
}

child = subprocess.Popen([sys.executable, SERVER, "own-descriptor"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
assert child.stdin is not None and child.stdout is not None and child.stderr is not None
for message in (INIT, READY):
    child.stdin.write(json.dumps(message) + "\n")
    child.stdin.flush()
child.stdout.readline()
for number, (label, params) in enumerate(CASES.items(), start=10):
    child.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": "tools/call", "params": params}) + "\n")
    child.stdin.flush()
    print(f"{label:34} -> {child.stdout.readline().strip()[:150]}")
child.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 99, "method": "resources/list"}) + "\n")
child.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 100, "method": "prompts/list"}) + "\n")
child.stdin.flush()
print(f"{'resources/list':34} -> {child.stdout.readline().strip()[:150]}")
print(f"{'prompts/list':34} -> {child.stdout.readline().strip()[:150]}")
child.stdin.close()
child.wait(timeout=10)
print("handler entries:", sum(1 for line in child.stderr.read().splitlines() if line.startswith("handler: started")))
