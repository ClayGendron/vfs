"""What a commit that returned survives on the engine serving a mount, read once from the engine's own setting.

A profile declares its probe (:class:`~vfs.storage.backends.database.dialects.DurabilityProbe`):
SQLite's ``synchronous`` of the mount's own database, since each attached
database has its own, and Postgres's ``synchronous_commit`` as the session
sees it, which folds in the server, database and role settings. The answer is
``full`` when a returned commit survives a crash of the engine's host and
``relaxed`` when such a crash may lose it. Anything else declares nothing:
no probe, an answer in neither set, or a driver error that is a verdict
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
    """Read the engine's commit setting once and judge it by *profile*'s two answer sets; ``None`` declares nothing.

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
            answer = (await conn.exec_driver_sql(probe.statement.format(schema=schema))).scalar_one_or_none()
        except DBAPIError as exc:
            if exc.connection_invalidated or is_retryable(profile, exc):
                raise
            return None
    if answer is None:
        return None
    if str(answer) in probe.full:
        return "full"
    if str(answer) in probe.relaxed:
        return "relaxed"
    return None
