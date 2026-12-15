"""Sliced trash retention: bounded writer transactions for expired roots, orphans, and trash history.

A retention pass walks five fixed phases in order -- ``roots``, ``content``,
``blobs``, ``versions``, ``history`` -- committing one slice of at most one
membership budget (``B``) of expired roots or table keys, or 5,000 aged
trash-history file rows, per serialized writer transaction. Between committed
slices no transaction is open, so rival topology verbs wait for one slice at
most, and a pass stopped by refusal, failure, in-doubt commit, or cancellation
preserves every committed slice and resumes cleanly from remaining rows on the
next call.

Honest scale profile:

- A deleted root is destroyed with its whole delete set in one slice, so a
  very large deleted directory is still collected and purged B rows at a
  time inside one transaction.
- The three orphan phases walk every key of ``vfs_content``, ``vfs_blobs``,
  and ``vfs_versions`` in key-ordered windows of ``B + 1`` index entries,
  doing O(corpus + history) index work in bounded memory and short commits.
- The history phase removes at most 5,000 expired ``vfs_trash_history_entries``
  rows per commit in key order, together with spent change and subject rows,
  holding every statement to at most four binds. Each slice probes from the
  key the previous committed slice left, and the last probes once from the
  start for a change committed late with an older id.
- On SQLite the writer transaction is the mount lock; run long passes when
  the mount is quiet so concurrent writers stay within SQLite's busy budget.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

from sqlalchemy import case, delete, func, select

from vfs.paths import TRASH_ROOT, Path
from vfs.results import Change, ErrorKind, ResultError, Rows, Severity, classified, refused
from vfs.storage.backends.database.cutoffs import EARLIEST_UTC, as_utc, retention_cutoff
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.labels import watch_postures
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.serialized import serialize
from vfs.storage.backends.database.slices import SQL_INT_MAX
from vfs.storage.backends.database.trash import destroy_expired_roots, posture_below_open
from vfs.storage.backends.database.trash_history import HISTORY_SLICE_LIMIT, ExpiredHistory, remove_expired

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy import Table
    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.vid import VidMint

RetentionPhase = Literal["roots", "content", "blobs", "versions", "history"]
"""One phase of a retention pass, run as bounded slices until no work remains."""

OrphanPhase = Literal["content", "blobs", "versions"]
"""One orphan-reclaim phase keyed by ``entry_id``."""

RETENTION_PHASES: Final[tuple[RetentionPhase, ...]] = ("roots", "content", "blobs", "versions", "history")
"""Fixed order of phases in every retention pass: roots, body and version orphans, then aged trash history."""

ORPHAN_AGE_FENCE: Final = timedelta(hours=24)
"""Minimum age of an orphaned body or version row before retention reclaims it."""

DEFAULT_TRASH_DAYS: Final = 90
"""Default trash retention window seeded on a newly provisioned mount."""

META_ROW_MISSING: Final = "the mount's metadata row is missing; repair or re-provision the mount"
"""Detail of the refusal a call gives when ``vfs_meta`` holds no row, so no stored period can be read or set."""

_TRASH_ROOT_PATH: Final = Path._brand(TRASH_ROOT)


class RetentionOutcome(NamedTuple):
    """Result of a retention pass: rows/warnings envelope plus exact orphan and trash-history counts."""

    result: Rows[Change]
    orphans_reclaimed: int
    history_removed: int = 0


# ---------------------------------------------------------------------------
# Cutoff and orphan reclaim
# ---------------------------------------------------------------------------


def checked_trash_days(value: object) -> int:
    """Validate a trash retention window in days, refusing booleans, non-integers, negatives, and SQL int overflow."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > SQL_INT_MAX:
        raise ValueError(f"trash_days must be an int between 0 and {SQL_INT_MAX}, got {value!r}")
    return int.__int__(value)


def meta_row_missing() -> ResultError:
    """The refusal of a call that found no ``vfs_meta`` row: not retryable, since no retry brings the row back."""
    return classified(ErrorKind.unavailable, retryable=False, detail=META_ROW_MISSING)


