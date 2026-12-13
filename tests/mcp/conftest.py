"""Shared fixtures and ASGI HTTP helpers for MCP wire, serving, and auth tests."""

from __future__ import annotations

import contextlib
import socket
from typing import TYPE_CHECKING, Any

import httpx2
import pytest

from tests.support.tokens import other_private_key, public_pem
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Mapping
    from pathlib import Path as FilePath

    from vfs.result_errors import ResultError

SYSTEM = Authority.system()


@contextlib.asynccontextmanager
async def mcp_http_client(app: Any, *, headers: dict[str, str] | None = None) -> AsyncGenerator[httpx2.AsyncClient]:
    """Open an in-process ASGI HTTP client against *app* on ``http://127.0.0.1:8000``."""
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport,
        base_url="http://127.0.0.1:8000",
        headers=headers or {},
    ) as client:
        yield client


def free_port() -> int:
    """Reserve and return an ephemeral loopback TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class CallbackVerifier:
    """Async token verifier delegating to a test callback and recording received tokens."""

    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[str] = []

    async def verify_token(self, token: str) -> Mapping[str, object] | ResultError:
        self.calls.append(token)
        return await self._handler(token)


@pytest.fixture
async def read_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    """In-memory router with ``/`` set to ``read`` posture, closed after the test."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    try:
        yield fs
    finally:
        await fs.close()


@pytest.fixture
def key_file(tmp_path: FilePath) -> FilePath:
    """Temporary PEM file holding the process test public key."""
    path = tmp_path / "public.pem"
    path.write_bytes(public_pem())
    return path


@pytest.fixture
def key_dir(tmp_path: FilePath) -> FilePath:
    """Temporary directory holding two rotated public PEM key files (``k1.pem``, ``k2.pem``)."""
    directory = tmp_path / "keys"
    directory.mkdir()
    (directory / "k1.pem").write_bytes(public_pem())
    (directory / "k2.pem").write_bytes(public_pem(other_private_key()))
    return directory
