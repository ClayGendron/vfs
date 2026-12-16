"""A rewind as the kernel stores it: the turn named and every later one removed, with what they were shown.

A rewind is one transaction of four statements, whatever the session
holds: the session's row is held, the cut is read, and the stamps and
the turns numbered at or above it are deleted.

    answer = await store.commit(lambda transaction: rewind_turns(store, transaction, ref, "msg_5"))

A rewind that put files back first hands the same transaction each
file it put back. The kept stamp of such a file names the version the
file had before the removed turns, and the file now holds that body at
a later version, so the stamp is moved to the file's vid now: the kept
turns' highest number is read, the current stamps of those paths are
read, and each that holds the earlier vid is written again.

The hold takes the session's row ``FOR UPDATE`` on Postgres, which waits
for every transaction that resolved the session and makes each later one
wait for the rewind's commit. So a flush of stamps, a start of a turn, a
shell's state and a removal are each wholly before the rewind or wholly
after it, and no read waits. On SQLite the transaction is the one
writer. Everything filed outside every turn is kept, and so is the
session's counter, so a removed turn's number is never given again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, NamedTuple

from sqlalchemy import func, select

from vfs.kernel_store.sessions import life_of, locking
from vfs.kernel_store.stamps import current_stamps, remove_stamps_from, stamp_row, write_stamps
from vfs.kernel_store.turns import SESSION_NOT_STORED, find_turn, remove_turns_from
from vfs.session_records import Rewind, not_found
from vfs.storage.request_keys import plain
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.session_records import SessionRef
    from vfs.vid import Vid

NO_SUCH_TURN: Final = (
    "this session has no turn of that id: it was never started, or a rewind removed it; nothing was rewound"
)
"""What a rewind says of a turn the session does not have. The id is not repeated."""


class PutBack(NamedTuple):
    """One file a rewind put back: its full path, its vid now, and the vid it had before the removed turns."""

    path: str
    vid: Vid | None
    before_vid: Vid | None


async def find_cut(store: KernelStore, transaction: Transaction, ref: SessionRef, before_turn: str) -> tuple[str, int]:
    """The life of *ref*'s session and the number of its turn *before_turn*, read with no lock.

    A session that is not stored, and a turn the session does not
    have, each raise ``vfs.not_found``, as :func:`rewind_turns` does.
    """
    life = await life_of(store, transaction, ref.scope)
    if life is None:
        raise not_found(SESSION_NOT_STORED, op="rewind")
    turn = await find_turn(store, transaction, ref, before_turn)
    if turn is None:
        raise not_found(NO_SUCH_TURN, op="rewind")
    return life, turn.number


async def turn_went(store: KernelStore, transaction: Transaction, ref: SessionRef, before_turn: str, life: str) -> bool:
    """Whether the session of *life* still stands and no longer has the turn *before_turn*: a rewind removed it."""
    if await life_of(store, transaction, ref.scope) != life:
        return False
    return await find_turn(store, transaction, ref, before_turn) is None


async def rewind_turns(
    store: KernelStore,
    transaction: Transaction,
    ref: SessionRef,
    before_turn: str,
    put_back: Sequence[PutBack | tuple[str, Vid | None, Vid | None]] = (),
) -> Rewind:
    """Remove the turn *before_turn* of *ref*'s session and every later one, with their stamps; what went.

    A session that is not stored, and a turn the session does not have,
    each raise ``vfs.not_found`` and remove nothing. The stamps go
    before the turns, the order in which a removed session's records go.
    Each file of *put_back* whose current stamp, once those are gone,
    holds the vid the file had before the removed turns is stamped
    again with its vid now, under the highest turn that is kept, so the
    session's next change of it is held to the version it now has. A
    stamp of any other state is left, and that change is refused until
    the file is read again.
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
    files = [PutBack(*each) for each in put_back]
    if files:
        kept = await transaction.execute(select(func.max(turns.c.number)).where(turns.c.session_key == key))
        under = kept.scalar_one_or_none() or NO_TURN
        current = await current_stamps(store, transaction, key, [each.path for each in files])
        moved = [
            stamp_row(ref, each.path, under, each.vid)
            for each in files
            if (held := current.get(plain(each.path))) is not None and _same(held.vid, each.before_vid)
        ]
        if moved:
            await write_stamps(store, transaction, moved)
    return Rewind(before_turn=before_turn, turns=removed, stamps=stamps)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _same(held: object, before: object) -> bool:
    """Whether a stamp holds the vid a file had before the removed turns."""
    return held is not None and before is not None and str(held) == str(before)
