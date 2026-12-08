"""Probe: what ty says of handing the SDK's stdio_server an async iterator of lines, bare and through one cast.

Run from the repository root: uv run --no-sync ty check <this file>. ty 0.0.60, mcp 2.3.0, anyio 4.12.1.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import cast

import anyio
from mcp.server.stdio import stdio_server


async def bare(lines: AsyncIterator[str]) -> None:
    async with stdio_server(stdin=lines, stdout=None):
        pass


async def cast_once(lines: AsyncIterator[str]) -> None:
    async with stdio_server(stdin=cast("anyio.AsyncFile[str]", lines), stdout=None):
        pass
