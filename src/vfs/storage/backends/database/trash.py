"""Trash-family statement builders for ``DatabaseStorage`` — delete,
restore, destroy.

A deleted row stays at its path with a tombstone: ``deleted_at`` and
``trash_root_id``, the row a delete named. The three verbs here set it,
clear it, and destroy what carries it. Each is a serialized verb
(``serialized.py``): its first statement takes the per-mount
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

Restore clears the tombstone. It is addressed by the row's own path:
the row must be a tombstoned root (a row inside a tombstoned tree
refuses ``not_found`` naming the root that restores it), its parent must
be live (a tombstoned ancestor is ``not_found`` at that component, as
for every parent gate), and the site cannot be occupied — a live row at
the path is ``exists``. The clear is guarded on the root's version, then
the root's whole set clears by its id. The caller's permit sees the row
before any refusal is worded, so a caller who may not see it is
answered as if the target were absent.

Destroy is the only verb that removes rows for good, and it acts only
on what is already deleted: its address is the trash view. At the head
it reclaims every tombstoned root whose ``deleted_at`` has aged past the
retention window, each with the rows sharing its root id, and also
reclaims orphaned content rows past an age fence, each surfacing as a
warning. At a trash path beneath the head it removes the newest deleted
root there with its set, whatever its age. Any other address is
``invalid``, so no call removes a live row. A caller other than the
system actor removes only rows everyone holds ``read_write`` on, and
runs the retention pass only where no posture of the mount is below it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, cast

from sqlalchemy import bindparam, case, delete, false, func, literal, select, true, update
from sqlalchemy.exc import IntegrityError

from vfs.authority import EVERYONE_NAME
from vfs.models import Change
from vfs.models.rows import vid_at
from vfs.paths import ROOT, TRASH_ROOT, Path, address_of, trash_path_of
from vfs.results import ErrorKind, ResultError, Rows, Severity, already_exists, classified, refused
from vfs.results.kinds import TRASH_ROOT_KEY
from vfs.storage.backends.database.authorized import BEYOND_RIGHTS, admit_beneath, left_nothing_live, live_beneath
from vfs.storage.backends.database.descent import (
    ancestor_chain,
    bound_descendants,
    classify_miss,
    descendant_binds,
    hinted,
    newest_deleted,
    rows_by_path,
    targets_with_ancestors,
    tombstone_side,
    tombstoned_roots,
    trashed_hint,
)
from vfs.storage.backends.database.dialects import StaleSnapshot, chunked
from vfs.storage.backends.database.edges import rehome_fs_rows
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.serialized import (
    SNAPSHOT_COLUMNS,
    Claim,
    PendingRow,
    bump_many,
    claim_rows,
    fetch_snapshot,
    final_rows,
    observe_final,
    serialize,
    snapshot_columns,
)
from vfs.storage.backends.database.staging import occupant_exists, required_refusal
from vfs.storage.grants import LEVEL_RANK
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence

    from sqlalchemy import ColumnElement, Table
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.descent import Admits
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.vid import VidMint, VidOrAbsent

# A restore target adds its root and what the caller's permit judges it by.
_TOMBSTONE_COLUMNS: Final[tuple[str, ...]] = (
    *SNAPSHOT_COLUMNS,
    "trash_root_id",
    "owner_id",
    "everyone_level",
    "content_hash",
)

# How old a content row with no entry must be before the retention pass
# reclaims it — the field's standard age fence, sized conservatively.
_ORPHAN_AGE_FENCE: Final = timedelta(hours=24)

# The everyone label below which only the system actor destroys a row.
_OPEN: Final = LEVEL_RANK["read_write"]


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
    *authority* is accepted for signature parity; a delete changes no
    ownership. *gate* runs right after the serialization point, so its
    checks judge the state the batch will act on; any refusal fails the
    batch whole.

    Nothing is written until every target is judged: a covered target
    that carries a key is held by one guarded set, the claims run as
    one guarded set, the descendant stamps once per chunk of claimed
    directories, a seek then proves nothing live is left beneath them,
    and each distinct parent is bumped once.
    """
    del authority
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
    refusal = await _tombstone_roots(session, entry, profile, parameter_budget, membership_budget, claims, now)
    if refusal is not None:
        return refused("delete", refusal)
    directories = [row for row in claims if row["kind"] == "directory"]
    await _tombstone_descendants(session, entry, profile, membership_budget, directories, now)
    if cascade:
        await left_nothing_live(
            session, entry, profile, parameter_budget, [row["path"] for row in directories], "delete's stamp"
        )
    # Judged again only where the gate judged it: without cascade a claimed directory had no live child.
    await admit_beneath(session, [Path._brand(row["path"]) for row in directories] if cascade else [])
    await bump_many(session, entry, profile, membership_budget, [row["parent_id"] for row in claims])
    return Rows[Change](ops=("delete",), rows=rows)


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------


