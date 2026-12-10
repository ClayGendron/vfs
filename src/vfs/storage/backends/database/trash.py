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
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import bindparam, case, delete, false, func, literal, select, true, update
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from vfs.authority import EVERYONE_NAME
from vfs.models import Change
from vfs.models.rows import vid_at
from vfs.ops import VERB_RUNGS
from vfs.paths import (
    DESTROY_ADDRESS,
    MAX_PATH_LENGTH,
    ROOT,
    TRASH_ROOT,
    Path,
    address_of,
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
from vfs.storage.backends.database.descent import (
    ancestor_chain,
    bound_descendants,
    classify_miss,
    descendant_binds,
    descendant_filter,
    hinted,
    newest_deleted,
    rows_by_path,
    targets_with_ancestors,
    tombstone_side,
    tombstoned_roots,
    trashed_hint,
)
from vfs.storage.backends.database.dialects import StaleSnapshot, chunked
from vfs.storage.backends.database.edges import insert_fs_rows, rehome_fs_rows
from vfs.storage.backends.database.labels import label_of, labels_for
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
    from vfs.ops import Rung
    from vfs.storage.backends.database.descent import Admits
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Rights
    from vfs.storage.grants import PostureRows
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
    refusal = await tombstone_roots(session, entry, profile, parameter_budget, membership_budget, claims, now)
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


async def restore_rows(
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
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    permit: Callable[
        [AsyncSession, Path, Path, Mapping[Any, Any] | None, ResultError | None], Awaitable[ResultError | None]
    ]
    | None = None,
    reach: Admits | None = None,
    hint: Callable[[AsyncSession, Sequence[ResultError]], Awaitable[list[ResultError]]],
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
) -> Rows[Change]:
    """Bring back the newest deleted row at each target's path, in place or at *to*, judged in request order.

    Both deleted roots and members inside deleted directories can be
    restored individually. With *parents*, missing live ancestor
    directories along each destination are minted shallowest-first while
    leaving deleted directories untouched in trash. With *to*, a single
    deleted entry (and its delete-set descendants when a directory) is
    restored at *to* with its labels, ``vfs_segments`` postings, and fs
    edge updated synchronously.
    """
    entry = tables.entry
    required = if_vids or {}
    owner = None if authority is None or authority.is_system else authority.owner_subject
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("restore", *refusals)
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
    if reach is not None and owner is not None and unreached:
        mine = await newest_deleted(session, entry, unreached, columns, profile, membership_budget, owner=owner)
        reached_own = {path: row for path, row in mine.items() if reach(row)}
    ladder = _RestoreLadder(live, gone, mint, judging(session, "read"), parents=parents)
    pending: list[PendingRow] = []
    claims: list[_RestoreClaim] = []
    mint_ids: dict[Path, str] = {}
    mint_targets: dict[Path, Path] = {}
    errors: list[ResultError] = []
    ladder_answers: set[int] = set()
    for target in targets:
        at = stored[target]
        dest = dest_of[target]
        row = reached.get(str(at)) or (reached_own.get(str(at)) if at == target else None)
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
        version = row["version"] + 1
        pending.append(PendingRow(dest, "created", row["kind"], version, row["size_bytes"], row["entry_id"]))

    create_rung = VERB_RUNGS["restore"].create
    assert create_rung is not None
    create_rights = judging(session, create_rung)
    ancestor_labels: dict[str, int] = {}
    if not errors and mint_ids:
        ancestor_labels = await labels_for(session, tables, profile, membership_budget, [str(p) for p in mint_ids])
        if create_rights is not None:
            for ancestor in sorted(mint_ids, key=lambda p: (p.depth, p)):
                level = ancestor_labels[str(ancestor)]
                if not create_rights.reaches(str(ancestor), level):
                    if authority is not None and authority.is_anonymous and level < LEVEL_RANK[create_rung]:
                        errors.append(classified(ErrorKind.unauthenticated, ancestor))
                    else:
                        errors.append(denied(ancestor, target=mint_targets[ancestor]))
                    break

    moved_plan: _MovedRestore | None = None
    if not errors:
        moved_claims = [c for c in claims if str(c.dest) != c.row["path"]]
        if moved_claims:
            [moved_claim] = moved_claims
            planned = await _plan_moved_restore(
                session,
                tables,
                profile,
                membership_budget,
                moved_claim,
                authority=authority,
                create_rung=create_rung,
                create_rights=create_rights,
            )
            if isinstance(planned, ResultError):
                errors.append(planned)
            else:
                moved_plan = planned

    if not errors:
        directories = [str(c.dest) for c in claims if c.row["kind"] == "directory"]
        if beneath := await live_beneath(session, entry, profile, parameter_budget, directories):
            errors.append(already_exists(Path._brand(beneath)))
    if errors:
        # The ladder's own answers, which no permit reworded, carry the hint; one lookup for all of them.
        answers = await hint(session, [errors[n] for n in sorted(ladder_answers)])
        errors = [*errors]
        for n, answer in zip(sorted(ladder_answers), answers, strict=True):
            errors[n] = answer
        return refused("restore", *errors)

    # The claim window: ladder passed, rows not yet cleared — a rival
    # create at the name here makes the claim break the name key.
    await seam("restore:post-resolve")
    now = datetime.now(UTC)
    anchor_parents: list[str] = []
    in_place = [c for c in claims if str(c.dest) == c.row["path"]]
    try:
        async with session.begin_nested():
            if mint_ids:
                anchor_parents = await _mint_missing_parents(
                    session, tables, live, mint_ids, ancestor_labels, owner=owner, now=now
                )
            refusal: ResultError | None = None
            if in_place:
                refusal = await _restore_roots(
                    session, entry, profile, parameter_budget, membership_budget, [c.row for c in in_place]
                )
                if refusal is None:
                    root_dir_ids = [
                        c.row["entry_id"]
                        for c in in_place
                        if c.row["kind"] == "directory" and c.row["trash_root_id"] == c.row["entry_id"]
                    ]
                    if root_dir_ids:
                        await _restore_sets(session, entry, profile, membership_budget, root_dir_ids)
                    member_dirs = [
                        c.row
                        for c in in_place
                        if c.row["kind"] == "directory" and c.row["trash_root_id"] != c.row["entry_id"]
                    ]
                    if member_dirs:
                        await _restore_member_subtrees(session, entry, profile, membership_budget, member_dirs)
            if refusal is None and moved_plan is not None:
                refusal = await _restore_moved_entry(session, entry, profile, moved_plan, now=now)
    except IntegrityError as exc:
        raise StaleSnapshot("a rival write took the name before this restore's claim") from exc
    if refusal is not None:
        return refused("restore", refusal)
    if moved_plan is not None:
        await rehome_fs_rows(session, tables.edges, profile, [(moved_plan.parent_id, moved_plan.row["entry_id"])])
        moves = [(moved_plan.row["entry_id"], moved_plan.row["path"], str(moved_plan.dest)), *moved_plan.descendants]
        await move_postings(session, tables.segments, profile, membership_budget, moves)
    repointed = [(c.row["entry_id"], c.parent_id) for c in in_place if c.row["parent_id"] != c.parent_id]
    if repointed:
        await _repoint_roots(session, tables, profile, membership_budget, repointed)
    existing_parents = [c.parent_id for c in claims if str(c.dest.parent_dir) in live]
    await bump_many(session, entry, profile, membership_budget, [*anchor_parents, *existing_parents])
    finals = await final_rows(session, entry, profile, membership_budget, [str(p.path) for p in pending])
    rows = [observe_final(p, finals.get(str(p.path)), mint) for p in pending]
    return Rows[Change](ops=("restore",), rows=rows)


# ---------------------------------------------------------------------------
# Destroy
# ---------------------------------------------------------------------------


async def destroy_expired_roots(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    path: Path,
    cutoff: datetime | Callable[[AsyncSession], Awaitable[datetime]],
    authority: Authority,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    mint: VidMint,
    limit: int,
) -> tuple[Rows[Change], bool]:
    """Destroy at most *limit* oldest expired tombstoned roots (each with its whole set) in one serialized slice.

    Returns the slice's ``Rows[Change]`` (ordered by trash path, then
    ``deleted_at``) and whether another slice of expired roots remains.
    When *cutoff* is a callable, it is awaited inside the serialized
    transaction after authorization and posture checks pass.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    slice_limit = min(limit, membership_budget)
    entry = tables.entry
    open_only = not authority.is_system
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("destroy", *refusals), False
    if open_only and await posture_below_open(session, tables):
        return refused("destroy", classified(ErrorKind.permission_denied, path)), False
    cutoff_at = cutoff if isinstance(cutoff, datetime) else await cutoff(session)
    expired = (
        select(*snapshot_columns(entry))
        .where(entry.c.deleted_at < cutoff_at, tombstoned_roots(entry))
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
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    shows: Admits | None = None,
    mint: VidMint,
) -> Rows[Change]:
    """Remove the newest deleted root at a trash path beneath ``/.vfs/trash`` with its set.

    Any address outside the trash view is ``invalid``. The head
    ``/.vfs/trash`` is routed through :mod:`vfs.storage.backends.database.retention`
    in bounded slices. A trash path beneath the head names the newest
    deleted row at its stored path: absent, or one *shows* hides from the
    caller, is ``not_found``; a member is ``not_found`` naming its root;
    a root purges with its set, every row observed. No parent is bumped.

    A caller other than the system actor (*authority*) removes only rows
    whose everyone label is ``read_write``; one row below it refuses the
    call whole with ``permission_denied``.
    """
    if not is_trash_path(str(path)) or path == TRASH_ROOT:
        return refused("destroy", classified(ErrorKind.invalid, path, detail=DESTROY_ADDRESS))
    open_only = not authority.is_system
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        return refused("destroy", *refusals)
    return await _destroy_newest(session, tables, profile, membership_budget, path, open_only, shows, mint)


async def tombstone_roots(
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


async def posture_below_open(session: AsyncSession, tables: VFSTables) -> bool:
    """Whether a posture row of the mount holds a level other than ``read_write``.

    One read of the everyone range of the grants key, which stops at the
    first such row. The posture rows are judged and not the labels on the
    entries, which lag a posture change by the length of its relabel.
    """
    grants = tables.grants
    below = (grants.c.principal_id == EVERYONE_NAME) & (grants.c.level != "read_write")
    return (await session.execute(select(grants.c.path_prefix).where(below).limit(1))).first() is not None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _RestoreClaim(NamedTuple):
    target: Path
    row: RowMapping
    dest: Path
    parent_id: str


class _MovedRestore(NamedTuple):
    row: RowMapping
    dest: Path
    parent_id: str
    postures: PostureRows
    descendants: list[tuple[str, str, str]]


async def _plan_moved_restore(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    moved: _RestoreClaim,
    *,
    authority: Authority | None,
    create_rung: Rung,
    create_rights: Rights | None,
) -> _MovedRestore | ResultError:
    """Resolve destination postures, descendant path rewrites, byte budget, and create rights for a moved restore."""
    entry = tables.entry
    postures = await destination_postures(session, tables, profile, membership_budget, str(moved.dest))
    descendants: list[tuple[str, str, str]] = []
    if moved.row["kind"] == "directory":
        desc_rows = (
            await session.execute(
                select(entry.c.entry_id, entry.c.path).where(
                    entry.c.trash_root_id == moved.row["trash_root_id"],
                    descendant_filter(entry, moved.row["path"], profile),
                    tombstone_side(entry, trashed=True),
                )
            )
        ).all()
        prefix_len = len(moved.row["path"])
        descendants = [(r.entry_id, r.path, str(moved.dest) + r.path[prefix_len:]) for r in desc_rows]
    budget = min(MAX_PATH_LENGTH, profile.key_byte_budget) if profile.key_byte_budget is not None else MAX_PATH_LENGTH
    all_new_paths = [str(moved.dest), *(new_p for _, _, new_p in descendants)]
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
    """Restore *plan.row* (and its delete-set descendants) at *plan.dest*, updating labels and parent."""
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
                **_LIVE_AGAIN,
            )
        )
        params = [
            {"b_id": entry_id, "b_path": new_path, "b_level": label_of(plan.postures, new_path)}
            for entry_id, _, new_path in plan.descendants
        ]
        await session.execute(desc_stmt, params)
    return None


async def _destroy_newest(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    path: Path,
    open_only: bool,
    shows: Admits | None,
    mint: VidMint,
) -> Rows[Change]:
    """Destroy the newest deleted root at trash path *path* with its set, or the refusal that stops it."""
    entry = tables.entry
    stored = address_of(str(path)).stored
    columns = snapshot_columns(entry, _TOMBSTONE_COLUMNS)
    row = (await newest_deleted(session, entry, [stored], columns, profile, membership_budget)).get(stored)
    if row is None or (shows is not None and not shows(row)):
        return refused("destroy", classified(ErrorKind.not_found, path))
    if row["trash_root_id"] != row["entry_id"]:
        hint = {**trashed_hint(row["deleted_at"]), TRASH_ROOT_KEY: row["trash_root_id"]}
        miss = classified(ErrorKind.not_found, path, detail="inside a deleted tree; destroy its root", data=hint)
        return refused("destroy", miss)
    scope = entry.c.trash_root_id == row["entry_id"]
    members = (await session.execute(select(*columns).where(scope).order_by(entry.c.path))).mappings().all()
    if open_only and any(member["everyone_level"] != _OPEN for member in members):
        return refused("destroy", classified(ErrorKind.permission_denied, path))
    proof = tombstone_side(entry, trashed=True)
    await _purge(session, tables, profile, membership_budget, scope, proof, open_only=open_only, judged=True)
    return Rows[Change](ops=("destroy",), rows=[_observe_destroyed(member, mint) for member in members])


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
    labels = [entry.c.everyone_level] if open_only else []
    while rows := (await session.execute(select(entry.c.entry_id, *labels).where(scope))).mappings().all():
        if open_only and any(row["everyone_level"] != _OPEN for row in rows):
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
