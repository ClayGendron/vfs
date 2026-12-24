"""Trash-family statement builders for ``DatabaseStorage`` — delete,
restore, destroy.

A deleted row stays at its path with a tombstone: ``deleted_at`` and
``trash_root_id``, the row a delete named. The three verbs here set it,
clear it, and destroy what carries it. Each is a serialized verb
(``serialized.py``): its body's first statement takes the per-mount
serialization point, its claims are guarded on the version it judged,
and a guard miss redrives the whole verb from a fresh snapshot. Nothing
here rewrites a path, a parent pointer or a posting — that is
``topology.py``'s province — so permissions never notice a delete and
the postings never move.

Every verb is set-based: it judges the whole batch against one bounded
fetch, then issues each kind of statement once per chunk of the batch,
so a 10,000-target call costs the same handful of round trips as a
one-target call on every engine.

Delete fetches one pre-batch committed snapshot for classification,
then walks targets in request order down the ladder the conformance
suite pins — root refusal, covered/repeat subsumption judged against
the snapshot, ``not_empty`` on ``cascade=False`` — and claims each
surviving target: ``deleted_at`` and ``trash_root_id`` (the row's own
id) on the row, guarded on its version, then the same stamp on every
live descendant of each claimed directory, each pointing at that root.
Path, parent, name, label, owner, postings and the fs mirror row are
untouched, and a descendant tombstoned earlier keeps its own root and
time. A tombstoned row in the snapshot reads as absent, and its refusal
carries the trashed hint.

Restore clears the tombstone on a deleted root or on a member inside a
deleted directory. Addressed by the row's own path or its trash path, it
restores in place or to another path on the same mount (``to``),
optionally minting missing live ancestors (``parents=True``) while
leaving deleted directories untouched in trash. Restoring a file brings
back that file alone; restoring an in-place root directory clears its
delete set by ``trash_root_id`` without touching ``vfs_segments``;
restoring a member directory clears only descendants in its delete set
beneath its path; restoring to a new path rewrites the root and its
delete-set descendants, updates their labels and ``vfs_segments``
postings synchronously, and rehomes the root's fs edge. The caller's
permit sees the row before any refusal is worded, so a caller who may
not see it is answered as if the target were absent.

Destroy is the only verb that removes rows for good, and it acts only
on what is already deleted: its address is the trash view. Until a
deleted file is destroyed, it keeps its body, version rows, and derived
rows (chunks, postings, edges) so ``grep`` and ``search`` scoped to
``/.vfs/trash`` remain operational. Destroy removes the entry, body,
version, chunk, segment, and edge rows immediately; epoch-scoped index
rows (trigram and lexical postings) stay in the index tables until a
full index build replaces the base epoch (they never surface in ``grep``
or ``search``). At the head,
retention runs in short serialized slices
(:mod:`vfs.storage.backends.database.retention`), reclaiming expired
tombstoned roots and aged orphan body/version rows.
At a trash path beneath the head it removes the newest deleted root
there with its set, whatever its age. Any other address is ``invalid``,
so no call removes a live row. A caller other than the system actor
removes only rows everyone holds ``read_write`` on, and runs retention
only where no posture of the mount is below it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol, cast

from sqlalchemy import and_, bindparam, case, column, delete, false, func, literal, not_, select, true, update, values
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from vfs.authority import EVERYONE_NAME, Authority
from vfs.deadline import current_stored_path_budget
from vfs.models import Change
from vfs.models.rows import vid_at
from vfs.ops import VERB_RUNGS
from vfs.paths import (
    DESTROY_ADDRESS,
    MAX_STORED_PATH_LENGTH,
    ROOT,
    TMP_ROOT,
    TRASH_ROOT,
    Path,
    address_of,
    beneath_tmp,
    byte_length,
    is_trash_path,
    trash_path_of,
)
from vfs.results import ErrorKind, ResultError, Rows, already_exists, classified, refused, wrong_kind
from vfs.results.kinds import TRASH_ROOT_KEY
from vfs.storage.backends.database.authorized import (
    BEYOND_RIGHTS,
    admit_beneath,
    destination_postures,
    judging,
    left_nothing_live,
    live_beneath,
)
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.cutoffs import retention_cutoff
from vfs.storage.backends.database.descent import (
    LIKE_ESCAPE,
    NOTHING_KEPT,
    KeptApart,
    ancestor_chain,
    bound_descendants,
    classify_miss,
    descendant_binds,
    descendant_bounds,
    descendant_filter,
    descendant_pattern,
    hinted,
    newest_deleted,
    outside_kept,
    rows_by_path,
    subtree_filter,
    targets_with_ancestors,
    tombstone_side,
    tombstoned_roots,
    trashed_hint,
)
from vfs.storage.backends.database.dialects import StaleSnapshot, chunked
from vfs.storage.backends.database.edges import insert_fs_rows, rehome_fs_rows
from vfs.storage.backends.database.labels import inflight_marks, label_of, labels_for, posture_rows, watch_postures
from vfs.storage.backends.database.lexical import record_stale, record_trashed_beneath
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.rights import denied, unauthenticated_at
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.segments import insert_postings, move_postings
from vfs.storage.backends.database.serialized import (
    SNAPSHOT_COLUMNS,
    Claim,
    PendingRow,
    bump_many,
    claim,
    claim_rows,
    fetch_snapshot,
    final_rows,
    observe_final,
    point_row,
    serialize,
    snapshot_columns,
)
from vfs.storage.backends.database.session_changes import ChangeNote, notes_of
from vfs.storage.backends.database.session_folders import folder_life, stamp_crossed
from vfs.storage.backends.database.staging import occupant_exists, required_refusal
from vfs.storage.backends.database.trash_history import record_change
from vfs.storage.grants import LEVEL_RANK, ancestors_and_self, covers
from vfs.storage.protocol import TOOL_HEADS
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence

    from sqlalchemy import ColumnElement, Select, Table
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.ops import Rung
    from vfs.storage.backends.database.descent import Admits
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Rights
    from vfs.storage.grants import PostureRows
    from vfs.storage.protocol import FolderLeft
    from vfs.vid import VidMint, VidOrAbsent

# A restore target adds its root and what the caller's permit judges it by.
_TOMBSTONE_COLUMNS: Final[tuple[str, ...]] = (
    *SNAPSHOT_COLUMNS,
    "trash_root_id",
    "owner_id",
    "everyone_level",
    "content_hash",
)

# The everyone label below which only the system actor destroys a row.
_OPEN: Final = LEVEL_RANK["read_write"]

# Column values that clear a row's tombstone back to live state.
_LIVE_AGAIN: Final[dict[str, object]] = {"deleted_at": None, "trash_root_id": None, "name_generation": 0}


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------


async def delete_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    targets: list[Path],
    cascade: bool,
    authority: Authority | None,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
) -> Rows[Change]:
    """Adjudicate and apply a batch of deletes as a set.

    Misses, covered targets, and repeats are judged against the
    pre-batch committed snapshot of the live rows — after an earlier
    target is deleted in-transaction, a live probe would blame the wrong
    path. The
    ``cascade=False`` occupancy check counts each directory target's
    live children once, in one chunked statement, and credits the
    children this batch claims ahead of it, so a target emptied earlier
    in the batch deletes cleanly. A path with no live row is a miss, and
    where a deleted row lies there it carries the trashed hint. Each deleted row
    observes its pre-delete snapshot state plus the time of the delete.
    A target with a key in *if_vids*, covered or not, whose live row has
    another vid, or any vid under the mark ``ABSENT``, is ``conflict``:
    judged after the miss and before ``not_empty``.
    *authority* is recorded in the mount's trash history (defaulting to the
    system actor when omitted). *gate* runs right after the serialization
    point, so its checks judge the state the batch will act on; any refusal
    fails the batch whole.

    Nothing is written until every target is judged: a covered target
    that carries a key is held by one guarded set, the claims run as
    one guarded set, the descendant stamps once per chunk of claimed
    directories, a seek then proves nothing live is left beneath them,
    each distinct parent is bumped once, and the trash history rows are
    appended as the transaction's last writes.
    """
    who = Authority.system() if authority is None else authority
    entry = tables.entry
    required = if_vids or {}
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("delete", *refusals)
    snapshot = await fetch_snapshot(session, entry, profile, membership_budget, targets)
    await seam("delete:post-snapshot")
    live = snapshot
    kinds = {path: row["kind"] for path, row in live.items()}
    unique = set(targets)
    occupancy = Counter[str]()
    if not cascade:
        directories = [row["entry_id"] for row in live.values() if row["kind"] == "directory"]
        occupancy = await _live_child_counts(session, entry, profile, membership_budget, directories)
    now = datetime.now(UTC)
    seen: set[Path] = set()
    claims: list[RowMapping] = []
    held: dict[str, RowMapping] = {}
    emptied = Counter[str]()
    rows: list[Change] = []
    errors: list[ResultError] = []
    for target in targets:
        if target == ROOT:
            errors.append(classified(ErrorKind.invalid, target, detail="the root directory cannot be deleted"))
            continue
        # A target inside another target's cascade — or a repeat — is
        # subsumed: judged against committed state, order-independent.
        covered = cascade and any(ancestor in unique for ancestor in ancestor_chain(target))
        if covered or target in seen:
            row = live.get(str(target))
            if row is None:
                errors.append(classify_miss(target, kinds))
            elif (stale := required_refusal(mint, target, row, required.get(target))) is not None:
                errors.append(stale)
            else:
                rows.append(_observe_deleted(target, row, mint, deleted_at=now))
                if covered and target in required:
                    held[row["entry_id"]] = row
            continue
        seen.add(target)
        row = live.get(str(target))
        if row is None:
            errors.append(classify_miss(target, kinds))
            continue
        if (stale := required_refusal(mint, target, row, required.get(target))) is not None:
            errors.append(stale)
            continue
        if not cascade and occupancy[row["entry_id"]] > emptied[row["entry_id"]]:
            errors.append(classified(ErrorKind.not_empty, target))
            continue
        claims.append(row)
        emptied[row["parent_id"]] += 1
        rows.append(_observe_deleted(target, row, mint, deleted_at=now))
    if errors:
        return refused("delete", *await hinted(session, entry, errors, profile, membership_budget))
    # The claim window: snapshot read, tombstones not yet set — a rival
    # child committing here bumps its parent and must flip the guard.
    await seam("delete:post-collect")
    refusal = await _hold_covered(session, entry, profile, parameter_budget, membership_budget, list(held.values()))
    if refusal is not None:
        return refused("delete", refusal)
    refusal = await tombstone_roots(session, tables, profile, parameter_budget, membership_budget, claims, now)
    if refusal is not None:
        return refused("delete", refusal)
    directories = [row for row in claims if row["kind"] == "directory"]
    await _tombstone_descendants(session, tables, profile, membership_budget, directories, now)
    if cascade:
        await left_nothing_live(
            session, entry, profile, parameter_budget, [row["path"] for row in directories], "delete's stamp"
        )
    # Judged again only where the gate judged it: without cascade a claimed directory had no live child.
    deleted_roots = {Path._brand(row["path"]): row["entry_id"] for row in directories} if cascade else {}
    await admit_beneath(session, list(deleted_roots), trash_roots=deleted_roots)
    await bump_many(session, entry, profile, membership_budget, [row["parent_id"] for row in claims])
    await record_change(session, tables, "delete", who, now, claims)
    if (notes := notes_of(session)) is not None:
        # The roots alone: what lies beneath a deleted directory keeps its version and follows its root.
        notes.extend(_stepped("deleted", row, row["path"]) for row in claims)
    return Rows[Change](ops=("delete",), rows=rows)


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


class _RestoreLadder:
    """The restore ladder over the pre-batch fetches, carrying the batch's own restores forward.

    *live* are the live rows at every destination path and its
    ancestors; *gone* the newest deleted rows at every target's stored
    path and its ancestors. Every target is judged against them plus
    what earlier targets in the batch restored or minted.
    """

    def __init__(
        self,
        live: Mapping[str, RowMapping],
        gone: Mapping[str, RowMapping],
        mint: VidMint,
        read_rights: Rights | None = None,
        *,
        parents: bool = False,
    ) -> None:
        self._live = dict(live)
        self._kinds = {path: row["kind"] for path, row in live.items()}
        self._sets: dict[str, list[RowMapping]] = defaultdict(list)
        for row in gone.values():
            if row["trash_root_id"] is not None:
                self._sets[row["trash_root_id"]].append(row)
        self._restored: dict[str, str] = {}
        self._mint = mint
        self._read_rights = read_rights
        self._parents = parents

    def occupant(self, path: str) -> RowMapping | None:
        """The live row at *path* before the batch, or ``None``."""
        return self._live.get(path)

    def verdict(self, target: Path, stored: Path, dest: Path, row: Mapping[Any, Any] | None) -> ResultError | None:
        """The ladder's refusal for *target* restoring from *stored* to *dest*, or ``None`` when *row* may come back.

        *row* is the deleted row the caller reaches at *stored*, or ``None``.
        """
        locus = dest if dest != stored else target
        if dest != stored and row is None:
            return classified(ErrorKind.not_found, target) if stored != target else classify_miss(target, self._kinds)
        if str(dest) in self._restored:
            return already_exists(locus)
        if (live := self._live.get(str(dest))) is not None:
            return occupant_exists(locus, live, self._mint, self._read_rights)
        if row is None:
            return classified(ErrorKind.not_found, target) if stored != target else classify_miss(target, self._kinds)
        for ancestor in ancestor_chain(dest):
            kind = self._kinds.get(str(ancestor))
            if kind is None:
                if self._parents:
                    continue
                return classified(ErrorKind.not_found, ancestor, target=dest)
            if kind != "directory":
                return wrong_kind(kind, ancestor, target=dest)
        return None

    def missing_ancestors(self, dest: Path) -> list[Path]:
        """Ancestors of *dest* absent from live state and not yet restored/minted, shallowest first."""
        return [ancestor for ancestor in ancestor_chain(dest) if str(ancestor) not in self._kinds]

    def mint_ancestors(self, ancestors: Sequence[Path], ids: Mapping[Path, str]) -> None:
        """Record implicitly minted parent directories so later batch targets see them as live."""
        for ancestor in ancestors:
            self._restored[str(ancestor)] = ids[ancestor]
            self._kinds[str(ancestor)] = "directory"

    def parent_of(self, dest: Path) -> str:
        """The entry id of the live directory at *dest*'s parent path, minted or earlier restored included."""
        parent = str(dest.parent_dir)
        if parent in self._restored:
            return self._restored[parent]
        return self._live[parent]["entry_id"]

    def restore(self, root: Mapping[Any, Any], dest: Path) -> None:
        """Record that *root* (and its delete-set descendants if a directory) is restored at *dest*."""
        self._restored[str(dest)] = root["entry_id"]
        self._kinds[str(dest)] = root["kind"]
        if root["kind"] != "directory":
            return
        old_prefix = root["path"] + "/"
        for member in self._sets[root["trash_root_id"]]:
            if member["path"].startswith(old_prefix):
                mapped = str(dest) + member["path"][len(root["path"]) :]
                self._kinds[mapped] = member["kind"]
                self._restored[mapped] = member["entry_id"]