class _RestoreLadder:
    """The restore ladder over the pre-batch fetches, carrying the batch's own restores forward.

    *live* are the live rows at every target's stored path and its
    ancestors; *gone* the newest deleted rows there. Every target is
    judged against them plus what earlier targets in the batch restored:
    a set restored earlier reads live for a later target — its root is
    ``exists``, its directories are live parents — so request order has
    the effect a live-state ladder had, from bounded fetches.
    """

    def __init__(self, live: Mapping[str, RowMapping], gone: Mapping[str, RowMapping], mint: VidMint) -> None:
        self._live = dict(live)
        self._kinds = {path: row["kind"] for path, row in live.items()}
        self._sets: dict[str, list[RowMapping]] = defaultdict(list)
        for row in gone.values():
            if row["trash_root_id"] is not None:
                self._sets[row["trash_root_id"]].append(row)
        self._restored: dict[str, str] = {}
        self._mint = mint

    def occupant(self, stored: str) -> RowMapping | None:
        """The live row at *stored* before the batch, or ``None``."""
        return self._live.get(stored)

    def verdict(self, target: Path, stored: Path, row: Mapping[Any, Any] | None) -> ResultError | None:
        """The ladder's refusal for *target*, whose stored path is *stored*, or ``None`` when *row* may come back.

        *row* is the deleted row the caller reaches there, or ``None``.
        """
        if str(stored) in self._restored:
            return already_exists(target)
        if (live := self._live.get(str(stored))) is not None:
            return occupant_exists(target, live["version"], live["content_hash"], vid_at(self._mint, *_identity(live)))
        if row is None:
            if stored != target:
                return classified(ErrorKind.not_found, target)
            return classify_miss(target, self._kinds)
        if row["trash_root_id"] != row["entry_id"]:
            hint = {**trashed_hint(row["deleted_at"]), TRASH_ROOT_KEY: row["trash_root_id"]}
            return classified(ErrorKind.not_found, target, detail="inside a deleted tree; restore its root", data=hint)
        if any(self._kinds.get(str(ancestor)) != "directory" for ancestor in ancestor_chain(stored)):
            return classify_miss(stored, self._kinds)
        return None

    def parent_of(self, stored: Path) -> str:
        """The entry id of the live directory at *stored*'s parent path, one an earlier target restored included."""
        parent = str(stored.parent_dir)
        if parent in self._restored:
            return self._restored[parent]
        return self._live[parent]["entry_id"]

    def restore(self, root: Mapping[Any, Any]) -> None:
        """Record that *root*'s set is restored: every fetched member of it now reads live."""
        self._restored[root["path"]] = root["entry_id"]
        self._kinds[root["path"]] = root["kind"]
        for member in self._sets[root["entry_id"]]:
            self._kinds[member["path"]] = member["kind"]
            self._restored[member["path"]] = member["entry_id"]


@dataclass(frozen=True, slots=True)
class RestorePlan:
    """The read-and-judge result of :func:`restore_plan`: either refusals or claims ready to apply."""

    refusals: tuple[ResultError, ...] = ()
    claims: tuple[tuple[RowMapping, str], ...] = ()
    pending: tuple[PendingRow, ...] = ()


