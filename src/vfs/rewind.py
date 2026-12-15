"""A rewind that puts files back: the plan, the questions to the policies, the walk, the undo and the report.

A session's changes are recorded on the mount they changed, a row for
each entry. A rewind with files reads the rows of the removed turns,
lays out one step for each row still to undo, newest first, and sends
nothing until every step is known to be possible::

    answer = await rewind_files(kernel, ref, authority, "msg_5", preview=False)
    answer.files.rows  # one row for each entry put back
    answer.edges  # edge changes of those turns, which are left

It is all or nothing. A reason one entry cannot go back is a block, and
one block on any mount stops the whole rewind with a report of every
block. A step refused after the plan, because another caller changed
something in between, stops the walk, and the walk then undoes what it
sent, newest first, before the rewind raises. The session's memory is
rewound last, in one commit that also moves the kept stamp of each file
put back.

Every step is an ordinary call of ``write``, ``delete``, ``restore`` or
``move`` as the handle's authority, held to the vid the entry was last
left at, so a step never lands on an entry somebody else changed.

The plan holds every row of the removed turns and one small record for
each entry, about 500 bytes a row. A directory's move, delete or restore
looks up what stands beneath it in an index of each entry's ancestors,
and a path is read through the directory moves laid out before it, one
comparison a move; a session that moved thousands of directories pays
that product. The direction for such a session is a plan made and
walked one mount at a time, from the record's index by entry.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from vfs import decisions, judging, steps
from vfs.call_ids import SessionLabel, session_scope
from vfs.exceptions import exception_for_kind
from vfs.kernel_store.rewinds import NO_SUCH_TURN, find_cut, rewind_turns, turn_went
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.models import Change, Entry, EntryRow
from vfs.mounts import admits_refusal
from vfs.ops import TwoPathOperation
from vfs.paths import MAX_SEGMENT_LENGTH, Path, byte_length, is_within, parent_of, rebase_overflows
from vfs.result_errors import ErrorKind, ResultError
from vfs.results import Rows, classified
from vfs.session_ids import session_error
from vfs.session_records import Rewind, not_found
from vfs.storage.protocol import ResolvedPair, SupportsSessionChanges
from vfs.storage.session_changes import (
    CHANGES_PAGE_MAX,
    VersionReadTarget,
    records_changes,
    rewind_undoes,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Coroutine, Iterable, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.decisions import PolicySet
    from vfs.kernel_store.store import KernelStore
    from vfs.mounts import Mount
    from vfs.ops import Op
    from vfs.paths import ObjectKind
    from vfs.session_records import SessionRef
    from vfs.storage.session_changes import Beneath, ChangeCursor, EntryNow, PathNow, SessionChange
    from vfs.vid import Vid

REWIND_BATCH: Final = 250
"""The most steps one call of a rewind's walk holds, so a batch's hold of a lock is near a tenth of a second."""

REWIND_MOVE_BATCH: Final = 10
"""The most moves one call of a rewind's walk holds; a move sends about a dozen statements a file."""

HOLDING_SUFFIX: Final = ".vfs-rewound-"
"""What a made entry's name gains, before its row's id, when it is moved aside to be deleted."""

REWIND_BODY_BYTES: Final = 8 * 1024 * 1024
"""The bytes of bodies one write of a rewind's walk holds; a larger body is written alone."""

Verb = Literal["write", "delete", "restore", "move"]
"""The verbs a rewind's walk sends."""

Reason = Literal["changed", "not_there", "gone", "path_taken", "no_parent", "name_too_long", "not_empty", "left"]
"""Why one entry cannot be put back, or was left as the rewind put it."""

REWIND_KEY: Final = "vfs.rewind"
"""Where an error of a rewind's report keeps its reason and the changes of the entry's chain."""

_REASONS: Final[Mapping[Reason, tuple[ErrorKind, str]]] = {
    "changed": (
        ErrorKind.conflict,
        "It changed after this session's last change in these turns, by another caller or by an earlier rewind "
        "with files of this session that did not finish, so nothing was put back.",
    ),
    "not_there": (ErrorKind.not_found, "Nothing is where this session left it, so nothing was put back."),
    "gone": (
        ErrorKind.not_found,
        "It was destroyed, or this caller may no longer list it, so it cannot be brought back and nothing was "
        "put back.",
    ),
    "path_taken": (
        ErrorKind.exists,
        "Its earlier path holds something this session did not put there, live or in the trash, "
        "so nothing was put back.",
    ),
    "no_parent": (ErrorKind.not_found, "The directory it goes back into is gone, so nothing was put back."),
    "name_too_long": (ErrorKind.invalid, "Its holding name would be too long, so nothing was put back."),
    "not_empty": (
        ErrorKind.not_empty,
        "This session made or brought back the directory, and it now holds entries the session did not put "
        "there, so nothing was put back.",
    ),
    "left": (
        ErrorKind.conflict,
        "The rewind, or an earlier try of it, stopped part way, and this entry is not where this session left "
        "it; it stands as the rewind put it.",
    ),
}

PREVIEW_ALONE: Final = "preview=True shows what files=True would put back; pass both"
"""What a rewind says of a preview asked for without the files."""

# The kinds of a proof's refusal that are of the caller's rights, whatever stands at the path.
_RIGHTS: Final = frozenset({ErrorKind.permission_denied, ErrorKind.unauthenticated, ErrorKind.read_only})
_RACED: Final = "it changed after this rewind was planned, so the rewind stopped"

# ---------------------------------------------------------------------------
# What a rewind holds of the file system
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RewindKernel:
    """The file system as a rewind holds it: its store, its mounts, its policies, its gate and four verbs.

    The rewind sits beneath the kernel and so is handed what it uses,
    never the class. ``fs`` is the kernel itself, held only as the mark
    its label and its policy seam are bound to.
    """

    fs: object
    store: KernelStore
    mounts: Sequence[Mount]
    policies: PolicySet
    mount_of: Callable[[Path], Path]
    gate: Callable[[Mount, Op, Sequence[Path]], ResultError | None]
    verbs: Mapping[Verb, Callable[..., Coroutine[Any, Any, Rows[Change]]]]


# ---------------------------------------------------------------------------
# The rewind
# ---------------------------------------------------------------------------


