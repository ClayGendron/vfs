"""What a session was shown: the version of each file it read or left, and every statement that keeps them.

A stamp is one row of ``vfs_session_stamps``: a session, a path, the
turn it is filed under, and the vid the session holds there, or null
when it holds none. A read and a change put their stamps behind with
:func:`put_stamps`, which sends nothing, and the flush writes them with
:func:`write_stamps`. A change finds what the session holds with
:func:`session_stamps`: what still waits in this process, then one read
for the rest.

The current stamp of a path is the one stored last. Each write of a
stamp under a turn number first deletes the path's stamps of a higher
number, so the row of the highest number left is the one stored last.
A stamp may be lost: a dropped stamp costs the guard on its own path,
or one refusal that a read clears, and nothing else.

    put_stamps(store, meter, ref, [stamp_row(ref, "/notes/a.md", STAMP_TURN, vid)])
    held = await session_stamps(store, ref, ["/notes/a.md"])

A session keeps at most :data:`SESSION_STAMP_BYTES` of stamps. A
:class:`StampMeter` counts what a process puts behind for each session
and has a trim put behind when a session enters it and at each
:data:`STAMP_TRIM_BYTES`; :func:`write_trims` measures a session and
removes its lowest turns first, down to three quarters of the bound.
"""

from __future__ import annotations

import itertools
from collections import OrderedDict
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import LargeBinary, and_, cast, delete, func, literal, null, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from vfs.kernel_store.behind import BehindKind
from vfs.kernel_store.sessions import find, resolve
from vfs.storage.request_keys import plain

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import ColumnElement

    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.session_records import SessionRef, SessionScope
    from vfs.vid import Vid

STAMP_TURN: Final = 0
"""The number a stamp is filed under by a handle in no turn; it is always live."""

STAMP_FORGET_RANGES: Final = 200
"""The most directories one statement of a forgetting names: a fan of ranges both engines take in one expression."""

SESSION_STAMP_BYTES: Final = 16 * 1024 * 1024
"""The most a session's stamps are charged before a trim removes its earliest turns."""

STAMP_ROW_BYTES: Final = 256
"""What a stamp is charged beside its path and its request id: above a row's cost on either engine, with its key."""

STAMP_TRIM_BYTES: Final = 1024 * 1024
"""The bytes of stamps a process puts behind for one session between two trims of it."""

STAMP_TRIM_ROWS: Final = 5_000
"""The most rows one statement of a trim removes from inside a turn."""

STAMP_COUNTED_SESSIONS: Final = 4_096
"""The most sessions a meter counts; past it the one charged longest ago gives way, and is trimmed when it returns."""

STAMP_TRIMS_A_FLUSH: Final = 8
"""The most sessions one flush trims; the rest are put behind again and wait their turn."""

# The characters of a request id, which is ASCII: what a keyed stamp is charged for it.
_REQUEST_ID_BYTES: Final = 64

_KEY: Final = ("session_key", "path", "turn_number")
_VALUES: Final = ("vid", "request_key", "held")


class Stamp(NamedTuple):
    """What a session holds of one path: the vid it was shown or left, and the keyed change that left it."""

    vid: Vid | None
    """The version the session holds, or ``None``: it was shown that no file is there, or it forgot."""
    request_key: str | None
    """The request id of the keyed change that left the stamp, or ``None``."""
    held: Vid | None
    """The vid that keyed change's precondition was filled with at this path, or ``None`` when it filled none."""


class TurnSize(NamedTuple):
    """What one turn's stamps of a session are charged: its number, its rows and their bytes."""

    turn_number: int
    rows: int
    charged: int


# ---------------------------------------------------------------------------
# Writing stamps behind
# ---------------------------------------------------------------------------


def stamp_row(
    ref: SessionRef,
    path: str,
    turn_number: int,
    vid: Vid | str | None,
    *,
    request_key: str | None = None,
    held: Vid | str | None = None,
) -> dict[str, object]:
    """One stamp as it is put behind: the session by its ref, the path, the turn, and what the session holds."""
    return {
        "owner_id": ref.owner_id,
        "id": ref.id,
        "path": plain(path),
        "turn_number": turn_number,
        "vid": vid,
        "request_key": request_key,
        "held": held,
        "ref": ref,
    }


