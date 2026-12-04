"""The schema step of first touch, and the refusals first touch names for a schema or a privilege.

On an engine whose profile declares ``creates_schema``, Postgres, a mount
or the kernel's store that names a ``schema`` has that schema made at
first touch when it is absent. The step runs only where the meta table
is absent, after the first pass of the provisioning transaction has
found that and ended, and before the pass that makes the tables: it
tests for the schema, sends nothing when it is present, and otherwise
sends ``CREATE SCHEMA IF NOT EXISTS`` and commits, in a session and
transaction of its own that take no lock. So the schema's catalog row is
held for one statement and a commit, and a rival that makes the same
schema waits for that commit alone, then fails on the catalog's unique
index, which is benign: the schema it wanted is present. The test comes
first because Postgres checks the right to create in the database before
it honours ``IF NOT EXISTS``, so a role that made nothing would be
refused a statement that had nothing to do.

A database role that lacks a privilege first touch needs is answered
``unavailable``, never retryable, since no wait grants a privilege or
makes a schema: ``data["schema"]`` names the schema the tables were
headed for, and ``data["privilege"]`` is ``CREATE`` where the missing
right is to create. Only first touch reads these codes; a verb's own
failure keeps the engine core's classification.

    refusal = await ensure_schema(host.session_factory, host.profile, host.engine.dialect, "vfs_demo")
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import inspect
from sqlalchemy.exc import DBAPIError
from sqlalchemy.schema import CreateSchema

from vfs.results import ErrorKind, ResultError, classified
from vfs.storage.backends.database.dialects import (
    driver_origin,
    is_insufficient_privilege,
    is_missing_schema,
    is_unique_violation,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.engine import Connection, Dialect
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import DialectProfile

# The privilege both refused statements need, the schema's and the tables'.
_CREATE = "CREATE"


class SchemaStep(Enum):
    """A provisioning pass's answer when it found its meta table absent with the step due: it left its transaction."""

    DUE = "due"


# ---------------------------------------------------------------------------
# The step
# ---------------------------------------------------------------------------


def schema_step_due(profile: DialectProfile, dialect: Dialect, schema: str | None) -> bool:
    """Whether first touch on *profile* makes *schema* when it is absent.

    It does for a declaring engine and a named schema whose name, counted
    in bytes, fits *dialect*'s identifier limit. A longer name is never
    made: the engine would make it under a truncated name the tables never
    reach, so first touch meets the name as it would with no step at all.
    """
    return profile.creates_schema and schema is not None and len(schema.encode()) <= dialect.max_identifier_length


async def ensure_schema(
    sessions: Callable[[], AsyncSession], profile: DialectProfile, dialect: Dialect, schema: str | None
) -> ResultError | None:
    """Make *schema* when it is absent, in a transaction of its own; the refusal of a role that may not, else ``None``.

    Opens nothing when the step is not due. Otherwise one session from
    *sessions*, with no execution options and no serialization point,
    tests for the schema and sends nothing more when it is present. An
    absent schema gets one ``CREATE SCHEMA IF NOT EXISTS``, quoted by the
    dialect, and a commit. A rival's schema committed first is a unique
    violation and answers ``None``; a refused privilege answers the
    refusal, and the session's exit rolls the step back, so no schema is
    left. Any other failure propagates to first touch's classifier.
    """
    if schema is None or not schema_step_due(profile, dialect, schema):
        return None
    async with sessions() as session:
        connection = await session.connection()
        if await connection.run_sync(_has_schema, schema):
            return None
        try:
            await connection.execute(CreateSchema(schema, if_not_exists=True))
        except DBAPIError as exc:
            if is_unique_violation(exc):
                return None
            if is_insufficient_privilege(exc):
                return _schema_refusal(exc, schema)
            raise
        await session.commit()
    return None


# ---------------------------------------------------------------------------
# The refusals
# ---------------------------------------------------------------------------


def named_schema(schema: str | None, dialect: Dialect) -> str | None:
    """The schema a refusal names: *schema* as given, else the live dialect's default, else ``None``."""
    return schema if schema is not None else dialect.default_schema_name


def first_touch_refusal(exc: BaseException, schema: str | None) -> ResultError | None:
    """First touch's answer for a refused privilege or a missing schema in *exc*; ``None`` for any other failure.

    The privilege is not guessed: the engine names the denied object in
    its own text, which the detail carries, and ``data`` holds the schema
    alone.
    """
    origin = driver_origin(exc)
    if is_insufficient_privilege(exc):
        where = f" on the schema {schema}" if schema is not None else ""
        detail = f"this database role lacks a privilege first touch needs{where} ({origin})"
        return classified(ErrorKind.unavailable, detail=detail, data=_named(schema))
    if is_missing_schema(exc):
        if schema is not None:
            detail = f"the schema {schema} does not exist ({origin}); create it, or name one that exists"
        else:
            detail = f"no schema on this role's search path exists ({origin}); create one, or name one with schema="
        return classified(ErrorKind.unavailable, detail=detail, data=_named(schema))
    return None


def table_refusal(exc: DBAPIError, schema: str | None) -> ResultError:
    """The refusal of a role that may not create the mount's tables in *schema*, naming it and ``CREATE``."""
    where = f"the schema {schema}" if schema is not None else "its schema"
    origin = driver_origin(exc)
    detail = f"this database role may not create tables in {where} ({origin}); grant it CREATE on that schema"
    data = {"privilege": _CREATE} if schema is None else {"schema": schema, "privilege": _CREATE}
    return classified(ErrorKind.unavailable, detail=detail, data=data)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _has_schema(connection: Connection, schema: str) -> bool:
    return inspect(connection).has_schema(schema)


def _schema_refusal(exc: DBAPIError, schema: str) -> ResultError:
    detail = (
        f"this database role may not create the schema {schema} ({driver_origin(exc)}); "
        "create it once with a role that may, or grant this role CREATE on the database"
    )
    return classified(ErrorKind.unavailable, detail=detail, data={"schema": schema, "privilege": _CREATE})


def _named(schema: str | None) -> dict[str, str] | None:
    """A refusal's data naming *schema*, or ``None`` where no schema is known and no key is written."""
    return None if schema is None else {"schema": schema}