async def rewind_files(
    kernel: RewindKernel, ref: SessionRef, who: Authority, before_turn: str, *, preview: bool
) -> Rewind:
    """Put back every file *ref*'s session changed in the turn *before_turn* and later, then rewind its memory.

    The order is fixed: the cut is read, every mount is planned, every
    batch is proven against the caller's rights, a preview returns, a
    block raises, the policies are asked about every batch, the walk
    sends them, and the memory is rewound. A preview changes nothing
    and returns its blocks; a rewind raises the first block's kind with
    the whole report as the exception's ``result``. A walk stopped by
    a refused step is undone, unless another rewind removed the turn
    meanwhile: that rewind finished the work, so nothing is undone and
    the call is ``vfs.not_found``, as the same call would be after it.
    """
    store = kernel.store
    try:
        life, number = await store.query(lambda transaction: find_cut(store, transaction, ref, before_turn))
    except KernelStoreUnavailable as failure:
        raise session_error(failure.error, op="rewind") from failure
    plans = [await _planned(mount, storage, life, number, who) for mount, storage in _recording(kernel.mounts)]
    edges = sum(plan.edges for plan in plans)
    blocks = [error for plan in plans for error in plan.blocked()]
    blocks += [error for plan in plans for error in await _unproven(kernel, who, plan)]
    if blocks:
        blocks += [error for plan in plans for error in plan.left_earlier()]
    if preview:
        shown = [] if blocks else [(plan, plan.shown_rows(None)) for plan in plans]
        return _rewind_of(before_turn, _report(shown, blocks), edges)
    if blocks:
        raise _refusal(_report([], blocks))
    if not who.is_system and (denied := await _denied(kernel, who, plans)) is not None:
        raise _refusal(denied)

    label = SessionLabel(ref.owner_id, ref.id, before_turn, number)
    walks = [_Walk(kernel, who, label, plan) for plan in plans]
    for position, walk in enumerate(walks):
        stopped = await walk.run()
        if stopped is not None:
            # A store that cannot answer is taken as a turn that stands, and the walk is undone.
            with suppress(KernelStoreUnavailable):
                if await store.query(lambda transaction: turn_went(store, transaction, ref, before_turn, life)):
                    raise not_found(NO_SUCH_TURN, op="rewind")
            raise _refusal(await _undone(kernel, who, label, life, walks[: position + 1], stopped))

    shown: list[tuple[_Plan, Sequence[tuple[Change, Vid | None]]]] = []
    put_back: list[tuple[str, Vid | None, Vid | None]] = []
    for walk in walks:
        plan = walk.plan
        after = await _found(plan.storage, plan.asking(plan.shown), who)
        shown.append((plan, plan.shown_rows(after)))
        put_back += walk.put_back(after)
    try:
        await store.drain(ref.scope)
        answer = await store.commit(lambda transaction: rewind_turns(store, transaction, ref, before_turn, put_back))
    except KernelStoreUnavailable as failure:
        raise session_error(failure.error, op="rewind") from failure
    return replace(answer, files=_report(shown, []), edges=edges)


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------


class _Step(NamedTuple):
    """One undo of one entry by one verb, at the path the entry stands at when the step is sent."""

    verb: Verb
    entry_id: str
    kind: str
    path: str
    dest: str | None = None
    mark: int | None = None
    sweep: bool = False
    body: SessionChange | None = None


class _Link(NamedTuple):
    """One link of a chain: a row still to undo, or the rows an earlier rewind undid, standing as one."""

    row: SessionChange | None
    before: int | None
    after: int | None


@dataclass(slots=True)
class _Stand:
    """Where the plan has one entry: its path, and whether it is live, deleted or no longer held."""

    kind: str
    path: str
    live: bool
    gone: bool = False
    set_root: str | None = None


class _Check(NamedTuple):
    """A path the plan needs free, or needs held by a directory, read once every step is laid out.

    ``path`` is the path as the mount holds it now. With ``root`` it is
    asked of the trash set that root's restore brings back, and
    without it of the live namespace.
    """

    entry_id: str
    reason: Reason
    path: str | None
    free: bool
    at: str
    root: str | None = None


@dataclass(slots=True)
class _Plan:
    """Every step a rewind would send on one mount, with what blocks it and what its report shows."""

    mount: Mount
    storage: SupportsSessionChanges
    groups: dict[str, list[SessionChange]]
    now: Mapping[str, EntryNow]
    cut: int = 0
    high: int = 0
    edges: int = 0
    stands: dict[str, _Stand] = field(default_factory=dict)
    steps: list[_Step] = field(default_factory=list)
    blocks: dict[str, ResultError] = field(default_factory=dict)
    shown: dict[str, int] = field(default_factory=dict)
    sweeps: dict[str, frozenset[str]] = field(default_factory=dict)
    left: dict[str, int | None] = field(default_factory=dict)

    def asking(self, entries: Iterable[str]) -> list[tuple[str, int]]:
        """Each of *entries* with the version it had before the oldest row of its group."""
        asked: list[tuple[str, int]] = []
        for entry_id in entries:
            oldest = self.groups[entry_id][0]
            asked.append((entry_id, oldest.version_before or oldest.version_after or 1))
        return asked

    def blocked(self) -> list[ResultError]:
        """The plan's blocks, each at its full path."""
        return list(Rows[Change](ops=("rewind",), errors=list(self.blocks.values())).with_mount(self.mount.path).errors)

    def left_earlier(self) -> list[ResultError]:
        """An error for each entry an earlier try of this rewind put back and left so, at the path it stands at.

        Such an entry's newest row is a rewind's, filed under the cut,
        that undoes a change of the session. A row that undoes a
        rewind's own row is an undo's, and returned its entry.
        """
        named: list[ResultError] = []
        for entry_id, group in self.groups.items():
            last = group[-1]
            if entry_id in self.blocks or last.undoes is None or last.turn_number != self.cut:
                continue
            undone = next((row for row in group if row.id == last.undoes), None)
            if undone is not None and undone.undoes is not None:
                continue
            found = self.now.get(entry_id)
            path = last.path if found is None else found.path
            named.append(_block("left", path, [row.what for row in group]).with_mount(Path(self.mount.path)))
        return named

    def shown_rows(self, after: Mapping[str, EntryNow] | None) -> list[tuple[Change, Vid | None]]:
        """A row for each entry the plan reports, in the order of the walk, with the vid it had before the cut.

        With *after*, each row is the entry as that read found it, once
        the walk is done; without, a preview's row: the path the entry
        would end at, with the version and the vid it has now.
        """
        rows: list[tuple[Change, Vid | None]] = []
        stepped = {step.entry_id for step in self.steps}
        for entry_id in sorted(self.shown, key=lambda each: self.shown[each], reverse=True):
            stand, before = self.stands[entry_id], self.now.get(entry_id)
            found = before if after is None else after.get(entry_id)
            path = stand.path if after is None or found is None else found.path
            if before is None or stand.gone:
                status = "unchanged"
            elif not stand.live:
                status = "deleted" if entry_id in stepped or not before.deleted else "unchanged"
            elif before.deleted or before.path != stand.path:
                status = "created"
            else:
                status = "updated" if entry_id in stepped else "unchanged"
            row = Change(
                path=Path(path),
                kind=_kind(stand.kind),
                version=None if found is None else found.version,
                vid=None if found is None else found.vid,
                status=status,
            )
            rows.append((row, None if found is None else found.before_vid))
        return rows


