"""A fresh schema per test on the real-engine legs.

vfs's table names are fixed, so a running server isolates two mounts by
schema. Each engine-leg test gets a schema of its own, created before the
backend's first touch and dropped (with every table in it) after. That
keeps the legs reentrant: concurrent runs against one server never tear
each other down.

A name is new to the server the first time a process uses it, and no two
processes share one. A process uses its dropped names again, because vfs
keeps its tables' model by schema name and a new name builds all of it
anew. A name waits for that until its test has ended and closed what it
opened, and a name whose drop failed is never used again. The schemas
are made and dropped on one connection that the process keeps.
``tests/conftest.py`` registers this module as a plugin for its two hooks.

    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await storage.mkdir(path=Path("/docs"))

    with server_schema("VFS_TEST_POSTGRES_URL") as (url, schema):   # a caller that owns its own loop
        ...

    async with absent_schema("VFS_TEST_POSTGRES_URL") as (url, name):   # a name first touch must make
        async with server_role("VFS_TEST_POSTGRES_URL", "GRANT USAGE ON SCHEMA public TO {role}") as role_url:
            ...

A role is shared by the whole server, so each one is made per test with
a fresh name and dropped by the test that made it. Each is granted
``CONNECT`` on the database by name, so a test that withdraws the grant
``PUBLIC`` holds by default refuses only the role it means to. An empty
URL variable reads as unset, as the collection hook reads it.

On Postgres a schema is a schema. Names are lowercase ascii and digits,
except a name :func:`absent_schema` is given a suffix for, which its own
drop quotes.
"""

from __future__ import annotations

import asyncio
import os
import threading
from contextlib import asynccontextmanager, contextmanager
from typing import TYPE_CHECKING, Any, Final
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.storage.backends.postgres import PostgresStorage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator

    from sqlalchemy.engine import URL

    from vfs.storage.backends.database import DatabaseStorage

OWNERS: Final[dict[str, str | None]] = {}
"""The schemas made here and not yet dropped, each with the role that made it and so owns it."""
_FREE: Final[list[str]] = []
"""The names whose schemas are dropped and whose tests have ended, each free to be used again."""
_DROPPED: Final[list[str]] = []
"""The names the running test has dropped: something it left open may still write there until it ends."""
_CONNECTIONS: Final[dict[str, psycopg.Connection]] = {}
"""The connection this process keeps for each server, for the schemas' own statements alone."""
_CONNECTING: Final = threading.Lock()

_SCHEMA_PRESENT = text("SELECT 1 FROM pg_namespace WHERE nspname = :schema")
_TABLES_IN = text("SELECT count(*) FROM pg_tables WHERE schemaname = :schema")


# ---------------------------------------------------------------------------
# Per-test schemas
# ---------------------------------------------------------------------------


# One leg per server engine, each marked so an unset URL deselects it.
ENGINE_LEGS = [
    pytest.param("VFS_TEST_POSTGRES_URL", marks=pytest.mark.postgres, id="postgres"),
]

# Each server driver as a leg of its own, for a case whose outcome rests on what a driver reports.
DRIVER_LEGS = [
    *ENGINE_LEGS,
    pytest.param("VFS_TEST_POSTGRES_PSYCOPG_URL", marks=pytest.mark.postgres_psycopg, id="psycopg"),
]


@asynccontextmanager
async def server_storage(env_var: str, **options: Any) -> AsyncGenerator[PostgresStorage]:
    """A backend on the server named by *env_var*, in a schema of its own.

    Skips when *env_var* is unset. *options* pass through to
    :class:`PostgresStorage`, the one server engine. Teardown closes the
    backend, then drops the schema and everything in it.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    # Off the loop: a drop may wait for a transaction that this loop must still turn to end.
    schema = await asyncio.to_thread(_make, url)
    storage = PostgresStorage(url=url, schema=schema, **options)
    try:
        yield storage
    finally:
        await storage.close()
        await asyncio.to_thread(_drop, url, schema)


@contextmanager
def server_schema(env_var: str) -> Generator[tuple[str, str]]:
    """A schema of its own on the server named by *env_var*, for a caller that owns its loop.

    Skips when *env_var* is unset. Yields the URL and the schema name; the
    caller builds and closes its own backend on whatever loop it runs. The
    schema's statements use no loop, so nothing here binds to the caller's.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    schema = _make(url)
    try:
        yield url, schema
    finally:
        _drop(url, schema)


