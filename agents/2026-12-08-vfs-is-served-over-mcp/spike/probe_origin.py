"""Probe: the SDK's Host and Origin check, off unless the app is handed its settings.

Run: uv run --no-sync python probe_origin.py
"""

from __future__ import annotations

import asyncio

import httpx
from mcp.server.transport_security import TransportSecuritySettings
from probe_http import BASE, HEADERS, ISSUER, PEM, raw, rpc, run_server, token
from serve_spike import demo_fs, http_app

from vfs.mcp import PyJWTVerifier

LOCAL = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["127.0.0.1:*", "localhost:*"],
    allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
)


async def main() -> None:
    fs = await demo_fs()
    verifier = PyJWTVerifier(issuer=ISSUER, audience="vfs", public_key=PEM)
    for name, security in (("no settings", None), ("loopback settings", LOCAL)):
        app = http_app(fs, verifier, allow_anonymous=False, base_url=BASE, issuer=ISSUER, seen=[], security=security)
        server, task = await run_server(app)
        try:
            async with httpx.AsyncClient() as client:
                good = {"Authorization": f"Bearer {token('alice')}", "MCP-Protocol-Version": "2025-11-25"}
                for label, extra in (
                    ("no Origin", {}),
                    ("Origin http://localhost:3000", {"Origin": "http://localhost:3000"}),
                    ("Origin http://evil.example", {"Origin": "http://evil.example"}),
                    ("Host evil.example", {"Host": "evil.example"}),
                ):
                    reply = await raw(client, "/mcp", rpc("tools/list"), **good, **extra)
                    print(f"{name:18} {label:30} -> {reply.status_code} {reply.text[:60]!r}")
        finally:
            server.should_exit = True
            await task
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
