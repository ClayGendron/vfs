"""Trash history — who deleted, restored, replaced, destroyed, or expired each file, in its own transaction.

Every committed trash change appends one change row to ``vfs_trash_history``,
one row per authority subject to ``vfs_trash_history_subjects`` (empty under
the system actor), and one short row per acted-on file or root to
``vfs_trash_history_entries``, inside the change's own transaction as its last
writes. Change ids are ULIDs minted from ``changed_at`` so primary-key order
is chronological on both SQLite and Postgres, letting the retention pass
remove aged rows in bounded 5,000-file-row slices with no timestamp index and
no join.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

from sqlalchemy import and_, delete, insert, literal, select, tuple_

from vfs.call_ids import MonotonicUlid
from vfs.call_ids import floor_ulid as floor_ulid
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.failures import plain
from vfs.storage.backends.database.rights_history import who_columns, who_subject_rows
from vfs.storage.backends.database.slices import SQL_INT_MAX

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models.rows import VFSTables

TrashVerb = Literal["delete", "move", "restore", "destroy", "expire"]
"""The five actions recorded in ``vfs_trash_history.verb``."""

DEFAULT_HISTORY_DAYS: Final = 365
"""Default trash history lifetime in days seeded on a newly provisioned mount."""

HISTORY_SLICE_LIMIT: Final = 5_000
"""Maximum file rows removed by one serialized history-retention slice."""

_CHANGE_ULIDS: Final = MonotonicUlid()


class ExpiredHistory(NamedTuple):
    """Outcome of one bounded history-expiry slice: file rows removed, whether more remain, and where to resume.

    *resume* is the oldest change id the slice left standing below the
    cutoff, which the pass's next slice probes from; ``None`` probes from
    the start.
    """

    removed: int
    has_more: bool
    resume: str | None = None


def checked_history_days(value: object) -> int:
    """Validate a trash-history lifetime in days, refusing booleans, non-integers, negatives, and SQL int overflow."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > SQL_INT_MAX:
        raise ValueError(f"history_days must be an int between 0 and {SQL_INT_MAX}, got {value!r}")
    return int.__int__(value)


def change_id_at(instant: datetime) -> str:
    """Mint a ULID whose 48-bit timestamp is *instant* in UTC, strictly rising within the same millisecond."""
    return _CHANGE_ULIDS.at(instant)


def change_row(verb: TrashVerb, authority: Authority, now: datetime) -> dict[str, object]:
    """Build one eight-column ``vfs_trash_history`` row for *verb* made by *authority* at *now*."""
    return {
        "change_id": change_id_at(now),
        "changed_at": now,
        "verb": plain(verb),
        **who_columns(authority),
    }


def subject_rows(change_id: str, authority: Authority) -> list[dict[str, object]]:
    """Build one ``vfs_trash_history_subjects`` row per subject of *authority*; empty under the system actor."""
    return who_subject_rows({"change_id": change_id}, authority)


def file_rows(
    change_id: str,
    rows: Sequence[Mapping[Any, Any]],
    to: Mapping[str, str] | None = None,
) -> list[dict[str, object]]:
    """Build one five-column ``vfs_trash_history_entries`` row per acted-on entry of a change."""
    built: list[dict[str, object]] = []
    for row in rows:
        entry_id = plain(row["entry_id"])
        path = plain(row["path"])
        dest = None if to is None else to.get(entry_id)
        built.append(
            {
                "change_id": change_id,
                "entry_id": entry_id,
                "kind": plain(row["kind"]),
                "path": path,
                "to_path": None if dest is None or dest == path else plain(dest),
            }
        )
    return built


async def record(
    session: AsyncSession,
    tables: VFSTables,
    change: Mapping[str, object],
    subjects: Sequence[Mapping[str, object]],
    files: Sequence[Mapping[str, object]],
) -> None:
    """Append one change row, its subject rows, and its file rows inside the caller's open transaction."""
    if not files:
        return
    await session.execute(insert(tables.trash_history).values(**change))
    await bulk_insert(session, tables.trash_history_subjects, subjects)
    await bulk_insert(session, tables.trash_history_entries, files)


async def record_change(
    session: AsyncSession,
    tables: VFSTables,
    verb: TrashVerb,
    authority: Authority,
    now: datetime,
    rows: Sequence[Mapping[Any, Any]],
    to: Mapping[str, str] | None = None,
) -> None:
    """Build and append one trash-history change with its subject and file rows."""
    change = change_row(verb, authority, now)
    change_id = str(change["change_id"])
    await record(session, tables, change, subject_rows(change_id, authority), file_rows(change_id, rows, to=to))


