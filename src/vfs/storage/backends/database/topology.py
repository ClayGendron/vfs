"""Topology-family statement builders for ``DatabaseStorage`` — move, copy.

Topology verbs rewrite the namespace's shape — parent pointers, path
caches, and the segment postings that mirror the path column inside the
same transaction. Each is a serialized verb (``serialized.py``): its
body's first statement takes the per-mount serialization point, its claims are
guarded on the version it judged, and a guard miss redrives the whole
verb from a fresh snapshot. The tombstone verbs that hide and reveal
rows without moving them live in ``trash.py``.

Move and copy share one pair ladder, pinned row for row by the
conformance suite: batch-shape refusals against the committed snapshot, live
per-pair reads, no-replace ``exists`` before the cycle checks, cycle
before occupant kind translation (the Linux rename-trap ordering), and
a byte-budget overflow refusing the pair before any statement runs.
Every check reads the live side: a deleted source is absent, and a name
that holds only deleted rows is free, so a transfer lands there beside
them. A move is a reparent of the root plus the path rewrites of its
live descendants; a deleted row stays at the path it was deleted at,
and is restored there. A copy mints fresh ULIDs at version 1 for the
live rows alone, never copies edges or ``external_id``, and an overwritten
occupant keeps its identity as a material update. Any per-pair error
fails the batch whole; the runner never commits a failed result. Every
row a transfer acts on and every path it creates are judged against the
caller's rights where the transfer finds them (``authorized.py``).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, Literal, NamedTuple, cast

from sqlalchemy import bindparam, delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from vfs.authority import Authority, owner_for
from vfs.batching import byte_chunked
from vfs.deadline import current_stored_path_budget
from vfs.models import Change, content_digest, encoded_at_creation
from vfs.models.fresh import FreshText
from vfs.models.rows import vid_at
from vfs.models.versioning import diff_line_count
from vfs.ops import VERB_RUNGS
from vfs.paths import MAX_STORED_PATH_LENGTH, ROOT, Path, beneath_tmp, byte_length
from vfs.results import ErrorKind, ResultError, Rows, already_exists, classified, refused, stale_vid
from vfs.results.kinds import TARGET_KEY
from vfs.storage.backends.database.authorized import (
    ATTEMPT_KEY,
    admit,
    admit_created,
    destination_postures,
    judging,
    left_nothing_live,
)
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.descent import (
    ancestor_chain,
    classify_miss,
    classify_misses,
    descendant_filter,
    hinted,
    rows_by_path,
    subtree_filter,
    tombstone_side,
)
from vfs.storage.backends.database.dialects import (
    BLOB_PAGE_BYTES,
    StaleSnapshot,
    chunked,
    raw_content,
    raw_text_bind,
    rows_per_statement,
)
from vfs.storage.backends.database.edges import insert_fs_rows, repoint_fs_row
from vfs.storage.backends.database.fresh import store_fresh
from vfs.storage.backends.database.labels import label_of
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.segments import insert_postings, move_postings
from vfs.storage.backends.database.serialized import (
    OCCUPANT_COLUMNS,
    SNAPSHOT_COLUMNS,
    PendingRow,
    bump,
    claim,
    dest_parent_id,
    fetch_snapshot,
    final_rows,
    observe_final,
    point_row,
    serialize,
    snapshot_columns,
)
from vfs.storage.backends.database.session_changes import ChangeNote, notes_of
from vfs.storage.backends.database.session_folders import stamp_crossed
from vfs.storage.backends.database.staging import occupant_exists, occupant_record, required_refusal
from vfs.storage.backends.database.trash import tombstone_roots
from vfs.storage.backends.database.trash_history import record_change
from vfs.storage.backends.database.versions import digest_raw, mint_copied_versions, mint_replaced_copy_version
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
    from typing import Any

    from sqlalchemy import Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.ops import Rung
    from vfs.storage.backends.database.authorized import Attempt
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.grants import PostureRows
    from vfs.storage.protocol import ResolvedPair
    from vfs.vid import VidMint, VidOrAbsent

# A transfer subtree adds the material columns a copy reproduces.
_SUBTREE_COLUMNS: Final[tuple[str, ...]] = (
    *SNAPSHOT_COLUMNS,
    "content_hash",
    "mime_type",
    "ext",
    "lines",
    "source",
    "render_status",
    "render_source_hash",
    "render_generation",
    "render_detail",
    "render_units",
    "media_width",
    "media_height",
    "executable",
)
# The copied material beyond the snapshot: every column a copy carries verbatim.
_COPIED_COLUMNS: Final[tuple[str, ...]] = _SUBTREE_COLUMNS[len(SNAPSHOT_COLUMNS) :]
# A replacing copy keeps the destination's ext and executable bit.
_REPLACED_COPY_COLUMNS: Final[tuple[str, ...]] = tuple(
    name for name in _COPIED_COLUMNS if name not in ("ext", "executable")
)
# A source's point read adds rights and hash columns needed by transfer and self-transfer checks.
_SOURCE_COLUMNS: Final[tuple[str, ...]] = (*SNAPSHOT_COLUMNS, "owner_id", "everyone_level", "content_hash")
# A replacing transfer's occupant probe carries rights and body-identity columns.
_OCCUPANT_COLUMNS: Final[tuple[str, ...]] = (
    *SNAPSHOT_COLUMNS,
    "body_version",
    "owner_id",
    "everyone_level",
    "content_hash",
    "source",
    "mime_type",
    "lines",
    "executable",
)

_MUTATED_SOURCE_VID: Final = "if_vids names a source that an earlier pair in this call already moved or wrote"
_MUTATED_DEST_VID: Final = "if_dest_vids names a destination that an earlier pair in this call already moved or wrote"


def _stored_budget(profile: DialectProfile) -> int:
    """Effective stored-path byte cap: stored ceiling, active mount reserve, and engine key budget."""
    ambient = current_stored_path_budget()
    ceiling = MAX_STORED_PATH_LENGTH if ambient is None else min(MAX_STORED_PATH_LENGTH, ambient)
    return min(ceiling, profile.key_byte_budget)


def _path_budget(limit: int) -> str:
    return f"the path would exceed {limit} bytes"


def _dest_req_refusal(
    dest: Path, row: RowMapping, dest_req: VidOrAbsent, mint: VidMint, session: AsyncSession
) -> ResultError | None:
    """Compare a destination precondition against a live row; ``None`` when satisfied."""
    row_vid = vid_at(mint, row["entry_id"], row["version"])
    if dest_req == ABSENT:
        return occupant_exists(dest, row, mint, judging(session, "read"))
    return stale_vid(dest, row["version"], row_vid) if dest_req != row_vid else None


# ---------------------------------------------------------------------------
# Move / copy
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Transfer:
    """The fixed terms of one transfer call, read by every phase of every pair.

    *move_srcs* and *committed_kinds* are the committed pre-batch shape
    a move's order-independent refusals are judged against; a copy
    leaves both empty. *now* is the one time every row the call writes
    carries.
    """

    session: AsyncSession
    tables: VFSTables
    profile: DialectProfile
    parameter_budget: int
    membership_budget: int
    op: Literal["move", "copy"]
    replace: bool
    authority: Authority | None
    mint: VidMint
    now: datetime
    src_required: Mapping[Path, VidOrAbsent]
    dest_required: Mapping[Path, VidOrAbsent]
    move_srcs: Counter[Path]
    committed_kinds: dict[str, str]
    keeps_folders: bool = False

    @property
    def entry(self) -> Table:
        """The mount's entries table."""
        return self.tables.entry

    @property
    def source_rung(self) -> Rung:
        """The rung a source row is judged at: a move's own, a copy's passing rung."""
        needs = VERB_RUNGS[self.op]
        return needs.primary if self.op == "move" else needs.passing or needs.primary

    @property
    def create_rung(self) -> Rung:
        """The rung a path the transfer creates is judged at."""
        rung = VERB_RUNGS[self.op].create
        assert rung is not None
        return rung

    @property
    def replaced_rung(self) -> Rung:
        """The rung a live file a replacing transfer lands on is judged at."""
        rung = VERB_RUNGS[self.op].replaced
        assert rung is not None
        return rung