class RestorePermit(Protocol):
    """The caller's say on one restore target, asked before the ladder's refusal is worded.

    It is given the target, its destination, the row the caller is
    shown there (or ``None``) and the ladder's verdict (or ``None``);
    an answer other than ``None`` refuses the target in its own words.
    """

    async def __call__(
        self,
        session: AsyncSession,
        target: Path,
        dest: Path,
        shown: Mapping[Any, Any] | None,
        verdict: ResultError | None,
        /,
    ) -> ResultError | None: ...


class _Restore(NamedTuple):
    """The fixed terms of one restore call, read by each of its phases; *owner* is the caller where rows have one."""

    session: AsyncSession
    tables: VFSTables
    profile: DialectProfile
    parameter_budget: int
    membership_budget: int
    authority: Authority | None
    owner: str | None
    mint: VidMint


class _Reached(NamedTuple):
    """What a restore reads before it judges, keyed by target or by path.

    *stored* is the path each target's row lies at and *dest_of* the
    path it comes back at. *live* are the live rows on those paths and
    their ancestors, *gone* the newest deleted row at each stored path
    and its ancestors, *reached* those of them the caller reaches, and
    *reached_own* the rows it reaches as their owner.
    """

    stored: dict[Path, Path]
    dest_of: dict[Path, Path]
    live: dict[str, RowMapping]
    gone: dict[str, RowMapping]
    reached: dict[str, RowMapping]
    reached_own: dict[str, RowMapping]

    def row(self, target: Path) -> RowMapping | None:
        """The deleted row the caller reaches for *target*; one reached as its owner serves its own path alone."""
        at = self.stored[target]
        return self.reached.get(str(at)) or (self.reached_own.get(str(at)) if at == target else None)


