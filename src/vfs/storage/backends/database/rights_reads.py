"""The read-only questions a caller asks of the rights tables without writing.

One lists the grants the caller may see. One says whether the caller
holds a level at a path. One answers the highest rung held at each of
many paths in one call. Each resolves the caller's rights on a read
session, and ``rights`` does the judging.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Final, cast

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from vfs.authority import EVERYONE_NAME
from vfs.deadline import Deadline
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool
from vfs.ops import VERB_RUNGS, Needs
from vfs.paths import Path
from vfs.results import Outcome, ResultError, Rungs, refused
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.labels import posture_rows_for_chunks
from vfs.storage.backends.database.rights import grant_refusal, list_grants, posture_chain, rung_at
from vfs.storage.protocol import HOLDS, RUNGS_AT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.ops import Rung
    from vfs.results import Grants
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.rights import Resolution, WriteGate
    from vfs.storage.grants import PostureRows

    GateFor = Callable[[AsyncSession, Authority, Needs], Awaitable[WriteGate | ResultError]]
    ResolveFor = Callable[[AsyncSession, Authority], Awaitable[Resolution | ResultError]]
    RungsSnapshot = tuple[Resolution, PostureRows] | ResultError
    ReadRungs = Callable[[Callable[[AsyncSession], Awaitable[RungsSnapshot]]], Awaitable[RungsSnapshot]]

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


async def rungs_at_paths(
    host: EngineHost,
    run_read: ReadRungs,
    resolve: ResolveFor,
    who: Authority,
    paths: Sequence[Path],
) -> Rungs:
    """Answer the highest rung *who* holds at each distinct path of *paths*, in first-input order.

    Checks storage readiness first for every caller. Once ready, empty
    inputs and the system actor answer without opening a session or
    hopping off the loop. Calls of ``MEASURE_OFFLOAD_ITEMS`` paths or
    more (counted before deduplication) run key planning before the read
    session opens and per-path judgement after it closes, in two hops on
    the offload pool so the connection is held for the reads alone.
    """
    if (refusal := await host.ensure_ready()) is not None:
        return refused(RUNGS_AT, refusal, answer=Rungs)
    if not paths:
        return Rungs(ops=(RUNGS_AT,), rungs={})
    if who.is_system:
        top: Rung = "read_write"
        return Rungs(ops=(RUNGS_AT,), rungs=dict.fromkeys(paths, top))

    offload = len(paths) >= MEASURE_OFFLOAD_ITEMS
    if offload:
        unique, chunks = await call_offloaded(offload_pool(), partial(_plan_keys, paths, host.membership_budget))
    else:
        unique, chunks = _plan_keys(paths, host.membership_budget)

    async def read(session: AsyncSession) -> RungsSnapshot:
        resolution = await resolve(session, who)
        if isinstance(resolution, ResultError):
            return resolution
        postures = await posture_rows_for_chunks(session, host.tables, host.profile, chunks, deadline=Deadline.never())
        assert postures is not None
        return resolution, postures

    try:
        loaded = await run_read(read)
    except (StaleSnapshot, SQLAlchemyError, OSError) as exc:
        return refused(RUNGS_AT, host.classify_failure(exc, context=RUNGS_AT), answer=Rungs)
    if isinstance(loaded, ResultError):
        return refused(RUNGS_AT, loaded, answer=Rungs)
    resolution, postures = loaded
    if offload:
        mapped = await call_offloaded(offload_pool(), partial(_judge_paths, who, resolution, postures, unique))
    else:
        mapped = _judge_paths(who, resolution, postures, unique)
    return Rungs(ops=(RUNGS_AT,), rungs=mapped)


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


# ---------------------------------------------------------------------------
# Pure helpers — run inline below the offload threshold, on the pool at it
# ---------------------------------------------------------------------------


def _plan_keys(paths: Sequence[Path], membership_budget: int) -> tuple[list[Path], list[list[str]]]:
    """Deduplicate *paths* in first-input order and cut their sorted ancestor chain by *membership_budget*."""
    unique = list(dict.fromkeys(paths))
    chunks = posture_chain([str(path) for path in unique], membership_budget, deadline=Deadline.never())
    assert chunks is not None
    return unique, chunks


def _judge_paths(
    who: Authority, resolution: Resolution, postures: PostureRows, paths: Sequence[Path]
) -> dict[Path, Rung]:
    """Judge every distinct path of *paths* against *resolution* and *postures*, preserving input order."""
    return {path: rung_at(who, resolution, postures, path) for path in paths}