class _Refusal(NamedTuple):
    """Why one pair did not land: its errors, and the two marks a batch keeps of a refusal.

    *missed_for* is the destination of a move whose source is plainly
    not there, which the batch's refusal may go on to describe.
    *stale_source* is the source a stale condition names, which a batch
    reports once however many pairs name it.
    """

    errors: list[ResultError]
    missed_for: Path | None = None
    stale_source: Path | None = None


class _Landed(NamedTuple):
    """One pair that landed: its change, every id it made, moved or touched, and whether it changed them."""

    change: PendingRow
    ids: Collection[str]
    mutated: bool = True
    warnings: Sequence[ResultError] = ()
    replaced: RowMapping | None = None


class _MovePlan(NamedTuple):
    """A judged move: the source row, the live parent it lands under, and the live file it replaces, if any."""

    src_row: RowMapping
    parent_id: str
    occupant: RowMapping | None


class _CopyPlan(NamedTuple):
    """A judged copy onto a free path: the source's live rows, and the path each lands at by its id."""

    src_row: RowMapping
    parent_id: str
    subtree: list[RowMapping]
    new_paths: dict[str, str]


class _ReplacingCopyPlan(NamedTuple):
    """A judged copy onto a live file: the source file's row with its material, and the file it overwrites."""

    src_full: RowMapping
    occupant: RowMapping


_Plan = _MovePlan | _CopyPlan | _ReplacingCopyPlan


@dataclass
class _Ledger:
    """What carries from one pair of a transfer call to the next, written only by ``land`` and ``refuse``.

    *own* holds the ids earlier pairs made, moved or touched, and
    *mutated_own* those of them a pair changed: an unchanged
    self-transfer or replacing copy joins *own* alone. *prior_dests*
    are the destinations that landed, *source_misses* the destination
    of each plain source miss by its place in *errors*, and *pending*
    the change of each landed pair, in request order.
    """

    own: set[str] = field(default_factory=set)
    mutated_own: set[str] = field(default_factory=set)
    prior_dests: set[Path] = field(default_factory=set)
    reported_stale_src: set[Path] = field(default_factory=set)
    source_misses: dict[int, Path] = field(default_factory=dict)
    pending: list[PendingRow] = field(default_factory=list)
    replaced: list[RowMapping] = field(default_factory=list)
    errors: list[ResultError] = field(default_factory=list)
    warnings: list[ResultError] = field(default_factory=list)

    def land(self, landed: _Landed) -> None:
        """Record a pair that landed: its ids, its destination, its warnings, any replaced file, and its change."""
        self.own.update(landed.ids)
        if landed.mutated:
            self.mutated_own.update(landed.ids)
        self.prior_dests.add(landed.change.path)
        self.warnings.extend(landed.warnings)
        if landed.replaced is not None:
            self.replaced.append(landed.replaced)
        self.pending.append(landed.change)

    def refuse(self, refusal: _Refusal) -> None:
        """Record a pair that did not land; a stale source already reported adds nothing."""
        if refusal.stale_source is not None:
            if refusal.stale_source in self.reported_stale_src:
                return
            self.reported_stale_src.add(refusal.stale_source)
        if refusal.missed_for is not None:
            self.source_misses[len(self.errors)] = refusal.missed_for
        self.errors.extend(refusal.errors)