async def reclaim_orphans(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    phase: OrphanPhase,
    *,
    path: Path,
    fence: datetime,
    after: str | None,
    limit: int,
    open_only: bool,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    keeps_folders: bool = False,
) -> tuple[Rows[Change], str | None, int]:
    """Reclaim one key-ordered window of aged orphans from *phase*'s table inside one serialized transaction.

    *limit* is clamped to *membership_budget* so no statement exceeds one
    membership budget. Returns ``(result, next_after, reclaimed_count)`` where
    ``next_after`` is the last ``entry_id`` examined when another window
    remains (or ``None`` when done) and ``reclaimed_count`` is the exact number
    of orphaned entry keys reclaimed in this slice. Statements issued beside
    the serialization point:
    - empty window: 1 (2 total with lock)
    - no orphan candidates: 2 (3 total)
    - all candidates younger than *fence*: 3 (4 total)
    - reclaim on ``content`` or ``blobs``: 4 (5 total)
    - reclaim on ``versions`` (including ``vfs_version_subjects``): 5 (6 total)
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    slice_limit = min(limit, membership_budget)
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("destroy", *refusals), None, 0
    if open_only and await posture_below_open(session, tables, keeps_folders=keeps_folders):
        return refused("destroy", classified(ErrorKind.permission_denied, path)), None, 0

    table = _orphan_table(tables, phase)
    entry = tables.entry
    window_stmt = select(table.c.entry_id)
    if phase == "versions":
        window_stmt = window_stmt.distinct()
    if after is not None:
        window_stmt = window_stmt.where(table.c.entry_id > after)
    window_stmt = window_stmt.order_by(table.c.entry_id).limit(slice_limit + 1)
    keys = [row.entry_id for row in await session.execute(window_stmt)]
    has_more = len(keys) > slice_limit
    window = keys[:slice_limit]
    if not window:
        return Rows[Change](ops=("destroy",)), None, 0
    next_after = window[-1] if has_more else None

    present_stmt = select(entry.c.entry_id).where(membership(entry.c.entry_id, window, profile))
    present = {row.entry_id for row in await session.execute(present_stmt)}
    candidates = [key for key in window if key not in present]
    if not candidates:
        return Rows[Change](ops=("destroy",)), next_after, 0

    if phase == "versions":
        stats_stmt = (
            select(
                table.c.entry_id,
                func.count(),
                func.max(case((table.c.created_at >= fence, 1), else_=0)),
            )
            .where(membership(table.c.entry_id, candidates, profile))
            .group_by(table.c.entry_id)
        )
        counts: dict[str, int] = {}
        young: set[str] = set()
        for entry_id, count, is_young in await session.execute(stats_stmt):
            counts[entry_id] = count
            if is_young:
                young.add(entry_id)
        aged = [key for key in candidates if key not in young]
        expected_rows = sum(counts.get(key, 0) for key in aged)
    else:
        young_stmt = (
            select(table.c.entry_id)
            .distinct()
            .where(membership(table.c.entry_id, candidates, profile), table.c.created_at >= fence)
        )
        young = {row.entry_id for row in await session.execute(young_stmt)}
        aged = [key for key in candidates if key not in young]
        expected_rows = len(aged)
    if not aged:
        return Rows[Change](ops=("destroy",)), next_after, 0

    absent = ~select(entry.c.id).where(entry.c.entry_id == table.c.entry_id).exists()
    del_stmt = delete(table).where(membership(table.c.entry_id, aged, profile), absent)
    deleted = cast("CursorResult[Any]", await session.execute(del_stmt))
    if 0 <= deleted.rowcount != expected_rows:
        raise StaleSnapshot(f"orphan reclaim on {table.name} lost rows mid-transaction")

    if phase == "versions":
        subjects = tables.version_subjects
        subjects_absent = ~select(entry.c.id).where(entry.c.entry_id == subjects.c.entry_id).exists()
        await session.execute(delete(subjects).where(membership(subjects.c.entry_id, aged, profile), subjects_absent))

    warnings = [
        classified(
            ErrorKind.internal,
            detail=f"destroy reclaimed an orphaned {table.name} row for entry {entry_id}",
            severity=Severity.warning,
            data={"entry_id": entry_id},
        )
        for entry_id in aged
    ]
    return Rows[Change](ops=("destroy",), errors=warnings), next_after, len(aged)


async def reclaim_history(
    session: AsyncSession,
    tables: VFSTables,
    *,
    path: Path,
    cutoff: datetime | Callable[[AsyncSession], Awaitable[datetime | ResultError]],
    limit: int = HISTORY_SLICE_LIMIT,
    resume: str | None = None,
    open_only: bool,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    keeps_folders: bool = False,
) -> tuple[Rows[Change], ExpiredHistory]:
    """Remove one bounded slice of aged trash-history rows inside one serialized transaction.

    *resume* is the ``resume`` of the same pass's previous committed slice,
    the change id the slice's probe starts at; ``None`` probes from the start.
    """
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("destroy", *refusals), ExpiredHistory(0, False)
    if open_only:
        await watch_postures(session, tables)
        if await posture_below_open(session, tables, keeps_folders=keeps_folders):
            return refused("destroy", classified(ErrorKind.permission_denied, path)), ExpiredHistory(0, False)
    cutoff_at = cutoff if isinstance(cutoff, datetime) else await cutoff(session)
    if isinstance(cutoff_at, ResultError):
        return refused("destroy", cutoff_at), ExpiredHistory(0, False)
    expired = await remove_expired(session, tables, cutoff_at, limit, resume=resume)
    return Rows[Change](ops=("destroy",)), expired


# ---------------------------------------------------------------------------
# Pass loop
# ---------------------------------------------------------------------------


async def run_retention(
    commit: Callable[[Callable[[AsyncSession], Awaitable[Rows[Change]]]], Awaitable[Rows[Change]]],
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    authority: Authority,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    mint: VidMint,
    instant: datetime,
    path: Path = _TRASH_ROOT_PATH,
    stop: Callable[[], bool] | None = None,
    keeps_folders: bool = False,
) -> RetentionOutcome:
    """Run all retention phases in short committed slices; knows nothing of its caller and takes no advisories.

    *commit* opens and commits one writer transaction per slice. *instant*
    is read once for the pass's orphan fence and for computing each roots
    and history slice's cutoff from the mount's stored ``vfs_meta`` periods.
    On refusal, engine failure, or in-doubt commit, committed slices remain
    committed and their rows, warnings, orphan counts, and history counts are
    returned beside the failing slice's error (with zero counts from the
    failing slice). With *keeps_folders* a named caller's pass reads no
    posture row at ``/tmp`` and destroys no root beneath it.
    """
    utc = as_utc(instant)
    fence = EARLIEST_UTC if (utc - EARLIEST_UTC) < ORPHAN_AGE_FENCE else utc - ORPHAN_AGE_FENCE
    open_only = not authority.is_system

    committed_rows: list[Change] = []
    committed_warnings: list[ResultError] = []
    orphans_reclaimed = 0
    history_removed = 0
    ran_any = False

    for phase in RETENTION_PHASES:
        after: str | None = None
        while True:
            if stop is not None and stop():
                return _report(committed_rows, committed_warnings, orphans_reclaimed, history_removed)
            if ran_any:
                await seam("retention:after-slice")
                if stop is not None and stop():
                    return _report(committed_rows, committed_warnings, orphans_reclaimed, history_removed)

            if phase == "roots":
                roots_runner = _RootsSlice(
                    tables, profile, membership_budget, path, utc, authority, gate, mint, keeps_folders
                )
                slice_result = await commit(roots_runner)
                slice_reclaimed = 0
                slice_history = 0
                more_in_phase = roots_runner.has_more
            elif phase == "history":
                history_runner = _HistorySlice(tables, path, utc, open_only, gate, after, keeps_folders)
                slice_result = await commit(history_runner)
                slice_reclaimed = 0
                slice_history = history_runner.removed
                more_in_phase = history_runner.has_more
                after = history_runner.next_after
            else:
                orphan_runner = _OrphanSlice(
                    tables, profile, membership_budget, phase, path, fence, after, open_only, gate, keeps_folders
                )
                slice_result = await commit(orphan_runner)
                slice_reclaimed = orphan_runner.reclaimed
                slice_history = 0
                after = orphan_runner.next_after
                more_in_phase = after is not None

            if not slice_result.success:
                return _report(
                    committed_rows, [*committed_warnings, *slice_result.errors], orphans_reclaimed, history_removed
                )
            ran_any = True
            committed_rows.extend(slice_result.rows)
            committed_warnings.extend(slice_result.errors)
            orphans_reclaimed += slice_reclaimed
            history_removed += slice_history
            if not more_in_phase:
                break

    return _report(committed_rows, committed_warnings, orphans_reclaimed, history_removed)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@dataclass
class _RootsSlice:
    """One serialized roots-retention slice, resetting its continuation flag on every retry."""

    tables: VFSTables
    profile: DialectProfile
    membership_budget: int
    path: Path
    utc: datetime
    authority: Authority
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None
    mint: VidMint
    keeps_folders: bool = False
    has_more: bool = False

    async def __call__(self, session: AsyncSession) -> Rows[Change]:
        self.has_more = False
        result, self.has_more = await destroy_expired_roots(
            session,
            self.tables,
            self.profile,
            self.membership_budget,
            path=self.path,
            cutoff=partial(_stored_cutoff, self.tables, self.utc),
            authority=self.authority,
            gate=self.gate,
            mint=self.mint,
            limit=self.membership_budget,
            now=self.utc,
            keeps_folders=self.keeps_folders,
        )
        return result


@dataclass
class _OrphanSlice:
    """One serialized orphan-reclaim slice, resetting its cursor and count on every retry."""

    tables: VFSTables
    profile: DialectProfile
    membership_budget: int
    phase: OrphanPhase
    path: Path
    fence: datetime
    after: str | None
    open_only: bool
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None
    keeps_folders: bool = False
    next_after: str | None = None
    reclaimed: int = 0

    async def __call__(self, session: AsyncSession) -> Rows[Change]:
        self.next_after = None
        self.reclaimed = 0
        result, self.next_after, self.reclaimed = await reclaim_orphans(
            session,
            self.tables,
            self.profile,
            self.membership_budget,
            self.phase,
            path=self.path,
            fence=self.fence,
            after=self.after,
            limit=self.membership_budget,
            open_only=self.open_only,
            gate=self.gate,
            keeps_folders=self.keeps_folders,
        )
        return result


@dataclass
class _HistorySlice:
    """One serialized trash-history expiry slice, resetting its count, flag and resume point on every retry."""

    tables: VFSTables
    path: Path
    utc: datetime
    open_only: bool
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None
    after: str | None
    keeps_folders: bool = False
    removed: int = 0
    has_more: bool = False
    next_after: str | None = None

    async def __call__(self, session: AsyncSession) -> Rows[Change]:
        self.removed = 0
        self.has_more = False
        self.next_after = None
        result, expired = await reclaim_history(
            session,
            self.tables,
            path=self.path,
            cutoff=partial(_stored_history_cutoff, self.tables, self.utc),
            limit=HISTORY_SLICE_LIMIT,
            resume=self.after,
            open_only=self.open_only,
            gate=self.gate,
            keeps_folders=self.keeps_folders,
        )
        self.removed = expired.removed
        self.has_more = expired.has_more
        self.next_after = expired.resume
        return result


def _report(
    rows: list[Change], errors: list[ResultError], orphans_reclaimed: int, history_removed: int = 0
) -> RetentionOutcome:
    """Package accumulated retention rows, warnings/errors, orphan count, and removed trash-history file count."""
    return RetentionOutcome(
        Rows[Change](ops=("destroy",), rows=rows, errors=errors), orphans_reclaimed, history_removed
    )


async def _stored_cutoff(tables: VFSTables, utc: datetime, session: AsyncSession) -> datetime | ResultError:
    """Read ``vfs_meta.trash_days`` inside the serialized slice: the UTC cutoff, or the refusal when no row holds it."""
    stored = select(tables.meta.c.trash_days).where(tables.meta.c.id == 1)
    stored_days = (await session.execute(stored)).scalar_one_or_none()
    if stored_days is None:
        return meta_row_missing()
    return retention_cutoff(utc, int(stored_days))


async def _stored_history_cutoff(tables: VFSTables, utc: datetime, session: AsyncSession) -> datetime | ResultError:
    """Read ``vfs_meta.history_days`` and ``trash_days``; never expires rows inside the trash window."""
    stored = select(tables.meta.c.trash_days, tables.meta.c.history_days).where(tables.meta.c.id == 1)
    row = (await session.execute(stored)).one_or_none()
    if row is None:
        return meta_row_missing()
    return retention_cutoff(utc, max(int(row.history_days), int(row.trash_days)))


def _orphan_table(tables: VFSTables, phase: OrphanPhase) -> Table:
    """Map an orphan phase name to its SQLAlchemy table."""
    match phase:
        case "content":
            return tables.content
        case "blobs":
            return tables.blobs
        case "versions":
            return tables.versions
