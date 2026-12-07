"""The engine's own code on a classified failure, read from the driver's attributes and never from its message.

Every failure vfs classifies from a database engine's error carries
``data["vfs.engine_error"]`` where the driver reports a code: the
profile's ``dialect``, then the SQLSTATE (Postgres) or SQLite's extended
code and its name. A caller routes on it without parsing ``message``.
The classifier itself is ``EngineCore.classify_failure`` in ``core.py``;
this module only reads the code.

    engine_error("sqlite", exc)          # EngineError("sqlite", None, 5, "SQLITE_BUSY")
    engine_error_data(profile, exc)      # {"vfs.engine_error": {"dialect": "sqlite", "code": 5, ...}}
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final, NamedTuple

from vfs.results.kinds import ENGINE_ERROR_KEY
from vfs.storage.backends.database.dialects import StaleSnapshot, driver_origin, retryable_link

if TYPE_CHECKING:
    from vfs.storage.backends.database.dialects import DialectProfile

# The SQLSTATE alphabet (ISO/IEC 9075) and the form of every name CPython's ``sqlite_errorname`` gives.
_SQLSTATE: Final = re.compile(r"[0-9A-Z]{5}")
_SQLITE_NAME: Final = re.compile(r"SQLITE_[0-9A-Z_]+")


# ---------------------------------------------------------------------------
# The record and its reader
# ---------------------------------------------------------------------------


class EngineError(NamedTuple):
    """The code an engine gave for a failure: data, never raised.

    ``dialect`` is the profile's name. ``sqlstate``, ``code`` and ``name``
    are each ``None`` when the driver does not report it. Two failures
    with the same code give equal mappings from :meth:`as_data`, in one
    member order, and the record holds nothing that differs between two
    calls: no statement, bind, path, count or time.
    """

    dialect: str
    sqlstate: str | None
    code: int | None
    name: str | None

    def as_data(self) -> dict[str, str | int]:
        """The members the driver reported, in declared order, as the value of ``vfs.engine_error``."""
        return {member: value for member, value in self._asdict().items() if value is not None}


def engine_error(dialect: str, exc: BaseException) -> EngineError | None:
    """The code on *exc*'s driver error, or ``None`` when the driver reports none.

    Reads ``sqlstate`` or ``pgcode`` for a SQLSTATE, ``sqlite_errorcode``
    for SQLite's extended code and ``sqlite_errorname`` for its name, and
    never ``str(exc)`` or ``exc.args``. A value of the wrong type or
    outside its alphabet is left out, and one of a driver's own subclass
    is kept as the plain ``str`` or ``int``, so no text of the driver's
    reaches the field on any driver. An attribute whose read raises is
    left out too: reading a code never raises.
    """
    origin = driver_origin(exc)
    state = _plain_text(_attribute(origin, "sqlstate")) or _plain_text(_attribute(origin, "pgcode"))
    code = _attribute(origin, "sqlite_errorcode")
    name = _plain_text(_attribute(origin, "sqlite_errorname"))
    record = EngineError(
        dialect,
        state if state is not None and _SQLSTATE.fullmatch(state) else None,
        int.__int__(code) if isinstance(code, int) and not isinstance(code, bool) else None,
        name if name is not None and _SQLITE_NAME.fullmatch(name) else None,
    )
    return None if record.sqlstate is None and record.code is None and record.name is None else record


def engine_error_data(profile: DialectProfile, exc: BaseException) -> dict[str, object] | None:
    """The ``data`` of a failure classified from *exc*: the engine's code under ``vfs.engine_error``, or ``None``.

    A :class:`StaleSnapshot` that outlived the retry is read from the
    first retryable link behind its cause, the code that made the call
    retryable; one a guard raised by itself, or from an error no profile
    retries, carries none. Any other failure is read from its own driver
    error.
    """
    if isinstance(exc, StaleSnapshot):
        cause = exc.__cause__
        link = None if cause is None else retryable_link(profile, cause)
        if link is None:
            return None
        exc = link
    record = engine_error(profile.name, exc)
    return None if record is None else {ENGINE_ERROR_KEY: record.as_data()}


def plain(value: str) -> str:
    """*value* as an exact ``str``: a string a driver or a caller hands in never reaches a record as its subclass.

    The one spelling of that rule, for a driver's code read here and for a caller's string an answer echoes.
    """
    return str.__str__(value) if isinstance(value, str) else value


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _attribute(origin: object, name: str) -> object:
    """*origin*'s attribute *name*, or ``None`` when it has none or its read raises."""
    try:
        return getattr(origin, name, None)
    except Exception:  # a driver's property that raises reports no code; a refusal stays a refusal
        return None


def _plain_text(value: object) -> str | None:
    """*value* as a plain ``str`` when it is a string, a driver's own subclass included, else ``None``."""
    return plain(value) if isinstance(value, str) else None
