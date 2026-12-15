"""A rewind as the kernel stores it: the turn named and every later one removed, with what they were shown.

A rewind is one transaction of four statements, whatever the session
holds: the session's row is held, the cut is read, and the stamps and
the turns numbered at or above it are deleted.

    answer = await store.commit(lambda transaction: rewind_turns(store, transaction, ref, "msg_5"))

The hold takes the session's row ``FOR UPDATE`` on Postgres, which waits
for every transaction that resolved the session and makes each later one
wait for the rewind's commit. So a flush of stamps, a start of a turn, a
shell's state and a removal are each wholly before the rewind or wholly
after it, and no read waits. On SQLite the transaction is the one
writer. Everything filed outside every turn is kept, and so is the
session's counter, so a removed turn's number is never given again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from sqlalchemy import select

from vfs.kernel_store.sessions import locking
from vfs.kernel_store.stamps import remove_stamps_from
from vfs.kernel_store.turns import SESSION_NOT_STORED, remove_turns_from
from vfs.session_records import Rewind, not_found

if TYPE_CHECKING:
    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.session_records import SessionRef

NO_SUCH_TURN: Final = (
    "this session has no turn of that id: it was never started, or a rewind removed it; nothing was rewound"
)
"""What a rewind says of a turn the session does not have. The id is not repeated."""


async def rewind_turns(store: KernelStore, transaction: Transaction, ref: SessionRef, before_turn: str) -> Rewind:
    """Remove the turn *before_turn* of *ref*'s session and every later one, with their stamps; what went.

    A session that is not stored, and a turn the session does not have,
    each raise ``vfs.not_found`` and remove nothing. The stamps go
    before the turns, the order in which a removed session's records go.
    """
    sessions, turns = store.tables.sessions, store.tables.session_turns
    live = (sessions.c.owner_id == ref.owner_id, sessions.c.id == ref.id, sessions.c.removed_at.is_(None))
    hold = locking(store, select(sessions.c.session_key).where(*live))
    key = (await transaction.execute(hold)).scalar_one_or_none()
    if key is None:
        raise not_found(SESSION_NOT_STORED, op="rewind")
    cut = select(turns.c.number).where(turns.c.session_key == key, turns.c.turn_id == before_turn)
    number = (await transaction.execute(cut)).scalar_one_or_none()
    if number is None:
        raise not_found(NO_SUCH_TURN, op="rewind")
    stamps = await remove_stamps_from(store, transaction, key, number)
    removed = await remove_turns_from(store, transaction, key, number)
    return Rewind(before_turn=before_turn, turns=removed, stamps=stamps)
