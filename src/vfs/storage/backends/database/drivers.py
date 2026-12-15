"""What VFS asks of a database driver when it builds an engine from a URL.

``url_of_engine`` reads which dialect a URL names, for a storage that
serves only one. ``merge_engine_arguments`` gives the arguments for one
URL: the ones the application gave, and the ones VFS requires. One driver
needs something. SQLite needs its connections opened as
``ClosingConnection``, whose cursors close themselves when a statement
fails, and an in-memory SQLite database, however it is spelled, needs
to keep its one connection. ``load_sqlite_vec`` loads the vector
extension into each SQLite connection that ``has_sqlite_vec`` finds
without it. No engine may autocommit, and ``refuse_held_pool`` and
``claim_pool`` hold a pool the application gives to one storage. ``record_place_of`` gives the
place a storage on a URL names for the kernel's records, and
``url_of_place`` reads a place's URL for the engine the kernel builds
there.

    create_async_engine(url, **merge_engine_arguments(url, given))

A statement can fail for an ordinary reason. Another writer holds the
database for longer than the wait allows, or ``close()`` stops a running
statement. SQLAlchemy does not close the cursor of a statement that failed,
and the error that reports the failure keeps that cursor alive until Python
next collects garbage. On Python 3.11 a cursor left open this way still
holds its statement inside SQLite, and two things go wrong.

A connection that is closed while the cursor lives is not really closed.
SQLite keeps the database file open, with its log and its index file beside
it, until the cursor is freed.

Freeing the cursor needs the connection it belongs to. When the garbage
collector frees it on the event loop while the connection waits for
another writer, the event loop waits too, for up to the whole wait. Every
call in the process stops for that long, and the writer that holds the
database is slowed with them.

Closing the cursor where the statement fails lets go of the statement at
once, on the thread that ran it, so neither can happen. Python 3.12 and
later let go of it without help, and the close changes nothing there.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import weakref
from collections.abc import Mapping
from contextlib import suppress
from functools import wraps
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool
from sqlalchemy.util import asbool
from sqlalchemy.util.concurrency import await_only

from vfs.storage.backends.database.dialects import SQLITE_VEC_PROBE
from vfs.storage.protocol import RecordPlace

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.engine import URL
    from sqlalchemy.pool import Pool

    from vfs.storage.backends.database.engine import EngineHost

_AUTOCOMMIT = "AUTOCOMMIT"
_ONE_CONNECTION_DIALECT = "sqlite"

RECORD_DIALECTS: Final = ("sqlite", "postgresql")
"""The dialects the kernel keeps its records in."""

_ONE_CONNECTION = "an in-memory database lives in its one connection"

# The driver's own autocommit default, which changes nothing; a Python before 3.12 takes no such argument.
_DRIVER_DEFAULT: Final = getattr(sqlite3, "LEGACY_TRANSACTION_CONTROL", object())

# Each pool a storage was built on, so a second storage on it is refused; a dropped pool leaves.
_CLAIMED: weakref.WeakSet[Pool] = weakref.WeakSet()

# A SQLite URI that names the database in memory, which SQLAlchemy reads as a file.
_MEMORY_URI: Final = "file::memory:"

# Some system Pythons build sqlite3 without extension loading; the hook
# then loads nothing and first touch refuses with the reason.
_EXTENSIONS_LOADABLE = hasattr(sqlite3.Connection, "enable_load_extension")

# The extension's loadable file, located without importing the package
# (its ``__init__`` pulls numpy in when numpy is installed).
_SQLITE_VEC_SPEC = importlib.util.find_spec("sqlite_vec")
SQLITE_VEC_PATH: str | None = (
    str(next(iter(_SQLITE_VEC_SPEC.submodule_search_locations or ()), "") or "") + "/vec0"
    if _SQLITE_VEC_SPEC is not None and _SQLITE_VEC_SPEC.submodule_search_locations
    else None
)

# ---------------------------------------------------------------------------
# Engine URLs and arguments
# ---------------------------------------------------------------------------


def url_of_engine(url: str | URL, *, engine: str, storage: str) -> URL:
    """Return ``url`` parsed, when it names the ``engine`` dialect.

    ``storage`` is the name of the class that serves only that engine.
    A URL of any other dialect raises a ``ValueError`` that names both
    dialects and never the URL, which can hold a password. The check
    reads the URL alone, so it runs before any engine is built.
    """
    address = make_url(url)
    given = address.get_backend_name()
    if given != engine:
        raise ValueError(
            f"{storage} serves the {engine!r} dialect and was given a URL of {given!r}. DatabaseStorage serves any "
            "SQLAlchemy URL, SQLite's and Postgres's on their tuned profiles and any other dialect on the generic "
            "floor, and SQLiteStorage takes a path."
        )
    return address


def merge_engine_arguments(url: str | URL, given: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return the arguments for the engine of ``url``: what the application gave, and what VFS requires.

    An argument VFS has no stake in passes through as it was given: the
    pool's class and size, ``pool_pre_ping``, ``async_creator`` off SQLite
    and the like. VFS requires a few, and puts each in. Where the
    application gives another value for one of them, or one that cannot
    work, a ``ValueError`` names it and says why, because a storage that
    dropped it in silence would corrupt text, leave files open or lose
    its database. ``connect_args`` is merged key by key, and the mapping
    that was given is not changed.

    No engine may autocommit. ``isolation_level`` set to ``AUTOCOMMIT``,
    on the engine or in its ``execution_options``, is refused on every
    dialect: a write is one transaction, and under autocommit each of
    its statements would commit alone. ``creator`` is refused on every
    dialect too: an async engine opens its connections with
    ``async_creator``.

    SQLite needs ``connect_args["factory"]`` to be ``ClosingConnection``,
    and the driver to leave transactions to VFS, so
    ``connect_args["autocommit"]`` is refused, except the driver's own
    default, ``sqlite3.LEGACY_TRANSACTION_CONTROL``, which changes
    nothing. SQLAlchemy passes ``connect_args`` to its own connect call
    only, so ``async_creator``, which opens connections VFS cannot make
    closing ones, is refused.

    A SQLite database in memory lives in its one connection. Whatever its
    spelling, ``file::memory:`` and the ``memdb`` VFS among them, its
    ``poolclass`` is ``StaticPool``, its ``pool_recycle`` is ``-1``,
    which is never, and a ``pool`` made by the application is refused.
    Any other pool, or a recycle, would open a second connection, and
    that is a new database with no table in it.
    """
    merged = dict(given or {})
    for within in (None, "execution_options"):
        # Options that are no mapping hold no isolation level to refuse, and are SQLAlchemy's to refuse.
        options = merged if within is None else merged.get(within)
        if isinstance(options, Mapping) and str(options.get("isolation_level")).upper() == _AUTOCOMMIT:
            raise ValueError(
                f"{_named('isolation_level', within)} must not be {_AUTOCOMMIT!r}, because a write is one "
                "transaction, and under autocommit each statement commits alone and a failed write is left half done"
            )
    _refuse(merged, "creator", "an async engine opens its connections with async_creator; give that instead")
    address = make_url(url)
    if address.get_backend_name() == "sqlite":
        _refuse(merged, "async_creator", "VFS opens each SQLite connection as a ClosingConnection; use connect_args")
        merged["connect_args"] = connect = dict(merged.get("connect_args") or {})
        _require(
            connect, "factory", ClosingConnection, "a cursor whose statement failed is closed at once", "connect_args"
        )
        if connect.get("autocommit", _DRIVER_DEFAULT) != _DRIVER_DEFAULT:
            _refuse(connect, "autocommit", "VFS begins and commits each transaction itself", "connect_args")
        if lives_in_one_connection(address) or _memory_read_as_file(address):
            if "pool" in merged:
                made = "VFS makes its pool, so leave it out"
                raise ValueError(f"{_named('pool')} must not be given, because {_ONE_CONNECTION}; {made}")
            _require(merged, "poolclass", StaticPool, f"{_ONE_CONNECTION}, and another pool opens a second, empty one")
            _require(merged, "pool_recycle", -1, f"{_ONE_CONNECTION}, and a recycled connection is a new, empty one")
    return merged


