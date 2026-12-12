"""Live PostgreSQL integration test for ``kernel_from_url`` and ``vfs rebuild`` on asyncpg and psycopg."""

from __future__ import annotations

import asyncio
import io

import pytest

from tests.support.server_schemas import DRIVER_LEGS, server_schema
from vfs.cli import _run
from vfs.command_line import EX_OK
from vfs.url import kernel_from_url


async def _seed_postgres(url: str, schema: str) -> None:
    fs = kernel_from_url(url, schema=schema, embedder="hash:32")
    try:
        written = await fs.write(path="/hello.txt", content="hello postgres")
        assert written.success is True
    finally:
        await fs.close()


@pytest.mark.parametrize("env_var", DRIVER_LEGS)
def test_kernel_from_url_and_rebuild_on_postgres(env_var: str) -> None:
    """``kernel_from_url`` and ``vfs rebuild`` work against PostgreSQL on both asyncpg and psycopg."""
    with server_schema(env_var) as (url, schema):
        asyncio.run(_seed_postgres(url, schema))

        out, err = io.StringIO(), io.StringIO()
        code = _run(
            ["rebuild", "--url", url, "--schema", schema, "--embedder", "hash:32"],
            stdout=out,
            stderr=err,
        )
        assert code == EX_OK, err.getvalue()
        assert "rebuilt" in out.getvalue()
        assert "embedded=" in out.getvalue()