class _RestoreClaim(NamedTuple):
    """One target the ladder passed: its deleted row, where it comes back, and the live parent it comes back under."""

    target: Path
    row: RowMapping
    dest: Path
    parent_id: str

    @property
    def in_place(self) -> bool:
        """Whether the row comes back at the path it holds, so it is cleared where it is and no path is rewritten."""
        return str(self.dest) == self.row["path"]


class _Judged(NamedTuple):
    """What judging a restore batch in request order leaves.

    *claims* are the targets that passed, *mint_ids* the fresh id of
    each missing ancestor they need and *mint_targets* the destination
    that first needed it. *errors* are the refusals, and
    *ladder_answers* the places in it of the ladder's own.
    """

    claims: list[_RestoreClaim]
    mint_ids: dict[Path, str]
    mint_targets: dict[Path, Path]
    errors: list[ResultError]
    ladder_answers: set[int]


class _Brought(NamedTuple):
    """One entry a restore at another path brings back beneath its root: where it lay, and where it comes back."""

    entry_id: str
    old_path: str
    new_path: str
    kind: str
    version: int


class _MovedRestore(NamedTuple):
    """The one entry a call restores at another path: its row, where it lands, and the rewrite of its delete set."""

    row: RowMapping
    dest: Path
    parent_id: str
    postures: PostureRows
    descendants: list[_Brought]


class _RestorePlan(NamedTuple):
    """What a judged batch will write beyond its claims: each minted ancestor's label, and its moved entry, if any."""

    ancestor_labels: dict[str, int]
    moved: _MovedRestore | None


@dataclass(frozen=True, slots=True)
class RestorePlan:
    """The read-and-judge result of :func:`restore_plan`: either refusals or a validated restore plan."""

    refusals: tuple[ResultError, ...] = ()
    call: _Restore | None = None
    live: Mapping[str, RowMapping] | None = None
    judged: _Judged | None = None
    plan: _RestorePlan | None = None


async def restore_plan(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    targets: list[Path],
    to: Path | None = None,
    parents: bool = False,
    authority: Authority | None,
    permit: RestorePermit | None = None,
    reach: Admits | None = None,
    hint: Callable[[AsyncSession, Sequence[ResultError]], Awaitable[list[ResultError]]],
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
) -> RestorePlan:
    """Read live and deleted rows for *targets*, judge rights, ladder, ``to``/``parents``, and ``if_vids``."""
    owner = None if authority is None or authority.is_system else authority.owner_subject
    call = _Restore(session, tables, profile, parameter_budget, membership_budget, authority, owner, mint)
    reached = await _read_reached(call, targets, to, reach)
    judged = await _judge_targets(call, reached, targets, permit, if_vids or {}, parents=parents)
    errors = [*judged.errors]
    if not errors:
        plan = await _plan_restore(call, judged)
        if isinstance(plan, _RestorePlan):
            return RestorePlan(call=call, live=reached.live, judged=judged, plan=plan)
        errors.append(plan)
    # The ladder's own answers, which no permit reworded, carry the hint; one lookup for all of them.
    answers = await hint(session, [errors[n] for n in sorted(judged.ladder_answers)])
    for n, answer in zip(sorted(judged.ladder_answers), answers, strict=True):
        errors[n] = answer
    return RestorePlan(refusals=tuple(errors))


async def restore_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    judge: Callable[[AsyncSession], Awaitable[tuple[tuple[ResultError, ...], RestorePlan | None]]],
    mint: VidMint,
    keeps_folders: bool = False,
) -> Rows[Change]:
    """Bring back the newest deleted row at each target's path, in place or at *to*, judged in request order.

    *judge* runs right after the serialization point and returns the plan's
    refusals or claims (built via :func:`restore_plan` under the caller's
    rights, ``to``/``parents`` rules, and preconditions). With
    *keeps_folders* an entry restored on the other side of ``/tmp``
    from where it was deleted is stamped for the next chunk pass.
    """
    del profile, parameter_budget, membership_budget, mint
    await serialize(session, tables.lock)
    refusals, plan = await judge(session)
    if refusals:
        return refused("restore", *refusals)
    assert plan is not None and plan.call is not None and plan.live is not None
    assert plan.judged is not None and plan.plan is not None
    return await _apply_restore(plan.call, plan.live, plan.judged, plan.plan, keeps_folders=keeps_folders)


# ---------------------------------------------------------------------------
# Destroy
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DestroyPlan:
    """The read-and-judge result of :func:`destroy_plan`: refusals, trash-path members, or head cutoff."""

    refusals: tuple[ResultError, ...] = ()
    root_id: str | None = None
    members: tuple[RowMapping, ...] = ()
    cutoff: datetime | None = None


async def destroy_plan(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    path: Path,
    authority: Authority,
    shows: Admits | None,
    trash_days: int,
    kept: KeptApart = NOTHING_KEPT,
) -> DestroyPlan:
    """Judge a ``destroy`` at *path* without mutating: trash-path set or head posture and expiry check.

    The branch for the trash head serves :meth:`DatabaseStorage.admits` alone. The verb at the head
    runs the sliced retention pass instead, which judges each slice under the same cutoff rule; this
    branch answers the same refusals in one bounded read, writing nothing and taking no lock, as a
    pre-flight must. It stays beside the trash-path branch so ``judge_destroy`` has one plan to ask.
    With *kept* a named caller's plan reads no posture row at or beneath ``/tmp``, ``/home`` or a
    tool head it keeps and no expired root there, as its slices destroy none.
    """
    entry = tables.entry
    open_only = not authority.is_system
    if path != TRASH_ROOT:
        stored = address_of(str(path)).stored
        columns = snapshot_columns(entry, _TOMBSTONE_COLUMNS)
        row = (await newest_deleted(session, entry, [stored], columns, profile, membership_budget)).get(stored)
        if row is None or (shows is not None and not shows(row)):
            return DestroyPlan(refusals=(classified(ErrorKind.not_found, path),))
        if row["trash_root_id"] != row["entry_id"]:
            hint = {**trashed_hint(row["deleted_at"]), TRASH_ROOT_KEY: row["trash_root_id"]}
            miss = classified(ErrorKind.not_found, path, detail="inside a deleted tree; destroy its root", data=hint)
            return DestroyPlan(refusals=(miss,))
        scope = entry.c.trash_root_id == row["entry_id"]
        members = (await session.execute(select(*columns).where(scope).order_by(entry.c.path))).mappings().all()
        if open_only and (
            _beneath_tool_heads(kept, members)
            or await _any_below_open(session, tables, profile, membership_budget, members)
        ):
            return DestroyPlan(refusals=(classified(ErrorKind.permission_denied, path),))
        return DestroyPlan(root_id=row["entry_id"], members=tuple(members))
    stored_days = (
        await session.execute(select(tables.meta.c.trash_days).where(tables.meta.c.id == 1))
    ).scalar_one_or_none()
    days = trash_days if stored_days is None else int(stored_days)
    if not open_only:
        return DestroyPlan(cutoff=retention_cutoff(datetime.now(UTC), days))
    if await posture_below_open(session, tables, kept=kept):
        return DestroyPlan(refusals=(classified(ErrorKind.permission_denied, path),))
    cutoff = retention_cutoff(datetime.now(UTC), days)
    # One bounded read checks whether any expired tombstoned set holds a row below read_write.
    root = entry.alias("expired_root")
    below_open = (
        select(entry.c.entry_id)
        .select_from(entry.join(root, entry.c.trash_root_id == root.c.entry_id))
        .where(root.c.deleted_at < cutoff, tombstoned_roots(root), entry.c.everyone_level != _OPEN)
        .where(*outside_kept(root, profile, kept))
        .limit(1)
    )
    if (await session.execute(below_open)).first() is not None:
        return DestroyPlan(refusals=(classified(ErrorKind.permission_denied, path),))
    return DestroyPlan(cutoff=cutoff)


