"""The two questions a caller asks of the rights tables without writing.

One lists the grants the caller may see. The other says whether the
caller holds a level at a path. Each resolves the caller's gate on the
read session it is given, and ``rights`` does the judging.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, cast

from sqlalchemy import select

from vfs.authority import EVERYONE_NAME
from vfs.ops import VERB_RUNGS, Needs
from vfs.paths import Path
from vfs.results import Outcome, ResultError, refused
from vfs.storage.backends.database.rights import grant_refusal, list_grants
from vfs.storage.protocol import HOLDS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.ops import Rung
    from vfs.results import Grants
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.rights import WriteGate

    GateFor = Callable[[AsyncSession, Authority, Needs], Awaitable[WriteGate | ResultError]]

_OPEN_POSTURE_LEVELS: Final[tuple[Rung, ...]] = ("add", "contribute", "read_write")

# ---------------------------------------------------------------------------
# The questions
# ---------------------------------------------------------------------------


async def listed_grants(
    session: AsyncSession, host: EngineHost, gate_for: GateFor, who: Authority, path: Path
) -> Grants:
    """Return the grants on ``path`` and its ancestors that ``who`` may see."""
    gate = await gate_for(session, who, VERB_RUNGS["grants"])
    if isinstance(gate, ResultError):
        return refused("grants", gate)
    return await list_grants(session, host.tables, host.profile, host.membership_budget, gate, path=path, authority=who)


async def held(
    session: AsyncSession, host: EngineHost, gate_for: GateFor, who: Authority, path: Path, level: Rung
) -> Outcome:
    """Say whether ``who`` holds ``level`` at ``path``. A failed answer carries the reason, as a refusal would."""
    gate = await gate_for(session, who, Needs(level))
    if isinstance(gate, ResultError):
        return refused(HOLDS, gate)
    refusal = await grant_refusal(
        session, host.tables, host.profile, host.membership_budget, HOLDS, gate, path, None, level, subtree=False
    )
    return Outcome(ops=(HOLDS,), errors=[] if refusal is None else [refusal])


async def open_posture_rows(session: AsyncSession, host: EngineHost) -> list[tuple[Path, Rung]]:
    """Return every stored everyone-posture row that grants writes, in path order."""
    grants = host.tables.grants
    stmt = (
        select(grants.c.path_prefix, grants.c.level)
        .where(grants.c.principal_id == EVERYONE_NAME, grants.c.level.in_(_OPEN_POSTURE_LEVELS))
        .order_by(grants.c.path_prefix)
        .execution_options(yield_per=host.membership_budget)
    )
    return [(Path._brand(row.path_prefix), cast("Rung", row.level)) async for row in await session.stream(stmt)]