class _Model:
    """Where each entry of one mount would stand as the walk's steps are laid out, newest first.

    It begins from what the mount holds now. ``at`` names the live
    entry at each path, ``under`` the live entries beneath each
    directory, at any depth, and ``sets`` the entries that come back
    with a deleted root. ``shifts`` keeps each directory move laid out,
    so a path can be read in the namespace as it stands now.
    """

    def __init__(self, plan: _Plan) -> None:
        self.stands = plan.stands
        self.at: dict[str, str] = {}
        self.under: dict[str, set[str]] = {}
        self.sets: dict[str, list[str]] = {}
        self.shifts: list[tuple[str, str]] = []
        self.kids: dict[str, int] = {}
        for entry_id, group in plan.groups.items():
            found = plan.now.get(entry_id)
            if found is None:
                self.stands[entry_id] = _Stand(group[-1].kind, group[-1].path, live=False, gone=True)
                continue
            self.stands[entry_id] = _Stand(found.kind, found.path, live=not found.deleted, set_root=found.set_root)
            if not found.deleted:
                self._place(entry_id)
                self.kids[parent_of(found.path)] = self.kids.get(parent_of(found.path), 0) + 1
            elif found.set_root is not None and found.set_root != entry_id:
                self.sets.setdefault(found.set_root, []).append(entry_id)

    def beneath(self, path: str) -> list[str]:
        """The live entries the plan has beneath the directory at *path*, at any depth."""
        return sorted(self.under.get(path, ()))

    def move(self, entry_id: str, dest: str) -> None:
        """Lay out a move of *entry_id* to *dest*, with every live entry beneath a directory."""
        stand = self.stands[entry_id]
        src = stand.path
        carried = self.beneath(src) if stand.kind == "directory" else []
        for each in (entry_id, *carried):
            self._lift(each)
        for each in carried:
            self.stands[each].path = dest + self.stands[each].path[len(src) :]
        stand.path = dest
        for each in (entry_id, *carried):
            self._place(each)
        if stand.kind == "directory":
            self.shifts.append((src, dest))

    def remove(self, entry_id: str, *, sweep: bool = False) -> list[str]:
        """Lay out a delete of *entry_id*, with every live entry beneath it for a *sweep*; what went with it."""
        swept = self.beneath(self.stands[entry_id].path) if sweep else []
        for each in (entry_id, *swept):
            self._lift(each)
            self.stands[each].live = False
            self.stands[each].set_root = entry_id
        if swept:
            self.sets[entry_id] = swept
        return swept

    def bring(self, entry_id: str) -> list[str]:
        """Lay out a restore of *entry_id* in place, with every entry of its set; what came back."""
        brought = [entry_id, *self.sets.pop(entry_id, ())]
        for each in brought:
            self.stands[each].live = True
            self.stands[each].set_root = None
            self._place(each)
        return brought

    def as_it_stands(self, path: str) -> str | None:
        """Where *path* of the plan reads in the namespace now, or ``None`` where a moved directory left it."""
        for src, dest in reversed(self.shifts):
            if is_within(path, dest):
                path = src + path[len(dest) :]
            elif is_within(path, src):
                return None
        return path

    def _place(self, entry_id: str) -> None:
        path = self.stands[entry_id].path
        self.at[path] = entry_id
        for above in _above(path):
            self.under.setdefault(above, set()).add(entry_id)

    def _lift(self, entry_id: str) -> None:
        path = self.stands[entry_id].path
        if self.at.get(path) == entry_id:
            del self.at[path]
        for above in _above(path):
            self.under.get(above, set()).discard(entry_id)


