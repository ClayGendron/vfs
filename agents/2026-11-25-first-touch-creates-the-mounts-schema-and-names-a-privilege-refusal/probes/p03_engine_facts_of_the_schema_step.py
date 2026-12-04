"""The engine facts the schema step rests on, re-run on this server and this SQLAlchemy.

The privilege check before IF NOT EXISTS, has_schema for a least-privilege role, the rollback of a CREATE SCHEMA,
default_schema_name with no schema on the search path, the compiled CreateSchema, and SQLite's default schema.
Names are vfs_p_<hex>, dropped on exit.

    uv run python agents/<work dir>/probes/p03_engine_facts_of_the_schema_step.py
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import sqlalchemy
from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import CreateSchema

URL = os.environ.get("VFS_PROBE_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_schema")
TAG = uuid4().hex[:8]


def name(part: str) -> str:
    return f"vfs_p_{TAG}_{part}"


def sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


async def admin(*statements: str) -> None:
    engine = create_async_engine(URL)
    try:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def main() -> None:
    print("sqlalchemy", sqlalchemy.__version__)
    role = name("role")
    pre, granted, rolled = name("pre"), name("granted"), name("rolled")
    role_url = make_url(URL).set(username=role, password="pw")
    await admin(
        f"CREATE ROLE {role} LOGIN PASSWORD 'pw'",
        f"CREATE SCHEMA {pre}",
        f"CREATE SCHEMA {granted}",
        f"GRANT USAGE, CREATE ON SCHEMA {granted} TO {role}",
    )
    try:
        engine = create_async_engine(role_url)
        try:
            async with engine.connect() as conn:
                print("server", (await conn.execute(text("SHOW server_version"))).scalar_one())
                try:
                    await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {pre}"))
                    print("no-create role, IF NOT EXISTS on a present schema: sent nothing")
                except DBAPIError as exc:
                    print("no-create role, IF NOT EXISTS on a present schema:", sqlstate(exc), exc.orig)
                await conn.rollback()
                present = await conn.run_sync(lambda c: inspect(c).has_schema(granted))
                await conn.execute(text(f"CREATE TABLE {granted}.t (id int)"))
                await conn.commit()
                print("least-privilege role: has_schema", present, "and CREATE TABLE served")
                print("dialect default_schema_name for this role", conn.dialect.default_schema_name)
        finally:
            await engine.dispose()
        engine = create_async_engine(URL)
        try:
            async with engine.connect() as conn:
                await conn.execute(text(f"CREATE SCHEMA {rolled}"))
                await conn.rollback()
                print(
                    "a rolled-back CREATE SCHEMA leaves it:",
                    await conn.run_sync(lambda c: inspect(c).has_schema(rolled)),
                )
        finally:
            await engine.dispose()
        nowhere = create_async_engine(URL, connect_args={"server_settings": {"search_path": name("nowhere")}})
        try:
            async with nowhere.connect() as conn:
                print("default_schema_name with no schema on the search path:", conn.dialect.default_schema_name)
                try:
                    await conn.execute(text("CREATE TABLE t_unqualified (id int)"))
                except DBAPIError as exc:
                    print("unqualified CREATE TABLE there:", sqlstate(exc), exc.orig)
                await conn.rollback()
        finally:
            await nowhere.dispose()
        for schema in ("vfs_demo", "Mixed Case", 'a"b'):
            print("compiled:", str(CreateSchema(schema, if_not_exists=True).compile(dialect=postgresql.dialect())))
        lite = create_async_engine("sqlite+aiosqlite://")
        try:
            async with lite.connect() as conn:
                print("sqlite default_schema_name:", conn.dialect.default_schema_name)
                print("sqlite supports_schemas:", conn.dialect.supports_schemas)
        finally:
            await lite.dispose()
    finally:
        await admin(
            *(f"DROP SCHEMA IF EXISTS {s} CASCADE" for s in (pre, granted, rolled)),
            f"DROP OWNED BY {role}",
            f"DROP ROLE {role}",
        )


if __name__ == "__main__":
    asyncio.run(main())
