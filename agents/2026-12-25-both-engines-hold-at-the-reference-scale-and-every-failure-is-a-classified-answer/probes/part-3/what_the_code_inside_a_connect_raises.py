"""What leaves a connect when a setting is refused, when the application's code inside it fails, and by whose frame.

    timeout 300 uv run python what_the_code_inside_a_connect_raises.py

For each case it prints the class, the SQLSTATE, the package whose frame raised it (the innermost frame of the
traceback) and the kind decision 2 gives by the rule under test. It makes no table and changes no row.
"""

from __future__ import annotations

import asyncio
import json
import ssl

import asyncpg
import psycopg
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.util.concurrency import greenlet_spawn

from vfs.storage.backends.database.dialects import sqlstate_attribute

URL = make_url("postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")
PSYCOPG = URL.set(drivername="postgresql+psycopg")
SETTING = {"22", "42", "0A"}


def raised_in(exc: BaseException) -> str:
    """The top-level package of the frame that raised *exc*."""
    trace = exc.__traceback__
    while trace.tb_next is not None:
        trace = trace.tb_next
    return str(trace.tb_frame.f_globals.get("__name__", "")).partition(".")[0]


def kind(engine, exc: BaseException) -> str:
    state = sqlstate_attribute(exc)
    if state is not None:
        refused = state[:2] == "28" or state == "3D000" or state[:2] in SETTING
        return "deployment" if refused else "backend_unavailable, retryable"
    if isinstance(exc, ssl.SSLCertVerificationError):
        return "deployment"
    argument = isinstance(exc, (ValueError, TypeError, engine.dialect.loaded_dbapi.ProgrammingError))
    return "deployment" if argument and raised_in(exc) in {"sqlalchemy", engine.dialect.driver} else "backend_unavailable, retryable"


async def shown(what: str, url=URL, listen=None, **arguments) -> None:
    engine = create_async_engine(url, **arguments)
    if listen is not None:
        event.listen(engine.sync_engine, *listen)
    try:
        await greenlet_spawn(lambda: engine.sync_engine.raw_connection().close())
        said = "connected"
    except Exception as exc:
        said = (
            f"{type(exc).__module__}.{type(exc).__name__}, code {sqlstate_attribute(exc)}, "
            f"raised in {raised_in(exc)}: {kind(engine, exc)}"
        )
    print(f"{engine.dialect.driver:8} {what}: {said}")
    await engine.dispose()


def page() -> str:
    return json.loads("<html>503</html>")["token"]


def null() -> str:
    return json.loads("null")["token"]


async def coroutine_page() -> str:
    return page()


def hook(_dialect, _record, _cargs, cparams) -> None:
    cparams["password"] = page()


def connected(_connection, _record) -> None:
    null()


async def main() -> None:
    print("-- settings and arguments")
    await shown("a setting with an unknown name", connect_args={"server_settings": {"nonsense": "1"}})
    await shown("a setting with a wrong value", connect_args={"server_settings": {"statement_timeout": "soon"}})
    await shown("a setting with an unknown name", PSYCOPG, connect_args={"options": "-c nonsense=1"})
    await shown("a setting with a wrong value", PSYCOPG, connect_args={"options": "-c statement_timeout=soon"})
    await shown("an argument the driver does not know", connect_args={"nonsense": 1})
    await shown("an argument the driver does not know", PSYCOPG, connect_args={"nonsense": 1})
    await shown("a value the driver refuses", URL.update_query_dict({"ssl": "sideways"}))
    await shown("a value of the wrong type", connect_args={"timeout": "soon"})
    await shown("a value the driver refuses", PSYCOPG.update_query_dict({"sslmode": "sideways"}))
    await shown("a certificate no authority signed", connect_args={"ssl": ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)})
    print("-- the application's own code")
    await shown("a password function gets an error page", connect_args={"password": page})
    await shown("an async password function gets an error page", connect_args={"password": coroutine_page})
    await shown("a password function gets null", connect_args={"password": null})
    await shown("a password function returns None", connect_args={"password": lambda: None})
    await shown("a password function returns a number", connect_args={"password": lambda: 7})
    await shown("a do_connect hook gets an error page", listen=("do_connect", hook))
    await shown("a do_connect hook gets an error page", PSYCOPG, listen=("do_connect", hook))
    await shown("a connect listener raises a TypeError", listen=("connect", connected))

    async def creator(*_args, **_kwargs):
        return await asyncpg.connect(host="localhost", port=15416, user="vfs", database="vfs", password=page())

    async def psycopg_creator(*_args, **_kwargs):
        return await psycopg.AsyncConnection.connect(password=null())

    await shown("an async_creator gets an error page", async_creator=creator)
    await shown("an async_creator gets null", PSYCOPG, async_creator=psycopg_creator)


asyncio.run(main())