async def restore_plan(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    targets: list[Path],
    authority: Authority | None,
    permit: Callable[[AsyncSession, Path, Mapping[Any, Any] | None, ResultError | None], Awaitable[ResultError | None]]
    | None = None,
    reach: Admits | None = None,
    hint: Callable[[AsyncSession, Sequence[ResultError]], Awaitable[list[ResultError]]],
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
) -> RestorePlan:
    """Read live and deleted rows for *targets*, judge rights, ladder and ``if_vids``, and return a plan."""
    entry = tables.entry
    required = if_vids or {}
    owner = None if authority is None or authority.is_system else authority.owner_subject
    columns = snapshot_columns(entry, _TOMBSTONE_COLUMNS)
    stored = {target: Path._brand(address_of(str(target)).stored) for target in targets}
    paths = targets_with_ancestors(stored.values())
    live = await rows_by_path(session, entry, paths, columns, profile, membership_budget, side="live")
    gone = await newest_deleted(session, entry, paths - {str(ROOT)}, columns, profile, membership_budget)
    reached = {path: row for path, row in gone.items() if reach is None or reach(row)}
    # The second step serves a row's own path alone: a trash path names the newest, and no other row.
    unreached = [str(target) for target in targets if stored[target] == target and str(target) in gone]
    unreached = [path for path in unreached if path not in reached]
    reached_own: dict[str, RowMapping] = {}
    if reach is not None and owner is not None and unreached:
        mine = await newest_deleted(session, entry, unreached, columns, profile, membership_budget, owner=owner)
        reached_own = {path: row for path, row in mine.items() if reach(row)}
    ladder = _RestoreLadder(live, gone, mint)
    pending: list[PendingRow] = []
    claims: list[tuple[RowMapping, str]] = []
    errors: list[ResultError] = []
    ladder_answers: set[int] = set()
    for target in targets:
        at = stored[target]
        row = reached.get(str(at)) or (reached_own.get(str(at)) if at == target else None)
        verdict = ladder.verdict(target, at, row)
        if permit is not None:
            shown = ladder.occupant(str(at)) or row or gone.get(str(at))
            if (reworded := await permit(session, target, shown, verdict)) is not None:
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
        claims.append((row, ladder.parent_of(at)))
        ladder.restore(row)
        version = row["version"] + 1
        pending.append(PendingRow(at, "created", row["kind"], version, row["size_bytes"], row["entry_id"]))
    if errors:
        # The ladder's own answers, which no permit reworded, carry the hint; one lookup for all of them.
        answers = await hint(session, [errors[n] for n in sorted(ladder_answers)])
        for n, answer in zip(sorted(ladder_answers), answers, strict=True):
            errors[n] = answer
        return RestorePlan(refusals=tuple(errors))
    return RestorePlan(claims=tuple(claims), pending=tuple(pending))


async def restore_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    targets: list[Path],
    authority: Authority | None,
    hint: Callable[[AsyncSession, Sequence[ResultError]], Awaitable[list[ResultError]]] | None = None,
    judge: Callable[[AsyncSession], Awaitable[tuple[tuple[ResultError, ...], RestorePlan | None]]] | None = None,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
) -> Rows[Change]:
    """Put back the newest deleted root at each target's path, at that path, judged in request order.

    A target is a row's own path or its trash path. The own path names
    the deleted row the caller reaches there, found in at most two
    seeks: the newest, or, where the caller's reach refuses it, the
    newest the caller (*authority*) owns. The trash path names the
    newest alone. Bounded fetches bring the live rows and the newest
    deleted rows at every target's stored path and its ancestors. The
    ladder for each target: a live row at the path is ``exists``; no
    row reached classifies through the descent ladder; a row inside
    another root's set is ``not_found`` naming that root; an ancestor
    that is no live directory is refused at that component; a directory
    with a live row beneath it is ``exists`` there. *judge* runs right
    after the serialization point and returns the plan's refusals or
    claims; callers without a *judge* fall through to
    :func:`restore_plan` directly.

    The claims run as one guarded set, each root's members clear once
    per chunk of roots, a root whose parent path now holds another
    directory is re-pointed to it, and each distinct parent is bumped.
    """
    entry = tables.entry
    await serialize(session, tables.lock)
    if judge is not None:
        refusals, plan = await judge(session)
    else:
        assert hint is not None
        plan = await restore_plan(
            session,
            tables,
            profile,
            membership_budget,
            targets=targets,
            authority=authority,
            hint=hint,
            if_vids=if_vids,
            mint=mint,
        )
        refusals = plan.refusals
    if refusals:
        return refused("restore", *refusals)
    assert plan is not None
    directories = [row["path"] for row, _ in plan.claims if row["kind"] == "directory"]
    if beneath := await live_beneath(session, entry, profile, parameter_budget, directories):
        return refused("restore", already_exists(Path._brand(beneath)))
    # The claim window: ladder passed, rows not yet cleared — a rival
    # create at the name here makes the claim break the name key.
    await seam("restore:post-resolve")
    roots = [row for row, _ in plan.claims]
    try:
        async with session.begin_nested():
            refusal = await _restore_roots(session, entry, profile, parameter_budget, membership_budget, roots)
            if refusal is None:
                await _restore_sets(session, entry, profile, membership_budget, [row["entry_id"] for row in roots])
    except IntegrityError as exc:
        raise StaleSnapshot("a rival write took the name before this restore's claim") from exc
    if refusal is not None:
        return refused("restore", refusal)
    moved = [(row["entry_id"], parent) for row, parent in plan.claims if row["parent_id"] != parent]
    await _repoint_roots(session, tables, profile, membership_budget, moved)
    await bump_many(session, entry, profile, membership_budget, [parent for _, parent in plan.claims])
    finals = await final_rows(session, entry, profile, membership_budget, [str(p.path) for p in plan.pending])
    rows = [observe_final(p, finals.get(str(p.path)), mint) for p in plan.pending]
    return Rows[Change](ops=("restore",), rows=rows)


