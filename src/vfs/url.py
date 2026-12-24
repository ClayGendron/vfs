"""Construct an :class:`~vfs.base.AsyncVirtualFileSystem` from a SQLAlchemy database URL.

:func:`kernel_from_url` lives in the core install with zero MCP, JWT, or ASGI
dependencies so both CLI maintenance commands (``vfs sh``, ``vfs rebuild``) and
``vfs.mcp`` share one password-safe constructor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError, InvalidRequestError, NoSuchModuleError

from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import EmbeddingProvider, embedder_from_spec
from vfs.storage.backends import DatabaseStorage, PostgresStorage, SQLiteStorage
from vfs.storage.grants import GRANT_LEVELS, Posture

if TYPE_CHECKING:
    from collections.abc import Mapping
    from os import PathLike

    from vfs.storage.protocol import StorageBackend

_INVALID_URL = "invalid database URL"
"""The one message for a URL that cannot name a database; it never quotes the URL, which may hold a password."""


def kernel_from_url(
    url: str | URL,
    *,
    schema: str | None = None,
    embedder: str | EmbeddingProvider | None = None,
    posture: Posture = "read_write",
    authority: Authority | None = None,
    engine_arguments: Mapping[str, Any] | None = None,
    python_image: str | PathLike[str] | None = None,
) -> AsyncVirtualFileSystem:
    """Build the kernel, an :class:`~vfs.base.AsyncVirtualFileSystem`, over the database at *url*.

    Requires explicit async drivers for the two supported engines
    (``sqlite+aiosqlite://...`` and ``postgresql+asyncpg://...`` or
    ``postgresql+psycopg://...``), routing plain SQLite file URLs to
    :class:`~vfs.storage.backends.SQLiteStorage`, in-memory or query-bearing
    SQLite URLs to :class:`~vfs.storage.backends.DatabaseStorage`, PostgreSQL
    URLs to :class:`~vfs.storage.backends.PostgresStorage`, and any other async
    dialect to :class:`~vfs.storage.backends.DatabaseStorage` on the generic
    floor. ``python_image`` is the kernel's own. Never echoes credentials from *url* in error messages or tracebacks.
    """
    parsed = _parse_url(url)

    if not isinstance(posture, str) or posture not in GRANT_LEVELS:
        msg = f"invalid posture {posture!r}; expected one of {sorted(GRANT_LEVELS)}"
        raise ValueError(msg)
    if authority is not None and not isinstance(authority, Authority):
        msg = f"authority must be an Authority or None, not {type(authority).__name__}"
        raise TypeError(msg)

    if embedder is None:
        resolved_embedder: EmbeddingProvider | None = None
    elif isinstance(embedder, str):
        resolved_embedder = embedder_from_spec(embedder)
    elif isinstance(embedder, EmbeddingProvider):
        resolved_embedder = embedder
    else:
        msg = f"embedder must be a spec str, EmbeddingProvider, or None, not {type(embedder).__name__}"
        raise TypeError(msg)

    options: dict[str, Any] = {
        "schema": schema,
        "embedder": resolved_embedder,
        "posture": posture,
        "engine_arguments": engine_arguments,
    }
    try:
        storage = _storage_for(parsed, options)
    except ArgumentError:
        # The URL parsed, but the engine refuses its shape (a SQLite URL with a user, for one).
        raise ValueError(_INVALID_URL) from None
    return AsyncVirtualFileSystem(storage=storage, default_authority=authority, python_image=python_image)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _storage_for(parsed: URL, options: Mapping[str, Any]) -> StorageBackend:
    """The storage for *parsed*, chosen by its backend and driver, built with *options*."""
    backend = parsed.get_backend_name()
    driver = parsed.get_driver_name()
    if backend == "sqlite":
        if driver != "aiosqlite":
            msg = "SQLite URLs require the async driver 'sqlite+aiosqlite://...'"
            raise ValueError(msg)
        database = parsed.database
        if not parsed.query and not parsed.host and not parsed.username and database and database != ":memory:":
            return SQLiteStorage(path=database, **options)
        return DatabaseStorage(url=parsed, **options)
    if backend == "postgresql":
        if driver not in {"asyncpg", "psycopg"}:
            msg = "PostgreSQL URLs require an async driver: 'postgresql+asyncpg://...' or 'postgresql+psycopg://...'"
            raise ValueError(msg)
        try:
            return PostgresStorage(url=parsed, **options)
        except ModuleNotFoundError as exc:
            mod = _top_module(exc)
            if mod in {"asyncpg", "pgvector"}:
                msg = "PostgreSQL URLs need the 'postgres' extra: install vfs-py[postgres]"
                raise ImportError(msg) from None
            if mod == "psycopg":
                msg = "postgresql+psycopg URLs need 'psycopg[binary]' and vfs-py[postgres]"
                raise ImportError(msg) from None
            msg = f"PostgreSQL URL driver {driver!r} is missing dependency {mod!r}"
            raise ImportError(msg) from None
    try:
        return DatabaseStorage(url=parsed, **options)
    except ModuleNotFoundError as exc:
        msg = f"database dialect {backend!r} (driver {driver!r}) is missing dependency {_top_module(exc)!r}"
        raise ImportError(msg) from None
    except (InvalidRequestError, NoSuchModuleError):
        msg = f"unsupported or non-async database dialect {backend!r} (driver {driver!r})"
        raise ValueError(msg) from None


def _top_module(exc: ModuleNotFoundError) -> str:
    """The top-level package a failed import named, or an empty string when it named none."""
    return (exc.name or "").split(".", 1)[0]


def _parse_url(url: str | URL) -> URL:
    if isinstance(url, URL):
        return url
    if not isinstance(url, str) or not url.strip():
        raise ValueError(_INVALID_URL)
    try:
        return make_url(url)
    except (ArgumentError, TypeError, ValueError):
        raise ValueError(_INVALID_URL) from None