async def transfer_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    op: Literal["move", "copy"],
    operations: list[ResolvedPair],
    replace: bool = False,
    authority: Authority | None,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]] | None = None,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    if_dest_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
    keeps_folders: bool = False,
) -> Rows[Change]:
    """Adjudicate and apply a batch of moves or copies, pair by pair.

    Batch-shape refusals — duplicate move sources, a source inside
    another moved source — are judged against the committed pre-batch
    snapshot so the outcome is order-independent; every other check
    reads live state inside the serialized transaction, so later pairs
    see earlier pairs' effects. ``if_vids`` conditions sources on both
    ``move`` and ``copy``; ``if_dest_vids`` conditions destinations under
    ``replace=True``. Without *replace*, any live occupant at the
    destination refuses ``exists`` before the cycle check. With *replace*,
    a file-over-file pair tombstones the occupant restorably on ``move``
    or updates the occupant in place with version archival on ``copy``;
    directories and hidden occupants still answer ``exists``.

    Each pair is judged down the ladder to a plan or a refusal, then
    applied; what a pair leaves for the pairs after it is recorded in
    one ledger, as a landing or a refusal.
    """
    entry = tables.entry
    await serialize(session, tables.lock)
    if gate is not None and (refusals := await gate(session)):
        if op == "move":
            refusals = await _enrich_move_misses(session, entry, profile, membership_budget, operations, refusals, mint)
        return refused(op, *refusals)
    move_srcs = Counter(pair.src for pair in operations) if op == "move" else Counter[Path]()
    committed: dict[str, RowMapping] = {}
    if op == "move":
        committed = await fetch_snapshot(session, entry, profile, membership_budget, list(move_srcs))
    committed_kinds = {path: row["kind"] for path, row in committed.items()}
    await seam("transfer:post-snapshot")
    call = _Transfer(
        session,
        tables,
        profile,
        parameter_budget,
        membership_budget,
        op=op,
        replace=replace,
        authority=authority,
        mint=mint,
        now=datetime.now(UTC),
        src_required=if_vids or {},
        dest_required=if_dest_vids or {},
        move_srcs=move_srcs,
        committed_kinds=committed_kinds,
        keeps_folders=keeps_folders,
    )
    ledger = _Ledger()
    for pair in operations:
        outcome = await _transfer_pair(call, ledger, pair)
        if isinstance(outcome, _Refusal):
            ledger.refuse(outcome)
        else:
            ledger.land(outcome)
    if ledger.errors:
        errors = ledger.errors
        if op == "move":
            errors = await _enrich_move_misses(
                session,
                entry,
                profile,
                membership_budget,
                operations,
                errors,
                mint,
                source_misses=ledger.source_misses,
                own=ledger.own,
            )
        return refused(op, *errors)
    if ledger.replaced:
        who = Authority.system() if authority is None else authority
        await record_change(session, tables, "move", who, call.now, ledger.replaced)
    finals = await final_rows(session, entry, profile, membership_budget, [str(p.path) for p in ledger.pending])
    rows = [observe_final(p, finals.get(str(p.path)), mint, hashed=True) for p in ledger.pending]
    return Rows[Change](ops=(op,), rows=rows, errors=ledger.warnings)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _transfer_pair(call: _Transfer, ledger: _Ledger, pair: ResolvedPair) -> _Landed | _Refusal:
    """Judge one pair, then apply it.

    The checks on the source, the destination and its occupant run before
    the pair's first write. A move still judges the rows beneath its source
    as it rewrites them, in ``_rewrite_descendants``, after that write.
    """
    judged = await _judge_pair(call, ledger, pair)
    if isinstance(judged, (_Landed, _Refusal)):
        return judged
    # The reverse-ordering window: subtree collected, claim not yet
    # taken — a rival committing here must flip the claim's guard.
    await seam("transfer:post-collect")
    return await _apply_pair(call, ledger.own, pair, judged)


async def _judge_pair(call: _Transfer, ledger: _Ledger, pair: ResolvedPair) -> _Plan | _Landed | _Refusal:
    """Judge one pair down the ladder, the first refusal winning, to the plan of what it will write.

    Each right the pair needs is asked beside the read that found the
    row it judges, and nothing is written here. A transfer onto its own
    source writes nothing at all, so it lands at once.
    """
    src, dest = pair.src, pair.dest
    session, entry = call.session, call.entry
    src_row = await _judge_source(call, ledger, pair)
    if isinstance(src_row, _Refusal):
        return src_row
    if dest == src:
        return _judge_self(call, ledger, dest, src_row)
    budget = _stored_budget(call.profile)
    if byte_length(str(dest)) > budget:
        return _Refusal([classified(ErrorKind.unaddressable, dest, target=src, detail=_path_budget(budget))])
    parent_id = await dest_parent_id(session, entry, dest, call.profile, call.membership_budget)
    if isinstance(parent_id, ResultError):
        return _Refusal([parent_id])
    occupant = await point_row(session, entry, str(dest), _OCCUPANT_COLUMNS if call.replace else OCCUPANT_COLUMNS)
    dest_req = call.dest_required.get(dest) if call.replace else None
    if occupant is None:
        return await _judge_free_destination(call, pair, src_row, parent_id, dest_req)
    if occ_err := _admit_occupant(call, ledger.own, pair, src_row, occupant, dest_req):
        return _Refusal([occ_err])
    if call.op == "move":
        return _MovePlan(src_row, parent_id, occupant)
    subtree = await _fetch_subtree(session, call.tables, call.profile, str(src))
    admit(judging(session, call.source_rung), subtree)
    return _ReplacingCopyPlan(next(row for row in subtree if row["path"] == str(src)), occupant)


async def _judge_source(call: _Transfer, ledger: _Ledger, pair: ResolvedPair) -> RowMapping | _Refusal:
    """The live source row of *pair*, once the batch's shape, the caller's rights and its condition admit it."""
    src, dest = pair.src, pair.dest
    session, entry, op = call.session, call.entry, call.op
    if src != ROOT and (call.move_srcs[src] > 1 or _covering_ancestor(src, call.move_srcs) is not None):
        overlap = _overlap_error(src, call.move_srcs, call.committed_kinds)
        return _Refusal(await hinted(session, entry, [overlap], call.profile, call.membership_budget))
    src_row = await point_row(session, entry, str(src), _SOURCE_COLUMNS)
    if src_row is None:
        miss = (await classify_misses(session, entry, [src], call.profile, call.membership_budget))[0]
        plain = (
            op == "move"
            and miss.kind == ErrorKind.not_found
            and miss.path == str(src)
            and (miss.data or {}).get(TARGET_KEY) is None
            and dest != ROOT
            and dest != src
            and src not in ledger.prior_dests
        )
        return _Refusal([miss], missed_for=dest if plain else None)
    if src == ROOT or dest == ROOT:
        detail = f"{op}: the root directory may be neither source nor destination"
        return _Refusal([classified(ErrorKind.invalid, src, target=dest, detail=detail)])
    admit(judging(session, call.source_rung), [src_row])
    if (src_req := call.src_required.get(src)) is not None:
        if src_row["entry_id"] in ledger.mutated_own:
            return _Refusal([classified(ErrorKind.invalid, src, detail=_MUTATED_SOURCE_VID)])
        if (stale := required_refusal(call.mint, src, src_row, src_req)) is not None:
            return _Refusal([stale], stale_source=src)
    return src_row