class _Layout:
    """The laying out of one mount's steps: each row still to undo, newest first, checked as it is laid.

    At each row the plan stands as that change left the namespace, so
    the row's paths are true there. A check that fails is a block on
    the row's entry, and none of that entry's older rows is laid out.
    """

    def __init__(self, plan: _Plan, *, replay: bool) -> None:
        self.plan = plan
        self.model = _Model(plan)
        self.replay = replay
        self.open: dict[str, list[SessionChange]] = {}
        self.made: set[str] = set()
        self.body: dict[str, SessionChange] = {}
        self.settled: set[str] = set()
        self.checks: list[_Check] = []
        self.restoring: dict[str, list[tuple[int, str]]] = {}
        self.raised: set[str] = set()
        self.came: dict[str, str] = {}
        self.closed: set[str] = set()
        self.behind: set[str] = set()
        self.rejoining: dict[str, list[SessionChange]] = {}
        self.members = _members(plan.groups)
        self.standing: dict[str, str] | None = None

    def lay(self) -> None:
        """Lay out every step of the mount, and name the entries the report shows."""
        plan = self.plan
        for entry_id, group in plan.groups.items():
            self._open(entry_id, group)
        for entry_id in sorted(self.closed):
            self._finish(entry_id)
        removed = {each for each in self.open if self._made_and_removed(each)}
        for entry_id, rows in self.open.items():
            if entry_id not in removed:
                self._restores(entry_id, rows)
        for entry_id in sorted(removed):
            rows = self.open[entry_id]
            path = plan.now[entry_id].path
            last = max((row.id for row in rows if row.what == "deleted"), default=0)
            if any(row_id < last and other != entry_id for row_id, other in self.restoring.get(path, ())):
                self._restores(entry_id, rows)
            else:
                self._settle(entry_id)
        ordered = sorted((row for rows in self.open.values() for row in rows), key=lambda row: row.id, reverse=True)
        for row in ordered:
            entry_id = row.entry_id
            if entry_id not in plan.blocks and entry_id not in self.settled and entry_id not in self.behind:
                self._undo(row)

    def settle(self, paths: Mapping[str, PathNow], members: Mapping[tuple[str, str], str]) -> None:
        """Judge each path the plan needs free or held, from what stands at it now, live or in a set."""
        for check in self.checks:
            if check.path is None:
                holder = None
            elif check.root is not None:
                holder = members.get((check.root, check.path))
            else:
                holder = paths[check.path].entry_id
            stranger = holder is not None and holder not in self.plan.groups
            if stranger == check.free:
                self._block(check.entry_id, check.reason, at=check.at)

    def sweep(self, entry_id: str, listed: Sequence[Beneath]) -> None:
        """Judge what stands beneath a directory the session restored: every entry must be one the plan expects.

        An entry the plan does not know is passed over where it stands
        in a directory the plan moves out before the sweep.
        """
        expected, groups = self.plan.sweeps[entry_id], self.plan.groups
        for each in listed:
            known = groups.get(each.entry_id)
            if known is None and self._carried_out(entry_id, each.path, expected):
                continue
            moved_on = known is not None and each.kind == "file" and known[-1].version_after != each.version
            if known is None or (each.entry_id in expected and moved_on):
                self._block(entry_id, "not_empty")
                return

    def _open(self, entry_id: str, group: list[SessionChange]) -> None:
        plan = self.plan
        links = [_Link(row, row.version_before, row.version_after) for row in group] if self.replay else _fold(group)
        plan.left[entry_id] = links[-1].after
        opened = [link.row for link in links if link.row is not None]
        steppable = [row for row in opened if row.what != "restored_with"]
        if not steppable:
            if not opened:
                plan.shown[entry_id] = group[-1].id
                if group[0].what == "made":
                    self.closed.add(entry_id)
            return
        plan.shown[entry_id] = steppable[-1].id
        found = plan.now.get(entry_id)
        made = group[0].what == "made" and opened[0] is group[0]
        if found is None:
            if not made:
                self.open[entry_id] = steppable
                self._block(entry_id, "gone")
            return
        self.open[entry_id] = steppable
        if made:
            self.made.add(entry_id)
            if found.deleted and found.set_root == entry_id:
                return
        if found.kind == "file" and not _continuous(links, found.version):
            self._block(entry_id, "changed")
            return
        body = next((row for row in steppable if row.what in ("written", "mode")), None)
        if body is not None and not made:
            self.body[entry_id] = body

    def _made_and_removed(self, entry_id: str) -> bool:
        found = self.plan.now.get(entry_id)
        return entry_id in self.made and found is not None and found.deleted and found.set_root == entry_id

    def _restores(self, entry_id: str, rows: Sequence[SessionChange]) -> None:
        for row in rows:
            if row.what == "deleted":
                self.restoring.setdefault(row.path, []).append((row.id, entry_id))

    def _settle(self, entry_id: str) -> None:
        self.settled.add(entry_id)

    def _block(self, entry_id: str, reason: Reason, *, at: str | None = None) -> None:
        if entry_id in self.plan.blocks:
            return
        whats = [row.what for row in self.open.get(entry_id, ())]
        self.plan.blocks[entry_id] = _block(reason, at or self.plan.stands[entry_id].path, whats)

    def _undo(self, row: SessionChange) -> None:
        entry_id, stand = row.entry_id, self.model.stands[row.entry_id]
        if row.what == "deleted":
            self._restore(row, stand)
        elif not stand.live or stand.path != row.path:
            in_another_set = not stand.live and not stand.gone and stand.set_root != entry_id
            if entry_id in self.made and in_another_set:
                self._settle(entry_id)
            else:
                self._block(entry_id, "gone" if stand.gone else "not_there")
        elif row.what == "made":
            self._unmake(row, stand)
        elif row.what == "moved":
            assert row.path_before is not None, "a moved row keeps the path it was moved from"
            self._move_back(row, stand, row.path_before, mark=row.id)
        elif row.what == "restored":
            self._unrestore(row, stand)
        elif row is self.body.get(entry_id):
            self._step(_Step("write", entry_id, stand.kind, stand.path, mark=row.id, body=row))

    def _restore(self, row: SessionChange, stand: _Stand) -> None:
        entry_id = row.entry_id
        if stand.live or stand.path != row.path or stand.set_root != entry_id:
            self._block(entry_id, "not_there")
            return
        found = self.plan.now[entry_id]
        if found.deleted and not self._uncovered(found):
            self._block(entry_id, "path_taken")
            return
        if not self._free(entry_id, row.path):
            return
        self._step(_Step("restore", entry_id, stand.kind, row.path, mark=row.id))
        self._bring(entry_id)
        for left in self.rejoining.pop(entry_id, ()):
            self._rejoin(left)

    def _rejoin(self, row: SessionChange) -> None:
        """Lay out the return of an entry the session restored alone, now that its set's root is back.

        One it restored in place was deleted there by an earlier step
        and is brought back; one it restored to another path was left
        there and is moved in.
        """
        entry_id, stand = row.entry_id, self.model.stands[row.entry_id]
        if row.path_before is not None:
            self._move_back(row, stand, row.path_before, mark=row.id)
        elif self._free(entry_id, stand.path):
            self._step(_Step("restore", entry_id, stand.kind, stand.path, mark=row.id))
            self._bring(entry_id)

    def _bring(self, entry_id: str) -> None:
        for each in self.model.bring(entry_id):
            self.raised.add(each)
            self.came[each] = entry_id

    def _uncovered(self, found: EntryNow) -> bool:
        """Whether a restore would bring *found* back: no deleted row lies in front of it once the plan gets there."""
        front = found.buried_by
        return front is None or front in self.raised or self._unbury(front)

    def _unbury(self, entry_id: str) -> bool:
        """Lay out the lifting of a made entry an earlier rewind deleted: brought back, moved aside, deleted there.

        Such an entry lies in front of an older deleted row at its path,
        and the record holds nothing more to undo of it. A file is
        lifted only when it stands at the version that rewind left it.
        Each step closes the entry's rows again, so a lift that stops
        part way leaves nothing to undo, and the next plan finishes it.
        """
        plan = self.plan
        found = plan.now.get(entry_id)
        if found is None or entry_id not in self.closed or entry_id in plan.blocks:
            return False
        if not found.deleted or found.set_root != entry_id:
            return False
        if found.kind == "file" and plan.left[entry_id] != found.version:
            return False
        made = plan.groups[entry_id][0].id
        holding = self._holding(found.path, made)
        if holding is None or not self._uncovered(found):
            return False
        if not self._free(entry_id, found.path) or not self._free(entry_id, holding):
            return False
        self._step(_Step("restore", entry_id, found.kind, found.path, mark=made))
        self._bring(entry_id)
        self._step(_Step("move", entry_id, found.kind, found.path, dest=holding, mark=made))
        self.model.move(entry_id, holding)
        self._step(_Step("delete", entry_id, found.kind, holding, mark=made))
        self.model.remove(entry_id)
        return True

    def _finish(self, entry_id: str) -> None:
        """Lay out the rest of a lift an earlier try of this rewind began and left: moved aside, deleted there.

        The entry is one the record holds nothing more to undo of,
        found live after that try's last row. One that try deleted and
        another caller brought back is left as it stands; one another
        caller moved, changed or filled since is a block.
        """
        plan = self.plan
        found, last = plan.now.get(entry_id), plan.groups[entry_id][-1]
        if found is None or found.deleted or last.undoes is None or last.turn_number != plan.cut:
            return
        if last.what == "deleted":
            return
        if found.path != last.path:
            self._block(entry_id, "not_there")
            return
        if found.kind == "file" and plan.left[entry_id] != found.version:
            self._block(entry_id, "changed")
            return
        if found.live_children:
            self._block(entry_id, "not_empty")
            return
        made, path = plan.groups[entry_id][0].id, found.path
        if not path.endswith(f"{HOLDING_SUFFIX}{made}"):
            holding = self._holding(path, made)
            if holding is None or not self._free(entry_id, holding):
                return
            self._step(_Step("move", entry_id, found.kind, path, dest=holding, mark=made))
            self.model.move(entry_id, holding)
            path = holding
        self._step(_Step("delete", entry_id, found.kind, path, mark=made))
        self.model.remove(entry_id)

    def _holding(self, path: str, mark: int) -> str | None:
        """The name an entry is moved aside to before its delete, or ``None`` where the mount cannot hold it."""
        holding = f"{path}{HOLDING_SUFFIX}{mark}"
        name = holding.rsplit("/", 1)[-1]
        if byte_length(name) > MAX_SEGMENT_LENGTH or rebase_overflows(self.plan.mount.path, holding):
            return None
        return holding

    def _unmake(self, row: SessionChange, stand: _Stand) -> None:
        entry_id, path = row.entry_id, stand.path
        if stand.kind == "directory":
            found = self.plan.now[entry_id]
            strangers = found.live_children - self.model.kids.get(found.path, 0)
            if strangers > 0 or self.model.beneath(path):
                self._block(entry_id, "not_empty")
                return
        if not self._aside(row, stand):
            return
        self._step(_Step("delete", entry_id, stand.kind, stand.path, mark=row.id))
        self.model.remove(entry_id)

    def _aside(self, row: SessionChange, stand: _Stand) -> bool:
        """Move an entry about to be deleted to its holding name, where an older row of another is restored there.

        A deleted row left at the path would lie in front of the row
        that restore brings back. ``False`` is a block.
        """
        entry_id, path = row.entry_id, stand.path
        if not any(row_id < row.id and other != entry_id for row_id, other in self.restoring.get(path, ())):
            return True
        holding = self._holding(path, row.id)
        if holding is None:
            self._block(entry_id, "name_too_long")
            return False
        return self._move_back(row, stand, holding, mark=None)

    def _unrestore(self, row: SessionChange, stand: _Stand) -> None:
        """Lay out the undo of a restore: the entry deleted where it lay in the trash, or kept for its set.

        An entry restored alone out of a set whose root's delete the
        walk also undoes goes back in after that root's restore. One
        out of a made directory the session deleted needs nothing more.
        Only an entry the walk leaves deleted is set aside; one an
        older step of its own brings back is deleted where it stands.
        """
        entry_id, root = row.entry_id, row.target_id
        rejoins = root is not None and root not in self.settled and self._restored_later(root, row.id)
        if rejoins:
            self.rejoining.setdefault(root, []).append(row)
            if row.path_before is not None:
                return
        if row.path_before is not None and not self._move_back(row, stand, row.path_before, mark=None):
            return
        stays = not rejoins and not self._restored_later(entry_id, row.id)
        if stays and not self._aside(row, stand):
            return
        if stand.kind != "directory":
            self._step(_Step("delete", entry_id, stand.kind, stand.path, mark=row.id))
            self.model.remove(entry_id)
        else:
            expected = self.model.beneath(stand.path)
            if any(each not in self.members.get(row.id, ()) for each in expected):
                self._block(entry_id, "not_empty")
                return
            self.plan.sweeps[entry_id] = frozenset(expected)
            self._step(_Step("delete", entry_id, stand.kind, stand.path, mark=row.id, sweep=True))
            self.model.remove(entry_id, sweep=True)
        if root in self.settled and entry_id in self.made:
            self._settle(entry_id)

    def _restored_later(self, entry_id: str, before: int) -> bool:
        """Whether the walk still undoes a delete of *entry_id* that is older than the row *before*."""
        return any(row.what == "deleted" and row.id < before for row in self.open.get(entry_id, ()))

    def _move_back(self, row: SessionChange, stand: _Stand, dest: str, *, mark: int | None) -> bool:
        entry_id = row.entry_id
        if not self._free(entry_id, dest):
            return False
        self._step(_Step("move", entry_id, stand.kind, stand.path, dest=dest, mark=mark))
        self.model.move(entry_id, dest)
        return True

    def _free(self, entry_id: str, path: str) -> bool:
        """Whether the plan may put *entry_id* at *path*: nothing live there, and a directory above it."""
        model = self.model
        if path in model.at:
            if self.replay or model.at[path] not in self.plan.blocks:
                self._block(entry_id, "path_taken")
            self.behind.add(entry_id)
            return False
        at = model.stands[entry_id].path
        self._ask(entry_id, "path_taken", path, free=True, at=at)
        parent = parent_of(path)
        if parent == "/":
            return True
        above = model.at.get(parent)
        if above is not None:
            if model.stands[above].kind == "directory":
                return True
            self._block(entry_id, "no_parent")
            return False
        self._ask(entry_id, "no_parent", parent, free=False, at=at)
        return True

    def _ask(self, entry_id: str, reason: Reason, path: str, *, free: bool, at: str) -> None:
        """Note a check of *path*, asked where the mount holds it now.

        Beneath a directory of the plan, the path is that directory's
        own path now and the rest; where a restore brings the directory
        back, it is asked of the set that restore brings.
        """
        for above in _above(path):
            holder = self.model.at.get(above)
            if holder is not None:
                stored = self.plan.now[holder].path + path[len(above) :]
                self.checks.append(_Check(entry_id, reason, stored, free, at, self.came.get(holder)))
                return
        self.checks.append(_Check(entry_id, reason, self.model.as_it_stands(path), free, at))

    def _carried_out(self, root: str, path: str, expected: frozenset[str]) -> bool:
        """Whether the entry at *path* now stands in a directory the plan moves out of *root* before its sweep."""
        if self.standing is None:
            now = self.plan.now.items()
            self.standing = {found.path: key for key, found in now if not found.deleted and found.kind == "directory"}
        holder = next((self.standing[above] for above in _above(path) if above in self.standing), root)
        return holder != root and holder not in expected and holder not in self.plan.blocks

    def _step(self, step: _Step) -> None:
        self.plan.steps.append(step)