# ---------------------------------------------------------------------------
# Destroy
# ---------------------------------------------------------------------------


def retention_cutoff(trash_days: int) -> datetime:
    """Compute the UTC expiry cutoff for a retention pass once per call."""
    return datetime.now(UTC) - timedelta(days=trash_days)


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
) -> DestroyPlan:
    """Judge a ``destroy`` at *path* without mutating: trash-path set or head posture and expiry check."""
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
        if open_only and any(member["everyone_level"] != _OPEN for member in members):
            return DestroyPlan(refusals=(classified(ErrorKind.permission_denied, path),))
        return DestroyPlan(root_id=row["entry_id"], members=tuple(members))
    if not open_only:
        return DestroyPlan(cutoff=retention_cutoff(trash_days))
    if await _posture_below_open(session, tables):
        return DestroyPlan(refusals=(classified(ErrorKind.permission_denied, path),))
    cutoff = retention_cutoff(trash_days)
    # One bounded read checks whether any expired tombstoned set holds a row below read_write.
    root = entry.alias("expired_root")
    below_open = (
        select(entry.c.entry_id)
        .select_from(entry.join(root, entry.c.trash_root_id == root.c.entry_id))
        .where(root.c.deleted_at < cutoff, tombstoned_roots(root), entry.c.everyone_level != _OPEN)
        .limit(1)
    )
    if (await session.execute(below_open)).first() is not None:
        return DestroyPlan(refusals=(classified(ErrorKind.permission_denied, path),))
    return DestroyPlan(cutoff=cutoff)


async def destroy_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    path: Path,
    trash_days: int,
    authority: Authority,
    judge: Callable[[AsyncSession], Awaitable[tuple[tuple[ResultError, ...], DestroyPlan | None]]] | None = None,
    mint: VidMint,
) -> Rows[Change]:
    """Remove deleted rows for good: by age at the trash view's head, or the newest deleted root at a trash path.

    Callers validate that *path* is in the trash view before opening the
    transaction. The head is the retention pass: every tombstoned root
    deleted more than *trash_days* ago purges with the rows sharing its
    root id, once per chunk of root ids, observed in path order; it also
    reclaims content rows that reference no entry once they age past the
    orphan fence, each a warning. A trash path beneath the head names
    the newest deleted row at its stored path: absent, or hidden from
    the caller, is ``not_found``; a member is ``not_found`` naming its
    root; a root purges with its set, every row observed. No parent is
    bumped.

    A caller other than the system actor (*authority*) runs the pass
    only while no posture row of the mount is below ``read_write``, and
    removes only rows whose everyone label is ``read_write``; at the head,
    one bounded ``LIMIT 1`` read over the same :func:`retention_cutoff`
    judges expired rows before purging, and one row below ``read_write``
    refuses the call whole with ``permission_denied``.
    """
    entry = tables.entry
    open_only = not authority.is_system
    await serialize(session, tables.lock)
    if judge is not None:
        refusals, plan = await judge(session)
    else:
        plan = await destroy_plan(
            session,
            tables,
            profile,
            membership_budget,
            path=path,
            authority=authority,
            shows=None,
            trash_days=trash_days,
        )
        refusals = plan.refusals
    if refusals:
        return refused("destroy", *refusals)
    assert plan is not None
    if path != TRASH_ROOT:
        assert plan.root_id is not None
        scope = entry.c.trash_root_id == plan.root_id
        proof = tombstone_side(entry, trashed=True)
        await _purge(session, tables, profile, membership_budget, scope, proof, open_only=open_only)
        return Rows[Change](ops=("destroy",), rows=[_observe_destroyed(member, mint) for member in plan.members])
    assert plan.cutoff is not None
    expired = (
        select(*snapshot_columns(entry))
        .where(entry.c.deleted_at < plan.cutoff, tombstoned_roots(entry))
        .order_by(entry.c.path)
    )
    roots = (await session.execute(expired)).mappings().all()
    # A root a rival restore brought back mid-purge is live again: the
    # tombstone proof misses it, and the redrive no longer finds it expired.
    still_tombstoned = tombstone_side(entry, trashed=True)
    for chunk in chunked([root["entry_id"] for root in roots], membership_budget):
        scope = membership(entry.c.trash_root_id, chunk, profile)
        await _purge(session, tables, profile, membership_budget, scope, still_tombstoned, open_only=open_only)
    rows = [_observe_destroyed(root, mint) for root in roots]
    notes = await _reclaim_orphan_content(session, tables, profile, membership_budget)
    return Rows[Change](ops=("destroy",), rows=rows, errors=notes)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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