async def remove_expired(
    session: AsyncSession,
    tables: VFSTables,
    cutoff: datetime,
    limit: int = HISTORY_SLICE_LIMIT,
    *,
    resume: str | None = None,
) -> ExpiredHistory:
    """Remove at most *limit* oldest trash-history file rows older than *cutoff*, plus their spent headers.

    Each statement carries at most four binds and a two-sided scalar
    ``change_id`` range from the ordered oldest-key probe so index range scans
    hold even under stale planner statistics. The probe starts at *resume*,
    the ``resume`` of the same pass's previous slice, so a slice never
    re-walks the index entries earlier slices removed; when nothing stands
    from there it probes once from the start. When fewer than *limit* + 1 file
    rows sit below *cutoff*, every row older than *cutoff* across all three
    tables is deleted and ``has_more`` is false. Otherwise the *limit* oldest
    file rows are removed by a typed composite-key range, and subject and
    change rows are deleted up through the last change whose final file row
    left in this slice, leaving zero orphaned headers at any stop point.
    A change committed late with an id below *resume* is found by one probe
    from the start in the slice that empties the range, which then reports
    ``has_more`` with no ``resume``, so the pass's next slice sweeps it.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    entries = tables.trash_history_entries
    subjects = tables.trash_history_subjects
    history = tables.trash_history
    bound = floor_ulid(cutoff)

    # Quiet passes return in one key-indexed probe and issue zero DELETE statements.
    oldest = await _oldest_entry(session, tables, bound, resume)
    if oldest is None and resume is not None:
        resume = None
        oldest = await _oldest_entry(session, tables, bound, None)
    if oldest is None:
        return ExpiredHistory(0, False)

    peek_stmt = (
        select(entries.c.change_id, entries.c.entry_id)
        .where(entries.c.change_id >= oldest, entries.c.change_id < bound)
        .order_by(entries.c.change_id, entries.c.entry_id)
        .offset(limit - 1)
        .limit(2)
    )
    peek = (await session.execute(peek_stmt)).all()
    if len(peek) == 2:
        last_cid, last_eid = peek[0].change_id, peek[0].entry_id
        next_cid = peek[1].change_id
        bound_pair = tuple_(
            literal(last_cid, entries.c.change_id.type),
            literal(last_eid, entries.c.entry_id.type),
        )
        deleted = cast(
            "CursorResult[Any]",
            await session.execute(
                delete(entries).where(
                    entries.c.change_id >= oldest,
                    entries.c.change_id <= last_cid,
                    tuple_(entries.c.change_id, entries.c.entry_id) <= bound_pair,
                )
            ),
        )
        if next_cid != last_cid:
            await session.execute(
                delete(subjects).where(subjects.c.change_id >= oldest, subjects.c.change_id <= last_cid)
            )
            await session.execute(delete(history).where(history.c.change_id >= oldest, history.c.change_id <= last_cid))
        else:
            await session.execute(
                delete(subjects).where(subjects.c.change_id >= oldest, subjects.c.change_id < last_cid)
            )
            await session.execute(delete(history).where(history.c.change_id >= oldest, history.c.change_id < last_cid))
        return ExpiredHistory(max(0, int(deleted.rowcount)), True, next_cid)

    deleted = cast(
        "CursorResult[Any]",
        await session.execute(delete(entries).where(entries.c.change_id >= oldest, entries.c.change_id < bound)),
    )
    await session.execute(delete(subjects).where(subjects.c.change_id >= oldest, subjects.c.change_id < bound))
    await session.execute(delete(history).where(history.c.change_id >= oldest, history.c.change_id < bound))
    removed = max(0, int(deleted.rowcount))
    if resume is not None and await _oldest_entry(session, tables, bound, None) is not None:
        return ExpiredHistory(removed, True)
    return ExpiredHistory(removed, False)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _oldest_entry(session: AsyncSession, tables: VFSTables, bound: str, resume: str | None) -> str | None:
    """The oldest ``change_id`` of a file row below *bound*, at or past *resume* when set, by the key's order."""
    entries = tables.trash_history_entries
    below = entries.c.change_id < bound
    where = below if resume is None else and_(entries.c.change_id >= resume, below)
    probe = select(entries.c.change_id).where(where).order_by(entries.c.change_id).limit(1)
    return (await session.execute(probe)).scalar_one_or_none()
