"""Run the logging page's block as a page test does, print the levels it leaves, and make the same calls on both sides of it.

Run from the root of the checkout: PYTHONPATH=. timeout 240 uv run python <this file>
The embedding API is a small HTTP server on the loopback, so nothing leaves the machine.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import importlib
import json
import logging
import tempfile
from typing import TYPE_CHECKING, Final

import httpx2
from openai import AsyncOpenAI

from tests.support.pages import fences, run_python_fences
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Authority, SQLiteStorage
from vfs.embedding import OpenAIEmbeddingProvider
from vfs.mcp.serve import HttpTransport, http_app
from vfs.mcp_servers.carrier import FILTERED_LOGGER_MODULES

if TYPE_CHECKING:
    from collections.abc import Iterator

LIBRARY_LOGGERS: Final = (
    "sqlalchemy.engine",
    "aiosqlite",
    "openai",
    "httpx",
    "httpcore",
    "httpx2",
    "httpcore2",
    "mcp",
    "sse_starlette",
)
PAGE = """## The Libraries' Loggers

```python
import logging

for name in (
    "sqlalchemy.engine",
    "aiosqlite",
    "openai",
    "httpx",
    "httpcore",
    "httpx2",
    "httpcore2",
    "mcp",
    "sse_starlette",
):
    logging.getLogger(name).setLevel(logging.WARNING)
```
"""
BODY = "planted-body-7c2b91f0"
SYSTEM = Authority.system()


@contextlib.contextmanager
def library_levels_kept() -> Iterator[None]:
    """The helper the spec names, as a sketch."""
    kept = [(logger, logger.level) for logger in map(logging.getLogger, (None, *LIBRARY_LOGGERS))]
    try:
        yield
    finally:
        for logger, level in kept:
            logger.setLevel(level)


class Kept(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.NOTSET)
        self.seen: list[tuple[str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.seen.append((record.name, logging.Formatter().format(record)))


KEPT = Kept()


async def answers(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    head = (await reader.readuntil(b"\r\n\r\n")).decode()
    length = next(int(line.split(":")[1]) for line in head.splitlines() if line.lower().startswith("content-length"))
    await reader.readexactly(length)
    item = {"object": "embedding", "index": 0, "embedding": [0.0, 1.0]}
    usage = {"prompt_tokens": 1, "total_tokens": 1}
    reply = json.dumps({"object": "list", "model": "m", "data": [item], "usage": usage})
    head = f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(reply)}\r\n"
    writer.write(f"{head}Connection: close\r\n\r\n{reply}".encode())
    await writer.drain()
    writer.close()


async def embeds() -> None:
    server = await asyncio.start_server(answers, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = AsyncOpenAI(api_key="sk-none", base_url=f"http://127.0.0.1:{port}/v1", max_retries=0)
    await OpenAIEmbeddingProvider(client, "m", dimensions=2).embed_documents([BODY])
    await client.close()
    server.close()


async def serves(folder: str) -> None:
    storage = SQLiteStorage(path=f"{folder}/vfs.db", engine_arguments={"hide_parameters": True})
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.write(path="/a.txt", content=BODY, authority=SYSTEM)
    await fs.read("/a.txt", authority=SYSTEM)
    app = await http_app(fs, HttpTransport(token_verifier=verifier()))
    headers = {
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {sign(lawful_claims())}",
        "MCP-Protocol-Version": "2025-11-25",
    }

    async def post(client: httpx2.AsyncClient, body: dict[str, object]) -> httpx2.Response:
        return await client.post("/mcp/verbs", json={"jsonrpc": "2.0", **body}, headers=headers)

    transport = httpx2.ASGITransport(app=app)
    async with app.lifespan(), httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        info = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}
        begun = await post(client, {"id": 0, "method": "initialize", "params": info})
        headers["Mcp-Session-Id"] = begun.headers["mcp-session-id"]
        await post(client, {"method": "notifications/initialized"})
        call = {"name": "read", "arguments": {"path": "/a.txt"}}
        assert BODY in (await post(client, {"id": 1, "method": "tools/call", "params": call})).text
    await fs.close()


async def calls() -> None:
    KEPT.seen.clear()
    await embeds()
    with tempfile.TemporaryDirectory() as folder:
        await serves(folder)


def levels() -> str:
    names = [name for name in LIBRARY_LOGGERS if logging.getLogger(name).level == logging.WARNING]
    return f"{len(names)} of {len(LIBRARY_LOGGERS)} at WARNING, the root at {logging.getLevelName(logging.root.level)}"


def reached() -> str:
    loggers = [importlib.import_module(name).logger for name in FILTERED_LOGGER_MODULES]
    return f"{sum(logger.isEnabledFor(logging.DEBUG) for logger in loggers)} of {len(loggers)} write at DEBUG"


def main() -> None:
    logging.root.addHandler(KEPT)
    logging.root.setLevel(logging.DEBUG)
    print("### The levels a run of the page leaves in the process, with the root at DEBUG\n")
    print(f"- before: {levels()}; of the client loggers that test_leaks.py reads, {reached()}")
    with library_levels_kept():
        assert run_python_fences(PAGE) == []
    print(f"- after run_python_fences inside the helper: {levels()}; {reached()}")
    before = [(logging.getLogger(name), logging.getLogger(name).level) for name in LIBRARY_LOGGERS]
    assert run_python_fences(PAGE) == []
    print(f"- after run_python_fences as it is today: {levels()}; {reached()}")
    for logger, level in before:
        logger.setLevel(level)

    (block,) = [fence for fence in fences(PAGE) if fence.language == "python"]
    named = [
        n.value for n in ast.walk(ast.parse(block.body)) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]
    print(f"- the string constants of the block are the nine names: {tuple(named) == LIBRARY_LOGGERS}")

    print("\n### The same calls on both sides of the block\n")
    with library_levels_kept():
        for name in LIBRARY_LOGGERS:
            logging.getLogger(name).setLevel(logging.DEBUG)
        asyncio.run(calls())
        for name in LIBRARY_LOGGERS:
            beneath = [shown for seen, shown in KEPT.seen if seen == name or seen.startswith(name + ".")]
            holding = sum(BODY in shown for shown in beneath)
            print(f"- the nine at DEBUG, {name}: {'some' if beneath else 'no'} records, {holding} hold the body")
        exec(compile(block.body, "<page>", "exec"), {})
        asyncio.run(calls())
        print(
            f"- after the block: {len(KEPT.seen)} records, {sum(BODY in shown for _, shown in KEPT.seen)} hold the body"
        )
    print(f"- after the helper: {levels()}")


main()