def _judge_self(call: _Transfer, ledger: _Ledger, dest: Path, src_row: RowMapping) -> _Landed | _Refusal:
    """Judge a transfer onto its own source: POSIX rename-to-self, a successful no-op, never a refusal.

    Under *replace* the row is first judged as the row the call would
    land on, by the caller's rights and by the destination's condition.
    """
    if call.replace:
        rung = call.replaced_rung if src_row["kind"] == "file" else call.create_rung
        admit(judging(call.session, rung), [src_row])
        if (dest_req := call.dest_required.get(dest)) is not None:
            if src_row["entry_id"] in ledger.mutated_own:
                return _Refusal([classified(ErrorKind.invalid, dest, detail=_MUTATED_DEST_VID)])
            if (dest_err := _dest_req_refusal(dest, src_row, dest_req, call.mint, call.session)) is not None:
                return _Refusal([dest_err])
    change = _pending(dest, "unchanged", src_row, src_row["version"], src_row["entry_id"])
    return _Landed(change, [src_row["entry_id"]], mutated=False)


def _admit_occupant(
    call: _Transfer,
    own: set[str],
    pair: ResolvedPair,
    src_row: RowMapping,
    occupant: RowMapping,
    dest_req: VidOrAbsent | None,
) -> ResultError | None:
    """Gate an occupied transfer destination; returns the refusal or ``None`` when replacement may proceed."""
    src, dest = pair.src, pair.dest
    session, mint = call.session, call.mint
    if not call.replace or src_row["kind"] != "file" or occupant["kind"] != "file":
        if occupant["entry_id"] in own:
            return already_exists(dest, target=src)
        return occupant_exists(dest, occupant, mint, judging(session, "read"), target=src)
    listing = judging(session, "list")
    if listing is not None and not listing.admits(str(dest), occupant["owner_id"], occupant["everyone_level"]):
        return already_exists(dest, target=src)
    if occupant["entry_id"] in own:
        detail = "the destination holds a file this call already moved or made there"
        return classified(ErrorKind.invalid, dest, target=src, detail=detail)
    admit(judging(session, call.replaced_rung), [occupant])
    if dest_req is not None and (dest_err := _dest_req_refusal(dest, occupant, dest_req, mint, session)):
        return dest_err
    return None


async def _judge_free_destination(
    call: _Transfer, pair: ResolvedPair, src_row: RowMapping, parent_id: str, dest_req: VidOrAbsent | None
) -> _MovePlan | _CopyPlan | _Refusal:
    """Judge a transfer onto a path that holds no live row, to the plan that lands the source's tree there."""
    src, dest = pair.src, pair.dest
    session, entry = call.session, call.entry
    if dest_req is not None and dest_req != ABSENT:
        miss = classified(ErrorKind.not_found, dest)
        attempt: Attempt | None = session.info.get(ATTEMPT_KEY)
        if attempt is not None and not attempt.gate.whole:
            return _Refusal(await attempt.gate.view.hint(session, [miss]))
        return _Refusal(await hinted(session, entry, [miss], call.profile, call.membership_budget))
    if dest.startswith(src + "/"):
        detail = f"{call.op} of a directory into itself"
        return _Refusal([classified(ErrorKind.invalid, src, target=dest, detail=detail)])
    subtree = await _fetch_subtree(session, call.tables, call.profile, str(src))
    if call.op == "copy":
        admit(judging(session, call.source_rung), subtree)
    new_paths = {row["entry_id"]: str(dest) + row["path"][len(str(src)) :] for row in subtree}
    budget = _stored_budget(call.profile)
    if any(byte_length(path) > budget for path in new_paths.values()):
        return _Refusal([classified(ErrorKind.unaddressable, dest, target=src, detail=_path_budget(budget))])
    if call.op == "move":
        return _MovePlan(src_row, parent_id, None)
    return _CopyPlan(src_row, parent_id, subtree, new_paths)


async def _apply_pair(call: _Transfer, own: set[str], pair: ResolvedPair, plan: _Plan) -> _Landed | _Refusal:
    """Apply one judged pair inside its window: its writes, and the judgment of each path they create."""
    if isinstance(plan, _ReplacingCopyPlan):
        return await _apply_replacing_copy(call, pair.dest, plan)
    session, tables, dest = call.session, call.tables, pair.dest
    postures = await destination_postures(session, tables, call.profile, call.membership_budget, str(dest))
    if isinstance(plan, _MovePlan):
        return await _apply_move(call, own, dest, plan, postures)
    return await _apply_copy(call, own, pair, plan, postures)


async def _apply_replacing_copy(call: _Transfer, dest: Path, plan: _ReplacingCopyPlan) -> _Landed | _Refusal:
    """Overwrite the occupant in place; a body it already holds lands unchanged and changes no id."""
    src_full, occupant = plan.src_full, plan.occupant
    replaced = await _execute_replace_copy(call, plan, dest)
    if isinstance(replaced, ResultError):
        return _Refusal([replaced])
    status, pair_warnings = replaced
    version = occupant["version"] if status == "unchanged" else occupant["version"] + 1
    carried = occupant if status == "unchanged" else src_full
    change = _pending(dest, status, carried, version, occupant["entry_id"])
    if status != "unchanged" and (notes := notes_of(call.session)) is not None:
        notes.append(
            ChangeNote(
                "written",
                occupant["kind"],
                occupant["entry_id"],
                str(dest),
                version_before=occupant["version"],
                version_after=version,
                mime_before=occupant["mime_type"],
                executable_before=bool(occupant["executable"]),
            )
        )
    return _Landed(change, [occupant["entry_id"]], mutated=status != "unchanged", warnings=pair_warnings)


async def _apply_move(
    call: _Transfer, own: set[str], dest: Path, plan: _MovePlan, postures: PostureRows
) -> _Landed | _Refusal:
    """Tombstone the live file a replacing move lands on, then move the source and everything beneath it."""
    src_row, occupant = plan.src_row, plan.occupant
    if occupant is not None and (
        error := await tombstone_roots(
            call.session,
            call.entry,
            call.profile,
            call.parameter_budget,
            call.membership_budget,
            [occupant],
            call.now,
        )
    ):
        return _Refusal([error])
    moved = await _execute_move(call, src_row, dest, plan.parent_id, postures, own)
    if isinstance(moved, ResultError):
        return _Refusal([moved])
    into_tmp = beneath_tmp(str(dest))
    if call.keeps_folders and into_tmp != beneath_tmp(src_row["path"]):
        landed = [src_row["entry_id"], *moved]
        await stamp_crossed(call.session, call.tables, call.profile, call.membership_budget, landed, into_tmp=into_tmp)
    change = _pending(dest, "created", src_row, src_row["version"] + 1, src_row["entry_id"])
    if (notes := notes_of(call.session)) is not None:
        # The file the move replaced is noted first: it left the path before the source took it.
        notes.extend(_changed(what, row, str(dest)) for what, row in (("deleted", occupant), ("moved", src_row)) if row)
    return _Landed(change, [src_row["entry_id"], *moved], replaced=occupant)


