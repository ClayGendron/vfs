"""Call claims for connected MCP servers: commit before send, settle after reply, and key-range retention.

Every outbound MCP tool call commits one row in ``vfs_call_claims`` before the
request is handed to the server and settles ``answered_at``, ``exit_code``, and
``error_kind`` through :meth:`~vfs.kernel_store.store.KernelStore.record_after`
when a reply is read. A row with ``answered_at IS NULL`` marks a call whose
outcome is in doubt.

This module is not public.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import insert, update
from sqlalchemy.exc import IntegrityError

from vfs.kernel_store.destroy import cutoff_and_ulid_floor, delete_ulid_chunk

if TYPE_CHECKING:
    from datetime import datetime, timedelta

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
        bounds = cutoff_and_ulid_floor(now, lifetime)
        if bounds is None:
            return 0
        _cutoff, floor = bounds
        claims = store.tables.call_claims
        return await delete_ulid_chunk(
            transaction, table=claims, key=claims.c.call_id, floor=floor, limit=limit, cursor=cursor
        )

    return destroy