async def write_stamps(store: KernelStore, transaction: Transaction, rows: Sequence[Mapping[str, Any]]) -> None:
    """Store one flush of stamps: the keys read, the stamps above each row deleted, then one upsert.

    A row whose session is not stored is dropped. The deletes go one for
    each turn number among the rows, in ascending order, and the upsert
    after the last, so the row a flush writes is the current one of its
    path. The upsert keeps no ``newest``: the last to arrive wins, since
    every stamp is a version the session was shown or left itself.
    """
    keys = await resolve(store, transaction, {row["ref"] for row in rows})
    stamps = store.tables.stamps
    stored: list[dict[str, object]] = []
    above: dict[Any, list[tuple[int, object]]] = {}
    for row in rows:
        key = keys.get((row["owner_id"], row["id"]))
        if key is None:
            continue
        stored.append({"session_key": key, "path": row["path"], "turn_number": row["turn_number"]})
        stored[-1].update({name: row[name] for name in _VALUES})
        above.setdefault(row["turn_number"], []).append((key, row["path"]))
    for number in sorted(above):
        for chunk in store.key_chunks(above[number], width=2):
            named = tuple_(stamps.c.session_key, stamps.c.path).in_(chunk)
            await transaction.execute(delete(stamps).where(stamps.c.turn_number > number, named))
    if stored:
        await store.upsert_rows(transaction, stamps, stored, key=_KEY, update=_VALUES)


STAMPS: Final = BehindKind(name="stamps", write=write_stamps, key=("owner_id", "id", "path"))
"""A stamp, written behind; a later stamp of a path replaces a waiting one, whatever its turn."""


class StampMeter:
    """The bytes of stamps this process has put behind for each session since its last trim.

    It holds at most :data:`STAMP_COUNTED_SESSIONS` sessions, and the
    one charged longest ago gives way to a new one. It keeps the counter
    that orders the trims put behind.
    """

    def __init__(self) -> None:
        self._charged: OrderedDict[SessionScope, int] = OrderedDict()
        self._seq = itertools.count(1)

    def charge(self, scope: SessionScope, rows: Sequence[Mapping[str, object]]) -> bool:
        """Add what *rows* are charged to *scope*'s count, and say whether a trim of the session is due.

        A trim is due when the session enters the meter and each time
        its count reaches :data:`STAMP_TRIM_BYTES`, where it starts again.
        """
        entered = scope not in self._charged
        count = self._charged.pop(scope, 0) + sum(_charge(row) for row in rows)
        due = entered or count >= STAMP_TRIM_BYTES
        self._charged[scope] = 0 if count >= STAMP_TRIM_BYTES else count
        while len(self._charged) > STAMP_COUNTED_SESSIONS:
            self._charged.popitem(last=False)
        return due

    def forget(self, scope: SessionScope) -> None:
        """Take a removed session out of the meter."""
        self._charged.pop(scope, None)

    def next_seq(self) -> int:
        """The next place in the order of trims put behind by this process."""
        return next(self._seq)


def put_stamps(store: KernelStore, meter: StampMeter, ref: SessionRef, rows: Sequence[Mapping[str, Any]]) -> None:
    """Put *rows*, stamps of *ref*'s session, behind, and a trim of it when the meter says one is due.

    It sends nothing and awaits nothing. A trim put while one of the
    session still waits keeps the waiting row's place.
    """
    store.put_behind(STAMPS, rows, scope=ref.scope)
    if not meter.charge(ref.scope, rows):
        return
    waiting = store.waiting_behind(STAMP_TRIMS, keys=[ref.scope])
    seq = waiting[-1]["seq"] if waiting else meter.next_seq()
    trim = {"owner_id": ref.owner_id, "id": ref.id, "ref": ref, "seq": seq}
    store.put_behind(STAMP_TRIMS, [trim], scope=ref.scope)


# ---------------------------------------------------------------------------
# Reading what a session holds
# ---------------------------------------------------------------------------


