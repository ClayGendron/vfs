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

    put_stamps(store, meter, ref, [stamp_row(ref, "/notes/a.md", NO_TURN, vid)])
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

from sqlalchemy import LargeBinary, and_, cast, delete, func, insert, literal, null, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from vfs.kernel_store.behind import BehindKind
from vfs.kernel_store.sessions import find, resolve
from vfs.kernel_store.turns import find_in_turn, live_numbers, turn_is_live
from vfs.models.kernel_rows import REQUEST_ID_LENGTH
from vfs.storage.request_keys import plain
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import ColumnElement, ScalarSelect, Table

    from vfs.kernel_store.store import KernelStore, Transaction
    from vfs.session_records import SessionRef, SessionScope
    from vfs.vid import Vid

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


class TurnStamps(NamedTuple):
    """What a call in a turn finds: the stamps the session holds, and whether the call's turn still stands."""

    stamps: dict[str, Stamp]
    """The session's stamp of each path asked for that it holds one of."""
    live: bool
    """``False`` when the session is stored and a rewind removed the call's turn."""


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
    """Store one flush of stamps: the keys read, the live turns read, the stamps above each row deleted, one upsert.

    A row whose session is not stored is dropped, and so is a row filed
    under a turn a rewind removed: the turns are read after the keys and
    before any delete, so a late stamp of a removed turn deletes nothing
    and is never current. A flush whose rows are all outside every turn
    sends no read of the turns. The deletes go one for each turn number
    among the rows, in ascending order, and the upsert after the last,
    so the row a flush writes is the current one of its path. The upsert
    keeps no ``newest``: the last to arrive wins, since every stamp is a
    version the session was shown or left itself.
    """
    keys = await resolve(store, transaction, {row["ref"] for row in rows})
    stamps = store.tables.stamps
    named = [(keys.get((row["owner_id"], row["id"])), row) for row in rows]
    in_turns = {(key, row["turn_number"]) for key, row in named if key is not None and row["turn_number"] > NO_TURN}
    live = await live_numbers(store, transaction, sorted(in_turns)) if in_turns else in_turns
    stored: list[dict[str, object]] = []
    above: dict[Any, list[tuple[int, object]]] = {}
    for key, row in named:
        if key is None or (row["turn_number"] > NO_TURN and (key, row["turn_number"]) not in live):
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
    highest = _highest_turn(stamps)
    found: dict[str, Stamp] = {}
    for chunk in store.key_chunks(sorted({plain(path) for path in paths})):
        named = and_(stamps.c.session_key == session_key, stamps.c.path.in_(chunk), stamps.c.turn_number == highest)
        read = select(stamps.c.path, stamps.c.vid, stamps.c.request_key, stamps.c.held).where(named)
        found.update({row.path: Stamp(row.vid, row.request_key, row.held) for row in await transaction.execute(read)})
    return found


async def session_stamps(store: KernelStore, ref: SessionRef, paths: Sequence[str]) -> dict[str, Stamp]:
    """What *ref*'s session holds of each of *paths*, for a call outside every turn; see :func:`stamps_in_turn`."""
    return (await stamps_in_turn(store, ref, paths, NO_TURN)).stamps


async def stamps_in_turn(store: KernelStore, ref: SessionRef, paths: Sequence[str], number: int) -> TurnStamps:
    """What *ref*'s session holds of each of *paths*, and whether the turn *number* of the call still stands.

    A path whose stamp waits in this process needs no read of the
    stamps, and the rest are read in the one ``query`` this sends: the
    session's key and their current stamps. A call in a turn always
    sends that query, which reads in one statement whether its turn has
    a row; when a rewind removed it, no stamp is answered and ``live``
    is false. A waiting stamp filed under another turn is used only
    while that turn has a row, which the same query reads; a path whose
    waiting stamp names a removed turn is read from the store as if
    nothing waited. A call outside every turn whose paths all wait under
    0 sends nothing. A session that is not stored holds nothing stored.
    A store that cannot be reached raises
    :class:`~vfs.kernel_store.store.KernelStoreUnavailable`.
    """
    names = [name for name in map(plain, paths) if _storable(name)]
    waiting: dict[str, Mapping[str, Any]] = {}
    # The rows come in the order they were put, so the last row of a path is its latest.
    keys = [(ref.owner_id, ref.id, path) for path in names]
    for row in store.waiting_behind(STAMPS, keys=keys) if names else ():
        waiting[row["path"]] = row  # ty: ignore[invalid-assignment]
    others = sorted({row["turn_number"] for row in waiting.values()} - {NO_TURN, number})
    rest = [path for path in names if path not in waiting]
    if number == NO_TURN and not others and not rest:
        return TurnStamps({path: _waiting_stamp(row) for path, row in waiting.items()}, live=True)

    async def read(transaction: Transaction) -> tuple[dict[str, Stamp], bool, set[int]]:
        if number == NO_TURN:
            key, live = await find(store, transaction, ref), True
        else:
            key, live = await find_in_turn(store, transaction, ref, number)
        if key is None:
            return {}, True, set()
        if not live:
            return {}, False, set()
        dead: set[int] = set()
        if others:
            alive = await live_numbers(store, transaction, [(key, other) for other in others])
            dead = {other for other in others if (key, other) not in alive}
        again = [*rest, *(path for path, row in waiting.items() if row["turn_number"] in dead)]
        return (await current_stamps(store, transaction, key, again) if again else {}), True, dead

    stored, live, dead = await store.query(read)
    if not live:
        return TurnStamps({}, live=False)
    held = {path: _waiting_stamp(row) for path, row in waiting.items() if row["turn_number"] not in dead}
    held.update(stored)
    return TurnStamps(held, live=True)