async def _planned(mount: Mount, storage: SupportsSessionChanges, life: str, number: int, who: Authority) -> _Plan:
    """The plan of one mount: its record from the turn *number*, folded, laid out and checked."""
    return await _plan(mount, storage, await _record(storage, life, number), who, cut=number)


async def _plan(
    mount: Mount,
    storage: SupportsSessionChanges,
    rows: Sequence[SessionChange],
    who: Authority,
    *,
    cut: int = 0,
    replay: bool = False,
) -> _Plan:
    """Lay out the undo of *rows* on one mount; with *replay*, of a walk's own rows, each taken as still to undo.

    A replay is sent whatever stands in its way, one step a call where
    a batch is refused, so its paths and its sweeps are judged by the
    storage alone and no read is spent on them here.
    """
    groups: dict[str, list[SessionChange]] = {}
    edges = 0
    for row in sorted(rows, key=lambda each: each.id):
        if row.what.startswith("edge_"):
            edges += 1
        else:
            groups.setdefault(row.entry_id, []).append(row)
    plan = _Plan(mount, storage, groups, {}, cut=cut, high=max((row.id for row in rows), default=0), edges=edges)
    plan.now = await _found(storage, plan.asking(groups), who)
    layout = _Layout(plan, replay=replay)
    layout.lay()
    if replay:
        return plan
    asked = sorted({check.path for check in layout.checks if check.path is not None and check.root is None})
    members = sorted({(check.root, check.path) for check in layout.checks if check.root and check.path})
    layout.settle(*(await _standing(storage, asked, members, who) if asked or members else ({}, {})))
    for entry_id in plan.sweeps:
        if entry_id not in plan.blocks:
            layout.sweep(entry_id, await _beneath(storage, entry_id))
    plan.steps = [step for step in plan.steps if step.entry_id not in plan.blocks]
    return plan


def _fold(group: Sequence[SessionChange]) -> list[_Link]:
    """The chain of one group, oldest first: a rewind's row closes every row from the one it undoes to itself."""
    links: list[_Link] = []
    index = len(group) - 1
    while index >= 0:
        row, first = group[index], index
        if row.undoes is not None:
            while first > 0 and group[first - 1].id >= row.undoes:
                first -= 1
        links.append(_Link(None if row.undoes is not None else row, group[first].version_before, row.version_after))
        index = first - 1
    links.reverse()
    return links


def _continuous(links: Sequence[_Link], version: int) -> bool:
    """Whether each link of a file's chain starts where the one before ended, and the last ends at *version*."""
    ended: int | None = None
    for link in links:
        if ended is not None and link.before != ended:
            return False
        ended = link.after
    return ended == version


def _members(groups: Mapping[str, Sequence[SessionChange]]) -> dict[int, set[str]]:
    """For each row of a restored directory, by its id, the entries its restore brought back beneath it."""
    rows = sorted((row for group in groups.values() for row in group), key=lambda row: row.id)
    roots: dict[str, SessionChange] = {}
    members: dict[int, set[str]] = {}
    for row in rows:
        if row.what == "restored" and row.kind == "directory":
            roots[row.path] = row
        elif row.what == "restored_with":
            above = [roots[path] for path in _above(row.path) if path in roots]
            root = max(above, key=lambda each: each.id, default=None)
            if root is not None and root.turn_number == row.turn_number:
                members.setdefault(root.id, set()).add(row.entry_id)
    return members


def _block(reason: Reason, path: str, whats: Sequence[str]) -> ResultError:
    """The error of one entry that cannot be put back, at its path as the storage holds it."""
    kind, words = _REASONS[reason]
    return classified(kind, Path(path), detail=words, data={REWIND_KEY: {"reason": reason, "whats": list(whats)}})