async def _apply_copy(
    call: _Transfer, own: set[str], pair: ResolvedPair, plan: _CopyPlan, postures: PostureRows
) -> _Landed | _Refusal:
    """Judge each path the copy creates by the label it stamps there, then mint the copied tree."""
    src, dest = pair.src, pair.dest
    session, tables, subtree = call.session, call.tables, plan.subtree
    created = [(plan.new_paths[row["entry_id"]], row["entry_id"]) for row in subtree]
    if refusal := await admit_created(
        session, tables, call.profile, call.membership_budget, call.create_rung, postures, created, own
    ):
        return _Refusal([refusal])
    id_map = await _execute_copy(call, plan, dest, postures)
    # The fallback only: a copy's destination is always re-read, so its row reports the hash the copy inserted.
    carried = next(row for row in subtree if row["path"] == str(src))
    change = _pending(dest, "created", carried, 1, id_map[plan.src_row["entry_id"]])
    if (notes := notes_of(session)) is not None:
        # By the path each landed at, so the copied directory is noted before every entry beneath it.
        landed = sorted((plan.new_paths[row["entry_id"]], row) for row in subtree)
        notes.extend(
            ChangeNote("made", row["kind"], id_map[row["entry_id"]], path, version_after=1) for path, row in landed
        )
    return _Landed(change, list(id_map.values()))


def _changed(what: Literal["deleted", "moved"], row: RowMapping, dest: str) -> ChangeNote:
    """The note of a root a move took to *dest*, or of the live file it replaced there, one version on."""
    path_before = row["path"] if what == "moved" else None
    versions = {"version_before": row["version"], "version_after": row["version"] + 1}
    return ChangeNote(what, row["kind"], row["entry_id"], dest, path_before=path_before, **versions)


async def _enrich_move_misses(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    operations: Sequence[ResolvedPair],
    errors: list[ResultError],
    mint: VidMint,
    *,
    source_misses: Mapping[int, Path] | None = None,
    own: set[str] | None = None,
) -> list[ResultError]:
    """Attach read-gated destination occupant records to source-level ``move`` misses in one chunked probe."""
    refused_paths = {e.path for e in errors if e.path is not None} | {
        target
        for e in errors
        if e.kind != ErrorKind.exists and isinstance(target := (e.data or {}).get(TARGET_KEY), str)
    }
    candidates: list[tuple[int, Path, Path]] = []
    if source_misses is not None:
        for idx, dest in source_misses.items():
            src_path = errors[idx].path
            if src_path is not None and str(dest) not in refused_paths:
                candidates.append((idx, Path._brand(src_path), dest))
    else:
        move_srcs = Counter(pair.src for pair in operations)
        dest_by_src = {
            str(pair.src): pair.dest
            for pair in operations
            if move_srcs[pair.src] == 1 and pair.dest != ROOT and pair.dest != pair.src
        }
        for idx, error in enumerate(errors):
            if error.kind != ErrorKind.not_found or error.path is None:
                continue
            if (error.data or {}).get(TARGET_KEY) is not None:
                continue
            dest = dest_by_src.get(error.path)
            if dest is None or str(dest) in refused_paths:
                continue
            candidates.append((idx, Path._brand(error.path), dest))
    if not candidates:
        return errors
    read_rights = judging(session, "read")
    probe_paths = list(dict.fromkeys(str(dest) for _, _, dest in candidates))
    probed = await rows_by_path(
        session, entry, probe_paths, snapshot_columns(entry, OCCUPANT_COLUMNS), profile, membership_budget, side="live"
    )
    enriched = list(errors)
    for idx, src, dest in candidates:
        dest_row = probed.get(str(dest))
        if dest_row is None or (own is not None and dest_row["entry_id"] in own):
            continue
        if read_rights is not None and not read_rights.admits(
            dest_row["path"], dest_row["owner_id"], dest_row["everyone_level"]
        ):
            continue
        base = errors[idx]
        enriched[idx] = classified(
            ErrorKind.not_found,
            src,
            target=dest,
            data={**(base.data or {}), "dest": occupant_record(dest_row, mint)},
        )
    return enriched


def _pending(
    dest: Path, status: Literal["created", "updated", "unchanged"], carried: RowMapping, version: int, landed: str
) -> PendingRow:
    """The captured change of a pair: the carried row's kind, size and recorded hash at *dest*."""
    return PendingRow(dest, status, carried["kind"], version, carried["size_bytes"], landed, carried["content_hash"])


def _covering_ancestor(src: Path, move_srcs: Counter[Path]) -> Path | None:
    """The batch move source whose subtree contains *src*, if any."""
    return next((ancestor for ancestor in ancestor_chain(src) if move_srcs[ancestor] > 0), None)


def _overlap_error(src: Path, move_srcs: Counter[Path], committed_kinds: dict[str, str]) -> ResultError:
    """Classify an overlapping move source against the committed snapshot.

    The miss outranks the batch-shape conflict: a duplicated or covered
    source that never existed classifies its own miss, order-independent.
    """
    if str(src) not in committed_kinds:
        return classify_miss(src, committed_kinds)
    if move_srcs[src] > 1:
        return classified(ErrorKind.invalid, src, detail="duplicate move source in batch")
    ancestor = _covering_ancestor(src, move_srcs)
    detail = "inside another source this batch also moves"
    return classified(ErrorKind.invalid, src, target=ancestor, detail=detail)


