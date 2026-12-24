"""The destroy pass: expired records are removed in bounded chunks, and only when the public ``destroy`` is called.

Expiry does not depend on the destroy pass: every read of a table that expires
filters on its expiry against ``store.now()``, so a record past its
expiry reads as absent before it is removed. The destroy pass only gives the
space back. A table that expires registers a :data:`Destroyer`, and a pass
calls each destroyer in a ``commit`` of its own with ``DESTROY_CHUNK`` until a
call removes no row. Each chunk is a transaction of its own, so a lock is
held for a commit's length, and a pass that is cancelled or fails has
removed whole chunks and nothing else. Between two chunks the store's own
flush goes first, so rows written behind wait a chunk and not a pass.

    store.register_destroyer("jobs", expiry_destroyer(jobs, key=jobs.c.job_id,
                                                  expires=jobs.c.expires_at,
                                                  dependents=(pages.c.job_id,)))
    removed = await store.destroy_expired()
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, TypeAlias

from sqlalchemy import and_, delete, exists, select

from vfs.call_ids import floor_ulid

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Sequence

    from sqlalchemy import Column, Table

    from vfs.kernel_store.store import KernelStore, Transaction

Destroyer: TypeAlias = "Callable[[KernelStore, Transaction, datetime, int, PassCursor], Awaitable[int]]"
"""A function that removes at most its limit of expired rows in the transaction it is handed, and says how many.