# ---------------------------------------------------------------------------
# Forgetting what is beneath a directory, and what a rewind removes
# ---------------------------------------------------------------------------


async def remove_stamps_from(store: KernelStore, transaction: Transaction, session_key: int, number: int) -> int:
    """Delete the stamps of the session *session_key* filed under *number* or more; return how many went.

    One statement, which visits every stamp of the session by the prefix
    of the table's key: the key holds the path before the turn, so the
    cost is the session's stamps and not the stamps removed. An index on
    the session and the turn would make it the stamps removed, at one
    more entry for every stamp written.
    """
    stamps = store.tables.stamps
    gone = delete(stamps).where(stamps.c.session_key == session_key, stamps.c.turn_number >= number)
    return (await transaction.execute(gone)).rowcount  # ty: ignore[missing-attribute]


async def copy_stamps(store: KernelStore, transaction: Transaction, src: int, new: int, cut: int, limit: int) -> int:
    """Copy at most *limit* more stamps of the session *src* filed below the turn *cut* to the session *new*.

    Two statements: the last stamp *new* holds in the order of the
    table's key, then one ``INSERT … SELECT`` of the rows after it in
    that order, read through the key. Every column of the table is
    copied as it stands, with *new* in place of the session's key. No
    turn is tested for being live, since no stamp of a removed turn is
    stored. Returns how many rows were copied, which is fewer than
    *limit* when none is left.
    """
    stamps = store.tables.stamps
    position = tuple_(stamps.c.path, stamps.c.turn_number)
    last = select(stamps.c.path, stamps.c.turn_number).where(stamps.c.session_key == new)
    after = (
        await transaction.execute(last.order_by(stamps.c.path.desc(), stamps.c.turn_number.desc()).limit(1))
    ).first()
    after_path, after_turn = ("", NO_TURN - 1) if after is None else (after.path, after.turn_number)
    carried = [literal(new) if column.name == "session_key" else column for column in stamps.columns]
    rows = (
        select(*carried)
        .where(
            stamps.c.session_key == src,
            position > tuple_(literal(after_path), literal(after_turn)),
            stamps.c.turn_number < cut,
        )
        .order_by(stamps.c.path, stamps.c.turn_number)
        .limit(limit)
    )
    names = [column.name for column in stamps.columns]
    # Not every driver counts the rows of an insert unless it is asked to.
    copy = insert(stamps).from_select(names, rows).execution_options(preserve_rowcount=True)
    return (await transaction.execute(copy)).rowcount  # ty: ignore[missing-attribute]


async def forget_beneath(
    store: KernelStore, transaction: Transaction, ref: SessionRef, directories: Sequence[str], turn_number: int
) -> None:
    """Leave *ref*'s session holding no vid at any path beneath *directories*, filed under *turn_number*.

    Two statements for each :data:`STAMP_FORGET_RANGES` directories: the
    delete of the stamps above the number in those ranges, then a null
    stamp under the number for each path whose current stamp holds a
    vid. Each statement tests that the number still counts, so a
    forgetting filed under a turn a rewind removed deletes nothing and
    writes nothing. A path beside a directory, however its name begins,
    is not touched, and a session that is not stored is sent nothing.
    The caller drains the session's waiting stamps first.
    """
    key = (await resolve(store, transaction, [ref])).get(ref.scope)
    if key is None:
        return
    stamps = store.tables.stamps
    highest = _highest_turn(stamps)
    insert = sqlite_insert if store.dialect_name == "sqlite" else postgres_insert
    names = sorted({plain(directory) for directory in directories})
    for start in range(0, len(names), STAMP_FORGET_RANGES):
        beneath = or_(*(_beneath(stamps.c.path, name) for name in names[start : start + STAMP_FORGET_RANGES]))
        ours = stamps.c.session_key == key
        live = turn_is_live(store.tables, literal(key), literal(turn_number))
        await transaction.execute(delete(stamps).where(ours, stamps.c.turn_number > turn_number, beneath, live))
        held = select(stamps.c.session_key, stamps.c.path, literal(turn_number), null(), null(), null()).where(
            ours, beneath, stamps.c.vid.is_not(None), stamps.c.turn_number == highest, live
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


def _storable(path: str) -> bool:
    """Whether *path* is text a store keeps; one with a lone surrogate is no path, and holds no stamp."""
    try:
        path.encode()
    except UnicodeEncodeError:
        return False
    return True


def _waiting_stamp(row: Mapping[str, Any]) -> Stamp:
    return Stamp(row["vid"], row["request_key"], row["held"])


def _highest_turn(stamps: Table) -> ScalarSelect[int]:
    """The highest turn number a row's session holds a stamp of the row's path under."""
    later = stamps.alias("later")
    return (
        select(func.max(later.c.turn_number))
        .where(later.c.session_key == stamps.c.session_key, later.c.path == stamps.c.path)
        .scalar_subquery()
    )


def _charge(row: Mapping[str, object]) -> int:
    """What one stamp put behind is charged: its path's bytes, its request id's, and the row's own."""
    # A request id is ASCII, so its characters are its bytes.
    keyed = REQUEST_ID_LENGTH if row["request_key"] is not None else 0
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