def refuse_held_pool(pool: Pool) -> None:
    """Raise if another storage holds ``pool``; called before an engine is built on it.

    A pool event put on an engine is put on its pool, so two storages on
    one pool would each run the other's listeners, and one ``close()``
    would dispose the pool the other uses. Building an engine on a pool
    already puts that engine's dialect and listeners on it, so the
    refusal comes first and leaves the holder's pool as it was.
    """
    if pool in _CLAIMED:
        raise ValueError(
            f"{_named('pool')} is held by another storage, and a pool serves one storage; give each its own"
        )


def claim_pool(pool: Pool) -> None:
    """Mark ``pool`` as one storage's, once its engine is built, for as long as the pool lasts.

    A build that raises never reaches the mark, so the pool it was
    given is held by no storage.
    """
    _CLAIMED.add(pool)


def lives_in_one_connection(url: str | URL) -> bool:
    """Whether SQLAlchemy gives ``url`` the pool of one connection, which it gives a SQLite database in memory.

    The dialect decides from the URL alone, so the answer is known
    before any engine is built.
    """
    address = make_url(url)
    if address.get_backend_name() != _ONE_CONNECTION_DIALECT:
        return False
    return address.get_dialect()().get_dialect_pool_class(address) is StaticPool


# ---------------------------------------------------------------------------
# Where the kernel keeps its records
# ---------------------------------------------------------------------------


