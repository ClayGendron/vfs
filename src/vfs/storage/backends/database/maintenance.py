"""The index maintenance pipeline and the index lease.

The phases the full pass and the incremental pass run and the lease one
pass of either holds at a time, written as functions over a
:class:`MaintenanceContext` that the backend builds per pass and that
names the running verb.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from functools import partial
from time import time
from typing import TYPE_CHECKING, Any, Final, Literal, Protocol, TypeVar, cast

from sqlalchemy import or_, select, update
from ulid import ULID

from vfs.batching import byte_chunked
from vfs.grammar import GrammarPool
from vfs.offload import call_offloaded, offload_pool
from vfs.paths import Path
from vfs.rendering.seam import failure
from vfs.results import A, ErrorKind, Maintenance, ResultError, RetentionReport, Severity, classified, refused
from vfs.storage.backends.database.descent import outside_tmp
from vfs.storage.backends.database.dialects import BLOB_PAGE_BYTES, chunked
from vfs.storage.backends.database.edges import EdgeRebuildState, collect_edge_drift, repair_edge_drift
from vfs.storage.backends.database.embed import (
    EMBED_PAGE_ROWS,
    EmbedReport,
    EmbedRow,
    cached_vectors,
    clear_embeddings,
    count_refused,
    count_unembedded,
    embed_page,
    pass_unembedded,
    read_identity,
    refusal_key,
    refused_paths,
    select_pass_page,
    select_unembedded,
    write_vectors,
)
from vfs.storage.backends.database.flags import FlagRebuildState, collect_flag_drift, repair_flag_drift
from vfs.storage.backends.database.fresh import derive, walk_fresh
from vfs.storage.backends.database.indexing import (
    ChunkCursor,
    DeltaState,
    RebuildState,
    build_delta,
    build_epoch,
    chunk_dirty,
    ordinary_stamps,
    plain_stamps,
    publish_delta,
    publish_epoch,
    reclaim_built_epoch,
    reclaim_epochs,
    refresh_refusal,
    stale_generation,
)
from vfs.storage.backends.database.render import (
    RENDER_PAGE_ROWS,
    Rendered,
    RenderReport,
    cached_renderings,
    count_unrendered,
    fresh_text,
    land_renderings,
    load_blobs,
    render_rows,
    row_size,
    select_render_dirty,
)
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.segments import SegmentRebuildState, collect_segment_drift, repair_segment_drift
from vfs.storage.backends.database.signals import (
    collect_graph,
    compute_signal,
    publish_signal,
    sweep_undeclared_signals,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable

    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.rendering.registry import RendererRegistry
    from vfs.rendering.seam import RenderLimits
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.embed import PassRows, RefusalKey
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.fresh import Derived
    from vfs.storage.ranking import Ranker

T = TypeVar("T")

# Lease staleness horizon and beat interval: the beat task pulses every
# interval, so the TTL tolerates four missed beats plus clock skew.
INDEX_LEASE_TTL_MS: Final = 5 * 60 * 1000
INDEX_LEASE_HEARTBEAT_SECONDS: Final = 60.0

# The seconds the chunk pass leaves SQLite's writer free after a slice whose parses outlasted their second: a
# writer that waits asks again at most 100 ms apart, and a pass that goes straight on takes the writer back first.
WRITER_TURN: Final = 0.15

# The lease-lost verdict's machine-readable mark on its ``ResultError``.
LEASE_LOST_DATA: Final = {"index_lease": "lost"}


class _Runner(Protocol):
    async def __call__(self, op: str, fn: Callable[[AsyncSession], Awaitable[A]], answer: type[A], /) -> A: ...


class _RowsRunner(Protocol):
    async def __call__(self, op: str, fn: Callable[[AsyncSession], Awaitable[T]], /) -> T: ...


@dataclass(frozen=True)
class MaintenanceContext:
    """The backend as the pipeline reads it: the host, the render and rank settings, the four runners, the verb.

    ``ranker`` is a getter, not a value: the signal phase calls it when
    it starts, so a ranker set while a pass runs is the one that phase reads.
    ``verb`` names the running pass in the shared phases' runner labels and seams.
    The three runners that answer an envelope are handed its type, here always
    :class:`~vfs.results.Maintenance`, and build a failure of their own as it.
    """

    host: EngineHost
    renderers: RendererRegistry
    render_limits: RenderLimits
    ranker: Callable[[], Ranker]
    embed_concurrency: int
    embed_timeout: float
    execute: _Runner
    execute_maintenance: _Runner
    execute_leased: _Runner
    rows: _RowsRunner
    verb: Literal["rebuild", "refresh"]
    run_retention: (
        Callable[[asyncio.Event, str], Awaitable[tuple[RetentionReport | None, list[ResultError]]]] | None
    ) = None


# ---------------------------------------------------------------------------
# The verb
# ---------------------------------------------------------------------------


async def rebuild(context: MaintenanceContext) -> Maintenance:
    """The full pass over *context*: claim the lease, run the phases, fill the vectors, run retention, release.

    The answer holds what the render step did as ``rendering``, what the
    embed step did as ``embedding``, and what the sliced trash retention
    pass removed as ``retention``, each ``None`` when the step did not
    run or touch anything. After its publish the pass walks the fresh rows
    once, in short transactions, and leaves those of live files that still
    await the index, a file no index takes among them.
    """
    tables = context.host.tables
    token = str(ULID())
    claim = partial(claim_index_lease, tables=tables, token=token)
    claimed = await context.execute_maintenance("rebuild", claim, Maintenance)
    if not claimed.success:
        return claimed
    async with _held_index_lease(context, tables, token) as lost:
        result = await _embedded(context, tables, lost, token, await _rebuild_phases(context, tables, lost, token))
        if not result.success or context.run_retention is None:
            return result
        if lost.is_set():
            return Maintenance(
                ops=result.ops,
                errors=[*result.errors, *lease_lost_result().errors],
                rendering=result.rendering,
                embedding=result.embedding,
            )
        report, notes = await context.run_retention(lost, token)
        return Maintenance(
            ops=result.ops,
            errors=[*result.errors, *notes],
            rendering=result.rendering,
            embedding=result.embedding,
            retention=report,
        )


async def refresh(context: MaintenanceContext) -> Maintenance:
    """The incremental pass over *context*: what writes changed since the last pass, indexed into a delta.

    It claims the lease the full pass holds, then refuses before any phase
    writes, each record naming ``rebuild``, when no index is published yet
    or the published one was built under other index options. Then the
    render step over the bytes rows a write changed, the chunk pass over the
    rows not yet chunked, the delta build of the dirty entries no live
    segment holds, its publish under the base and the lease holder, and the
    vectors. The publish deletes the fresh rows of the entries it marks, by
    key, and no other fresh row is visited: one whose file was deleted
    waits for the next rebuild. Cost, O(dirty): every read that finds its
    work seeks an index over live rows, so a pass costs what was written
    since the last one, never the corpus; a new renderer, link or chunk generation is the next
    rebuild's work. No segment, edge, flag or signal pass runs. Every answer
    is under ``ops=("refresh",)``.
    """
    tables = context.host.tables
    token = str(ULID())
    claim = partial(claim_index_lease, tables=tables, token=token)
    claimed = await context.execute_maintenance("refresh", claim, Maintenance)
    if not claimed.success:
        return _as_refresh(claimed)
    async with _held_index_lease(context, tables, token) as lost:
        refusal = await context.rows("refresh", partial(refresh_refusal, tables=tables))
        if refusal is not None:
            return refused("refresh", refusal)
        cursor = ChunkCursor()
        result = await _refresh_phases(context, tables, lost, token, cursor)
        return _as_refresh(await _embedded(context, tables, lost, token, result, cursor.resplit))


# ---------------------------------------------------------------------------
# The index lease
# ---------------------------------------------------------------------------


async def claim_index_lease(session: AsyncSession, tables: VFSTables, token: str) -> Maintenance:
    """Claim the index lease for *token*, or refuse naming the live run.

    One guarded UPDATE: the lease is free when the holder is NULL or the
    heartbeat is older than the TTL, so a crashed run frees itself by
    silence — there is no cleanup state. A zero-row claim means a rival
    is running; the refusal is the "rebuild in progress" signal, loud
    and retryable, carrying the running lease's heartbeat age.
    """
    lease = tables.index_state
    now = _now_ms()
    free = or_(lease.c.lease_holder.is_(None), lease.c.lease_heartbeat < now - INDEX_LEASE_TTL_MS)
    claim = update(lease).where(lease.c.id == 1, free).values(lease_holder=token, lease_heartbeat=now)
    if cast("CursorResult[Any]", await session.execute(claim)).rowcount == 1:
        return Maintenance(ops=("rebuild",))
    held = (await session.execute(select(lease.c.lease_heartbeat).where(lease.c.id == 1))).scalar_one_or_none()
    age = max(0, now - held) // 1000 if held is not None else 0
    detail = f"an index run is already running (lease heartbeat {age}s ago); retry after it finishes"
    return refused("rebuild", classified(ErrorKind.conflict, retryable=True, detail=detail))


async def heartbeat_index_lease(session: AsyncSession, tables: VFSTables, token: str) -> Maintenance:
    """Refresh *token*'s heartbeat; a miss means the lease was taken.

    A zero-row refresh means the lease expired mid-run and a rival
    claimed through. The beat task flags it and the run stops at the
    next phase boundary — the rival is rebuilding everything this run
    would have published — and every commit the index rests on ends
    with this same statement (:func:`lease_fenced`), so none lands.
    """
    lease = tables.index_state
    beat = update(lease).where(lease.c.id == 1, lease.c.lease_holder == token).values(lease_heartbeat=_now_ms())
    if cast("CursorResult[Any]", await session.execute(beat)).rowcount == 1:
        return Maintenance(ops=("rebuild",))
    return lease_lost_result()


def lease_fenced(
    tables: VFSTables, token: str, fn: Callable[[AsyncSession], Awaitable[Maintenance]]
) -> Callable[[AsyncSession], Awaitable[Maintenance]]:
    """*fn*, then the lease's heartbeat as the same transaction's last statement.

    A run whose lease was taken commits nothing: the zero-row heartbeat
    answers the lease-lost verdict, carrying *fn*'s own records, and the
    runner rolls the whole transaction back. Once the heartbeat has run,
    a rival's claim waits on the index-state row until this transaction ends.
    """

    async def fenced(session: AsyncSession) -> Maintenance:
        result = await fn(session)
        if not result.success:
            return result
        held = await heartbeat_index_lease(session, tables, token)
        return result if held.success else with_notes(held, list(result.errors))

    return fenced


def lease_lost_result() -> Maintenance:
    """The one spelling of "a rival claimed through": conflict, retryable,
    marked in ``data`` so the beat task can tell it from a transport
    conflict (a writer stalled behind the build's own lock, on SQLite)."""
    detail = "the index lease expired mid-run and was claimed by a rival; this run stopped"
    error = classified(ErrorKind.conflict, retryable=True, detail=detail, data=LEASE_LOST_DATA)
    return refused("rebuild", error)


def with_notes(result: Maintenance, notes: list[ResultError]) -> Maintenance:
    """*result* carrying *notes* — an earlier phase's advisory records — ahead of its own."""
    if not notes:
        return result
    return Maintenance(ops=result.ops, errors=[*notes, *result.errors])


def lease_lost(result: Maintenance) -> bool:
    """Whether *result* is the lease-lost verdict itself, not another conflict."""
    return any(error.data == LEASE_LOST_DATA for error in result.errors)


async def release_index_lease(session: AsyncSession, tables: VFSTables, token: str) -> Maintenance:
    """Release *token*'s lease, best-effort; a taken lease is left alone.

    The TTL, not this release, is the liveness guarantee — a release
    that never runs (crash, transport loss) costs one TTL of refused
    rivals and nothing else.
    """
    lease = tables.index_state
    drop = update(lease).where(lease.c.id == 1, lease.c.lease_holder == token)
    await session.execute(drop.values(lease_holder=None, lease_heartbeat=None))
    return Maintenance(ops=("rebuild",))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _held_index_lease(
    context: MaintenanceContext, tables: VFSTables, token: str
) -> AsyncGenerator[asyncio.Event]:
    """Hold a claimed lease: beat underneath, then cancel and release.

    The beat task is cancelled and awaited *before* the best-effort
    release, so a stray beat can never resurrect a released lease.
    The yielded event is set when a beat proves the lease taken.
    """
    lost = asyncio.Event()
    beat = asyncio.create_task(_beat_index_lease(context, tables, token, lost))
    try:
        yield lost
    finally:
        beat.cancel()
        with suppress(asyncio.CancelledError):
            await beat
        release = partial(release_index_lease, tables=tables, token=token)
        await context.execute_maintenance(context.verb, release, Maintenance)


async def _beat_index_lease(context: MaintenanceContext, tables: VFSTables, token: str, lost: asyncio.Event) -> None:
    """Pulse the lease heartbeat until cancelled or proven taken.

    A transient beat failure is not a lost lease — the TTL absorbs
    missed pulses, including a beat that never reaches its UPDATE
    because the build phase holds SQLite's write lock for longer
    than the beat's retries (that exhaustion is a ``conflict`` too);
    only the zero-row refresh, the marked lease-lost verdict, means
    a rival claimed through, and then the run must stop.
    """
    while True:
        await asyncio.sleep(INDEX_LEASE_HEARTBEAT_SECONDS)
        beat = await context.execute_maintenance(
            context.verb, lambda session: heartbeat_index_lease(session, tables, token), Maintenance
        )
        if lease_lost(beat):
            lost.set()
            return


async def _rebuild_phases(
    context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event, token: str
) -> Maintenance:
    """The lease-held phases: the renderings, the gram epochs, then the re-convergence passes.

    The render stage runs first so the chunk pass splits the text it
    wrote in the same run; its counts are the answer's ``rendering``
    report, with a warning when bytes rows remain pending. The
    segment pass rebuilds the path-segment postings and the edge
    pass re-converges the fs mirror to ``parent_id`` — each wholesale
    in effect, guarded delta in application: a plain read diffs the
    table against the recomputed truth, and only found drift opens a
    writer transaction, applied under per-row guards. Their warnings
    (drift is a maintenance bug surfacing) ride on the verb's final
    answer. The flag pass has the same shape and repairs the
    directories a store wrote before a directory was created encoded;
    it is the store predating a rule, not a bug, so it is reported
    once, as a count, never retryable.
    """
    rendered, report = await _render_step(context, tables, lost, token)
    if rendered is not None:
        return rendered
    result = await _gram_phases(context, tables, lost, token)
    if not result.success:
        return result
    if (stopped := await _walk_fresh_rows(context, tables, lost)) is not None:
        return stopped
    warnings: list[ResultError] = []
    if report.unrendered:
        warnings.append(
            classified(
                ErrorKind.unavailable,
                severity=Severity.warning,
                detail=f"{report.unrendered} binaries are still pending a rendering; run rebuild again",
                retryable=True,
                data=report.counts(),
            )
        )
    segment_state = SegmentRebuildState()
    outcome = await _reconverge(
        context,
        lost,
        lambda session: collect_segment_drift(session, tables, segment_state),
        lambda session: repair_segment_drift(
            session, tables, context.host.profile, context.host.membership_budget, segment_state
        ),
        lambda: segment_state.clean,
    )
    if not isinstance(outcome, list):
        return outcome
    warnings.extend(outcome)
    edge_state = EdgeRebuildState()
    outcome = await _reconverge(
        context,
        lost,
        lambda session: collect_edge_drift(session, tables, edge_state),
        lambda session: repair_edge_drift(
            session, tables, context.host.profile, context.host.membership_budget, edge_state
        ),
        lambda: edge_state.clean,
    )
    if not isinstance(outcome, list):
        return outcome
    warnings.extend(outcome)
    flag_state = FlagRebuildState()
    outcome = await _reconverge(
        context,
        lost,
        lambda session: collect_flag_drift(session, tables, flag_state),
        lambda session: repair_flag_drift(
            session, tables, context.host.profile, context.host.membership_budget, flag_state
        ),
        lambda: flag_state.clean,
    )
    if not isinstance(outcome, list):
        return outcome
    if flag_state.repaired:
        predated = "predated the rule that a directory never awaits the gram index"
        warnings.append(
            classified(
                ErrorKind.internal,
                severity=Severity.warning,
                detail=f"{flag_state.repaired} directories {predated}; repaired",
                retryable=False,
                data={"directories": flag_state.repaired},
            )
        )
    failing = await _signal_phase(context, tables, lost)
    if failing is not None:
        return failing
    if not warnings and not report.touched:
        return result
    rendering = report.rendering() if report.touched else None
    return Maintenance(ops=result.ops, errors=[*result.errors, *warnings], rendering=rendering)


async def _render_step(
    context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event, token: str, *, regenerate: bool = True
) -> tuple[Maintenance | None, RenderReport]:
    """Render every dirty bytes row in short, resumable pages under the held lease.

    Without *regenerate* the rows read are those whose bytes a write changed, so a renderer's new generation
    waits for the next rebuild, and ``unrendered`` is the rows read that no landing reached, never a count.

    Pages advance by keyset and are cut by bytes in flight; each cut
    borrows the settled renderings its hashes already have, reads the
    rest's blobs, renders them on the offload pool with no
    transaction open, and lands in one short write. The lease's
    ``lost`` flag is checked before every landing — a straggler never
    stamps over a rival's run — and a stage with nothing to land
    never consults it, so the phases after it still run. Answers the
    failing answer, or ``None`` with the stage's counts.
    """
    registry, limits = context.renderers, context.render_limits
    claims = registry.claims()
    profile, budget = context.host.profile, context.host.membership_budget
    report = RenderReport()
    verb = context.verb
    last = 0
    read = 0
    while True:
        select_page = partial(
            select_render_dirty,
            tables=tables,
            claims=claims,
            after=last,
            limit=RENDER_PAGE_ROWS,
            profile=profile,
            regenerate=regenerate,
        )
        page = await context.rows(verb, select_page)
        if not page:
            break
        last = page[-1].id
        read += len(page)
        for cut in byte_chunked(page, row_size, BLOB_PAGE_BYTES):
            lend = partial(
                cached_renderings,
                tables=tables,
                profile=profile,
                membership_budget=budget,
                hashes=[row.content_hash for row in cut],
                claims=claims,
            )
            cached = await context.rows(verb, lend)
            wanted = [row.entry_id for row in cut if row.key(registry) not in cached]
            fetch = partial(load_blobs, tables=tables, profile=profile, membership_budget=budget, entry_ids=wanted)
            blobs = await context.rows(verb, fetch) if wanted else {}
            await seam(f"{verb}:before-render")
            work = partial(render_rows, cut, blobs, registry, limits, cached)
            rendered = await call_offloaded(offload_pool(), work)
            texts = [text for item in rendered if (text := fresh_text(item)) is not None]
            derived = await derive(profile, texts, words=False)
            await seam(f"{verb}:before-render-land")
            if lost.is_set():
                return lease_lost_result(), report
            failing = await _land(context, tables, rendered, derived, report, token)
            if failing is not None:
                return failing, report
    if regenerate:
        report.unrendered = await context.rows(verb, partial(count_unrendered, tables=tables, profile=profile))
    else:
        report.unrendered = read - sum(report.counts().values())
    return None, report


async def _land(
    context: MaintenanceContext,
    tables: VFSTables,
    rendered: list[Rendered],
    derived: Derived,
    report: RenderReport,
    token: str,
) -> Maintenance | None:
    """Land one cut; a refused landing is retried row by row, and a row still refused lands as failed.

    One bad row — a value the engine will not take, whatever the seam
    missed — must not stop the stage or the phases after it: the
    row's rendering is replaced by a ``failed`` state naming the
    engine's refusal, which the skip law then leaves alone. Answers
    the failing answer only when even that state cannot land, and the
    lease-lost verdict at once: every landing is fenced by the lease.
    """
    host = context.host
    land = partial(land_renderings, tables=tables, profile=host.profile, membership_budget=host.membership_budget)

    def fenced(batch: list[Rendered]) -> Awaitable[Maintenance]:
        landing = partial(land, rendered=batch, report=report, derived=derived)
        return context.execute_leased(context.verb, lease_fenced(tables, token, landing), Maintenance)

    outcome = await fenced(rendered)
    if lease_lost(outcome):
        return outcome
    if outcome.success or len(rendered) == 0:
        return None
    for item in rendered:
        single = await fenced([item])
        if lease_lost(single):
            return single
        if single.success:
            continue
        reason = "; ".join(error.message for error in single.errors) or "the engine refused the row"
        quarantined = item._replace(rendering=failure("failed", f"landing refused: {reason}"), cached=False)
        fallback = await fenced([quarantined])
        if not fallback.success:
            return fallback
    return None


async def _gram_phases(context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event, token: str) -> Maintenance:
    """The gram-index phases; a lost lease stops at the next boundary.

    The chunk pass's advisory records (the extractor's unresolved
    count) ride out on whatever answer the phases end with.
    """
    state = RebuildState(token=token)
    result = await _chunk_pass(context, tables, lost, token)
    if not result.success:
        return result
    notes = list(result.errors)
    if lost.is_set():
        return lease_lost_result()
    bounds = outside_tmp(tables.entry, context.host.profile, keeps_folders=context.host.keeps_folders)
    result = await context.execute_maintenance(
        "rebuild", lambda session: build_epoch(session, tables, state, offload_pool(), bounds), Maintenance
    )
    if not result.success or state.epoch is None:
        return with_notes(result, notes)
    await seam("rebuild:before-publish")
    if lost.is_set():
        return lease_lost_result()
    epoch = state.epoch
    result = await context.execute_leased(
        "rebuild",
        lambda session: publish_epoch(
            session, tables, context.host.profile, context.host.parameter_budget, context.host.membership_budget, state
        ),
        Maintenance,
    )
    if not result.success:
        # The lost build's rows are unpublished residue — reclaim them
        # so a rival's next mint is not forced past a dead number.
        reclaim = partial(reclaim_built_epoch, tables=tables, built=epoch)
        await context.execute_maintenance("rebuild", reclaim, Maintenance)
        return result
    await seam("rebuild:before-reclaim")
    reclaimed = await context.execute_maintenance("rebuild", partial(reclaim_epochs, tables=tables), Maintenance)
    return with_notes(reclaimed, notes)


async def _walk_fresh_rows(context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event) -> Maintenance | None:
    """Remove every fresh row no pending file needs: the table once by primary key, a transaction a slice.

    It runs in every rebuild, one that published nothing among them, since rows are orphaned by deletes as well as
    by a publish. Nothing it holds outlives a slice, and a run whose lease was taken stops between two of them.
    """
    host = context.host
    if not host.profile.bit_test:
        return None
    after: str | None = None
    reached: str | None = None

    async def walk_on(session: AsyncSession) -> Maintenance:
        nonlocal reached
        reached = await walk_fresh(session, tables, host.profile, after)
        return Maintenance(ops=("rebuild",))

    while True:
        walked = await context.execute_maintenance("rebuild", walk_on, Maintenance)
        if not walked.success:
            return walked
        if reached is None:
            return None
        if lost.is_set():
            return lease_lost_result()
        after = reached


async def _refresh_phases(
    context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event, token: str, cursor: ChunkCursor
) -> Maintenance:
    """The incremental pass's lease-held phases: the renderings, the chunk pass, then the delta's build and publish.

    The render step reads only the rows whose bytes changed and the chunk
    pass only the rows not yet chunked, so a pass after a renderer, link or
    chunk generation change still reads what writes dirtied. The build
    lists the kept entries and posts the rest; a pass with neither writes
    nothing more, and one with only kept entries publishes their flips and
    the generation alone. A publish that loses its race reclaims its own
    delta, which no live set ever named.
    """
    rendered, report = await _render_step(context, tables, lost, token, regenerate=False)
    if rendered is not None:
        return rendered
    result = await _chunk_pass(context, tables, lost, token, cursor)
    if not result.success:
        return result
    notes = list(result.errors)
    if lost.is_set():
        return lease_lost_result()
    host = context.host
    state = DeltaState(token=token)
    build = partial(build_delta, tables=tables, state=state, executor=offload_pool(), profile=host.profile)
    bounds = outside_tmp(tables.entry, host.profile, keeps_folders=host.keeps_folders)
    build = partial(build, membership_budget=host.membership_budget, index_bounds=bounds)
    result = await context.execute_maintenance("refresh", build, Maintenance)
    if not result.success:
        return with_notes(result, notes)
    if state.kept or state.posted:
        await seam("refresh:before-publish")
        if lost.is_set():
            return lease_lost_result()
        budgets = (host.profile, host.parameter_budget, host.membership_budget)
        result = await context.execute_leased(
            "refresh", lambda session: publish_delta(session, tables, *budgets, state), Maintenance
        )
        if not result.success:
            if state.epoch is not None:
                reclaim = partial(reclaim_built_epoch, tables=tables, built=state.epoch)
                await context.execute_maintenance("refresh", reclaim, Maintenance)
            return with_notes(result, notes)
    if report.unrendered:
        detail = f"{report.unrendered} binaries are still pending a rendering; run refresh again"
        warning = classified(
            ErrorKind.unavailable, severity=Severity.warning, detail=detail, retryable=True, data=report.counts()
        )
        notes.append(warning)
    return Maintenance(ops=("refresh",), errors=notes, rendering=report.rendering() if report.touched else None)


async def _chunk_pass(
    context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event, token: str, cursor: ChunkCursor | None = None
) -> Maintenance:
    """The chunk pass, one leased and fenced slice a transaction; what the committed slices met makes at most one
    record of links and one of grammars, which ride on the pass's answer or on the first failing one. Given the
    refresh's *cursor* the pass skips the generation probe and its slices seek the rows not yet chunked, so a new
    generation waits for a rebuild, and the cursor keeps the entries its slices split.

    The pass's grammar workers live as long as this call: however it ends, they are ended without blocking the
    loop and then waited for on the offload pool."""
    grammars = GrammarPool()
    try:
        return await _chunk_slices(context, tables, lost, token, cursor, grammars)
    finally:
        grammars.stop()
        await call_offloaded(offload_pool(), grammars.close)


async def _chunk_slices(
    context: MaintenanceContext,
    tables: VFSTables,
    lost: asyncio.Event,
    token: str,
    cursor: ChunkCursor | None,
    grammars: GrammarPool,
) -> Maintenance:
    """The slices of one chunk pass, one after another; a slow one is followed by a turn for a waiting writer."""
    host = context.host
    regenerate = cursor is None
    if cursor is None:
        cursor = ChunkCursor(stale=await context.rows(context.verb, partial(stale_generation, tables=tables)))
        # A worker is asked for only where a stamp says so: on a host with none, a plain stamp is a current one.
        if cursor.stale and not await call_offloaded(offload_pool(), grammars.able):
            cursor.accepted = (ordinary_stamps(), plain_stamps())
    while not cursor.done:
        if lost.is_set():
            return with_notes(lease_lost_result(), cursor.records())
        work = partial(
            chunk_dirty,
            tables=tables,
            profile=host.profile,
            parameter_budget=host.parameter_budget,
            membership_budget=host.membership_budget,
            executor=offload_pool(),
            cursor=cursor,
            grammars=grammars,
            carry_embeddings=not host.embedding_stale,
            verb=context.verb,
            seek=not regenerate,
            keeps_folders=host.keeps_folders,
        )
        sliced = await context.execute_leased(context.verb, lease_fenced(tables, token, work), Maintenance)
        if not sliced.success:
            return with_notes(sliced, cursor.records())
        cursor.adopt()
        if cursor.reason is not None:
            host.warn_of_no_grammar_worker(cursor.reason)
        if cursor.next_slow:
            await asyncio.sleep(WRITER_TURN)
    return Maintenance(ops=(context.verb,), errors=cursor.records())


async def _embedded(
    context: MaintenanceContext,
    tables: VFSTables,
    lost: asyncio.Event,
    token: str,
    result: Maintenance,
    entries: list[str] | None = None,
) -> Maintenance:
    """*result*, the phases' answer, then the embed step's records and its ``embedding`` report beside the
    phases' ``rendering`` when an embedder is configured: over a refresh's *entries*, the entries its chunk
    pass split, their rows alone."""
    if not result.success or context.host.embedder is None:
        return result
    embedded = await _embed_step(context, tables, lost, token, entries=entries)
    errors = [*result.errors, *embedded.errors]
    return Maintenance(ops=result.ops, errors=errors, rendering=result.rendering, embedding=embedded.embedding)


def _as_refresh(result: Maintenance) -> Maintenance:
    """*result* answered under the incremental pass's name: the lease's and shared phases' own label is ``rebuild``."""
    return Maintenance(ops=("refresh",), errors=result.errors, rendering=result.rendering, embedding=result.embedding)


async def _reconverge(
    context: MaintenanceContext,
    lost: asyncio.Event,
    collect: Callable[[AsyncSession], Awaitable[Maintenance]],
    repair: Callable[[AsyncSession], Awaitable[Maintenance]],
    clean: Callable[[], bool],
) -> Maintenance | list[ResultError]:
    """One collect/repair pass: its warnings on success, the failing answer otherwise."""
    collected = await context.execute("rebuild", collect, Maintenance)
    if not collected.success:
        return collected
    if clean():
        return []
    if lost.is_set():
        return lease_lost_result()
    repaired = await context.execute_maintenance("rebuild", repair, Maintenance)
    if not repaired.success:
        return repaired
    return list(repaired.errors)


async def _signal_phase(context: MaintenanceContext, tables: VFSTables, lost: asyncio.Event) -> Maintenance | None:
    """Store every declared prior under a fresh generation; signals no longer declared are swept.

    The graph is collected once in a read transaction; each signal
    computes off the event loop and publishes in its own write
    transaction, the lease's ``lost`` flag checked between them.
    """
    ranker = context.ranker()
    if ranker.signals:
        graph = await context.rows("rebuild", partial(collect_graph, tables=tables))
        for signal in ranker.signals:
            if lost.is_set():
                return lease_lost_result()
            values = await compute_signal(offload_pool(), graph, signal)
            generation = str(ULID())
            publish = partial(publish_signal, tables=tables, signal=signal, generation=generation, values=values)
            published = await context.execute_maintenance("rebuild", publish, Maintenance)
            if not published.success:
                return published
    declared = [signal.name for signal in ranker.signals]
    sweep = partial(sweep_undeclared_signals, tables=tables, profile=context.host.profile, declared=declared)
    swept = await context.execute_maintenance("rebuild", sweep, Maintenance)
    return None if swept.success else swept


async def _embed_step(
    context: MaintenanceContext,
    tables: VFSTables,
    lost: asyncio.Event,
    token: str,
    entries: list[str] | None = None,
) -> Maintenance:
    """Fill every NULL embedding in short, resumable batches under the held lease.

    A stale stored identity is migrated first — every vector
    cleared, the pair unstamped — so the first batch written stamps
    the configured space. Pages advance by keyset; each page's
    batches embed with no transaction open and land in one short
    write; the lease's ``lost`` flag is checked between pages. A
    transient provider failure ends the step with a warning and
    leaves the rest NULL for the next run; a text refused for its
    input is recorded, skipped from then on, and named in one
    ``invalid`` warning, and the step moves on. The answer's
    ``embedding`` report holds the counts.

    Given a refresh's *entries*, the entries its chunk pass split, the
    step reads and counts only their rows (:func:`_embed_pages`), so it
    costs what the pass chunked; a stale identity then answers a warning
    naming ``rebuild``, never a migration, and the rows a transient
    failure leaves NULL wait for the next rebuild, not the next run.
    """
    provider = context.host.embedder
    assert provider is not None
    identity = (provider.model_id, provider.dimension)
    # Re-read, never trusted from first touch: a rival's run may have stamped or migrated since.
    verb = context.verb
    profile = context.host.profile
    context.host.embedding_identity = await context.rows(verb, partial(read_identity, tables=tables))
    if context.host.embedding_identity is not None and context.host.embedding_identity != identity:
        if entries is not None:
            detail = "the embedding model changed since the last rebuild; run rebuild"
            stale = classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail, retryable=False)
            return Maintenance(ops=("rebuild",), errors=[stale])
        migration = lease_fenced(tables, token, lambda session: clear_embeddings(session, tables))
        cleared = await context.execute_leased(verb, migration, Maintenance)
        if not cleared.success:
            return cleared
        context.host.embedding_identity = None
    report = EmbedReport()
    key = refusal_key(provider)
    refused_entries: list[str] = []
    listed: set[str] = set()
    refused_rows = 0
    semaphore = asyncio.Semaphore(context.embed_concurrency)
    known: dict[str, list[float]] = {}
    budget = context.host.membership_budget
    async for page in _embed_pages(context, tables, lost, key, entries):
        hashes = [row.content_hash for row in page if row.content_hash is not None and row.content_hash not in known]
        lend = partial(cached_vectors, tables=tables, profile=profile, hashes=hashes, membership_budget=budget)
        known.update(await context.rows(verb, lend))
        await seam(f"{verb}:before-embed")
        outcome = await embed_page(page, provider, known, report, semaphore, timeout=context.embed_timeout)
        # A recorded refusal stamps too: the canary proved the provider answers in its space.
        answered = bool(outcome.vectors or outcome.refused)
        stamp = identity if answered and context.host.embedding_identity is None else None
        land = partial(
            write_vectors,
            tables=tables,
            pairs=outcome.vectors,
            stamp=stamp,
            refused=[row.content_hash for row in outcome.refused if row.content_hash is not None],
            key=key,
            profile=context.host.profile,
            membership_budget=budget,
        )
        written = await context.execute_leased(verb, lease_fenced(tables, token, land), Maintenance)
        if not written.success:
            return written
        if answered:
            context.host.embedding_identity = identity
        refused_rows += len(outcome.refused)
        for row in sorted(outcome.refused):
            if len(refused_entries) >= EMBED_PAGE_ROWS:
                break
            if row.entry_id is not None and row.entry_id not in listed:
                listed.add(row.entry_id)
                refused_entries.append(row.entry_id)
        if outcome.failure is not None:
            report.stopped_by = f"{type(outcome.failure).__name__}: {outcome.failure}"
            break
    if lost.is_set():
        return lease_lost_result()
    if entries is None:
        report.unembedded = await context.rows(verb, lambda session: count_unembedded(session, tables, key))
        report.refused = await context.rows(verb, lambda session: count_refused(session, tables, key))
    else:
        left = await context.rows(verb, _pass_read(tables, key, profile, budget, entries))
        report.unembedded = len(left.ids)
        report.refused = left.refused
    errors: list[ResultError] = []
    if refused_rows:
        paths = await context.rows(
            verb,
            partial(
                refused_paths,
                tables=tables,
                entry_ids=refused_entries,
                profile=context.host.profile,
                membership_budget=budget,
            ),
        )
        detail = (
            f"the provider refused {refused_rows} chunks; they stay unembedded until their text,"
            f" the model or its declared caps change: {report.refusal}"
        )
        errors.append(
            classified(
                ErrorKind.invalid,
                Path(paths[0]) if paths else None,
                severity=Severity.warning,
                detail=detail,
                data={"provider": provider.model_id, "refused": refused_rows, "paths": paths},
            )
        )
    if report.stopped_by is not None:
        detail = f"embedding stopped after {report.requests} answered requests: {report.stopped_by}"
        if entries is not None:
            detail += "; the chunks this pass left without a vector are embedded by the next rebuild"
        errors.append(
            classified(
                ErrorKind.unavailable,
                severity=Severity.warning,
                detail=detail,
                retryable=entries is None,
                data={"provider": provider.model_id},
            )
        )
    return Maintenance(ops=("rebuild",), errors=errors, embedding=report.embedding(provider.model_id))


