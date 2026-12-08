"""Probe: start the spike over stdio as a client would, and call the cli tool.

Run: uv run --no-sync python probe_stdio.py
"""

from __future__ import annotations

import asyncio
import sys
import time

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["serve_spike.py", "stdio"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        init = await session.initialize()
        print("revision:", init.protocol_version, "| server:", init.server_info.name)
        print("capabilities:", init.capabilities.model_dump(exclude_none=True))
        tools = (await session.list_tools()).tools
        print("tools:", [tool.name for tool in tools])
        for line in (
            "grep -rn needle /notes | wc -l",
            "grep -c nothing-here /notes/a.md",
            "cat /nope",
            "echo hi > /notes/new.md && cat /notes/new.md",
            "if then",
            "seq 1 20000",
            "while true; do :; done",
        ):
            started = time.monotonic()
            reply = await session.call_tool("cli", {"line": line})
            took = time.monotonic() - started
            text = reply.content[0].text if reply.content else ""
            shown = text if len(text) < 300 else f"{text[:80]!r} ... {text[-150:]!r} ({len(text)} characters)"
            print(f"\n$ {line}\n  is_error={reply.is_error} seconds={took:.1f}\n  text={shown!r}")
        try:
            bad = await session.call_tool("cli", {"command": "ls /"})
            print("\nwrong argument name:", bad.is_error, repr(bad.content[0].text[:200]))
        except Exception as exc:  # noqa: BLE001
            print("\nwrong argument name: the handler raised, and the client got", type(exc).__name__, getattr(exc, "code", None), repr(str(exc)))


asyncio.run(main())
