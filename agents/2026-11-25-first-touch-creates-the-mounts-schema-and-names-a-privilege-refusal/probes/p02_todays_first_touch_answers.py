"""What today's whole first touch answers on a real Postgres with pgvector, for each role and schema the spec names.

Needs a superuser URL in VFS_PROBE_POSTGRES_URL (default: the review's scratch database vfs_schema on port 54320),
and pgvector installed in that database. Every role and schema it makes is named vfs_p_<hex> and dropped on exit.

    uv run python agents/<work dir>/probes/p02_todays_first_touch_answers.py
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.results.render import render_result
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ.get("VFS_PROBE_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_schema")
TAG = uuid4().hex[:8]


def name(part: str) -> str:
    return f"vfs_p_{TAG}_{part}"


async def admin(*statements: str) -> None:
    engine = create_async_engine(URL)
    try:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def answer(label: str, url: str, schema: str | None) -> None:
    storage = PostgresStorage(url=url, schema=schema)
    try:
        result = await asyncio.wait_for(storage.first_touch(), timeout=30)
    finally:
        await storage.close()
    if result.success:
        print(f"{label}: served")
        return
    [error] = result.errors
    print(f"{label}: kind={error.kind} retryable={error.retryable} data={error.data}")
    print(f"    message: {error.message}")
    print(f"    rendered: {render_result(result)}")


async def main() -> None:
    role = name("role")
    role_url = make_url(URL).set(username=role, password="pw").render_as_string(hide_password=False)
    absent, bare, usage, full, provisioned = (name(p) for p in ("absent", "bare", "usage", "full", "prov"))
    await admin(f"CREATE ROLE {role} LOGIN PASSWORD 'pw'")
    try:
        await admin(
            f"CREATE SCHEMA {bare}",
            f"CREATE SCHEMA {usage}",
            f"GRANT USAGE ON SCHEMA {usage} TO {role}",
            f"CREATE SCHEMA {full}",
            f"GRANT USAGE, CREATE ON SCHEMA {full} TO {role}",
        )
        await answer("a superuser, schema absent", URL, absent)
        await answer("a no-create role, no schema=", role_url, None)
        await answer("a no-create role, schema absent", role_url, name("absent2"))
        await answer("a role with no USAGE on a pre-made schema", role_url, bare)
        await answer("a role with USAGE alone on a pre-made schema", role_url, usage)
        await answer("a role with USAGE, CREATE on a pre-made schema", role_url, full)
        await admin(f"CREATE SCHEMA {provisioned}")
        await answer("the leg's role provisions a mount", URL, provisioned)
        await answer("a role with no grant on that provisioned mount", role_url, provisioned)
    finally:
        drops = [
            f"DROP SCHEMA IF EXISTS {s} CASCADE" for s in (absent, bare, usage, full, provisioned, name("absent2"))
        ]
        await admin(*drops, f"DROP OWNED BY {role}", f"DROP ROLE {role}")


if __name__ == "__main__":
    asyncio.run(main())
