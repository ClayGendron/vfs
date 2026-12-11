"""Live PostgreSQL integration test for ``router_from_url`` and ``vfs rebuild`` on asyncpg and psycopg."""

from __future__ import annotations

import io
import os
from uuid import uuid4

import pytest
from sqlalchemy.engine import make_url

from vfs.cli import EX_OK, _run
from vfs.url import router_from_url


@pytest.mark.postgres
async def test_router_from_url_and_rebuild_on_postgres() -> None:
    """``router_from_url`` and ``vfs rebuild`` work against PostgreSQL on both asyncpg and psycopg."""
    base_url = os.environ["VFS_TEST_POSTGRES_URL"]
    parsed = make_url(base_url)
    for driver in ("asyncpg", "psycopg"):
        driver_url = parsed.set(drivername=f"postgresql+{driver}").render_as_string(hide_password=False)
        schema = f"vfs_cli_{driver}_{uuid4().hex[:8]}"
        fs = router_from_url(driver_url, schema=schema, embedder="hash:32")
        try:
            written = await fs.write(path="/hello.txt", content="hello postgres")
            assert written.success is True
        finally:
            await fs.close()

        out, err = io.StringIO(), io.StringIO()
        code = _run(
            ["rebuild", "--url", driver_url, "--schema", schema, "--embedder", "hash:32"],
            stdout=out,
            stderr=err,
        )
        assert code == EX_OK, err.getvalue()
        assert "rebuilt" in out.getvalue()
        assert "embedded=" in out.getvalue()