async def _embed_pages(
    context: MaintenanceContext,
    tables: VFSTables,
    lost: asyncio.Event,
    key: RefusalKey,
    entries: list[str] | None,
) -> AsyncIterator[list[EmbedRow]]:
    """The rows the embed step fills, a page at a time, until the lease is lost.

    For the rebuild, the whole chunk table by keyset on chunk id. For a
    refresh, its *entries*' rows alone: their ids read once by the keys
    the pass holds (:func:`~vfs.storage.backends.database.embed.pass_unembedded`),
    then paged by the primary key, so no read orders the chunk table or
    leans on the order identity values were handed out in. The ids are
    held in memory for the step, one per chunk row the pass wrote.
    """
    verb = context.verb
    profile = context.host.profile
    budget = context.host.membership_budget
    if entries is None:
        last = 0
        while not lost.is_set():
            read = partial(
                select_unembedded, tables=tables, after=last, limit=EMBED_PAGE_ROWS, key=key, profile=profile
            )
            page = await context.rows(verb, read)
            if not page:
                return
            last = page[-1].id
            yield page
        return
    left = await context.rows(verb, _pass_read(tables, key, profile, budget, entries))
    for ids in chunked(left.ids, EMBED_PAGE_ROWS):
        if lost.is_set():
            return
        yield await context.rows(verb, partial(select_pass_page, tables=tables, profile=profile, chunk_ids=ids))


def _pass_read(
    tables: VFSTables, key: RefusalKey, profile: DialectProfile, budget: int, entries: list[str]
) -> Callable[[AsyncSession], Awaitable[PassRows]]:
    """The read of a refresh's own rows without a vector, as the session callable the context runs."""
    return partial(
        pass_unembedded, tables=tables, key=key, profile=profile, membership_budget=budget, entry_ids=entries
    )


def _now_ms() -> int:
    """Wall-clock epoch milliseconds — the lease's cross-instance currency."""
    return int(time() * 1000)