# ---------------------------------------------------------------------------
# The proof and the policies
# ---------------------------------------------------------------------------


async def _unproven(kernel: RewindKernel, who: Authority, plan: _Plan) -> list[ResultError]:
    """The rights *who* lacks for the plan's batches: the mount's gate, and the storage's own proof of each batch.

    A proof judges the mount as it stands, before any step, so only a
    refusal of a right is kept; what a refusal says of a path an
    earlier step will change is left to the step itself.
    """
    missing: dict[tuple[str, str | None], ResultError] = {}
    for batch in _batches(plan.steps):
        verb = batch[0].verb
        rels = [Path(each) for step in batch for each in (step.path, step.dest) if each is not None]
        refused = kernel.gate(plan.mount, verb, rels)
        errors = [] if refused is None else [refused]
        if refused is None and not who.is_system:
            proof = await admits_refusal(plan.mount, verb, who, _proof_call(batch))
            errors = [] if proof is None else [error for error in proof.errors if error.kind in _RIGHTS]
        for error in errors:
            missing.setdefault((str(error.kind), error.path), error)
    return list(missing.values())


def _proof_call(batch: Sequence[_Step]) -> dict[str, Any]:
    """What a storage is asked to judge for one batch: the batch's own arguments, with no body and no vid."""
    verb = batch[0].verb
    if verb == "write":
        entries = [Entry(path=Path(step.path), content="") for step in batch]
        return {"entries": entries, "if_absent": False, "append": False, "parents": False}
    if verb == "move":
        return {"operations": [ResolvedPair(Path(step.path), Path(step.dest or step.path)) for step in batch]}
    paths = [Path(step.path) for step in batch]
    return {"paths": paths, "cascade": batch[0].sweep} if verb == "delete" else {"paths": paths}


async def _denied(kernel: RewindKernel, who: Authority, plans: Sequence[_Plan]) -> Rows[Change] | None:
    """Ask the policies about every batch of every plan, in the walk's order; the first denial, or ``None``.

    Each batch is shown as the step its own verb is shown as, with the
    paths and the keywords the walk will send. A write is shown with
    the bodies it puts back, read only when some policy is typed for it.
    """
    via = decisions.current_context().via
    for plan in plans:
        for batch in _batches(plan.steps):
            verb = batch[0].verb
            matched = kernel.policies.for_op(verb)
            if not matched:
                continue
            async for call in _questions(plan, batch, who):
                if isinstance(call, ResultError):
                    return Rows[Change](ops=(verb,), errors=[call]).with_mount(plan.mount.path)
                step = steps.build(verb, call, authority=who, via=via, mount_of=kernel.mount_of)
                with decisions.consulting(kernel.fs):
                    verdict = await judging.judge(step, matched)
                if verdict.refusals:
                    return judging.policy_refusal(verb, step, verdict, answer=Rows[Change])
    return None


async def _questions(
    plan: _Plan, batch: Sequence[_Step], who: Authority
) -> AsyncIterator[dict[str, object] | ResultError]:
    """The call each write of *batch* will be, with its bodies, or the one call of any other batch.

    A file that stands deleted now is read by its entry id, since no
    live path names it yet. A body that cannot be read is answered as
    its error in place of a call, so no policy is asked without it.
    """
    if batch[0].verb != "write":
        yield _call(plan.mount, batch, {})
        return
    targets = {step.entry_id: _asked_at(plan.now[step.entry_id], step) for step in batch}
    async for group, bodies in _bodies(plan.storage, batch, targets, who):
        if isinstance(bodies, ResultError):
            yield bodies
        else:
            yield {"entries": [_entry(plan.mount, step, bodies[step.entry_id]) for step in group]}


def _asked_at(found: EntryNow, step: _Step) -> VersionReadTarget:
    """Where a write step's body is read before the walk: the live path, or the entry itself when deleted."""
    target = VersionReadTarget(Path(found.path), _before(step))
    return target._replace(entry_id=step.entry_id) if found.deleted else target


# ---------------------------------------------------------------------------
# The walk and the undo
# ---------------------------------------------------------------------------


class _Walk:
    """The sending of one plan's steps, batch after batch, each held to the vid its entry was last left at."""

    def __init__(self, kernel: RewindKernel, who: Authority, label: SessionLabel, plan: _Plan) -> None:
        self.kernel = kernel
        self.who = who
        self.label = label
        self.plan = plan
        self.vids: dict[str, Vid | None] = {entry_id: found.vid for entry_id, found in plan.now.items()}
        self.versions: dict[str, int | None] = {entry_id: found.version for entry_id, found in plan.now.items()}
        self.wrote: set[tuple[str, int]] = set()
        self.touched: set[str] = set()
        self.served: set[int] = set()
        self.failed: set[str] = set()

    async def run(self, *, forgiving: bool = False) -> Rows[Change] | None:
        """Send every batch; the refusal that stopped the walk, or ``None`` when every step was served.

        A *forgiving* walk is the undo: a batch refused is sent again
        one step a call, and an entry whose step is refused is left
        with every older step of it unsent.
        """
        for batch in _batches(self.plan.steps):
            waiting = [step for step in batch if step.entry_id not in self.failed]
            refusal = await self._send(waiting) if waiting else None
            if refusal is None:
                continue
            if not forgiving:
                return refusal
            for step in waiting:
                unsent = id(step) not in self.served and step.entry_id not in self.failed
                if unsent and (len(waiting) == 1 or await self._send([step]) is not None):
                    self.failed.add(step.entry_id)
        return None

    async def _send(self, batch: Sequence[_Step]) -> Rows[Change] | None:
        stale = await self._refresh(batch)
        if stale is not None:
            return stale
        if batch[0].verb == "write":
            return await self._write(batch)
        extra: dict[str, Vid] = {}
        if batch[0].sweep:
            listed = await self._listed(batch[0])
            if isinstance(listed, Rows):
                return listed
            extra = listed
        return await self._do(batch, _call(self.plan.mount, batch, {**self._held(batch), **extra}))

    async def _refresh(self, batch: Sequence[_Step]) -> Rows[Change] | None:
        """Read the vid of each directory of *batch*, and of each entry whose last step answered none."""
        unknown = [step for step in batch if step.kind == "directory" or self.vids.get(step.entry_id) is None]
        if not unknown:
            return None
        found = await _found(self.plan.storage, self.plan.asking(step.entry_id for step in unknown), self.who)
        for step in unknown:
            stands, version = found.get(step.entry_id), self.versions.get(step.entry_id)
            moved_on = stands is not None and step.kind == "file" and version is not None and stands.version != version
            if stands is None or stands.path != step.path or stands.deleted != (step.verb == "restore") or moved_on:
                return self._raced(step)
            self.vids[step.entry_id], self.versions[step.entry_id] = stands.vid, stands.version
        return None

    async def _listed(self, step: _Step) -> dict[str, Vid] | Rows[Change]:
        """The vid of every entry beneath a directory the session restored, each one the plan expects there."""
        expected, held = self.plan.sweeps[step.entry_id], {}
        listed = await _beneath(self.plan.storage, step.entry_id)
        for each in listed:
            version = self.versions.get(each.entry_id)
            moved_on = each.kind == "file" and version is not None and each.version != version
            if each.entry_id not in expected or moved_on:
                return self._raced(step)
            held[_full(self.plan.mount, each.path)] = each.vid
        return held if len(listed) == len(expected) else self._raced(step)

    async def _write(self, batch: Sequence[_Step]) -> Rows[Change] | None:
        targets = {step.entry_id: VersionReadTarget(Path(step.path), _before(step)) for step in batch}
        async for group, bodies in _bodies(self.plan.storage, batch, targets, self.who):
            if isinstance(bodies, ResultError):
                return Rows[Change](ops=("write",), errors=[bodies]).with_mount(self.plan.mount.path)
            entries = [_entry(self.plan.mount, step, bodies[step.entry_id]) for step in group]
            refusal = await self._do(group, {"entries": entries, "if_vids": self._held(group)})
            if refusal is not None:
                return refusal
        return None

    def _held(self, batch: Sequence[_Step]) -> dict[str, Vid]:
        held: dict[str, Vid] = {}
        for step in batch:
            vid = self.vids.get(step.entry_id)
            if vid is not None:
                held[_full(self.plan.mount, step.path)] = vid
        return held

    async def _do(self, batch: Sequence[_Step], call: Mapping[str, object]) -> Rows[Change] | None:
        """Send one call as the handle's authority, filed under the cut; its refusal, or ``None``."""
        verb, fs = batch[0].verb, self.kernel.fs
        marks = {step.entry_id: step.mark for step in batch if step.mark is not None}
        with rewind_undoes(marks), session_scope(self.label, kernel=fs), decisions.within(fs):
            answer = await self.kernel.verbs[verb](**call, authority=self.who)
        if not answer.success:
            return answer
        rows = {str(row.path): row for row in answer.rows}
        for step in batch:
            entry_id = step.entry_id
            row = rows.get(_full(self.plan.mount, step.dest or step.path))
            self.served.add(id(step))
            self.touched.add(entry_id)
            # A delete answers the entry as it was, and leaves its row one version later with a vid not yet read.
            vid = None if row is None or verb == "delete" else row.vid
            version = None if row is None else row.version
            if version is not None and verb == "delete":
                version += 1
            self.vids[entry_id], self.versions[entry_id] = vid, version
            if version is not None and row is not None and row.status != "unchanged":
                self.wrote.add((entry_id, version))
        return None

    def put_back(self, after: Mapping[str, EntryNow]) -> list[tuple[str, Vid | None, Vid | None]]:
        """Each live file the rewind left as it now stands: its full path, its vid now and its vid before the cut.

        A file whose version is not the one its last step answered, or
        for a file no step touched the one the record's chain ends at,
        was changed by another caller since, and is left out: its
        stamp stays, and the session reads it before it changes it.
        """
        plan, files = self.plan, []
        for entry_id in plan.shown:
            found = after.get(entry_id)
            if found is None or found.deleted or found.kind != "file":
                continue
            left = self.versions.get(entry_id) if entry_id in self.touched else plan.left.get(entry_id)
            if left is not None and found.version == left:
                files.append((_full(plan.mount, found.path), found.vid, found.before_vid))
        return files

    def _raced(self, step: _Step) -> Rows[Change]:
        error = classified(ErrorKind.conflict, Path(step.path), detail=_RACED)
        return Rows[Change](ops=(step.verb,), errors=[error]).with_mount(self.plan.mount.path)