@asynccontextmanager
async def absent_schema(env_var: str, suffix: str = "") -> AsyncGenerator[tuple[str, str]]:
    """The URL of the server named by *env_var* and a fresh schema name it does not create.

    Skips when *env_var* is unset or empty. The name is ``vfs_t_``, twelve
    hex digits and *suffix*, so the schema a test's first touch makes is
    dropped with everything in it on exit, if it exists.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    schema = f"vfs_t_{uuid4().hex[:12]}{suffix}"
    try:
        yield url, schema
    finally:
        await run_as_owner(url, f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


@asynccontextmanager
async def server_role(env_var: str, *grants: str, connect: bool = True, options: str = "") -> AsyncGenerator[URL]:
    """The URL of a fresh login role on the server named by *env_var*, holding *grants* and nothing else.

    Skips when *env_var* is unset or empty. The role is ``vfs_r_`` and
    twelve hex digits, with a password of its own and *options* added to
    its ``CREATE ROLE``; it is granted ``CONNECT`` on the database unless
    *connect* is false, when it connects only while ``PUBLIC`` may. Each
    grant is run as the leg's own role with ``{role}`` set to the role's
    name. On exit everything the role owns is dropped, then the role. The
    caller closes every storage on the role's URL before it leaves.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    role, password = f"vfs_r_{uuid4().hex[:12]}", uuid4().hex
    made = [f"CREATE ROLE {role} LOGIN PASSWORD '{password}' {options}".rstrip()]
    if connect:
        made.append(f"GRANT CONNECT ON DATABASE {make_url(url).database} TO {role}")
    await run_as_owner(url, *made, *(g.format(role=role) for g in grants))
    try:
        yield make_url(url).set(username=role, password=password)
    finally:
        await run_as_owner(url, f"DROP OWNED BY {role}", f"DROP ROLE {role}")


@asynccontextmanager
async def public_connect_revoked(env_var: str) -> AsyncGenerator[None]:
    """``CONNECT`` on the leg's database withdrawn from ``PUBLIC`` while the block runs, and given back on exit.

    A role made with ``connect=False`` is then refused at connect, and
    every other role :func:`server_role` makes keeps its own grant.
    """
    url = os.environ.get(env_var)
    if not url:
        pytest.skip(f"{env_var} is not set")
    database = make_url(url).database
    await run_as_owner(url, f"REVOKE CONNECT ON DATABASE {database} FROM PUBLIC")
    try:
        yield
    finally:
        await run_as_owner(url, f"GRANT CONNECT ON DATABASE {database} TO PUBLIC")


async def run_as_owner(url: str, *statements: str) -> None:
    """Run *statements* on the server at *url* as the URL's own role, each committed alone, on a short-lived engine."""
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def tables_in(url: str, schema: str) -> int | None:
    """How many tables *schema* holds on the server at *url*, read as the URL's role; ``None`` when it is absent."""
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            if (await conn.execute(_SCHEMA_PRESENT, {"schema": schema})).scalar_one_or_none() is None:
                return None
            return (await conn.execute(_TABLES_IN, {"schema": schema})).scalar_one()
    finally:
        await engine.dispose()


def sibling(env_var: str, storage: DatabaseStorage, **options: Any) -> PostgresStorage:
    """A rival handle on *storage*'s own schema — a second process on the same mount."""
    return PostgresStorage(url=os.environ[env_var], schema=storage._host.tables.entry.schema, **options)


# ---------------------------------------------------------------------------
# What a process keeps from test to test
# ---------------------------------------------------------------------------


def pytest_runtest_logfinish() -> None:
    """Let the names a test dropped be used again, now that its whole teardown has ended."""
    _FREE.extend(_DROPPED)
    _DROPPED.clear()


def pytest_unconfigure() -> None:
    """Close the connections kept for the schemas' statements, at the end of the run."""
    while _CONNECTIONS:
        _CONNECTIONS.popitem()[1].close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _make(url: str) -> str:
    """Make a schema under a name an ended test dropped, else one new to the server, and answer the name."""
    schema = _FREE.pop() if _FREE else f"vfs_t_{uuid4().hex[:12]}"
    _send(url, f"CREATE SCHEMA {schema}")
    OWNERS[schema] = make_url(url).username
    return schema


def _drop(url: str, schema: str) -> None:
    """Drop *schema* with everything in it, and keep its name for a later test only once that has landed."""
    OWNERS.pop(schema, None)
    _send(url, f"DROP SCHEMA {schema} CASCADE")
    _DROPPED.append(schema)


def _send(url: str, statement: str) -> None:
    """Run *statement* on the server at *url*, committed alone, on the connection kept for it."""
    with _CONNECTING:
        kept = _CONNECTIONS.get(url)
        if kept is None or kept.closed:
            plain = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
            kept = _CONNECTIONS[url] = psycopg.connect(plain, autocommit=True)
    kept.execute(statement.encode())
