"""What a commit that returned survives on the engine serving a mount, read once from the engine's own settings.

A profile declares its probe (:class:`~vfs.storage.backends.database.dialects.DurabilityProbe`):
SQLite's ``synchronous`` of the mount's own database, since each attached
database has its own, and Postgres's ``synchronous_commit`` as the session
sees it, which folds in the server, database and role settings, beside its
``fsync``, in one statement. The answer is ``full`` when every setting read
waits for the flush and ``relaxed`` when one does not, so a crash may lose a
returned commit. Anything else declares nothing: no probe, a value in
neither set, a row of another length, or a driver error that is a verdict
rather than a transient. An in-memory database is never probed; its caller
skips it, since SQLite answers FULL for a database that keeps nothing.

    durability = await probe_durability(sessions, SQLITE, '"main"')   # "full"
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from sqlalchemy.exc import DBAPIError

from vfs.storage.backends.database.dialects import is_retryable

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import DialectProfile

Durability = Literal["full", "relaxed"]
"""The two values of the ``durability`` trait: a returned commit survives a crash of the host, or may not."""


# ---------------------------------------------------------------------------
# The probe
# ---------------------------------------------------------------------------


async def probe_durability(
    sessions: Callable[[], AsyncSession], profile: DialectProfile, schema: str
) -> Durability | None:
    """Read the engine's commit settings once and judge the row by *profile*'s columns; ``None`` declares nothing.

    *schema* is the quoted schema the mount's tables live in, for a probe
    whose setting is per database. The statement runs on a session of its
    own, outside vfs's begin, as the vector probe's does. A driver error
    that cost the connection, or that the retry policy would restart, is
    not a verdict on the setting and propagates to the caller's retry and
    classifier; any other leaves the trait undeclared and the mount serving.
    """
    probe = profile.durability_probe
    if probe is None:
        return None
    async with sessions() as session:
        conn = await session.connection(execution_options={"vfs_no_begin": True})
        try:
            row = (await conn.exec_driver_sql(probe.statement.format(schema=schema))).first()
        except DBAPIError as exc:
            if exc.connection_invalidated or is_retryable(profile, exc):
                raise
            return None
    if row is None or len(row) != len(probe.columns):
        return None
    answers = [str(value) for value in row]
    if any(answer not in column.full | column.relaxed for answer, column in zip(answers, probe.columns, strict=True)):
        return None
    if any(answer in column.relaxed for answer, column in zip(answers, probe.columns, strict=True)):
        return "relaxed"
    return "full"
