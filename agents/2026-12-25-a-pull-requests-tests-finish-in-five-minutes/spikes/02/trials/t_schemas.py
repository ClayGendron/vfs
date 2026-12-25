"""Trial: a schema's name is used again once dropped, and one kept connection makes and drops every schema."""

from __future__ import annotations

import asyncio
import os
from typing import Any
from uuid import uuid4

import psycopg
import tests.support.server_schemas as schemas
from sqlalchemy.engine import make_url

_FREE: list[str] = []
LIVE: set[str] = set()
"""The schemas made here and not dropped: ``t_replay`` sends its script to these alone."""
_HELD: dict[str, psycopg.Connection] = {}


class _Name:
    """Stands for ``uuid4()`` in ``server_schemas``: twelve digits of a schema dropped before, or new ones."""

    def __call__(self) -> Any:
        return _Hex(_FREE.pop() if _FREE else uuid4().hex)


class _Hex:
    def __init__(self, value: str) -> None:
        self.hex = value


def _connection(url: str) -> psycopg.Connection:
    held = _HELD.get(url)
    if held is None or held.closed or held.broken:
        plain = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
        held = _HELD[url] = psycopg.connect(plain, autocommit=True)
    return held


async def _sent(url: str, statement: str) -> None:
    """Off the loop: a drop waits for any transaction the test's own loop still holds, so it must keep turning."""
    await asyncio.to_thread(lambda: _connection(url).execute(statement))


async def _apply(url: str, schema: str, *, create: bool) -> None:
    if create:
        await _sent(url, f"CREATE SCHEMA {schema}")
        LIVE.add(schema)
    else:
        LIVE.discard(schema)
        await _sent(url, f"DROP SCHEMA {schema} CASCADE")
        if os.environ.get("T_NAMES", "1") == "1":
            _FREE.append(schema.removeprefix("vfs_t_"))


schemas._apply = _apply


def pytest_configure() -> None:
    # server_role and absent_schema draw names too, and never give one back: only a fresh one is right there.
    if os.environ.get("T_NAMES", "1") == "1":
        schemas.uuid4 = _pick


def _pick() -> Any:
    import sys

    caller = sys._getframe(1).f_code.co_name
    return _Name()() if caller in ("server_storage", "server_schema") else uuid4()


def pytest_unconfigure() -> None:
    for held in _HELD.values():
        held.close()