async def _fetch_subtree(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, src: str
) -> list[RowMapping]:
    """The live source row and every live descendant, with the metadata columns a copy reproduces.

    A deleted descendant stays where it is, restorable there: neither a
    move nor a copy carries it. Narrow rows only — never a body: a copy reads bodies afterwards in
    bytes-bounded pages (:func:`_copy_bodies`), each guarded on the
    version read here, so a rival's commit between the two reads is a
    redrive rather than a torn ``content_hash``.
    """
    entry = tables.entry
    columns: list[Any] = [entry.c[name] for name in (*_SUBTREE_COLUMNS, "owner_id", "everyone_level")]
    stmt = select(*columns).where(subtree_filter(entry, src, profile), tombstone_side(entry, trashed=False))
    return list((await session.execute(stmt)).mappings())


async def _execute_move(
    call: _Transfer,
    src_row: RowMapping,
    dest: Path,
    dest_parent_id: str,
    postures: PostureRows,
    own: set[str],
) -> list[str] | ResultError:
    """Reparent the root, rewrite descendants, bump both parents; answers the ids of the descendants it moved.

    The destination was probed empty by the ladder; nothing is ever
    unlinked here — no transfer destroys. The root claim is guarded on
    the version read this pair (a rival write bumping the source
    mid-window flips it). Every moved row takes the everyone level its
    new path has under *postures*, the destination's posture, in the
    statement that rewrites its path. A unique violation on the claim —
    a rival write took the destination address after this pair's
    occupant probe — redrives: the fresh ladder returns the honest
    per-pair refusal, never a classification off mid-race state.

    The rewrite waits on any moved row a create's parent bump holds and
    rewrites only the rows its own statements saw, so a seek after it,
    a statement of its own at READ COMMITTED, finds any live row left
    beneath the old path and redrives; on SQLite it finds none.
    """
    session, tables, profile, op = call.session, call.tables, call.profile, call.op
    entry = tables.entry
    stmt = (
        update(entry)
        .where(entry.c.entry_id == src_row["entry_id"], entry.c.version == src_row["version"])
        .values(
            parent_id=dest_parent_id,
            name=dest.name,
            path=str(dest),
            ext=dest.ext,
            everyone_level=label_of(postures, str(dest)),
            tool=False,
            version=entry.c.version + 1,
            updated_at=call.now,
        )
    )
    try:
        async with session.begin_nested():
            refused = await claim(
                session, profile, stmt, entry.c.entry_id, miss=f"a rival write moved the source mid-{op}"
            )
    except IntegrityError as exc:
        raise StaleSnapshot(f"a rival write took the destination before this {op}'s claim") from exc
    if refused is not None:
        return refused
    # The moved root's fs mirror row re-sources by id.
    await repoint_fs_row(session, tables.edges, src_row["entry_id"], dest_parent_id)
    root_move = [(src_row["entry_id"], src_row["path"], str(dest))]
    await move_postings(session, tables.segments, profile, call.membership_budget, root_move)
    old, new = src_row["path"], str(dest)
    moved = await _rewrite_descendants(call, old, new, postures, own)
    if isinstance(moved, ResultError):
        return moved
    # A create that held a moved row's lock committed rows the rewrite never saw; the move redrives to carry them.
    if src_row["kind"] == "directory":
        await left_nothing_live(session, entry, profile, call.parameter_budget, [old], f"{op}'s rewrite")
    await bump(session, entry, src_row["parent_id"])
    # Both parents bump even when identical — two increments, per the
    # conformance contract.
    await bump(session, entry, dest_parent_id)
    return moved


async def _descendant_rewrites(
    session: AsyncSession, entry: Table, profile: DialectProfile, old_prefix: str, new_prefix: str
) -> list[dict[str, Any]]:
    """Each live descendant's id, old path, recomputed path cache under the new prefix, and its rights' fields.

    Raw ``str`` slicing, no ``Path`` minted — the caller may still refuse
    the whole set on the byte budget before anything is applied. A
    deleted descendant stays at the path it was deleted at: rewriting it
    by path prefix is sound only while a path holds one row.
    """
    beneath = descendant_filter(entry, old_prefix, profile)
    found = await session.execute(
        select(entry.c.entry_id, entry.c.path, entry.c.owner_id, entry.c.everyone_level).where(
            beneath, tombstone_side(entry, trashed=False)
        )
    )
    return [
        {
            "b_id": r.entry_id,
            "b_old": r.path,
            "b_path": new_prefix + r.path[len(old_prefix) :],
            "owner_id": r.owner_id,
            "everyone_level": r.everyone_level,
        }
        for r in found
    ]


async def _apply_rewrites(
    session: AsyncSession, entry: Table, rows: list[dict[str, Any]], postures: PostureRows
) -> None:
    """Executemany path-cache rewrite; bumps no versions and takes no guard.

    Nothing observable on a descendant changed, and one directory move
    must not flood the dirty overlay. Each row's everyone level is
    rewritten from *postures* — the destination's posture — in the same
    statement as its path, and its tool mark is cleared there: a moved
    row is no longer at the path a tool is registered at.
    """
    if not rows:
        return
    stmt = (
        update(entry)
        .where(entry.c.entry_id == bindparam("b_id"))
        .values(path=bindparam("b_path"), everyone_level=bindparam("b_level"), tool=False)
    )
    params = [
        {"b_id": row["b_id"], "b_path": row["b_path"], "b_level": label_of(postures, row["b_path"])} for row in rows
    ]
    await session.execute(stmt, params)


async def _rewrite_descendants(
    call: _Transfer, old_prefix: str, new_prefix: str, postures: PostureRows, own: set[str]
) -> list[str] | ResultError:
    """Recompute descendant path caches under the moved prefix, collected live.

    Runs after the root claim, so a child committed inside the pre-claim
    window is carried. A late arrival whose rewritten path overflows the
    byte budget raises :class:`StaleSnapshot` instead of storing it —
    the redriven ladder then refuses the whole target honestly. The
    segment postings ride the same rewrite list, so they mirror the
    rewritten path caches inside this same transaction; the labels ride
    it too, from *postures*, the destination's posture. Every collected
    row is judged at the move's rung and every new path as a creation
    before any is rewritten; the answer is the ids it moved.
    """
    session, tables, profile, membership_budget = call.session, call.tables, call.profile, call.membership_budget
    rewrites = await _descendant_rewrites(session, tables.entry, profile, old_prefix, new_prefix)
    budget = _stored_budget(call.profile)
    if any(byte_length(r["b_path"]) > budget for r in rewrites):
        raise StaleSnapshot("a late arrival under the moved prefix overflows the path budget")
    needs = VERB_RUNGS["move"]
    assert needs.create is not None
    admit(judging(session, needs.primary), [{**row, "path": row["b_old"]} for row in rewrites])
    created = [(row["b_path"], row["b_id"]) for row in rewrites]
    if refused := await admit_created(
        session, tables, profile, membership_budget, needs.create, postures, created, own
    ):
        return refused
    await _apply_rewrites(session, tables.entry, rewrites, postures)
    moves = [(row["b_id"], row["b_old"], row["b_path"]) for row in rewrites]
    await move_postings(session, tables.segments, profile, membership_budget, moves)
    return [row["b_id"] for row in rewrites]


