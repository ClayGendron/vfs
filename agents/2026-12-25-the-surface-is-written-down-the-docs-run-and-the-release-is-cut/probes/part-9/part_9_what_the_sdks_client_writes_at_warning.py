"""Answer VFS's MCP client with a notification and a reply that it cannot parse, and print which logger writes the text.

Run from the root of the checkout: PYTHONPATH=. timeout 240 uv run python <this file>
The nine loggers of the page's block are at WARNING, the root is at DEBUG, and the server is in this process.
"""

from __future__ import annotations

import asyncio
import json
import logging

import httpx2

from tests.support.mcp_http import RecordingServer, ok
from vfs import AsyncVirtualFileSystem, Authority, Credential
from vfs.mcp_servers import transport

NINE = ("sqlalchemy.engine", "aiosqlite", "openai", "httpx", "httpcore", "httpx2", "httpcore2", "mcp", "sse_starlette")
MARK = "planted-7c2b91f0"
SYSTEM = Authority.system()


class Kept(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.NOTSET)
        self.seen: set[tuple[str, str, str]] = set()

    def emit(self, record: logging.LogRecord) -> None:
        if MARK in logging.Formatter().format(record):
            self.seen.add((record.name, record.levelname, str(record.msg)))


KEPT = Kept()


def bad_notification(request: httpx2.Request, body: dict) -> httpx2.Response:
    note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": MARK, "progressToken": 1}}
    answer = ok(body["id"], {"content": [{"type": "text", "text": "ok"}]})
    events = "".join(f"event: message\ndata: {json.dumps(each)}\n\n" for each in (note, answer))
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=events.encode(), request=request)


def bad_reply(request: httpx2.Request, body: dict) -> httpx2.Response:
    content = json.dumps({"jsonrpc": MARK, "id": body["id"], "result": {}}).encode()
    return httpx2.Response(200, headers={"content-type": "application/json"}, content=content, request=request)


async def main() -> None:
    logging.root.addHandler(KEPT)
    logging.root.setLevel(logging.DEBUG)
    for name in NINE:
        logging.getLogger(name).setLevel(logging.WARNING)
    for case, hook in (("a notification", bad_notification), ("a reply", bad_reply)):
        for credentials in (None, Credential.bearer("some-token")):
            KEPT.seen.clear()
            server = RecordingServer()
            server.override["tools/call"] = hook
            transport.build_http_transport = lambda server=server: server
            fs = AsyncVirtualFileSystem()
            await fs.add_mcp("maps", "https://maps.example/mcp", credentials=credentials)
            await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            await fs.close()
            held = [f"`{name}` {level} {msg!r}" for name, level, msg in sorted(KEPT.seen)] or ["no record"]
            print(f"- {case} it cannot parse, {'with' if credentials else 'no'} credential: {'; '.join(held)}")


asyncio.run(main())