def record_place_of(url: URL, engine_arguments: Mapping[str, Any] | None, schema: str | None) -> RecordPlace | None:
    """The place a storage on ``url`` names for the kernel's records: its own database, read with no I/O.

    A SQLite file names itself, labelled by its path; Postgres names its
    database and ``schema``, labelled by the schema's name. Both pass on
    ``engine_arguments`` without ``pool``, which belongs to one engine:
    a ``creator`` or ``connect_args`` opens a connection each time it is
    called, so a file only they can open is opened for the records too.
    A database SQLAlchemy gives the pool of one connection names a
    second database in memory. A ``file::memory:`` URI or one through the
    ``memdb`` VFS, which SQLAlchemy reads as a file, and every other
    dialect name none.
    """
    if lives_in_one_connection(url):
        return RecordPlace.in_memory()
    arguments = None if engine_arguments is None else {k: v for k, v in engine_arguments.items() if k != "pool"}
    backend = url.get_backend_name()
    if backend == "sqlite" and not _memory_read_as_file(url):
        return RecordPlace(url=url, label=str(url.database), engine_arguments=arguments)
    if backend == "postgresql":
        label = schema if schema is not None else "the default schema"
        return RecordPlace(url=url, label=label, engine_arguments=arguments, schema=schema)
    return None


def url_of_place(place: RecordPlace) -> URL:
    """Return the URL of ``place`` parsed, when it names a dialect the kernel keeps its records in.

    Any other dialect raises a ``ValueError`` that names it and never the
    URL, which can hold a password. It reads the URL alone, so it runs
    before the kernel builds an engine on the place.
    """
    address = make_url(place.url)
    given = address.get_backend_name()
    if given not in RECORD_DIALECTS:
        raise ValueError(
            f"the kernel keeps its records in SQLite or Postgres, and the root storage's record_place names a URL "
            f"of {given!r}"
        )
    return address


# ---------------------------------------------------------------------------
# SQLite connections whose cursors close on a failure
# ---------------------------------------------------------------------------