async def current_stamps(
    store: KernelStore, transaction: Transaction, session_key: int, paths: Sequence[str]
) -> dict[str, Stamp]:
    """The current stamp of each of *paths* the session holds one for: the row of its highest turn.

    A path with no row is left out. A path whose current row holds no
    vid is answered with a :class:`Stamp` whose ``vid`` is ``None``.
    """
    stamps = store.tables.stamps
    later = stamps.alias("later")
    highest = (
        select(func.max(later.c.turn_number))
        .where(later.c.session_key == stamps.c.session_key, later.c.path == stamps.c.path)
        .scalar_subquery()
    )
    found: dict[str, Stamp] = {}
    for chunk in store.key_chunks(sorted({plain(path) for path in paths})):
        named = and_(stamps.c.session_key == session_key, stamps.c.path.in_(chunk), stamps.c.turn_number == highest)
        read = select(stamps.c.path, stamps.c.vid, stamps.c.request_key, stamps.c.held).where(named)
        found.update({row.path: Stamp(row.vid, row.request_key, row.held) for row in await transaction.execute(read)})
    return found


async def session_stamps(store: KernelStore, ref: SessionRef, paths: Sequence[str]) -> dict[str, Stamp]:
    """What *ref*'s session holds of each of *paths*: the stamp that waits in this process, else the one stored.

    A path whose stamp waits needs no statement, and when every path
    waits none is sent. The rest are read in one ``query``: the
    session's key and their current stamps. A session that is not stored
    holds nothing. A store that cannot be reached raises
    :class:`~vfs.kernel_store.store.KernelStoreUnavailable`.
    """
    names = [plain(path) for path in paths]
    held: dict[str, Stamp] = {}
    # The rows come in the order they were put, so the last row of a path is its latest.
    for row in store.waiting_behind(STAMPS, keys=[(ref.owner_id, ref.id, path) for path in names]):
        held[row["path"]] = Stamp(row["vid"], row["request_key"], row["held"])  # ty: ignore[invalid-argument-type, invalid-assignment]
    rest = [path for path in names if path not in held]
    if not rest:
        return held

    async def read(transaction: Transaction) -> dict[str, Stamp]:
        key = await find(store, transaction, ref)
        return {} if key is None else await current_stamps(store, transaction, key, rest)

    held.update(await store.query(read))
    return held


# ---------------------------------------------------------------------------
# Forgetting what is beneath a directory
# ---------------------------------------------------------------------------


async def forget_beneath(
    store: KernelStore, transaction: Transaction, ref: SessionRef, directories: Sequence[str], turn_number: int
) -> None:
    """Leave *ref*'s session holding no vid at any path beneath *directories*, filed under *turn_number*.

    Two statements for each :data:`STAMP_FORGET_RANGES` directories: the
    delete of the stamps above the number in those ranges, then a null
    stamp under the number for each path whose current stamp holds a
    vid. A path beside a directory, however its name begins, is not
    touched, and a session that is not stored is sent nothing. The
    caller drains the session's waiting stamps first.
    """
    key = (await resolve(store, transaction, [ref])).get(ref.scope)
    if key is None:
        return
    stamps = store.tables.stamps
    later = stamps.alias("later")
    highest = (
        select(func.max(later.c.turn_number))
        .where(later.c.session_key == stamps.c.session_key, later.c.path == stamps.c.path)
        .scalar_subquery()
    )
    insert = sqlite_insert if store.dialect_name == "sqlite" else postgres_insert
    names = sorted({plain(directory) for directory in directories})
    for start in range(0, len(names), STAMP_FORGET_RANGES):
        beneath = or_(*(_beneath(stamps.c.path, name) for name in names[start : start + STAMP_FORGET_RANGES]))
        ours = stamps.c.session_key == key
        await transaction.execute(delete(stamps).where(ours, stamps.c.turn_number > turn_number, beneath))
        held = select(stamps.c.session_key, stamps.c.path, literal(turn_number), null(), null(), null()).where(
            ours, beneath, stamps.c.vid.is_not(None), stamps.c.turn_number == highest
        )
        forgotten = insert(stamps).from_select([*_KEY, *_VALUES], held)
        nothing = dict.fromkeys(_VALUES)
        await transaction.execute(forgotten.on_conflict_do_update(index_elements=list(_KEY), set_=nothing))


# ---------------------------------------------------------------------------
# The trim
# ---------------------------------------------------------------------------


