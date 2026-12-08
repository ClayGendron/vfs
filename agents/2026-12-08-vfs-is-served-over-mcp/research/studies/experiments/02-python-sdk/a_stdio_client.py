"""Experiment (a), client half: call the stdio server with the SDK's own `Client`, then probe EOF and SIGTERM.

Prints one line per observation. Run with the scratch environment's interpreter:
    <venv>/bin/python a_stdio_client.py
"""

from __future__ import annotations

import asyncio
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

from mcp import Client, StdioServerParameters

SERVER = str(Path(__file__).with_name("a_stdio_server.py"))
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "raw", "version": "0"}},
}


async def call_with(mode: str) -> None:
    params = StdioServerParameters(command=sys.executable, args=[SERVER])
    async with Client(params, mode=mode) as client:
        tools = await client.list_tools()
        result = await client.call_tool("echo", {"text": "hello"})
        print(
            f"mode={mode!r}: negotiated={client.protocol_version} tools={[t.name for t in tools.tools]} "
            f"text={result.content[0].text!r} is_error={result.is_error}"
        )


def raw(lines: list[dict], *, close_stdin: bool, send_signal: int | None = None) -> None:
    proc = subprocess.Popen(
        [sys.executable, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    for line in lines:
        proc.stdin.write(json.dumps(line) + "\n")
        proc.stdin.flush()
        print("  reply:", proc.stdout.readline().strip()[:160])
    started = time.monotonic()
    if close_stdin:
        proc.stdin.close()
    if send_signal is not None:
        proc.send_signal(send_signal)
    try:
        code = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        print("  still running 5s after the signal; closing stdin now")
        proc.stdin.close()
        try:
            code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = proc.wait(timeout=5)
            print("  still running 5s after stdin closed; killed")
    stderr_tail = proc.stderr.read().strip().splitlines()[-1:]
    print(f"  exit code={code} after {time.monotonic() - started:.2f}s stderr tail={stderr_tail}")


def main() -> None:
    for mode in ("auto", "legacy", "2026-07-28"):
        asyncio.run(call_with(mode))
    print("EOF on stdin after an initialize:")
    raw([INITIALIZE], close_stdin=True)
    print("EOF on stdin with nothing sent:")
    raw([], close_stdin=True)
    print("a line that is not JSON, then EOF:")
    proc = subprocess.run([sys.executable, SERVER], input="not json\n", capture_output=True, text=True, timeout=10)
    print(f"  exit code={proc.returncode} stdout={proc.stdout.strip()[:200]!r}")
    print("SIGTERM with stdin left open:")
    raw([INITIALIZE], close_stdin=False, send_signal=signal.SIGTERM)
    print("SIGINT with stdin left open:")
    raw([INITIALIZE], close_stdin=False, send_signal=signal.SIGINT)


if __name__ == "__main__":
    main()
