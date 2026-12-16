"""Call claims for connected MCP servers: commit before send, settle after reply, and key-range retention.

Every outbound MCP tool call commits one row in ``vfs_call_claims`` before the
request is handed to the server and settles ``answered_at``, ``exit_code``, and
``error_kind`` through :meth:`~vfs.kernel_store.store.KernelStore.record_after`
when a reply is read. A row with ``answered_at IS NULL`` marks a call whose
outcome is in doubt.

This module is not public.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import and_, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from vfs.call_ids import floor_ulid

if TYPE_CHECKING:
    from sqlalchemy import Table

    from vfs.kernel_store.destroy import Destroyer, PassCursor
    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.results import ResultError


class ClaimConflictError(Exception):
    """Raised when ``vfs_call_claims`` already holds a row for ``call_id``."""

    def __init__(self, call_id: str) -> None:
        super().__init__(f"call id {call_id!r} is already claimed")
        self.call_id = call_id


async def commit_claim(
    store: KernelStore,
    *,
    call_id: str,
    server: str,
    tool: str,
    actor: str,
    actor_kind: str,
    session_owner_id: str | None,
    session_id: str | None,
) -> None:
    """Commit one unsettled claim row in ``vfs_call_claims`` before handing a call to a server."""
    claims = store.tables.call_claims

    async def _insert(transaction: Transaction) -> None:
        row = {
            "call_id": call_id,
            "claimed_at": store.now(),
            "server": server,
            "tool": tool,
            "actor": actor,
            "actor_kind": actor_kind,
            "session_owner_id": session_owner_id,
            "session_id": session_id,
            "answered_at": None,
            "exit_code": None,
            "error_kind": None,
        }
        try:
            await transaction.execute(insert(claims).values(row))
        except IntegrityError as exc:
            raise ClaimConflictError(call_id) from exc

    await store.commit(_insert)


async def settle_claim(
    store: KernelStore,
    *,
    call_id: str,
    exit_code: int,
    error_kind: str | None,
) -> ResultError | None:
    """Record ``answered_at``, ``exit_code``, and ``error_kind`` on a claim via ``record_after``."""
    claims = store.tables.call_claims

    async def _update(transaction: Transaction) -> None:
        await transaction.execute(
            update(claims)
            .where(claims.c.call_id == call_id)
            .values(answered_at=store.now(), exit_code=exit_code, error_kind=error_kind)
        )

    return await store.record_after(_update)


def claims_destroyer(lifetime: timedelta) -> Destroyer:
    """Remove expired ``vfs_call_claims`` rows in bounded primary-key ranges matching ``calls_destroyer``."""

    async def destroy(
        store: KernelStore, transaction: Transaction, now: datetime, limit: int, cursor: PassCursor
    ) -> int:
        floor = _floor_for(now, lifetime)
        if floor is None:
            return 0
        claims = store.tables.call_claims

        after = cursor.after
        oldest = await _oldest_expired_claim_id(transaction, claims, floor, after=after)
        if oldest is None and after is not None:
            oldest = await _oldest_expired_claim_id(transaction, claims, floor)
        if oldest is None:
            return 0

        last = (
            await transaction.execute(
                select(claims.c.call_id)
                .where(claims.c.call_id >= oldest, claims.c.call_id < floor)
                .order_by(claims.c.call_id)
                .limit(1)
                .offset(limit - 1)
            )
        ).scalar_one_or_none()

        if last is None:
            claim_range = and_(claims.c.call_id >= oldest, claims.c.call_id < floor)
        else:
            claim_range = and_(claims.c.call_id >= oldest, claims.c.call_id <= last)

        deleted = delete(claims).where(claim_range).execution_options(preserve_rowcount=True)
        cursor.stage(last)
        return (await transaction.execute(deleted)).rowcount  # ty: ignore[missing-attribute]

    return destroy


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _floor_for(now: datetime, lifetime: timedelta) -> str | None:
    """Return ``floor_ulid(now - lifetime)`` in UTC, or ``None`` if subtraction underflows ``datetime.min``."""
    utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    try:
        cutoff = utc - lifetime
    except OverflowError:
        return None
    return floor_ulid(cutoff)


async def _oldest_expired_claim_id(
    transaction: Transaction, claims: Table, floor: str, *, after: str | None = None
) -> str | None:
    """Return the smallest ``call_id`` in ``vfs_call_claims`` below *floor* (and above *after* when set)."""
    predicate = claims.c.call_id < floor if after is None else and_(claims.c.call_id > after, claims.c.call_id < floor)
    return (
        await transaction.execute(select(claims.c.call_id).where(predicate).order_by(claims.c.call_id).limit(1))
    ).scalar_one_or_none()