async def destroy_expired_roots(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    path: Path,
    cutoff: datetime | Callable[[AsyncSession], Awaitable[datetime | ResultError]],
    authority: Authority,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    mint: VidMint,
    limit: int,
    now: datetime | None = None,
    kept: KeptApart = NOTHING_KEPT,
) -> tuple[Rows[Change], bool]:
    """Destroy at most *limit* oldest expired tombstoned roots (each with its whole set) in one serialized slice.

    Returns the slice's ``Rows[Change]`` (ordered by trash path, then
    ``deleted_at``) and whether another slice of expired roots remains.
    When *cutoff* is a callable, it is awaited inside the serialized
    transaction after authorization and posture checks pass, and a
    refusal it answers in place of a cutoff refuses the slice. With
    *kept* a named caller's slice reads no posture row at or beneath
    ``/tmp``, ``/home`` or a tool head it keeps and takes no root there;
    what a session deleted stays until the system authority's pass or
    the end of its folder, and what a home or a tool head deleted until
    the system authority's pass.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    slice_limit = min(limit, membership_budget)
    entry = tables.entry
    open_only = not authority.is_system
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("destroy", *refusals), False
    if open_only:
        await watch_postures(session, tables)
        if await posture_below_open(session, tables, kept=kept):
            return refused("destroy", classified(ErrorKind.permission_denied, path)), False
    cutoff_at = cutoff if isinstance(cutoff, datetime) else await cutoff(session)
    if isinstance(cutoff_at, ResultError):
        return refused("destroy", cutoff_at), False
    reached = outside_kept(entry, profile, kept if open_only else NOTHING_KEPT)
    expired = (
        select(*snapshot_columns(entry))
        .where(entry.c.deleted_at < cutoff_at, tombstoned_roots(entry), *reached)
        .order_by(entry.c.deleted_at)
        .limit(slice_limit + 1)
    )
    found = (await session.execute(expired)).mappings().all()
    has_more = len(found) > slice_limit
    roots = list(found[:slice_limit])
    if not roots:
        return Rows[Change](ops=("destroy",)), False
    # A root a rival restore brought back mid-purge is live again: the
    # tombstone proof misses it, and the redrive no longer finds it expired.
    still_tombstoned = tombstone_side(entry, trashed=True)
    scope = membership(entry.c.trash_root_id, [root["entry_id"] for root in roots], profile)
    if await _purge(session, tables, profile, membership_budget, scope, still_tombstoned, open_only=open_only):
        return refused("destroy", classified(ErrorKind.permission_denied, path)), False
    ordered = sorted(roots, key=lambda r: (r["path"], r["deleted_at"]))
    stamped = datetime.now(UTC) if now is None else now
    await record_change(session, tables, "expire", authority, stamped, ordered)
    rows = [_observe_destroyed(root, mint) for root in ordered]
    return Rows[Change](ops=("destroy",), rows=rows), has_more


async def destroy_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    path: Path,
    authority: Authority,
    judge: Callable[[AsyncSession], Awaitable[tuple[tuple[ResultError, ...], DestroyPlan | None]]],
    mint: VidMint,
) -> Rows[Change]:
    """Remove the newest deleted root at a trash path beneath ``/.vfs/trash`` with its set.

    The head ``/.vfs/trash`` is routed through :mod:`vfs.storage.backends.database.retention`
    in bounded slices. *judge* runs right after the serialization point and
    returns refusals or the :class:`DestroyPlan` (built via :func:`destroy_plan`).
    """
    if not is_trash_path(str(path)) or path == TRASH_ROOT:
        return refused("destroy", classified(ErrorKind.invalid, path, detail=DESTROY_ADDRESS))
    entry = tables.entry
    open_only = not authority.is_system
    await serialize(session, tables.lock)
    refusals, plan = await judge(session)
    if refusals:
        return refused("destroy", *refusals)
    assert plan is not None and plan.root_id is not None
    scope = entry.c.trash_root_id == plan.root_id
    proof = tombstone_side(entry, trashed=True)
    await _purge(session, tables, profile, membership_budget, scope, proof, open_only=open_only, judged=True)
    root = next(member for member in plan.members if member["entry_id"] == plan.root_id)
    await record_change(session, tables, "destroy", authority, datetime.now(UTC), [root])
    if (notes := notes_of(session)) is not None:
        # The members are read in path order, so the root comes before every entry beneath it.
        notes.extend(
            ChangeNote("destroyed", m["kind"], m["entry_id"], m["path"], version_before=m["version"])
            for m in plan.members
        )
    return Rows[Change](ops=("destroy",), rows=[_observe_destroyed(member, mint) for member in plan.members])


async def delete_by_life(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    folder: str,
    life: str,
    mint: VidMint,
) -> Rows[Change]:
    """Delete the live directory at *folder*, and every row beneath it, when its row carries *life*.

    The serialization point is taken first and the row read behind it,
    so the life judged is the life of the folder the cascade stamps.
    No live row at the path, or a row of another life, changes nothing
    and answers no row; ``NO_LIFE`` is the life of a row that carries
    none. The delete is the system's, as every ending of a session's
    folder is.
    """
    entry = tables.entry
    await serialize(session, tables.lock)
    if await folder_life(session, entry, folder) != life:
        return Rows[Change](ops=("delete",), rows=[])
    return await delete_rows(
        session,
        tables,
        profile,
        parameter_budget,
        membership_budget,
        targets=[Path._brand(folder)],
        cascade=True,
        authority=None,
        mint=mint,
    )


async def purge_slice(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    path: str,
    limit: int,
    mint: VidMint,
) -> tuple[Rows[Change], FolderLeft]:
    """Remove for good at most *limit* deleted rows at or beneath *path*, deepest first, and say what is left.

    The serialization point is taken first. A live row at *path* stops
    the slice before it removes a row: the deleted rows beneath a live
    folder are its session's own trash. The rows are read in descending
    order of path, so a row goes before its parent and a pass stopped
    between two slices leaves no row without its ancestors. Each is
    removed from every family table, proved still deleted. A slice
    holds the point for its length, so the verbs that take the point
    wait behind at most *limit* rows.
    """
    entry = tables.entry
    await serialize(session, tables.lock)
    if await point_row(session, entry, path, ("entry_id",)) is not None:
        return Rows[Change](ops=("destroy",), rows=[]), "live_folder"
    gone = tombstone_side(entry, trashed=True)
    within = subtree_filter(entry, path, profile)
    columns = snapshot_columns(entry, _TOMBSTONE_COLUMNS)
    deepest = select(*columns).where(within, gone).order_by(entry.c.path.desc(), entry.c.entry_id.desc()).limit(limit)
    rows = (await session.execute(deepest)).mappings().all()
    for chunk in chunked([row["entry_id"] for row in rows], membership_budget):
        scope = membership(entry.c.entry_id, chunk, profile) & gone
        await _purge(session, tables, profile, membership_budget, scope, gone)
    stands = (await session.execute(select(entry.c.entry_id).where(within).limit(1))).first()
    removed = Rows[Change](ops=("destroy",), rows=[_observe_destroyed(row, mint) for row in rows])
    return removed, "empty" if stands is None else "deleted_rows"


async def tombstone_roots(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    rows: Sequence[RowMapping],
    now: datetime,
) -> ResultError | None:
    """Mark every claimed row deleted — each its own root — guarded on the version the snapshot judged.

    Writes are not serialized with this verb, and every child create or
    update bumps its parent, so a rival committing between the snapshot
    and this claim flips the guard. The miss raises
    :class:`StaleSnapshot`; the verb redrives whole from a fresh
    snapshot, which is correctness by construction.

    Stamping ``deleted_at`` also demotes ``encoded`` for the content
    kinds: the next index build excludes the row, so leaving the flag up
    would make the row invisible to both grep tiers when it comes back.
    Demoted, it is served scan-side immediately — the trash view
    included — and a restore finds ``chunked & ~encoded``,
    already pending re-coverage. A directory has nothing to re-cover and
    keeps the flag true. Every other row is recorded stale for the
    lexical index where it was deleted
    (:func:`~vfs.storage.backends.database.lexical.record_stale`), so a
    search cuts its base numbers there: the delete verb's roots and the
    file a replacing move lands on pass here alike.
    """
    entry = tables.entry
    claims = [Claim(row["entry_id"], row["version"]) for row in rows]
    assign = {
        "deleted_at": now,
        "trash_root_id": entry.c.entry_id,
        "name_generation": entry.c.id,
        "encoded": _encoded_once_deleted(entry),
        "version": entry.c.version + 1,
    }
    miss = "a rival write moved an entry past the delete's snapshot"
    side = tombstone_side(entry, trashed=False)
    refusal = await claim_rows(
        session, entry, profile, parameter_budget, membership_budget, claims, side=side, assign=assign, miss=miss
    )
    if refusal is None:
        stale = [(row["entry_id"], row["path"]) for row in rows if row["kind"] != "directory"]
        await record_stale(session, tables, profile, membership_budget, stale)
    return refusal


async def posture_below_open(session: AsyncSession, tables: VFSTables, *, kept: KeptApart = NOTHING_KEPT) -> bool:
    """Whether a posture row of the mount holds a level other than ``read_write``.

    One read of the everyone range of the grants key, which stops at the
    first such row. The posture rows are judged and not the labels on the
    entries, which lag a posture change by the length of its relabel.
    Where *kept* says the storage keeps session folders, the posture row
    at ``/tmp`` is left out; where it keeps homes, every posture row at
    and beneath ``/home`` is, and where it keeps tools, every one at and
    beneath ``/bin`` and ``/mcp``: a host sets these as the system, and a
    named caller's pass reaches nothing beneath them whatever they say.
    """
    grants = tables.grants
    below = (grants.c.principal_id == EVERYONE_NAME) & (grants.c.level != "read_write")
    if kept.folders:
        below &= grants.c.path_prefix != TMP_ROOT
    for root in (root for root in kept.roots() if root != TMP_ROOT):
        beneath = func.substr(grants.c.path_prefix, 1, len(root) + 1) == root + "/"
        below &= (grants.c.path_prefix != root) & not_(beneath)
    return (await session.execute(select(grants.c.path_prefix).where(below).limit(1))).first() is not None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _read_reached(call: _Restore, targets: list[Path], to: Path | None, reach: Admits | None) -> _Reached:
    """Read what the ladder judges *targets* against: two bounded fetches, and a third for the caller's own rows."""
    session, entry, profile, membership_budget = call.session, call.tables.entry, call.profile, call.membership_budget
    columns = snapshot_columns(entry, _TOMBSTONE_COLUMNS)
    stored = {target: Path._brand(address_of(str(target)).stored) for target in targets}
    dest_of = {target: (to if to is not None else stored[target]) for target in targets}
    live_paths = targets_with_ancestors([*dest_of.values(), *stored.values()])
    gone_paths = targets_with_ancestors(stored.values()) - {str(ROOT)}
    live = await rows_by_path(session, entry, live_paths, columns, profile, membership_budget, side="live")
    gone = await newest_deleted(session, entry, gone_paths, columns, profile, membership_budget)
    reached = {path: row for path, row in gone.items() if reach is None or reach(row)}
    # The second step serves a row's own path alone: a trash path names the newest, and no other row.
    unreached = [str(target) for target in targets if stored[target] == target and str(target) in gone]
    unreached = [path for path in unreached if path not in reached]
    reached_own: dict[str, RowMapping] = {}
    if reach is not None and call.owner is not None and unreached:
        mine = await newest_deleted(session, entry, unreached, columns, profile, membership_budget, owner=call.owner)
        reached_own = {path: row for path, row in mine.items() if reach(row)}
    return _Reached(stored, dest_of, live, gone, reached, reached_own)