It is handed the store, a transaction, the pass's one reading of the
clock, a limit, and its own :class:`PassCursor` for this pass, and removes
a parent only when its dependents are gone. A destroyer keeps no state of
its own between calls: what it needs from one chunk to the next it stages
on the cursor, which belongs to one pass and one destroyer alone.
"""

DESTROY_CHUNK: Final = 5_000
"""The rows one call of a destroyer may remove: one transaction of a pass."""

_log: Final = logging.getLogger(__name__)

_FAILED: Final = (
    "a destroy pass of the kernel store at %s failed after %d records were removed (%s); the next pass starts over"
)


class PassCursor:
    """One destroyer's place in one pass: a chunk stages it, and it holds only once that chunk commits.

    :func:`destroy_pass` makes one for each destroyer it runs, so two
    passes at once, or two destroyers of one pass, never share a place. A
    chunk that is retried or fails stages nothing the next chunk reads.
    """

    __slots__ = ("_after", "_has_staged", "_staged")

    def __init__(self) -> None:
        self._after: str | None = None
        self._staged: str | None = None
        self._has_staged = False

    @property
    def after(self) -> str | None:
        """The place the last committed chunk staged, or ``None`` before any did or after one staged ``None``."""
        return self._after

    def stage(self, value: str | None) -> None:
        """Stage *value* as the place to resume from, kept only if this chunk commits."""
        self._staged = value
        self._has_staged = True

    def discard(self) -> None:
        """Drop what the chunk staged: the pass calls it before each try of a chunk."""
        self._staged = None
        self._has_staged = False

    def promote(self) -> None:
        """Keep what the chunk staged: the pass calls it once that chunk has committed."""
        if self._has_staged:
            self._after = self._staged
        self.discard()


# ---------------------------------------------------------------------------
# A table that expires with its dependents
# ---------------------------------------------------------------------------


def expiry_destroyer(
    table: Table,
    *,
    key: Column[Any],
    expires: Column[datetime],
    dependents: Sequence[Column[Any]] = (),
) -> Destroyer:
    """A destroyer for *table*, whose rows expire at *expires*, and for the rows of other tables that name them.

    Each of *dependents* is a column of another table that holds the
    parent's *key*; that table's primary key is what its rows are deleted
    by. One call first removes, for each dependent in order, its rows that
    name an expired parent, then the expired parents that have no
    dependent row left, oldest first, each up to what is left of the
    limit. A parent is never removed before its dependents, and every
    statement binds the same few values at any size.
    """

    async def destroy(
        store: KernelStore, transaction: Transaction, now: datetime, limit: int, _cursor: PassCursor
    ) -> int:
        removed = 0
        expired = select(key).where(expires <= now)
        for column in dependents:
            if removed >= limit:
                return removed
            dependent = column.table
            primary = list(dependent.primary_key.columns)
            removed += await store.delete_where(
                transaction, dependent, key=primary, where=column.in_(expired), limit=limit - removed
            )
        if removed >= limit:
            return removed
        orphaned = and_(expires <= now, *(~exists().where(column == key) for column in dependents))
        removed += await store.delete_where(
            transaction, table, key=key, where=orphaned, limit=limit - removed, order_by=expires
        )
        return removed

    return destroy


def cutoff_and_ulid_floor(now: datetime, lifetime: timedelta) -> tuple[datetime, str] | None:
    """Compute UTC ``(cutoff, floor_ulid(cutoff))``, or ``None`` if *now - lifetime* underflows ``datetime.min``."""
    utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    try:
        cutoff = utc - lifetime
    except OverflowError:
        return None
    return (cutoff, floor_ulid(cutoff))


async def oldest_expired_ulid(
    transaction: Transaction, key: Column[Any], floor: str, *, after: str | None = None
) -> str | None:
    """Return the smallest ULID in *key* below *floor* (and above *after* when set) via its primary key."""
    predicate = key < floor if after is None else and_(key > after, key < floor)
    return (await transaction.execute(select(key).where(predicate).order_by(key).limit(1))).scalar_one_or_none()


async def delete_ulid_chunk(
    transaction: Transaction,
    *,
    table: Table,
    key: Column[Any],
    floor: str,
    limit: int,
    cursor: PassCursor,
    dependents: Sequence[Column[Any]] = (),
) -> int:
    """Delete at most *limit* rows from *table* (and *dependents*) in one two-sided ULID primary-key range."""
    after = cursor.after
    oldest = await oldest_expired_ulid(transaction, key, floor, after=after)
    if oldest is None and after is not None:
        oldest = await oldest_expired_ulid(transaction, key, floor)
    if oldest is None:
        return 0

    last = (
        await transaction.execute(
            select(key).where(key >= oldest, key < floor).order_by(key).limit(1).offset(limit - 1)
        )
    ).scalar_one_or_none()

    for dep_col in dependents:
        dep_range = (
            and_(dep_col >= oldest, dep_col < floor) if last is None else and_(dep_col >= oldest, dep_col <= last)
        )
        await transaction.execute(delete(dep_col.table).where(dep_range))

    key_range = and_(key >= oldest, key < floor) if last is None else and_(key >= oldest, key <= last)
    deleted = delete(table).where(key_range).execution_options(preserve_rowcount=True)
    cursor.stage(last)
    return (await transaction.execute(deleted)).rowcount  # ty: ignore[missing-attribute]


# ---------------------------------------------------------------------------
# A pass
# ---------------------------------------------------------------------------


async def destroy_pass(
    store: KernelStore,
    destroyers: Iterable[Destroyer],
    *,
    label: str,
    keeps_records: Callable[[], Awaitable[bool]],
    between: Callable[[], Awaitable[None]],
) -> int:
    """One pass: each destroyer in turn, a ``commit`` a chunk, until a call removes no row; the rows removed.

    *keeps_records* says whether the place holds the kernel's tables at
    all; a place that holds none is swept of nothing and given no table.
    *between* runs between two chunks, and lets the store's own flush go
    first. Each chunk commits at snapshot isolation so dependent and parent
    deletes see one view. A concurrent change to a row in a chunk's range
    makes the chunk retry; four lost tries fail the pass with its warning,
    and the next pass resumes. A pass that fails logs one ``WARNING`` and raises.
    """
    removed = 0
    try:
        if not await keeps_records():
            return 0
        now = store.now()
        for destroyer in destroyers:
            cursor = PassCursor()
            while True:
                found = await store.commit(_chunk(store, destroyer, now, cursor), repeatable=True)
                cursor.promote()
                removed += found
                if not found:
                    break
                await between()
    except Exception as failure:
        _log.warning(_FAILED, label, removed, failure)
        raise
    return removed


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _chunk(
    store: KernelStore, destroyer: Destroyer, now: datetime, cursor: PassCursor
) -> Callable[[Transaction], Awaitable[int]]:
    """The ``fn`` of one chunk's commit: one call of *destroyer*, discarding what a failed try staged."""

    async def chunk(transaction: Transaction) -> int:
        cursor.discard()
        return await destroyer(store, transaction, now, DESTROY_CHUNK, cursor)

    return chunk
