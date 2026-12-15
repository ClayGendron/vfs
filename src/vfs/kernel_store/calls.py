"""The call-log behind kind writing ``vfs_calls``, ``vfs_call_subjects``, writer rows, and loss episodes."""

from __future__ import annotations

import functools
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Final, NamedTuple, Protocol, cast

from sqlalchemy import and_, delete, exists, or_, select

from vfs.call_ids import floor_ulid
from vfs.kernel_store.behind import BehindAccount, BehindKind

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import Table

    from vfs.kernel_store.destroy import Destroyer, PassCursor
    from vfs.kernel_store.store import KernelStore, Transaction

SUBJECTS_FIELD: Final = "subjects"
"""Buffered record key carrying subject principal names alongside the call row columns."""

_UNSTORABLE: Final = re.compile("[\x00\ud800-\udfff]")


def storable(text: str) -> str:
    """Replace each NUL character and unpaired UTF-16 surrogate in *text* with U+FFFD."""
    return _UNSTORABLE.sub("\ufffd", str.__str__(text))


_WRITER_UPDATE_COLUMNS: Final = (
    "written_at",
    "complete_through",
    "ended_at",
    "rows_put",
    "rows_written",
    "rows_dropped",
)
_LOSS_UPDATE_COLUMNS: Final = (
    "reason",
    "rows",
    "first_started_at",
    "last_started_at",
    "recorded_at",
)


class CallFlushSnapshot(NamedTuple):
    """Absolute writer and open-episode rows to upsert in one call-log flush transaction."""

    writer_row: Mapping[str, object]
    episode_rows: Sequence[Mapping[str, object]]


class CallFlushAccount(BehindAccount, Protocol):
    """Behind account supplying absolute writer and loss-episode snapshots for each flush."""

    def prepare_flush(self, records: Sequence[Mapping[str, object]]) -> CallFlushSnapshot | None:
        """Build the writer and open-episode rows to upsert alongside *records*, or ``None``."""


async def write_calls(
    store: KernelStore,
    transaction: Transaction,
    records: Sequence[Mapping[str, object]],
    *,
    account: CallFlushAccount | None = None,
) -> None:
    """Write a flush of call records, then upsert the writer row and any open loss episodes.

    When *records* is non-empty, sends one single-row ``ON CONFLICT DO NOTHING``
    statement for ``vfs_calls`` and, when any call carries subjects, a second
    statement for ``vfs_call_subjects``. When *records* is empty, neither insert
    is sent. When *account* supplies a snapshot, upserts ``vfs_call_writers``
    and any open ``vfs_call_losses`` rows in the same transaction.
    """
    if records:
        call_rows: list[dict[str, object]] = []
        subject_rows: list[dict[str, object]] = []
        for record in records:
            row = dict(record)
            subjects = cast("Sequence[str]", row.pop(SUBJECTS_FIELD, ()))
            call_rows.append(row)
            call_id = row["call_id"]
            started_at = row["started_at"]
            subject_rows.extend(
                {"call_id": call_id, "principal_id": principal_id, "started_at": started_at}
                for principal_id in subjects
            )
        await store.insert_new_rows(transaction, store.tables.calls, call_rows, key=("call_id",))
        if subject_rows:
            await store.insert_new_rows(
                transaction,
                store.tables.call_subjects,
                subject_rows,
                key=("call_id", "principal_id"),
            )
    if account is not None:
        snapshot = account.prepare_flush(records)
        if snapshot is not None:
            await store.upsert_rows(
                transaction,
                store.tables.call_writers,
                (snapshot.writer_row,),
                key=("writer",),
                update=_WRITER_UPDATE_COLUMNS,
            )
            if snapshot.episode_rows:
                await store.upsert_rows(
                    transaction,
                    store.tables.call_losses,
                    snapshot.episode_rows,
                    key=("writer", "episode"),
                    update=_LOSS_UPDATE_COLUMNS,
                )


def calls_kind(account: CallFlushAccount | None = None) -> BehindKind:
    """Build the ``calls`` behind kind wired to *account*, or stateless when *account* is ``None``."""
    writer = write_calls if account is None else functools.partial(write_calls, account=account)
    return BehindKind(name="calls", write=writer, key=("call_id",), account=account)


CALLS: Final = calls_kind()
"""Stateless behind kind for call-log rows and their companion subject rows."""


