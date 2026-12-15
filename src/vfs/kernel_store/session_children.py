"""The rows that depend on a session, and the statement that removes each sort when the session is reclaimed.

A removed session is first a marker, and the reclaim deletes what
depends on it before the marker itself. Each function here deletes at
most its limit of one sort of dependent row, by the session's key, and
says how many went, so a reclaim is a chunk at a time however much a
session held. The module imports the store and the tables alone, so the
module that orders these steps imports it with no cycle.

    removed = await remove_stamps(store, transaction, session_key, DESTROY_CHUNK)
    removed = await remove_turns(store, transaction, session_key, DESTROY_CHUNK)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vfs.kernel_store.store import KernelStore, Transaction

# ---------------------------------------------------------------------------
# What a session was shown
# ---------------------------------------------------------------------------


async def remove_stamps(store: KernelStore, transaction: Transaction, session_key: int, limit: int) -> int:
    """Delete at most *limit* stamps of the session *session_key*, and return how many went."""
    stamps = store.tables.stamps
    key = (stamps.c.session_key, stamps.c.path, stamps.c.turn_number)
    return await store.delete_where(
        transaction, stamps, key=key, where=stamps.c.session_key == session_key, limit=limit
    )


# ---------------------------------------------------------------------------
# A session's turns
# ---------------------------------------------------------------------------


async def remove_turns(store: KernelStore, transaction: Transaction, session_key: int, limit: int) -> int:
    """Delete at most *limit* turns of the session *session_key*, lowest number first, and return how many went.

    The row that holds what the session's shell kept outside any turn goes with the others.
    """
    turns = store.tables.session_turns
    return await store.delete_where(
        transaction,
        turns,
        key=(turns.c.session_key, turns.c.number),
        where=turns.c.session_key == session_key,
        limit=limit,
        order_by=turns.c.number,
    )