async def _undone(
    kernel: RewindKernel, who: Authority, label: SessionLabel, life: str, walks: Sequence[_Walk], stopped: Rows[Change]
) -> Rows[Change]:
    """Undo every batch the *walks* sent, newest first, and return the report of a walk stopped by a race.

    The record is read again for the walks' own rows, and the same
    layout is run over them. The report's first errors are the refusal
    that stopped the walk; an entry the undo could not return is named
    ``left``, with a row for it as it stands.
    """
    errors, rows = list(stopped.errors), []
    for walk in reversed(walks):
        plan = walk.plan
        if not walk.touched:
            continue
        own = _own_rows(await _record(plan.storage, life, label.turn_number), walk)
        back = await _plan(plan.mount, plan.storage, own, who, replay=True)
        returning = _Walk(kernel, who, label, back)
        await returning.run(forgiving=True)
        found = {(row.entry_id, row.version_after) for row in own}
        lost = {entry_id for entry_id, version in walk.wrote if (entry_id, version) not in found}
        left = sorted(walk.touched & (returning.failed | set(back.blocks) | lost))
        stands = await _found(plan.storage, plan.asking(left), who) if left else {}
        for entry_id in left:
            stand = stands.get(entry_id)
            path = plan.stands[entry_id].path if stand is None else stand.path
            whats = [row.what for row in plan.groups[entry_id]]
            errors.append(_block("left", path, whats).with_mount(Path(plan.mount.path)))
            if stand is not None:
                status = "deleted" if stand.deleted else "updated"
                row = Change(
                    path=Path(path), kind=_kind(stand.kind), version=stand.version, vid=stand.vid, status=status
                )
                rows.extend(Rows[Change](ops=("rewind",), rows=(row,)).with_mount(plan.mount.path).rows)
    return Rows[Change](ops=("rewind",), rows=tuple(rows), errors=errors)


def _own_rows(rows: Sequence[SessionChange], walk: _Walk) -> list[SessionChange]:
    """The rows of the record that the walk's own steps wrote, each taken as still to undo."""
    high, number = walk.plan.high, walk.label.turn_number
    fresh = [row for row in rows if row.id > high and row.turn_number == number]
    own = [row for row in fresh if (row.entry_id, row.version_after) in walk.wrote and row.what != "restored_with"]
    roots: dict[str, int] = {}
    for row in own:
        if row.what == "restored" and row.kind == "directory":
            roots[row.path] = min(row.id, roots.get(row.path, row.id))
    own += [
        row
        for row in fresh
        if row.what == "restored_with" and any(roots.get(path, row.id) < row.id for path in _above(row.path))
    ]
    return [row._replace(undoes=None) for row in own]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _recording(mounts: Sequence[Mount]) -> list[tuple[Mount, SupportsSessionChanges]]:
    """The mounts whose storage keeps the record, in the order of their paths."""
    kept = [(mount, mount.storage) for mount in sorted(mounts, key=lambda mount: str(mount.path))]
    return [(mount, s) for mount, s in kept if records_changes(s) and isinstance(s, SupportsSessionChanges)]


async def _record(storage: SupportsSessionChanges, life: str, number: int) -> list[SessionChange]:
    """Every row of *life* on one mount from the turn *number*, read a page at a time to the end."""
    rows: list[SessionChange] = []
    cursor: ChangeCursor | None = None
    while True:
        page = await storage.session_changes(life=life, from_turn=number, after=cursor, limit=CHANGES_PAGE_MAX)
        if isinstance(page, ResultError):
            raise session_error(page, op="rewind")
        rows.extend(page.rows)
        if page.cursor is None:
            return rows
        cursor = page.cursor


async def _found(
    storage: SupportsSessionChanges, entries: Sequence[tuple[str, int]], who: Authority
) -> Mapping[str, EntryNow]:
    """Where each of *entries* stands, read as *who*; an entry the caller may not list is absent."""
    if not entries:
        return {}
    answered = await storage.find_entries(entries=entries, paths=(), authority=who)
    if isinstance(answered, ResultError):
        raise session_error(answered, op="rewind")
    return answered[0]


