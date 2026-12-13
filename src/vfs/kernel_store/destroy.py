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
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Final, TypeAlias

from sqlalchemy import and_, exists, select

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Sequence
    from datetime import datetime

    from sqlalchemy import Column, Table

    from vfs.kernel_store.store import KernelStore, Transaction

Destroyer: TypeAlias = "Callable[[KernelStore, Transaction, datetime, int], Awaitable[int]]"
"""A function that removes at most its limit of expired rows in the transaction it is handed, and says how many.

It is handed the store, a transaction, the pass's one reading of the
clock and a limit, and removes a parent only when its dependents are gone.
"""

DESTROY_CHUNK: Final = 5_000
"""The rows one call of a destroyer may remove: one transaction of a pass."""

_log: Final = logging.getLogger(__name__)

_FAILED: Final = (
    "a destroy pass of the kernel store at %s failed after %d records were removed (%s); the next pass starts over"
)


class _PassCursor:
    """Per-pass cursor map whose staged values promote only after their chunk commits."""

    __slots__ = ("committed", "staged")

    def __init__(self) -> None:
        self.committed: dict[str, str | None] = {}
        self.staged: dict[str, str | None] = {}


_PASS_CURSOR: Final[ContextVar[_PassCursor | None]] = ContextVar("vfs_destroy_pass_cursor", default=None)


def pass_cursor_after(key: str) -> str | None:
    """Return the committed cursor for *key* in the active :func:`destroy_pass`, or ``None``."""
    cursor = _PASS_CURSOR.get()
    return None if cursor is None else cursor.committed.get(key)


def stage_pass_cursor(key: str, value: str | None) -> None:
    """Stage *value* as the cursor for *key* in the active pass; promoted only after commit."""
    cursor = _PASS_CURSOR.get()
    if cursor is not None:
        cursor.staged[key] = value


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

    async def destroy(store: KernelStore, transaction: Transaction, now: datetime, limit: int) -> int:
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
    cursor = _PassCursor()
    token = _PASS_CURSOR.set(cursor)
    try:
        if not await keeps_records():
            return 0
        now = store.now()
        for destroyer in destroyers:
            while True:
                found = await store.commit(_chunk(store, destroyer, now, cursor), repeatable=True)
                cursor.committed.update(cursor.staged)
                cursor.staged.clear()
                removed += found
                if not found:
                    break
                await between()
    except Exception as failure:
        _log.warning(_FAILED, label, removed, failure)
        raise
    finally:
        _PASS_CURSOR.reset(token)
    return removed


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _chunk(
    store: KernelStore, destroyer: Destroyer, now: datetime, cursor: _PassCursor
) -> Callable[[Transaction], Awaitable[int]]:
    """The ``fn`` of one chunk's commit: one call of *destroyer*, clearing staged cursors on each retry."""

    async def chunk(transaction: Transaction) -> int:
        cursor.staged.clear()
        return await destroyer(store, transaction, now, DESTROY_CHUNK)

    return chunk
