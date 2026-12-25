"""Embed one text through OpenAI's SDK and serve one file over HTTP, with every logger at DEBUG, and print which library's logger holds what.

Run from the root of the checkout: PYTHONPATH=. timeout 240 uv run python <this file>
The embedding API is a small HTTP server on the loopback, so nothing leaves the machine.
"""

from __future__ import annotations

import asyncio
import json
import logging

import httpx2
from openai import AsyncOpenAI

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage
from vfs.embedding import OpenAIEmbeddingProvider
from vfs.mcp.serve import HttpTransport, http_app

BODY = "planted-body-7c2b91f0"
KEY = "sk-planted-key-7c2b91f0"
COOKIE = "planted-cookie-7c2b91f0"
SYSTEM = Authority.system()


class Kept(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.NOTSET)
        self.seen: list[tuple[str, str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.seen.append((record.name, record.levelname, logging.Formatter().format(record)))


KEPT = Kept()
logging.getLogger().addHandler(KEPT)


def report(case: str, wanted: dict[str, str]) -> None:
    print(f"### {case}\n")
    found: dict[tuple[str, str], set[str]] = {}
    for name, level, shown in KEPT.seen:
        found.setdefault((name, level), set()).update(label for label, text in wanted.items() if text in shown)
    for (name, level), held in sorted(found.items()):
        print(f"- {name} {level}: holds {', '.join(sorted(held)) or 'none of them'}")
    print()
    KEPT.seen.clear()


async def answers(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    head = (await reader.readuntil(b"\r\n\r\n")).decode()
    length = next(int(line.split(":")[1]) for line in head.splitlines() if line.lower().startswith("content-length"))
    await reader.readexactly(length)
    reply = json.dumps(
        {
            "object": "list",
            "model": "m",
            "data": [{"object": "embedding", "index": 0, "embedding": [0.0, 1.0]}],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        }
    )
    writer.write(
        f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nSet-Cookie: s={COOKIE}\r\n"
        f"Content-Length: {len(reply)}\r\nConnection: close\r\n\r\n{reply}".encode()
    )
    await writer.drain()
    writer.close()


async def embeds() -> None:
    server = await asyncio.start_server(answers, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = AsyncOpenAI(api_key=KEY, base_url=f"http://127.0.0.1:{port}/v1", max_retries=0)
    provider = OpenAIEmbeddingProvider(client, "planted-model", dimensions=2)
    KEPT.seen.clear()
    await provider.embed_documents([BODY])
    report(
        "One text embedded through OpenAI's SDK",
        {"the text": BODY, "the key": KEY, "a reply's header": COOKIE, "the URL": f"127.0.0.1:{port}/v1/embeddings"},
    )
    await client.close()
    server.close()


async def serves() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.write(path="/a.txt", content=BODY, authority=SYSTEM)
    app = await http_app(fs, HttpTransport(token_verifier=verifier()))
    token = sign(lawful_claims())
    headers = {
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
        "MCP-Protocol-Version": "2025-11-25",
    }

    async def post(client: httpx2.AsyncClient, body: dict[str, object]) -> httpx2.Response:
        return await client.post("/mcp/verbs", json={"jsonrpc": "2.0", **body}, headers=headers)

    transport = httpx2.ASGITransport(app=app)
    async with app.lifespan(), httpx2.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        info = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}
        begun = await post(client, {"id": 0, "method": "initialize", "params": info})
        session = begun.headers["mcp-session-id"]
        headers["Mcp-Session-Id"] = session
        await post(client, {"method": "notifications/initialized"})
        call = {"name": "read", "arguments": {"path": "/a.txt"}}
        answer = await post(client, {"id": 1, "method": "tools/call", "params": call})
        assert BODY in answer.text
    report("One read served over HTTP", {"the body": BODY, "the token": token, "the session's id": session})
    await fs.close()


async def main() -> None:
    logging.getLogger().setLevel(logging.DEBUG)
    await embeds()
    await serves()


asyncio.run(main())