async def _execute_copy(call: _Transfer, plan: _CopyPlan, dest: Path, postures: PostureRows) -> dict[str, str]:
    """Mint the copied tree under a probed-empty destination; answers each fresh id by the id of its source row.

    Every row is fresh: new ULIDs at version 1, ownership follows the
    writer, the everyone level is the destination's (*postures*), and
    neither ``external_id`` nor any edge row is copied. A
    rival child committed under the destination mid-window merges
    rather than refusing: the outcome equals the legal serial history
    copy-then-write, and a copy destroys nothing. Bodies are copied
    after the rows, in bytes-bounded pages, each page's source rows
    guarded on the version the metadata read saw, so the stamped
    ``content_hash``/``size_bytes`` and the copied body cannot straddle
    a rival's commit — a changed version redrives. A unique violation on
    the inserts — a rival write took an address under the destination
    after the occupant probe — redrives the verb: the fresh ladder
    returns the honest per-pair refusal at the address the race
    actually reached.
    """
    session, tables, profile, authority, now = call.session, call.tables, call.profile, call.authority, call.now
    subtree, dest_parent_id, new_paths = plan.subtree, plan.parent_id, plan.new_paths
    entry = tables.entry
    root_id = plan.src_row["entry_id"]
    id_map = {row["entry_id"]: str(ULID()) for row in subtree}
    values = [
        {
            "entry_id": id_map[row["entry_id"]],
            "parent_id": dest_parent_id if row["entry_id"] == root_id else id_map[row["parent_id"]],
            "path": new_paths[row["entry_id"]],
            "name": dest.name if row["entry_id"] == root_id else row["name"],
            "kind": row["kind"],
            "version": 1,
            "body_version": 1 if row["kind"] != "directory" else None,
            **{name: row[name] for name in _COPIED_COLUMNS},
            # A copied content row's grams are not in the epoch under its new
            # identity, so a copy starts life as a creation does.
            "encoded": encoded_at_creation(row["kind"]),
            "ext": dest.ext if row["entry_id"] == root_id else row["ext"],
            "size_bytes": row["size_bytes"],
            "owner_id": owner_for(authority),
            "everyone_level": label_of(postures, new_paths[row["entry_id"]]),
            "created_at": now,
            "updated_at": now,
        }
        for row in subtree
    ]
    for chunk in chunked(values, rows_per_statement(call.parameter_budget, values)):
        try:
            async with session.begin_nested():
                await bulk_insert(session, entry, list(chunk))
        except IntegrityError as exc:
            raise StaleSnapshot("a rival write took an address under the destination mid-copy") from exc
    copied = [(id_map[row["entry_id"]], new_paths[row["entry_id"]]) for row in subtree]
    await insert_postings(session, tables.segments, copied)
    # Fresh ids get fresh fs mirror rows; authored edges are never copied.
    mirror = [
        (dest_parent_id if row["entry_id"] == root_id else id_map[row["parent_id"]], id_map[row["entry_id"]])
        for row in subtree
    ]
    await insert_fs_rows(session, tables.edges, mirror)
    exts = {row["entry_id"]: dest.ext if row["entry_id"] == root_id else row["ext"] for row in subtree}
    text_lines, body_hashes = await _copy_bodies(
        session, tables, profile, call.membership_budget, subtree, id_map, exts, now
    )
    await mint_copied_versions(
        session,
        tables,
        subtree,
        id_map,
        authority=authority,
        now=now,
        text_lines=text_lines,
        body_hashes=body_hashes,
    )
    await bump(session, entry, dest_parent_id)
    return id_map


async def _copy_bodies(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    subtree: list[RowMapping],
    id_map: dict[str, str],
    exts: Mapping[str, str | None],
    now: datetime,
) -> tuple[dict[str, int], dict[str, str]]:
    """Copy the subtree's bodies under the fresh ids, one bytes-bounded page in flight at a time.

    The content-bearing rows are cut by their recorded sizes under the
    blob page; each cut's bodies are read with the row's current
    version and hash and refused as stale when either differs from the
    metadata read — a rival wrote the source between the two reads, and
    the copy redrives whole rather than stamping a torn pair. Each cut
    ends with its texts' fresh rows, whose values are derived here
    because the texts are read here; *exts* is each copy's extension, by
    its source's id. A copy of more than one page holds more bytes than
    any call may have words counted for, so only a single page is judged.
    """
    entry, content, blobs = tables.entry, tables.content, tables.blobs
    bearing = [row for row in subtree if row["kind"] != "directory"]
    observed = {row["entry_id"]: (row["version"], row["content_hash"]) for row in bearing}
    joined = tables.bodies_joined(content=True, data=True)
    content_col = raw_content(content.c.content, profile)
    text_lines: dict[str, int] = {}
    body_hashes: dict[str, str] = {}
    cuts = list(byte_chunked(bearing, lambda row: cast("int", row["size_bytes"]), BLOB_PAGE_BYTES))
    for cut in cuts:
        texts: list[dict[str, object]] = []
        binaries: list[dict[str, object]] = []
        held: dict[str, FreshText | None] = {}
        for ids in chunked([row["entry_id"] for row in cut], membership_budget):
            stmt = (
                select(
                    entry.c.entry_id,
                    entry.c.version,
                    entry.c.content_hash,
                    entry.c.render_generation,
                    content_col,
                    blobs.c.data,
                )
                .select_from(joined)
                .where(membership(entry.c.entry_id, ids, profile))
            )
            for row in await session.execute(stmt):
                if (row.version, row.content_hash) != observed[row.entry_id]:
                    raise StaleSnapshot(f"a rival write changed {row.entry_id} under the copy")
                dest_id = id_map[row.entry_id]
                if row.content is not None:
                    texts.append({"entry_id": dest_id, "created_at": now, "content": row.content})
                    if row.content_hash is not None:
                        named = (row.content_hash, row.render_generation, exts[row.entry_id])
                        held[dest_id] = FreshText(*named, row.content)
                    if row.data is None:
                        text_lines[dest_id] = diff_line_count(row.content)
                        if row.content_hash is None:
                            body_hashes[dest_id] = content_digest(row.content)
                if row.data is not None:
                    binaries.append({"entry_id": dest_id, "created_at": now, "data": row.data})
                    if row.content_hash is None:
                        body_hashes[dest_id] = content_digest(row.data)
        if texts and profile.content_bytes:
            raw_insert = insert(content).values(
                entry_id=bindparam("entry_id"),
                created_at=bindparam("created_at"),
                content=raw_text_bind(),
            )
            for chunk in chunked(texts, membership_budget):
                await session.execute(raw_insert, list(chunk))
        else:
            await bulk_insert(session, content, texts)
        await bulk_insert(session, blobs, binaries)
        whole = len(cuts) == 1
        await store_fresh(session, tables, profile, membership_budget, held, minted=frozenset(held), words=whole)
    return text_lines, body_hashes