def calls_destroyer(lifetime: timedelta) -> Destroyer:
    """Remove expired ``vfs_calls`` and their ``vfs_call_subjects`` in bounded key-range chunks.

    Each chunk finds the oldest standing call id past the place its
    :class:`PassCursor` holds from the previous committed chunk and below the
    cutoff floor, then probes the ``limit``-th call
    id from that lower bound and deletes matching rows from ``vfs_call_subjects``
    and ``vfs_calls`` in one transaction over that two-sided key range so
    Postgres avoids stale-statistics table scans and re-walking dead index keys.
    """

    async def destroy(
        store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
    ) -> int:
        bounds = _cutoff_and_floor(now, lifetime)
        if bounds is None:
            return 0
        _cutoff, floor = bounds
        calls = store.tables.calls
        subjects = store.tables.call_subjects

        after = cursor.after
        oldest = await _oldest_expired_call_id(transaction, calls, floor, after=after)
        if oldest is None and after is not None:
            # Check once from the start in case an older call flushed behind after an earlier chunk committed.
            oldest = await _oldest_expired_call_id(transaction, calls, floor)
        if oldest is None:
            return 0

        last = (
            await transaction.execute(
                select(calls.c.call_id)
                .where(calls.c.call_id >= oldest, calls.c.call_id < floor)
                .order_by(calls.c.call_id)
                .limit(1)
                .offset(limit - 1)
            )
        ).scalar_one_or_none()

        if last is None:
            subject_range = and_(subjects.c.call_id >= oldest, subjects.c.call_id < floor)
            call_range = and_(calls.c.call_id >= oldest, calls.c.call_id < floor)
        else:
            subject_range = and_(subjects.c.call_id >= oldest, subjects.c.call_id <= last)
            call_range = and_(calls.c.call_id >= oldest, calls.c.call_id <= last)

        await transaction.execute(delete(subjects).where(subject_range))
        deleted = delete(calls).where(call_range).execution_options(preserve_rowcount=True)
        cursor.stage(last)
        return (await transaction.execute(deleted)).rowcount  # ty: ignore[missing-attribute]

    return destroy


def call_writers_destroyer(lifetime: timedelta) -> Destroyer:
    """Remove expired ``vfs_call_losses`` and unreferenced stale ``vfs_call_writers`` after expired calls are gone.

    Checks that no expired call id still stands before removing losses or writers so
    a concurrent pass never removes a writer while another pass is still deleting its calls.
    """

    async def destroy(
        store: KernelStore, transaction: Transaction, now: datetime, limit: int, _cursor: PassCursor
    ) -> int:
        bounds = _cutoff_and_floor(now, lifetime)
        if bounds is None:
            return 0
        cutoff, floor = bounds
        calls = store.tables.calls
        losses = store.tables.call_losses
        writers = store.tables.call_writers

        if await _oldest_expired_call_id(transaction, calls, floor) is not None:
            return 0

        removed = await store.delete_where(
            transaction,
            losses,
            key=(losses.c.writer, losses.c.episode),
            where=and_(losses.c.writer < floor, losses.c.last_started_at < cutoff),
            limit=limit,
            order_by=losses.c.writer,
        )
        if removed >= limit:
            return removed

        stale_writer = and_(
            writers.c.writer < floor,
            or_(
                and_(writers.c.ended_at.is_not(None), writers.c.ended_at < cutoff),
                and_(writers.c.ended_at.is_(None), writers.c.written_at < cutoff),
            ),
            ~exists().where(losses.c.writer == writers.c.writer),
        )
        removed += await store.delete_where(
            transaction,
            writers,
            key=writers.c.writer,
            where=stale_writer,
            limit=limit - removed,
            order_by=writers.c.writer,
        )
        return removed

    return destroy


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _cutoff_and_floor(now: datetime, lifetime: timedelta) -> tuple[datetime, str] | None:
    """Compute UTC ``(cutoff, floor_ulid(cutoff))``, or ``None`` if *now - lifetime* underflows ``datetime.min``."""
    utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    try:
        cutoff = utc - lifetime
    except OverflowError:
        return None
    return (cutoff, floor_ulid(cutoff))


async def _oldest_expired_call_id(
    transaction: Transaction, calls: Table, floor: str, *, after: str | None = None
) -> str | None:
    """Return the smallest ``call_id`` below *floor* (and above *after* when set) via the primary key."""
    predicate = calls.c.call_id < floor if after is None else and_(calls.c.call_id > after, calls.c.call_id < floor)
    return (
        await transaction.execute(select(calls.c.call_id).where(predicate).order_by(calls.c.call_id).limit(1))
    ).scalar_one_or_none()