async def stamp_bytes(store: KernelStore, transaction: Transaction, session_key: int) -> list[TurnSize]:
    """What each turn's stamps of the session are charged, lowest turn first: one read through the key.

    A row is charged the bytes of its path and of its request id, and
    :data:`STAMP_ROW_BYTES`. A path is measured in bytes on both engines.
    """
    stamps = store.tables.stamps
    if store.dialect_name == "sqlite":
        path_bytes = func.length(cast(stamps.c.path, LargeBinary))
    else:
        path_bytes = func.octet_length(stamps.c.path)  # pragma: no cover - the Postgres leg runs it
    charged = path_bytes + func.coalesce(func.length(stamps.c.request_key), 0) + STAMP_ROW_BYTES
    measure = (
        select(stamps.c.turn_number, func.count(), func.sum(charged))
        .where(stamps.c.session_key == session_key)
        .group_by(stamps.c.turn_number)
        .order_by(stamps.c.turn_number)
    )
    return [TurnSize(number, rows, int(total)) for number, rows, total in await transaction.execute(measure)]


async def write_trims(store: KernelStore, transaction: Transaction, rows: Sequence[Mapping[str, Any]]) -> None:
    """Trim the :data:`STAMP_TRIMS_A_FLUSH` sessions put first among *rows*, and put the rest behind again.

    A session at or under :data:`SESSION_STAMP_BYTES` is measured and
    left. One over it loses whole turns, the lowest first, while more
    than one is left and it is over three quarters of the bound, and
    then rows of the last turn in path order. Inside one turn an early
    stamp cannot be told from a late one.
    """
    ordered = sorted(rows, key=lambda row: row["seq"])
    now, later = ordered[:STAMP_TRIMS_A_FLUSH], ordered[STAMP_TRIMS_A_FLUSH:]
    for row in later:
        store.put_behind(STAMP_TRIMS, [row], scope=(row["owner_id"], row["id"]))
    keys = await resolve(store, transaction, [row["ref"] for row in now])
    for row in now:
        key = keys.get((row["owner_id"], row["id"]))
        if key is not None:
            await _trim(store, transaction, key)


STAMP_TRIMS: Final = BehindKind(name="stamp_trims", write=write_trims, key=("owner_id", "id"))
"""A session whose stamps are due a measure, written behind after the stamps of its flush."""


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _charge(row: Mapping[str, object]) -> int:
    """What one stamp put behind is charged: its path's bytes, its request id's, and the row's own."""
    keyed = _REQUEST_ID_BYTES if row["request_key"] is not None else 0
    return len(str(row["path"]).encode("utf-8", "surrogatepass")) + keyed + STAMP_ROW_BYTES


def _beneath(path: Any, directory: str) -> ColumnElement[bool]:
    """Whether *path* is beneath *directory*: from the directory and a separator to the byte after the separator."""
    lower = directory if directory.endswith("/") else f"{directory}/"
    return and_(path >= lower, path < f"{lower[:-1]}0")


async def _trim(store: KernelStore, transaction: Transaction, session_key: int) -> None:
    """Measure one session and, when it is over the bound, remove down to three quarters of it."""
    stamps = store.tables.stamps
    turns = await stamp_bytes(store, transaction, session_key)
    total = sum(turn.charged for turn in turns)
    if total <= SESSION_STAMP_BYTES:
        return
    target = SESSION_STAMP_BYTES * 3 // 4
    ours = stamps.c.session_key == session_key
    cut: int | None = None
    while len(turns) > 1 and total > target:
        lowest = turns.pop(0)
        total -= lowest.charged
        cut = lowest.turn_number
    if cut is not None:
        await transaction.execute(delete(stamps).where(ours, stamps.c.turn_number <= cut))
    if total <= target:
        return
    last = turns[0]
    # The rows over three quarters, at the turn's mean charge, rounded up.
    left = -(-(total - target) * last.rows // last.charged)
    key = (stamps.c.session_key, stamps.c.path, stamps.c.turn_number)
    inside = and_(ours, stamps.c.turn_number == last.turn_number)
    removed = left
    # A pass that removes nothing ends the trim: another process removed the rows it measured.
    while left > 0 and removed:
        limit = min(STAMP_TRIM_ROWS, left)
        removed = await store.delete_where(
            transaction, stamps, key=key, where=inside, limit=limit, order_by=stamps.c.path
        )
        left -= removed