async def _judge_targets(
    call: _Restore,
    reached: _Reached,
    targets: list[Path],
    permit: RestorePermit | None,
    required: Mapping[Path, VidOrAbsent],
    *,
    parents: bool,
) -> _Judged:
    """Judge every target down the restore ladder in request order, each seeing what earlier ones restored.

    The caller's permit sees a target before its refusal is worded, the
    ladder's verdict comes next, and the target's condition last. A
    target that passes claims its row and, with *parents*, a fresh id
    for each ancestor its destination lacks.
    """
    session, mint, gone = call.session, call.mint, reached.gone
    ladder = _RestoreLadder(reached.live, gone, mint, judging(session, "read"), parents=parents)
    claims: list[_RestoreClaim] = []
    mint_ids: dict[Path, str] = {}
    mint_targets: dict[Path, Path] = {}
    errors: list[ResultError] = []
    ladder_answers: set[int] = set()
    for target in targets:
        at = reached.stored[target]
        dest = reached.dest_of[target]
        row = reached.row(target)
        verdict = ladder.verdict(target, at, dest, row)
        if permit is not None:
            shown = (
                (row or gone.get(str(at))) if dest != at else (ladder.occupant(str(dest)) or row or gone.get(str(at)))
            )
            if (reworded := await permit(session, target, dest, shown, verdict)) is not None:
                errors.append(reworded)
                continue
        if verdict is not None:
            ladder_answers.add(len(errors))
            errors.append(verdict)
            continue
        assert row is not None
        # The mark adds nothing to a restore: the ladder already answers a live row.
        if (key := required.get(target)) != ABSENT and (stale := required_refusal(mint, target, row, key)):
            errors.append(stale)
            continue
        if parents:
            missing = ladder.missing_ancestors(dest)
            for ancestor in missing:
                if ancestor not in mint_ids:
                    mint_ids[ancestor] = str(ULID())
                    mint_targets[ancestor] = dest
            ladder.mint_ancestors(missing, mint_ids)
        claims.append(_RestoreClaim(target, row, dest, ladder.parent_of(dest)))
        ladder.restore(row, dest)
    return _Judged(claims, mint_ids, mint_targets, errors, ladder_answers)


async def _plan_restore(call: _Restore, judged: _Judged) -> _RestorePlan | ResultError:
    """Plan what an error-free batch's claims will write, or the first refusal the plan meets.

    Three checks, in order: each ancestor the batch mints, by the label
    it will carry; the one entry restored at another path, with all it
    carries there; and that no live row lies beneath a directory about
    to come back.
    """
    session, tables, profile, membership_budget = call.session, call.tables, call.profile, call.membership_budget
    create_rung = VERB_RUNGS["restore"].create
    assert create_rung is not None
    create_rights = judging(session, create_rung)
    ancestor_labels: dict[str, int] = {}
    if judged.mint_ids:
        minted = [str(p) for p in judged.mint_ids]
        ancestor_labels = await labels_for(session, tables, profile, membership_budget, minted)
        barred = _barred_ancestor(call.authority, judged.mint_targets, ancestor_labels, create_rung, create_rights)
        if barred is not None:
            return barred
    moved: _MovedRestore | None = None
    moved_claims = [c for c in judged.claims if not c.in_place]
    if moved_claims:
        [moved_claim] = moved_claims
        planned = await _plan_moved_restore(call, moved_claim, create_rung, create_rights)
        if isinstance(planned, ResultError):
            return planned
        moved = planned
    directories = [str(c.dest) for c in judged.claims if c.row["kind"] == "directory"]
    if beneath := await live_beneath(session, tables.entry, profile, call.parameter_budget, directories):
        return already_exists(Path._brand(beneath))
    return _RestorePlan(ancestor_labels, moved)


def _barred_ancestor(
    authority: Authority | None,
    mint_targets: Mapping[Path, Path],
    labels: Mapping[str, int],
    create_rung: Rung,
    create_rights: Rights | None,
) -> ResultError | None:
    """The refusal at the shallowest ancestor a restore would mint where its caller may not create, or ``None``."""
    if create_rights is None:
        return None
    for ancestor in sorted(mint_targets, key=lambda p: (p.depth, p)):
        level = labels[str(ancestor)]
        if not create_rights.reaches(str(ancestor), level):
            if authority is not None and authority.is_anonymous and level < LEVEL_RANK[create_rung]:
                return classified(ErrorKind.unauthenticated, ancestor)
            return denied(ancestor, target=mint_targets[ancestor])
    return None


async def _plan_moved_restore(
    call: _Restore, moved: _RestoreClaim, create_rung: Rung, create_rights: Rights | None
) -> _MovedRestore | ResultError:
    """Resolve destination postures, descendant path rewrites, byte budget, and create rights for a moved restore."""
    session, tables, profile, authority = call.session, call.tables, call.profile, call.authority
    entry = tables.entry
    postures = await destination_postures(session, tables, profile, call.membership_budget, str(moved.dest))
    descendants: list[_Brought] = []
    if moved.row["kind"] == "directory":
        desc_rows = (
            await session.execute(
                select(entry.c.entry_id, entry.c.path, entry.c.kind, entry.c.version).where(
                    entry.c.trash_root_id == moved.row["trash_root_id"],
                    descendant_filter(entry, moved.row["path"], profile),
                    tombstone_side(entry, trashed=True),
                )
            )
        ).all()
        prefix_len = len(moved.row["path"])
        descendants = [
            _Brought(r.entry_id, r.path, str(moved.dest) + r.path[prefix_len:], r.kind, r.version) for r in desc_rows
        ]
    ambient = current_stored_path_budget()
    ceiling = MAX_STORED_PATH_LENGTH if ambient is None else min(MAX_STORED_PATH_LENGTH, ambient)
    budget = min(ceiling, profile.key_byte_budget)
    all_new_paths = [str(moved.dest), *(brought.new_path for brought in descendants)]
    if any(byte_length(p) > budget for p in all_new_paths):
        detail = "rewritten path exceeds the path length limit"
        return classified(ErrorKind.unaddressable, moved.dest, target=moved.target, detail=detail)
    if (
        create_rights is not None
        and (blocked := next((p for p in all_new_paths if not create_rights.reaches(p, label_of(postures, p))), None))
        is not None
    ):
        unauth = unauthenticated_at(authority, postures, blocked, create_rung) if authority is not None else None
        return unauth or denied(Path._brand(blocked), target=moved.dest)
    return _MovedRestore(moved.row, moved.dest, moved.parent_id, postures, descendants)