async def _read_guarded_body(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    entry_id: str,
    expected_version: int,
    expected_hash: str | None,
    *,
    miss: str,
) -> tuple[str | bytes | None, bytes | None]:
    """Read one file's body rows guarded against its observed ``(version, content_hash)``."""
    entry, content, blobs = tables.entry, tables.content, tables.blobs
    content_col = raw_content(content.c.content, profile)
    stmt = (
        select(entry.c.version, entry.c.content_hash, content_col, blobs.c.data)
        .select_from(tables.bodies_joined(content=True, data=True))
        .where(entry.c.entry_id == entry_id, tombstone_side(entry, trashed=False))
    )
    row = (await session.execute(stmt)).first()
    if row is None or (row.version, row.content_hash) != (expected_version, expected_hash):
        raise StaleSnapshot(miss)
    return row.content, row.data


async def _execute_replace_copy(
    call: _Transfer, plan: _ReplacingCopyPlan, dest: Path
) -> tuple[Literal["updated", "unchanged"], list[ResultError]] | ResultError:
    """Update the plan's occupant in place with its source's material and body, keeping identity and history."""
    session, tables, profile, now = call.session, call.tables, call.profile, call.now
    src_full, occupant = plan.src_full, plan.occupant
    entry, content, blobs = tables.entry, tables.content, tables.blobs
    src_id: str = src_full["entry_id"]
    occ_id: str = occupant["entry_id"]
    src_content, src_data = await _read_guarded_body(
        session,
        tables,
        profile,
        src_id,
        src_full["version"],
        src_full["content_hash"],
        miss=f"a rival write changed {src_id} under the replacing copy",
    )
    src_raw: str | bytes | None = src_data if src_full["source"] == "bytes" else src_content
    occ_body: tuple[str | bytes | None, bytes | None] | None = None
    if (
        occupant["content_hash"] is not None
        and occupant["content_hash"] == src_full["content_hash"]
        and occupant["source"] == src_full["source"]
        and occupant["mime_type"] == src_full["mime_type"]
    ):
        occ_content, occ_data = await _read_guarded_body(
            session,
            tables,
            profile,
            occ_id,
            occupant["version"],
            occupant["content_hash"],
            miss=f"a rival write changed {occ_id} under the replacing copy",
        )
        occ_body = (occ_content, occ_data)
        occ_raw: str | bytes | None = occ_data if occupant["source"] == "bytes" else occ_content
        if (
            occ_raw is not None
            and src_raw is not None
            and await digest_raw(occ_raw) == occupant["content_hash"]
            and occ_raw == src_raw
        ):
            return "unchanged", []
    same_body = (
        occupant["content_hash"] is not None
        and occupant["content_hash"] == src_full["content_hash"]
        and occupant["source"] == src_full["source"]
        and occupant["body_version"] is not None
    )
    stmt = (
        update(entry)
        .where(
            entry.c.entry_id == occ_id,
            entry.c.version == occupant["version"],
            tombstone_side(entry, trashed=False),
        )
        .values(
            **{name: src_full[name] for name in _REPLACED_COPY_COLUMNS},
            size_bytes=src_full["size_bytes"],
            chunked=False,
            encoded=encoded_at_creation("file"),
            indexable=False,
            indexed_epoch=None,
            chunk_source_hash=None,
            chunk_generation=None,
            link_source_hash=None,
            link_generation=None,
            version=entry.c.version + 1,
            body_version=occupant["body_version"] if same_body else entry.c.version + 1,
            updated_at=now,
        )
    )
    if refused := await claim(
        session, profile, stmt, entry.c.entry_id, miss="a rival write moved the destination mid-copy"
    ):
        return refused
    minted, pair_warnings = await mint_replaced_copy_version(
        session,
        tables,
        profile,
        call.membership_budget,
        dest=str(dest),
        occupant=occupant,
        src_full=src_full,
        src_raw=src_raw,
        occ_body=occ_body,
        authority=call.authority,
        now=now,
        mint=call.mint,
    )
    if same_body and minted:
        await session.execute(
            update(entry).where(entry.c.entry_id == occ_id).values(body_version=occupant["version"] + 1)
        )
    await session.execute(delete(content).where(content.c.entry_id == occ_id))
    await session.execute(delete(blobs).where(blobs.c.entry_id == occ_id))
    if src_content is not None:
        if profile.content_bytes:
            raw_insert = insert(content).values(
                entry_id=bindparam("entry_id"),
                created_at=bindparam("created_at"),
                content=raw_text_bind(),
            )
            await session.execute(raw_insert, [{"entry_id": occ_id, "created_at": now, "content": src_content}])
        else:
            await bulk_insert(session, content, [{"entry_id": occ_id, "created_at": now, "content": src_content}])
    if src_data is not None:
        await bulk_insert(session, blobs, [{"entry_id": occ_id, "created_at": now, "data": src_data}])
    copied: FreshText | None = None
    if src_content is not None and src_full["content_hash"] is not None:
        copied = FreshText(src_full["content_hash"], src_full["render_generation"], dest.ext, src_content)
    await store_fresh(session, tables, profile, call.membership_budget, {occ_id: copied})
    return "updated", pair_warnings