def _closing(method: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap ``method`` of a cursor so that the cursor is closed when the method fails."""

    @wraps(method)
    def run(self: sqlite3.Cursor, *arguments: Any) -> Any:
        try:
            return method(self, *arguments)
        except BaseException:
            # The failure of the statement is the one the caller sees, never a failure to close.
            with suppress(sqlite3.Error):
                self.close()
            raise

    return run


class ClosingCursor(sqlite3.Cursor):
    """A cursor that closes itself when its statement fails.

    It covers every method that runs a statement or steps one forward. A
    cursor closed this way refuses further use, as any closed cursor does.
    """

    execute = _closing(sqlite3.Cursor.execute)
    executemany = _closing(sqlite3.Cursor.executemany)
    executescript = _closing(sqlite3.Cursor.executescript)
    fetchone = _closing(sqlite3.Cursor.fetchone)
    fetchmany = _closing(sqlite3.Cursor.fetchmany)
    fetchall = _closing(sqlite3.Cursor.fetchall)


class ClosingConnection(sqlite3.Connection):
    """A connection whose every cursor is a ``ClosingCursor``.

    The three methods that run a statement on the connection itself make
    their cursor through ``cursor``. The standard ones make a plain cursor
    and would leave it open on a failure.
    """

    def cursor(self, factory: Callable[[sqlite3.Connection], Any] | None = None) -> Any:
        """Return a new cursor, a ``ClosingCursor`` unless ``factory`` names another class."""
        return super().cursor(ClosingCursor if factory is None else factory)

    def execute(self, *arguments: Any) -> Any:
        """Run one statement on a new cursor and return that cursor."""
        return self.cursor().execute(*arguments)

    def executemany(self, *arguments: Any) -> Any:
        """Run one statement once for each row of parameters on a new cursor and return that cursor."""
        return self.cursor().executemany(*arguments)

    def executescript(self, *arguments: Any) -> Any:
        """Run a script of statements on a new cursor and return that cursor."""
        return self.cursor().executescript(*arguments)


# ---------------------------------------------------------------------------
# The vector extension SQLite connections load
# ---------------------------------------------------------------------------


def load_sqlite_vec(dbapi_connection: Any) -> None:
    """Load the sqlite-vec extension into one DBAPI connection.

    The async adapter wraps an ``aiosqlite`` connection whose worker
    thread owns the real ``sqlite3`` handle, so the load is issued as
    that connection's own coroutines, awaited from the pool event's
    greenlet — the adapter's own pattern for ``create_function``. An
    interpreter without extension loading is left as it is; first touch
    probes and refuses with the reason.
    """
    inner = getattr(dbapi_connection, "_connection", None)
    if not _EXTENSIONS_LOADABLE or inner is None or SQLITE_VEC_PATH is None:
        return
    await_only(inner.enable_load_extension(True))
    try:
        await_only(inner.load_extension(SQLITE_VEC_PATH))
    finally:
        await_only(inner.enable_load_extension(False))


def has_sqlite_vec(cursor: Any) -> bool:
    """Whether one SQLite connection already answers the extension's version function, so it needs no load."""
    try:
        cursor.execute(SQLITE_VEC_PROBE)
    except sqlite3.OperationalError:
        return False
    cursor.fetchall()
    return True


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _require(arguments: dict[str, Any], key: str, value: object, reason: str, within: str | None = None) -> None:
    """Put ``value`` at ``key`` of ``arguments``, or raise if the application gave it another value."""
    if arguments.setdefault(key, value) != value:
        raise ValueError(f"{_named(key, within)} must be {value!r}, because {reason}; VFS sets it, so leave it out")


def _refuse(arguments: Mapping[str, Any], key: str, reason: str, within: str | None = None) -> None:
    """Raise if the application gave ``key`` in ``arguments``, which VFS cannot honour."""
    if key in arguments:
        raise ValueError(f"{_named(key, within)} must not be given, because {reason}")


def _memory_read_as_file(url: URL) -> bool:
    """Whether ``url`` is a SQLite URI naming a database in memory, which SQLAlchemy opens as a file.

    Two URIs do: ``file::memory:``, and any file opened through the
    ``memdb`` VFS.
    """
    in_memory = str(url.database or "").startswith(_MEMORY_URI) or url.query.get("vfs") == "memdb"
    return asbool(url.query.get("uri", False)) and in_memory


def _named(key: str, within: str | None = None) -> str:
    """How an error names one engine argument, as the application wrote it."""
    return f"engine_arguments[{within!r}][{key!r}]" if within else f"engine_arguments[{key!r}]"


def declared_traits(host: EngineHost, *, keeps_replays: bool) -> Mapping[str, str]:
    """Operating-quality traits declared by a ``DatabaseStorage`` on *host*."""
    declared = {
        "version_encoding": "per_entry64",
        "arbitration": host.profile.arbitration,
        "grep_tier": "indexed",
        "grep_staleness": "overlay",
        "search_signals": "hybrid" if host.embedder is not None else "lexical",
        "search_staleness": "overlay",
        "listing_cursor": "keyset",
        "vid": "entry_version",
        "read_check": "content_hash",
        "read_range": "engine" if host.profile.body_slice is not None else None,
        "versions": "kept",
        "read_version": "verified",
        "durability": host.durability,
        "atomic_unit": "call" if host.tuned else None,
        "replay": "keyed" if keeps_replays else None,
        "transfer_replace": "undoable",
        "session_changes": "recorded",
    }
    return {key: value for key, value in declared.items() if value is not None}