async def _tombstone_roots(
    session: AsyncSession,
    entry: Table,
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
    keeps the flag true.
    """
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
    return await claim_rows(
        session, entry, profile, parameter_budget, membership_budget, claims, side=side, assign=assign, miss=miss
    )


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
    entry: Table,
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
    after it, by the gate's subtree judgment run again over the roots.
    """
    if not roots:
        return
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


def _encoded_once_deleted(entry: Table) -> ColumnElement[bool]:
    """The ``encoded`` value a delete stamps: a directory keeps true, a content row is demoted.

    A ``CASE`` rather than the predicate itself, which an engine without
    a boolean expression in a value position can also carry.
    """
    return case((entry.c.kind == "directory", true()), else_=false())


def _identity(row: Mapping[Any, Any]) -> tuple[str, int]:
    """The id and version a live row's vid is minted from."""
    return row["entry_id"], row["version"]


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
    assign = {"deleted_at": None, "trash_root_id": None, "name_generation": 0, "version": entry.c.version + 1}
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
        stmt = (
            update(entry)
            .where(membership(entry.c.trash_root_id, chunk, profile))
            .values(deleted_at=None, trash_root_id=None, name_generation=0)
        )
        await session.execute(stmt)


async def _posture_below_open(session: AsyncSession, tables: VFSTables) -> bool:
    """Whether a posture row of the mount holds a level other than ``read_write``.

    One read of the everyone range of the grants key, which stops at the
    first such row. The posture rows are judged and not the labels on the
    entries, which lag a posture change by the length of its relabel.
    """
    grants = tables.grants
    below = (grants.c.principal_id == EVERYONE_NAME) & (grants.c.level != "read_write")
    return (await session.execute(select(grants.c.path_prefix).where(below).limit(1))).first() is not None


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


async def _purge(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    scope: ColumnElement[bool],
    proof: ColumnElement[bool],
    *,
    open_only: bool = False,
) -> None:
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
    *open_only*, each round's rows are re-checked before any is deleted:
    the caller's plan already judged the scope, so a row everyone does
    not hold ``read_write`` on raises :class:`StaleSnapshot` and the
    verb redrives.
    """
    entry = tables.entry
    edges = tables.edges
    labels = [entry.c.everyone_level] if open_only else []
    while rows := (await session.execute(select(entry.c.entry_id, *labels).where(scope))).mappings().all():
        if open_only and any(row["everyone_level"] != _OPEN for row in rows):
            raise StaleSnapshot(BEYOND_RIGHTS)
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


async def _reclaim_orphan_content(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int
) -> list[ResultError]:
    """Reclaim content rows that reference no entry, once past the age fence.

    The schema carries no foreign keys, so a body row orphaned before
    entry-first purge ordering landed — or by any residue an aborted
    transaction never cleaned — is unreachable by every path-addressed
    verb. The retention pass drains them: rows older than the fence
    are deleted and each reclaim surfaces as a warning; younger rows
    survive until a later pass, keeping any in-flight rival's freshly
    written body out of reach.

    The orphan test is an anti-join over the whole body table — a body
    row is an orphan by the absence of its entry, which no index on the
    body row can witness — so each retention pass scans ``vfs_content``
    and ``vfs_blobs`` end to end, inside the serialized transaction. On
    a corpus of many millions of bodies that scan is the pass's
    dominant cost; the direction is to run the reclaim rarely, as its
    own maintenance verb, or to reclaim at purge time and retire the
    scan.
    """
    entry = tables.entry
    fence = datetime.now(UTC) - _ORPHAN_AGE_FENCE
    notes: list[ResultError] = []
    for body in (tables.content, tables.blobs):
        referenced = select(entry.c.id).where(entry.c.entry_id == body.c.entry_id)
        stmt = select(body.c.entry_id).where(~referenced.exists(), body.c.created_at < fence)
        orphans = sorted(row.entry_id for row in await session.execute(stmt))
        for chunk in chunked(orphans, membership_budget):
            await session.execute(delete(body).where(membership(body.c.entry_id, chunk, profile)))
        notes.extend(
            classified(
                ErrorKind.internal,
                detail=f"destroy reclaimed an orphaned {body.name} row for entry {entry_id}",
                severity=Severity.warning,
                data={"entry_id": entry_id},
            )
            for entry_id in orphans
        )
    return notes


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