async def _apply_restore(
    call: _Restore, live: Mapping[str, RowMapping], judged: _Judged, plan: _RestorePlan, *, keeps_folders: bool = False
) -> Rows[Change]:
    """Write a planned batch inside its claim window, and answer each restored row as it stands afterwards."""
    session, entry, profile, membership_budget = call.session, call.tables.entry, call.profile, call.membership_budget
    # The claim window: ladder passed, rows not yet cleared — a rival
    # create at the name here makes the claim break the name key.
    await seam("restore:post-resolve")
    now = datetime.now(UTC)
    anchor_parents = await _claim_restores(call, live, judged, plan, now)
    if isinstance(anchor_parents, ResultError):
        return refused("restore", anchor_parents)
    await _rewire_restored(call, live, judged.claims, plan.moved, anchor_parents)
    if keeps_folders and (moved := plan.moved) is not None:
        into_tmp = beneath_tmp(str(moved.dest))
        if into_tmp != beneath_tmp(moved.row["path"]):
            landed = [moved.row["entry_id"], *(brought.entry_id for brought in moved.descendants)]
            await stamp_crossed(session, call.tables, profile, membership_budget, landed, into_tmp=into_tmp)
    who = Authority.system() if call.authority is None else call.authority
    to_map = {c.row["entry_id"]: str(c.dest) for c in judged.claims if not c.in_place}
    await record_change(session, call.tables, "restore", who, now, [c.row for c in judged.claims], to=to_map)
    pending = [
        PendingRow(c.dest, "created", c.row["kind"], c.row["version"] + 1, c.row["size_bytes"], c.row["entry_id"])
        for c in judged.claims
    ]
    finals = await final_rows(session, entry, profile, membership_budget, [str(p.path) for p in pending])
    rows = [observe_final(p, finals.get(str(p.path)), call.mint) for p in pending]
    return Rows[Change](ops=("restore",), rows=rows)


async def _claim_restores(
    call: _Restore, live: Mapping[str, RowMapping], judged: _Judged, plan: _RestorePlan, now: datetime
) -> list[str] | ResultError:
    """Mint the missing parents and clear every claimed tombstone inside one savepoint.

    Answers the ids of the live parents the minted ancestors hang from,
    or the refusal of a guard that missed. A name key broken inside the
    savepoint is a rival's create at the name, and redrives.
    """
    session, tables, profile = call.session, call.tables, call.profile
    anchor_parents: list[str] = []
    in_place = [c.row for c in judged.claims if c.in_place]
    notes = notes_of(session)
    try:
        async with session.begin_nested():
            if judged.mint_ids:
                anchor_parents = await _mint_missing_parents(
                    session, tables, live, judged.mint_ids, plan.ancestor_labels, owner=call.owner, now=now
                )
                if notes is not None:
                    # The parents first, shallowest first: each stands before what comes back beneath it.
                    made = sorted(judged.mint_ids.items(), key=lambda minted: (minted[0].depth, minted[0]))
                    notes.extend(
                        ChangeNote("made", "directory", made_id, str(at), version_after=1) for at, made_id in made
                    )
            refusal = await _restore_in_place(call, in_place)
            if refusal is None and (moved := plan.moved) is not None:
                refusal = await _restore_moved_entry(session, tables.entry, profile, moved, now=now)
                if refusal is None and notes is not None:
                    notes.append(_stepped("restored", moved.row, str(moved.dest), path_before=moved.row["path"]))
                    notes.extend(
                        _came_back(brought.kind, brought.entry_id, brought.new_path, brought.version)
                        for brought in sorted(moved.descendants, key=lambda brought: brought.new_path)
                    )
    except IntegrityError as exc:
        raise StaleSnapshot("a rival write took the name before this restore's claim") from exc
    return anchor_parents if refusal is None else refusal


async def _restore_in_place(call: _Restore, rows: Sequence[RowMapping]) -> ResultError | None:
    """Clear the tombstone of each row restored at its own path, then of the delete set beneath each directory."""
    if not rows:
        return None
    session, entry, profile, membership_budget = call.session, call.tables.entry, call.profile, call.membership_budget
    refusal = await _restore_roots(session, entry, profile, call.parameter_budget, membership_budget, rows)
    if refusal is None:
        notes = notes_of(session)
        if notes is not None:
            notes.extend(_stepped("restored", row, row["path"]) for row in rows)
        directories = [row for row in rows if row["kind"] == "directory"]
        root_dir_ids = [row["entry_id"] for row in directories if row["trash_root_id"] == row["entry_id"]]
        if root_dir_ids:
            if notes is not None:
                # After the roots' claims and before the sets are cleared, so the read finds the members alone.
                notes.extend(await _set_members(session, entry, profile, membership_budget, root_dir_ids))
            await _restore_sets(session, entry, profile, membership_budget, root_dir_ids)
        member_dirs = [row for row in directories if row["trash_root_id"] != row["entry_id"]]
        if member_dirs:
            if notes is not None:
                notes.extend(await _subtree_members(session, entry, profile, call.parameter_budget, member_dirs))
            await _restore_member_subtrees(session, entry, profile, membership_budget, member_dirs)
    return refusal


async def _rewire_restored(
    call: _Restore,
    live: Mapping[str, RowMapping],
    claims: Sequence[_RestoreClaim],
    moved: _MovedRestore | None,
    anchor_parents: Sequence[str],
) -> None:
    """Settle what the cleared rows hang from: the moved entry's edge and postings, new parents, and the bumps."""
    session, tables, profile, membership_budget = call.session, call.tables, call.profile, call.membership_budget
    if moved is not None:
        await rehome_fs_rows(session, tables.edges, profile, [(moved.parent_id, moved.row["entry_id"])])
        beneath = ((brought.entry_id, brought.old_path, brought.new_path) for brought in moved.descendants)
        moves = [(moved.row["entry_id"], moved.row["path"], str(moved.dest)), *beneath]
        await move_postings(session, tables, profile, membership_budget, moves)
    in_place = [c for c in claims if c.in_place]
    repointed = [(c.row["entry_id"], c.parent_id) for c in in_place if c.row["parent_id"] != c.parent_id]
    if repointed:
        await _repoint_roots(session, tables, profile, membership_budget, repointed)
    existing_parents = [c.parent_id for c in claims if str(c.dest.parent_dir) in live]
    await bump_many(session, tables.entry, profile, membership_budget, [*anchor_parents, *existing_parents])


async def _live_child_counts(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, parent_ids: Iterable[str]
) -> Counter[str]:
    """Live children per parent id, one grouped count per chunk of parents.

    The ``cascade=False`` occupancy check: a count rather than an
    existence probe, so the children this batch claims ahead of a
    directory can be credited against it in request order.
    """
    counts = Counter[str]()
    for chunk in chunked(sorted(set(parent_ids)), membership_budget):
        stmt = (
            select(entry.c.parent_id, func.count())
            .where(membership(entry.c.parent_id, chunk, profile), tombstone_side(entry, trashed=False))
            .group_by(entry.c.parent_id)
        )
        for parent_id, count in await session.execute(stmt):
            counts[parent_id] = count
    return counts


async def _hold_covered(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    rows: Sequence[RowMapping],
) -> ResultError | None:
    """Hold each covered target that carries a key at the version it was judged, changing nothing.

    The descendant stamp has no version term, so a rival's rewrite of a
    keyed row beneath a claimed root would ride with the root. This
    guarded claim misses that rival, and the delete redrives into the
    ``conflict`` the fresh snapshot gives. It runs before the root
    claims, whose bumps never reach a covered row, and only where a
    covered target carries a key.
    """
    claims = [Claim(row["entry_id"], row["version"]) for row in rows]
    miss = "a rival write moved a covered entry past the delete's snapshot"
    side = tombstone_side(entry, trashed=False)
    return await claim_rows(
        session,
        entry,
        profile,
        parameter_budget,
        membership_budget,
        claims,
        side=side,
        assign={"version": entry.c.version},
        miss=miss,
    )