async def _standing(
    storage: SupportsSessionChanges, paths: Sequence[str], members: Sequence[tuple[str, str]], who: Authority
) -> tuple[Mapping[str, PathNow], Mapping[tuple[str, str], str]]:
    """The live entry at each of *paths*, and the row each set of *members* holds at its path, read as *who*."""
    answered = await storage.find_entries(entries=(), paths=paths, members=members, authority=who)
    if isinstance(answered, ResultError):
        raise session_error(answered, op="rewind")
    return answered[1], answered[2]


async def _beneath(storage: SupportsSessionChanges, entry_id: str) -> list[Beneath]:
    """Every entry that goes with the directory *entry_id* when it is deleted, read a page at a time."""
    listed: list[Beneath] = []
    after: str | None = None
    while True:
        answered = await storage.entries_beneath(entry_id=entry_id, after=after, limit=CHANGES_PAGE_MAX)
        if isinstance(answered, ResultError):
            raise session_error(answered, op="rewind")
        page, after = answered
        listed.extend(page)
        if after is None:
            return listed


async def _bodies(
    storage: SupportsSessionChanges, batch: Sequence[_Step], targets: Mapping[str, VersionReadTarget], who: Authority
) -> AsyncIterator[tuple[list[_Step], dict[str, EntryRow] | ResultError]]:
    """The bodies a batch of writes puts back, a group at a time, each group within the walk's bytes.

    *targets* is what each entry's body is read as. The sizes are read
    first and no body of that read is kept, so a group is cut before
    its bodies are held. A storage checks a body whatever columns are
    asked, so each body is read twice; a read of sizes alone would
    halve that. A group one of whose bodies cannot be read answers
    that read's error, and the caller stops there.
    """
    sizes: dict[str, int] = {}
    if len(batch) > 1:
        sized = [targets[step.entry_id]._replace(columns=frozenset({"size_bytes"})) for step in batch]
        measured = await storage.read_versions(targets=sized, authority=who)
        if len(measured.rows) == len(batch):
            sizes = {step.entry_id: row.size_bytes or 0 for step, row in zip(batch, measured.rows, strict=True)}
    group: list[_Step] = []
    held = 0
    for step in [*batch, None]:
        size = 0 if step is None else sizes.get(step.entry_id, 0)
        if group and (step is None or held + size > REWIND_BODY_BYTES):
            yield group, await _read(storage, group, targets, who)
            group, held = [], 0
        if step is not None:
            group.append(step)
            held += size


async def _read(
    storage: SupportsSessionChanges, group: Sequence[_Step], targets: Mapping[str, VersionReadTarget], who: Authority
) -> dict[str, EntryRow] | ResultError:
    """The body each step of *group* puts back, by entry, or the error of the read that could not answer them all."""
    wanted = [targets[each.entry_id] for each in group]
    read = await storage.read_versions(targets=wanted, authority=who)
    if not read.success:
        return read.errors[0]
    if len(read.rows) != len(group):
        return classified(ErrorKind.not_found, wanted[len(read.rows)].path)
    return {each.entry_id: row for each, row in zip(group, read.rows, strict=True)}


def _before(step: _Step) -> int:
    """The version whose body a write step puts back."""
    assert step.body is not None
    return step.body.version_before or 1


def _entry(mount: Mount, step: _Step, body: EntryRow) -> Entry:
    """The entry one write step sends: the body before, with the type and the bit before."""
    assert step.body is not None
    fields: dict[str, Any] = {"path": Path(_full(mount, step.path)), "executable": step.body.executable_before}
    if step.body.mime_before is not None:
        fields["mime_type"] = step.body.mime_before
    if body.data is not None:
        fields["data"] = body.data
    else:
        fields["content"] = body.content
    return Entry(**fields)


def _call(mount: Mount, batch: Sequence[_Step], held: Mapping[str, Vid]) -> dict[str, object]:
    """The keywords of one batch's call of its verb, with full paths and the vids it is held to."""
    verb = batch[0].verb
    vids: dict[str, object] = {"if_vids": dict(held)} if held else {}
    if verb == "move":
        pairs = [TwoPathOperation(_full(mount, step.path), _full(mount, step.dest or step.path)) for step in batch]
        return {"moves": pairs, **vids}
    if verb == "restore":
        return {"paths": [_full(mount, step.path) for step in batch], **vids}
    paths = [_full(mount, step.path) for step in batch]
    if batch[0].sweep:
        paths += [path for path in held if path != paths[0]]
    return {"paths": paths, "cascade": batch[0].sweep, **vids}


def _batches(laid: Sequence[_Step]) -> list[list[_Step]]:
    """The calls a walk sends: steps next to each other of one verb, of different entries, cut at the batch size.

    A move or a restore whose paths lie within another's of the same
    batch starts a new one, since a call judges its paths as the mount
    stood before it. A restored directory's delete is a call of its own.
    """
    batches: list[list[_Step]] = []
    entries: set[str] = set()
    paths: list[str] = []
    for step in laid:
        current = batches[-1] if batches else None
        size = REWIND_MOVE_BATCH if step.verb == "move" else REWIND_BATCH
        joins = (
            current is not None
            and not step.sweep
            and not current[0].sweep
            and current[0].verb == step.verb
            and len(current) < size
            and step.entry_id not in entries
            and not _tangled(step, paths)
        )
        if not joins:
            batches.append([])
            entries, paths = set(), []
        batches[-1].append(step)
        entries.add(step.entry_id)
        paths.extend(each for each in (step.path, step.dest) if each is not None)
    return batches


def _tangled(step: _Step, paths: Sequence[str]) -> bool:
    """Whether a move or a restore names a path within, or above, one its batch already names."""
    if step.verb not in ("move", "restore"):
        return False
    named = [each for each in (step.path, step.dest) if each is not None]
    return any(is_within(mine, theirs) or is_within(theirs, mine) for mine in named for theirs in paths)


def _report(
    shown: Sequence[tuple[_Plan, Sequence[tuple[Change, Vid | None]]]], errors: Sequence[ResultError]
) -> Rows[Change]:
    """A rewind's report: the rows of every mount at their full paths, and the errors."""
    rows: list[Change] = []
    for plan, each in shown:
        local = Rows[Change](ops=("rewind",), rows=tuple(row for row, _ in each))
        rows.extend(local.with_mount(plan.mount.path).rows)
    return Rows[Change](ops=("rewind",), rows=tuple(rows), errors=list(errors))


def _rewind_of(before_turn: str, report: Rows[Change], edges: int) -> Rewind:
    """A preview's answer: the report, and no turn and no stamp removed."""
    return Rewind(before_turn=before_turn, turns=0, stamps=0, files=report, edges=edges)


def _refusal(report: Rows[Change]) -> Exception:
    """The exception a refused rewind raises: of its first error's kind, with the report as its result."""
    first = report.errors[0]
    return exception_for_kind(first.kind)(first.message, result=report)


def _kind(kind: str) -> ObjectKind:
    """The kind of a report's row, from the word the record keeps."""
    return "directory" if kind == "directory" else "file"


def _full(mount: Mount, path: str) -> str:
    """The full path of *path* of the mount's storage."""
    return str(Path(path).with_mount(mount.path))


def _above(path: str) -> list[str]:
    """Every directory above *path*, but for the root."""
    above: list[str] = []
    parent = parent_of(path)
    while parent != "/":
        above.append(parent)
        parent = parent_of(parent)
    return above
