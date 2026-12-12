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

import os
import threading
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

from sqlalchemy import delete, insert, literal, select, tuple_
from ulid import ULID

from vfs.call_ids import current_call_id
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.cutoffs import as_utc
from vfs.storage.backends.database.failures import plain
from vfs.storage.backends.database.slices import SQL_INT_MAX

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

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

_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_MAX_ULID_MS: Final = (1 << 48) - 1
_RAND_79_MASK: Final = (1 << 79) - 1
_RAND_80_MASK: Final = (1 << 80) - 1

_ID_LOCK: Final = threading.Lock()
_last_ms = -1
_last_rand = 0


class _Current:
    """Sentinel instructing :func:`change_row` to read :func:`~vfs.call_ids.current_call_id`."""

    __slots__ = ()


_CURRENT: Final = _Current()


class ExpiredHistory(NamedTuple):
    """Outcome of one bounded history-expiry slice: file rows removed and whether more remain."""

    removed: int
    has_more: bool


def checked_history_days(value: object) -> int:
    """Validate a trash-history lifetime in days, refusing booleans, non-integers, negatives, and SQL int overflow."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > SQL_INT_MAX:
        raise ValueError(f"history_days must be an int between 0 and {SQL_INT_MAX}, got {value!r}")
    return int.__int__(value)


def change_id_at(instant: datetime) -> str:
    """Mint a ULID whose 48-bit timestamp is *instant* in UTC, strictly rising within the same millisecond."""
    global _last_ms, _last_rand
    ms = _epoch_ms(instant)
    with _ID_LOCK:
        if ms == _last_ms:
            _last_rand = (_last_rand + 1) & _RAND_80_MASK
        else:
            _last_ms = ms
            _last_rand = int.from_bytes(os.urandom(10), "big") & _RAND_79_MASK
        rand = _last_rand
    return str(ULID.from_bytes(ms.to_bytes(6, "big") + rand.to_bytes(10, "big")))


def floor_ulid(instant: datetime) -> str:
    """Return the lowest ULID at *instant*'s millisecond (zero random bits); older milliseconds sort strictly below."""
    ms = _epoch_ms(instant)
    return str(ULID.from_bytes(ms.to_bytes(6, "big") + b"\x00" * 10))


def change_row(
    verb: TrashVerb,
    authority: Authority,
    now: datetime,
    *,
    call_id: str | None | _Current = _CURRENT,
) -> dict[str, object]:
    """Build one eight-column ``vfs_trash_history`` row for *verb* made by *authority* at *now*."""
    source = authority.source_identity
    resolved_call_id = current_call_id() if isinstance(call_id, _Current) else call_id
    return {
        "change_id": change_id_at(now),
        "changed_at": now,
        "verb": plain(verb),
        "actor": plain(authority.actor.sub),
        "actor_kind": plain(authority.actor.kind),
        "provenance": plain(authority.provenance),
        "source_identity": None if source is None else plain(source),
        "call_id": resolved_call_id,
    }


def subject_rows(change_id: str, authority: Authority) -> list[dict[str, object]]:
    """Build one ``vfs_trash_history_subjects`` row per subject of *authority*; empty under the system actor."""
    return [{"change_id": change_id, "principal_id": plain(name)} for name in authority.subject_names]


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


async def remove_expired(
    session: AsyncSession,
    tables: VFSTables,
    cutoff: datetime,
    limit: int = HISTORY_SLICE_LIMIT,
) -> ExpiredHistory:
    """Remove at most *limit* oldest trash-history file rows older than *cutoff*, plus their spent headers.

    Each statement carries at most three binds. When fewer than *limit* + 1
    file rows sit below *cutoff*, every row older than *cutoff* across all
    three tables is deleted and ``has_more`` is false. Otherwise the *limit*
    oldest file rows are removed by a typed composite-key range, and subject
    and change rows are deleted up through the last change whose final file
    row left in this slice, leaving zero orphaned headers at any stop point.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    entries = tables.trash_history_entries
    subjects = tables.trash_history_subjects
    history = tables.trash_history
    bound = floor_ulid(cutoff)

    # Quiet passes return in one key-indexed probe and issue zero DELETE statements.
    probe = select(entries.c.change_id).where(entries.c.change_id < bound).limit(1)
    if (await session.execute(probe)).first() is None:
        return ExpiredHistory(0, False)

    peek_stmt = (
        select(entries.c.change_id, entries.c.entry_id)
        .where(entries.c.change_id < bound)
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
            await session.execute(delete(entries).where(tuple_(entries.c.change_id, entries.c.entry_id) <= bound_pair)),
        )
        if next_cid != last_cid:
            await session.execute(delete(subjects).where(subjects.c.change_id <= last_cid))
            await session.execute(delete(history).where(history.c.change_id <= last_cid))
        else:
            await session.execute(delete(subjects).where(subjects.c.change_id < last_cid))
            await session.execute(delete(history).where(history.c.change_id < last_cid))
        return ExpiredHistory(max(0, int(deleted.rowcount)), True)

    deleted = cast(
        "CursorResult[Any]",
        await session.execute(delete(entries).where(entries.c.change_id < bound)),
    )
    await session.execute(delete(subjects).where(subjects.c.change_id < bound))
    await session.execute(delete(history).where(history.c.change_id < bound))
    return ExpiredHistory(max(0, int(deleted.rowcount)), False)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _epoch_ms(instant: datetime) -> int:
    """Exact UTC milliseconds since the Unix epoch, clamped to the 48-bit ULID range."""
    delta = as_utc(instant) - _EPOCH
    ms = delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000
    return min(max(ms, 0), _MAX_ULID_MS)