async def _tombstone_descendants(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    roots: Sequence[RowMapping],
    now: datetime,
) -> None:
    """Mark every live descendant of each claimed directory deleted under it — one statement per chunk of roots.

    Runs after the root claims. A descendant tombstoned earlier keeps
    its own root and time, so restore and destroy act on each delete's
    set alone. The statement sees the rows committed when it runs, so
    a child a rival landed after the snapshot rides with its parent; a
    rival landing afterwards finds its parent tombstoned at its own
    bump guard and redrives into a refusal. The rows it stamps are judged
    after it, by the gate's subtree judgment run again over the roots,
    and recorded stale for the lexical index where they were deleted
    (:func:`~vfs.storage.backends.database.lexical.record_trashed_beneath`).
    """
    if not roots:
        return
    entry = tables.entry
    stmt = (
        update(entry)
        .where(bound_descendants(entry.c.path, profile), tombstone_side(entry, trashed=False))
        .values(
            deleted_at=now,
            trash_root_id=bindparam("b_root"),
            name_generation=entry.c.id,
            encoded=_encoded_once_deleted(entry),
        )
    )
    params = [{**descendant_binds(row["path"], profile), "b_root": row["entry_id"]} for row in roots]
    for chunk in chunked(params, membership_budget):
        await session.execute(stmt, chunk)
    root_ids = [row["entry_id"] for row in roots]
    await record_trashed_beneath(session, tables, profile, membership_budget, root_ids, now)


def _encoded_once_deleted(entry: Table) -> ColumnElement[bool]:
    """The ``encoded`` value a delete stamps: a directory keeps true, a content row is demoted.

    A ``CASE`` rather than the predicate itself, which an engine without
    a boolean expression in a value position can also carry.
    """
    return case((entry.c.kind == "directory", true()), else_=false())


async def _repoint_roots(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    moved: Sequence[tuple[str, str]],
) -> None:
    """Point each restored root of *moved* (``entry_id``, new parent id) at the directory now at its parent path.

    One update of ``parent_id`` a chunk of roots, then their fs mirror
    rows written afresh, since the parent they named may be gone: one
    delete of the chunk's fs in-edges and one insert. No root moved, no
    statement.
    """
    entry = tables.entry
    for chunk in chunked(list(moved), max(1, membership_budget // 3)):
        pointed = case(*((entry.c.entry_id == root, literal(parent, entry.c.parent_id.type)) for root, parent in chunk))
        await session.execute(
            update(entry)
            .where(membership(entry.c.entry_id, [root for root, _ in chunk], profile))
            .values(parent_id=pointed)
        )
        await rehome_fs_rows(session, tables.edges, profile, [(parent, root) for root, parent in chunk])


async def _restore_roots(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    rows: Sequence[RowMapping],
) -> ResultError | None:
    """Clear every claimed root's tombstone, guarded on the version the ladder judged.

    A rival restore of the same root inside the window bumps it and
    flips the guard; the miss raises :class:`StaleSnapshot`, and the
    fresh ladder answers ``exists`` for the row now live.
    """
    claims = [Claim(row["entry_id"], row["version"]) for row in rows]
    assign = {**_LIVE_AGAIN, "version": entry.c.version + 1}
    miss = "a rival restored an entry past the restore's snapshot"
    side = tombstone_side(entry, trashed=True)
    return await claim_rows(
        session, entry, profile, parameter_budget, membership_budget, claims, side=side, assign=assign, miss=miss
    )


async def _restore_sets(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, root_ids: Sequence[str]
) -> None:
    """Clear the tombstone on every member of the claimed roots' sets — one statement per chunk, no version bump.

    Runs after the root claims, which already cleared each root's own
    ``trash_root_id``, so only the members still match.
    """
    for chunk in chunked(root_ids, membership_budget):
        stmt = update(entry).where(membership(entry.c.trash_root_id, chunk, profile)).values(**_LIVE_AGAIN)
        await session.execute(stmt)


async def _set_members(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, root_ids: Sequence[str]
) -> list[ChangeNote]:
    """A ``restored_with`` note for each row :func:`_restore_sets` is about to clear, one read a chunk of roots.

    The read is the update's own predicate, a seek on the leading column of the trash-root index.
    """
    notes: list[ChangeNote] = []
    columns = (entry.c.kind, entry.c.entry_id, entry.c.path, entry.c.version)
    for chunk in chunked(root_ids, membership_budget):
        members = await session.execute(select(*columns).where(membership(entry.c.trash_root_id, chunk, profile)))
        notes.extend(_came_back(*member) for member in members)
    return sorted(notes, key=lambda note: note.path)


async def _subtree_members(
    session: AsyncSession, entry: Table, profile: DialectProfile, parameter_budget: int, dirs: Sequence[RowMapping]
) -> list[ChangeNote]:
    """A ``restored_with`` note for each row :func:`_restore_member_subtrees` is about to clear.

    One read for each chunk of member directories, three binds a
    directory: each directory's set root and the bounds of its
    descendants, joined to the rows of that set beneath it.
    """
    notes: list[ChangeNote] = []
    for chunk in chunked(dirs, max(1, parameter_budget // 3)):
        members = await session.execute(subtree_members_statement(entry, profile, chunk))
        notes.extend(_came_back(*member) for member in members)
    return sorted(notes, key=lambda note: note.path)


def subtree_members_statement(entry: Table, profile: DialectProfile, dirs: Sequence[RowMapping]) -> Select[Any]:
    """The kind, id, path and version of every deleted row of each directory's set beneath it, in one statement.

    Each value row is a set's root and a path range, so each is one
    range of the trash-root index. The spelling is the profile's driven
    seek: a plain join, or on Postgres the values joined ``LATERAL`` to a
    select fenced by ``OFFSET 0``, which the planner would otherwise
    flatten into a hash join over a scan of the table. Where keys are not
    bytewise the range is the descendants' ``LIKE`` pattern.
    """
    columns = (entry.c.kind, entry.c.entry_id, entry.c.path, entry.c.version)
    root, path = entry.c.trash_root_id, entry.c.path
    if profile.bytewise_keys:
        shape = (column("root", root.type), column("low", path.type), column("high", path.type))
        data = [(row["trash_root_id"], *descendant_bounds(row["path"])) for row in dirs]
        ranges = values(*shape, name="restored").data(data).cte("restored")
        beneath = and_(path > ranges.c.low, path < ranges.c.high)
    else:
        shape = (column("root", root.type), column("pattern", path.type))
        data = [(row["trash_root_id"], descendant_pattern(row["path"], profile)) for row in dirs]
        ranges = values(*shape, name="restored").data(data).cte("restored")
        beneath = path.like(ranges.c.pattern, escape=LIKE_ESCAPE)
    terms = (root == ranges.c.root, beneath, tombstone_side(entry, trashed=True))
    if profile.target_seek == "lateral":
        brought = select(*columns).where(*terms).offset(0).lateral("brought")
        return select(brought).select_from(ranges).join(brought, true())
    return select(*columns).select_from(ranges.join(entry, and_(*terms)))


async def _mint_missing_parents(
    session: AsyncSession,
    tables: VFSTables,
    live: Mapping[str, RowMapping],
    mint_ids: Mapping[Path, str],
    labels: Mapping[str, int],
    *,
    owner: str | None,
    now: datetime,
) -> list[str]:
    """Insert missing live ancestor directories shallowest-first; return pre-existing live anchor parent ids."""
    ordered = sorted(mint_ids, key=lambda p: (p.depth, p))
    live_ids: dict[str, str] = {path: row["entry_id"] for path, row in live.items()}
    anchors: list[str] = []
    rows: list[dict[str, object]] = []
    postings: list[tuple[str, str]] = []
    fs_pairs: list[tuple[str, str]] = []
    for ancestor in ordered:
        entry_id = mint_ids[ancestor]
        parent_path = str(ancestor.parent_dir)
        parent_id = live_ids[parent_path]
        if parent_path in live:
            anchors.append(parent_id)
        live_ids[str(ancestor)] = entry_id
        rows.append(
            {
                "entry_id": entry_id,
                "parent_id": parent_id,
                "path": str(ancestor),
                "name": ancestor.name,
                "ext": ancestor.ext,
                "kind": "directory",
                "content_hash": None,
                "mime_type": None,
                "version": 1,
                "body_version": None,
                "size_bytes": 0,
                "lines": 0,
                "executable": False,
                "chunked": False,
                "encoded": True,
                "indexable": False,
                "source": "text",
                "owner_id": owner,
                "everyone_level": labels[str(ancestor)],
                "created_at": now,
                "updated_at": now,
                "deleted_at": None,
                "trash_root_id": None,
                "name_generation": 0,
                "render_status": None,
                "render_source_hash": None,
                "render_generation": None,
                "render_detail": None,
                "render_units": None,
                "media_width": None,
                "media_height": None,
            }
        )
        postings.append((entry_id, str(ancestor)))
        fs_pairs.append((parent_id, entry_id))
    await bulk_insert(session, tables.entry, rows)
    await insert_postings(session, tables.segments, postings)
    await insert_fs_rows(session, tables.edges, fs_pairs)
    return anchors


async def _restore_member_subtrees(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    dirs: Sequence[RowMapping],
) -> None:
    """Clear tombstones on descendants belonging to each restored member directory's delete set."""
    stmt = (
        update(entry)
        .where(
            entry.c.trash_root_id == bindparam("b_root"),
            bound_descendants(entry.c.path, profile),
            tombstone_side(entry, trashed=True),
        )
        .values(**_LIVE_AGAIN)
    )
    params = [{**descendant_binds(row["path"], profile), "b_root": row["trash_root_id"]} for row in dirs]
    for chunk in chunked(params, membership_budget):
        await session.execute(stmt, chunk)


async def _restore_moved_entry(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    plan: _MovedRestore,
    *,
    now: datetime,
) -> ResultError | None:
    """Restore *plan.row* (and its delete-set descendants) at *plan.dest*, updating labels and parent, mark cleared."""
    stmt = (
        update(entry)
        .where(
            entry.c.entry_id == plan.row["entry_id"],
            entry.c.version == plan.row["version"],
            tombstone_side(entry, trashed=True),
        )
        .values(
            parent_id=plan.parent_id,
            path=str(plan.dest),
            name=plan.dest.name,
            ext=plan.dest.ext,
            everyone_level=label_of(plan.postures, str(plan.dest)),
            tool=False,
            **_LIVE_AGAIN,
            version=entry.c.version + 1,
            updated_at=now,
        )
    )
    refusal = await claim(
        session, profile, stmt, entry.c.entry_id, miss="a rival restored an entry past the restore's snapshot"
    )
    if refusal is not None:
        return refusal
    if plan.descendants:
        desc_stmt = (
            update(entry)
            .where(entry.c.entry_id == bindparam("b_id"), tombstone_side(entry, trashed=True))
            .values(
                path=bindparam("b_path"),
                everyone_level=bindparam("b_level"),
                tool=False,
                **_LIVE_AGAIN,
            )
        )
        params = [
            {"b_id": row.entry_id, "b_path": row.new_path, "b_level": label_of(plan.postures, row.new_path)}
            for row in plan.descendants
        ]
        await session.execute(desc_stmt, params)
    return None


def _stepped(
    what: Literal["deleted", "restored"], row: RowMapping, path: str, *, path_before: str | None = None
) -> ChangeNote:
    """The note of a root a delete or a restore claimed: *row* as it stood, one version on, at *path*.

    A row restored alone out of another row's delete set names that
    set's root as its ``target_id``, so a rewind can put it back in.
    """
    versions = {"version_before": row["version"], "version_after": row["version"] + 1}
    left = row["trash_root_id"] if what == "restored" and row["trash_root_id"] != row["entry_id"] else None
    note = ChangeNote(what, row["kind"], row["entry_id"], path, path_before=path_before, **versions)
    return note._replace(target_id=left)


def _came_back(kind: str, entry_id: str, path: str, version: int) -> ChangeNote:
    """The note of an entry a restore brought back beneath a directory: its version does not move."""
    return ChangeNote("restored_with", kind, entry_id, path, version_before=version, version_after=version)


def _observe_destroyed(row: Mapping[Any, Any], mint: VidMint) -> Change:
    """A row a destroy removed, at its trash path, with its version, its vid and the time it was deleted."""
    return Change(
        path=Path._brand(trash_path_of(row["path"])),
        kind=row["kind"],
        size_bytes=row["size_bytes"],
        version=row["version"],
        vid=vid_at(mint, row["entry_id"], row["version"]),
        status="destroyed",
        deleted_at=row["deleted_at"],
    )


def _beneath_tool_heads(kept: KeptApart, rows: Sequence[Mapping[Any, Any]]) -> bool:
    """Whether the storage keeps tools and one of *rows* stands at or beneath a tool head, where no caller destroys."""
    return kept.tools and any(covers(head, row["path"]) for row in rows for head in TOOL_HEADS)


async def _any_below_open(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    rows: Sequence[Mapping[Any, Any]],
) -> bool:
    """Whether any of *rows* sits below ``read_write``, checking posture rows while a relabel is in flight."""
    if any(row["everyone_level"] != _OPEN for row in rows):
        return True
    await watch_postures(session, tables)
    if not await inflight_marks(session, tables):
        return False
    prefixes = {ancestor for row in rows for ancestor in ancestors_and_self(row["path"])}
    postures = await posture_rows(session, tables, profile, membership_budget, prefixes)
    return any(label_of(postures, row["path"]) != _OPEN for row in rows)


async def _purge(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    scope: ColumnElement[bool],
    proof: ColumnElement[bool],
    *,
    open_only: bool = False,
    judged: bool = False,
) -> bool:
    """Hard-delete the rows *scope* names across every family table, chunked.

    Collection and deletion repeat until the scope reads empty: writes
    are not serialized with this verb, so a rival can commit a new child
    between the collecting select and the deletes — purging from that
    stale id list alone would leave the child an orphan row.

    Every entry delete re-proves *proof* beside the collected ids — a
    bind-free predicate, never the id list again — so a row that left
    the scope in the window is missed, not destroyed: each row is proved
    still tombstoned, and a root a rival restore brought back between
    the collect and the delete survives. A shortfall raises
    :class:`StaleSnapshot` and the verb redrives.

    Entry rows go first in every chunk, and the side tables follow the
    same id set only once the entry delete is verified: in the old
    side-tables-first order a rival's content replace could commit a
    fresh body row after this purge's content delete had already run —
    an orphan no re-collection ever sees. With the entry row gone
    first, a rival's guarded write misses and takes its own rows down
    with it; whatever side rows remain here were committed before the
    entry delete and are reclaimed by the passes below. With
    *open_only*, each round's rows are judged before any is deleted: a
    row everyone does not hold ``read_write`` on makes the purge stop and
    answer true in the first round, unless the caller *judged* those rows
    already, and redrives in a later one.
    """
    entry = tables.entry
    edges = tables.edges
    labels = [entry.c.path, entry.c.everyone_level] if open_only else []
    while rows := (await session.execute(select(entry.c.entry_id, *labels).where(scope))).mappings().all():
        if open_only and await _any_below_open(session, tables, profile, membership_budget, rows):
            if not judged:
                return True
            raise StaleSnapshot(BEYOND_RIGHTS)
        judged = True
        ids = [row["entry_id"] for row in rows]
        await seam("purge:post-collect")
        for chunk in chunked(ids, membership_budget):
            await seam("purge:pre-entry-delete")
            stmt = delete(entry).where(membership(entry.c.entry_id, chunk, profile)).where(proof)
            result = cast("CursorResult[Any]", await session.execute(stmt))
            # Collected entries cannot vanish under the serialization
            # point; a shortfall (where rowcount is sane) is a stale list.
            if 0 <= result.rowcount != len(chunk):
                raise StaleSnapshot(f"purge lost {len(chunk) - result.rowcount} collected row(s) mid-transaction")
            await session.execute(delete(tables.content).where(membership(tables.content.c.entry_id, chunk, profile)))
            await session.execute(delete(tables.blobs).where(membership(tables.blobs.c.entry_id, chunk, profile)))
            await session.execute(delete(tables.versions).where(membership(tables.versions.c.entry_id, chunk, profile)))
            subjects = tables.version_subjects
            await session.execute(delete(subjects).where(membership(subjects.c.entry_id, chunk, profile)))
            await session.execute(delete(tables.chunks).where(membership(tables.chunks.c.entry_id, chunk, profile)))
            await session.execute(delete(tables.segments).where(membership(tables.segments.c.entry_id, chunk, profile)))
            # Two single-list deletes: one OR'd statement would carry the
            # chunk's binds twice, doubling past the tightest engine cap.
            await session.execute(delete(edges).where(membership(edges.c.source_id, chunk, profile)))
            await session.execute(delete(edges).where(membership(edges.c.target_id, chunk, profile)))
    return False


def _observe_deleted(
    target: Path, row: Mapping[Any, Any], mint: VidMint, *, deleted_at: datetime | None = None
) -> Change:
    """The row a delete changed, as it was before: its version and its vid at that version."""
    return Change(
        path=target,
        kind=row["kind"],
        size_bytes=row["size_bytes"],
        version=row["version"],
        vid=vid_at(mint, row["entry_id"], row["version"]),
        status="deleted",
        deleted_at=deleted_at,
    )
