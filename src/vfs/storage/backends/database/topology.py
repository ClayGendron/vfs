"""Topology-family statement builders for ``DatabaseStorage`` — move, copy.

Topology verbs rewrite the namespace's shape — parent pointers, path
caches, and the segment postings that mirror the path column inside the
same transaction. Each is a serialized verb (``serialized.py``): its
first statement takes the per-mount serialization point, its claims are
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
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, Literal, cast

from sqlalchemy import LargeBinary, Text, bindparam, delete, insert, select, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from vfs.authority import owner_for
from vfs.batching import byte_chunked
from vfs.models import Change, content_digest, encoded_at_creation
from vfs.models.rows import vid_at
from vfs.models.versioning import diff_line_count
from vfs.ops import VERB_RUNGS
from vfs.paths import MAX_PATH_LENGTH, ROOT, Path, byte_length
from vfs.results import ErrorKind, ResultError, Rows, already_exists, classified, refused, stale_vid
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
from vfs.storage.backends.database.dialects import BLOB_PAGE_BYTES, StaleSnapshot, chunked, rows_per_statement
from vfs.storage.backends.database.edges import insert_fs_rows, repoint_fs_row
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
from vfs.storage.backends.database.staging import occupant_exists, occupant_record, required_refusal
from vfs.storage.backends.database.trash import tombstone_roots
from vfs.storage.backends.database.versions import digest_raw, mint_copied_versions, mint_replaced_copy_version
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence
    from typing import Any

    from sqlalchemy import Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models.rows import VFSTables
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
)

_PATH_BUDGET: Final = f"the path would exceed {MAX_PATH_LENGTH} bytes"
_MUTATED_SOURCE_VID: Final = "if_vids names a source that an earlier pair in this call already moved or wrote"
_MUTATED_DEST_VID: Final = "if_dest_vids names a destination that an earlier pair in this call already moved or wrote"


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
    now = datetime.now(UTC)
    # The ids this call's earlier pairs minted, moved, or self-touched; mutated_own excludes unchanged self-transfers.
    own: set[str] = set()
    mutated_own: set[str] = set()
    prior_dests: set[Path] = set()
    reported_stale_src: set[Path] = set()
    source_misses: dict[int, Path] = {}
    needs = VERB_RUNGS[op]
    assert needs.create is not None
    src_required = if_vids or {}
    dest_required = if_dest_vids or {}
    pending: list[PendingRow] = []
    errors: list[ResultError] = []
    warnings: list[ResultError] = []
    for pair in operations:
        src, dest = pair.src, pair.dest
        if src != ROOT and (move_srcs[src] > 1 or _covering_ancestor(src, move_srcs) is not None):
            overlap = _overlap_error(src, move_srcs, committed_kinds)
            errors.extend(await hinted(session, entry, [overlap], profile, membership_budget))
            continue
        src_row = await point_row(session, entry, str(src), _SOURCE_COLUMNS)
        if src_row is None:
            miss = (await classify_misses(session, entry, [src], profile, membership_budget))[0]
            if (
                op == "move"
                and miss.kind == ErrorKind.not_found
                and miss.path == str(src)
                and (miss.data or {}).get("vfs.target") is None
                and dest != ROOT
                and dest != src
                and src not in prior_dests
            ):
                source_misses[len(errors)] = dest
            errors.append(miss)
            continue
        if src == ROOT or dest == ROOT:
            detail = f"{op}: the root directory may be neither source nor destination"
            errors.append(classified(ErrorKind.invalid, src, target=dest, detail=detail))
            continue
        admit(judging(session, needs.primary if op == "move" else needs.passing or needs.primary), [src_row])
        if (src_req := src_required.get(src)) is not None:
            if src_row["entry_id"] in mutated_own:
                errors.append(classified(ErrorKind.invalid, src, detail=_MUTATED_SOURCE_VID))
                continue
            if (stale := required_refusal(mint, src, src_row, src_req)) is not None:
                if src not in reported_stale_src:
                    reported_stale_src.add(src)
                    errors.append(stale)
                continue
        if dest == src:
            if replace:
                assert needs.replaced is not None
                admit(judging(session, needs.replaced if src_row["kind"] == "file" else needs.create), [src_row])
                if (dest_req := dest_required.get(dest)) is not None:
                    if src_row["entry_id"] in mutated_own:
                        errors.append(classified(ErrorKind.invalid, dest, detail=_MUTATED_DEST_VID))
                        continue
                    if (dest_err := _dest_req_refusal(dest, src_row, dest_req, mint, session)) is not None:
                        errors.append(dest_err)
                        continue
            # POSIX rename-to-self: a successful no-op, never a refusal.
            own.add(src_row["entry_id"])
            prior_dests.add(dest)
            pending.append(_pending(dest, "unchanged", src_row, src_row["version"], src_row["entry_id"]))
            continue
        parent_id = await dest_parent_id(session, entry, dest, profile, membership_budget)
        if isinstance(parent_id, ResultError):
            errors.append(parent_id)
            continue
        occupant = await point_row(session, entry, str(dest), _OCCUPANT_COLUMNS if replace else OCCUPANT_COLUMNS)
        dest_req = dest_required.get(dest) if replace else None
        if occupant is not None:
            if not replace or src_row["kind"] != "file" or occupant["kind"] != "file":
                if occupant["entry_id"] in own:
                    errors.append(already_exists(dest, target=src))
                else:
                    errors.append(occupant_exists(dest, occupant, mint, judging(session, "read"), target=src))
                continue
            listing = judging(session, "list")
            if listing is not None and not listing.admits(str(dest), occupant["owner_id"], occupant["everyone_level"]):
                errors.append(already_exists(dest, target=src))
                continue
            if occupant["entry_id"] in own:
                detail = "the destination holds a file this call already moved or made there"
                errors.append(classified(ErrorKind.invalid, dest, target=src, detail=detail))
                continue
            assert needs.replaced is not None
            admit(judging(session, needs.replaced), [occupant])
            if dest_req is not None and (dest_err := _dest_req_refusal(dest, occupant, dest_req, mint, session)):
                errors.append(dest_err)
                continue
            if op == "copy":
                subtree = await _fetch_subtree(session, tables, profile, str(src))
                admit(judging(session, needs.passing or needs.primary), subtree)
                src_full = next(row for row in subtree if row["path"] == str(src))
                await seam("transfer:post-collect")
                replaced = await _execute_replace_copy(
                    session,
                    tables,
                    profile,
                    membership_budget,
                    src_full=src_full,
                    occupant=occupant,
                    dest=dest,
                    authority=authority,
                    now=now,
                    mint=mint,
                )
                if isinstance(replaced, ResultError):
                    errors.append(replaced)
                    continue
                status, pair_warnings = replaced
                own.add(occupant["entry_id"])
                if status != "unchanged":
                    mutated_own.add(occupant["entry_id"])
                prior_dests.add(dest)
                warnings.extend(pair_warnings)
                version = occupant["version"] if status == "unchanged" else occupant["version"] + 1
                carried = occupant if status == "unchanged" else src_full
                pending.append(_pending(dest, status, carried, version, occupant["entry_id"]))
                continue
        else:
            if dest_req is not None and dest_req != ABSENT:
                miss = classified(ErrorKind.not_found, dest)
                attempt: Attempt | None = session.info.get(ATTEMPT_KEY)
                if attempt is not None and not attempt.gate.whole:
                    errors.extend(await attempt.gate.view.hint(session, [miss]))
                else:
                    errors.extend(await hinted(session, entry, [miss], profile, membership_budget))
                continue
            if dest.startswith(src + "/"):
                errors.append(
                    classified(ErrorKind.invalid, src, target=dest, detail=f"{op} of a directory into itself")
                )
                continue
            subtree = await _fetch_subtree(session, tables, profile, str(src))
            if op == "copy":
                admit(judging(session, needs.passing or needs.primary), subtree)
            new_paths = {row["entry_id"]: str(dest) + row["path"][len(str(src)) :] for row in subtree}
            if any(byte_length(path) > MAX_PATH_LENGTH for path in new_paths.values()):
                errors.append(classified(ErrorKind.unaddressable, dest, target=src, detail=_PATH_BUDGET))
                continue
        # The reverse-ordering window: subtree collected, claim not yet
        # taken — a rival committing here must flip the claim's guard.
        await seam("transfer:post-collect")
        postures = await destination_postures(session, tables, profile, membership_budget, str(dest))
        if op == "move":
            if occupant is not None and (
                error := await tombstone_roots(
                    session, entry, profile, parameter_budget, membership_budget, [occupant], now
                )
            ):
                errors.append(error)
                continue
            error = await _execute_move(
                session,
                tables,
                profile,
                parameter_budget,
                membership_budget,
                src_row,
                dest,
                parent_id,
                postures,
                now,
                op=op,
                own=own,
                mutated_own=mutated_own,
            )
            if error is not None:
                errors.append(error)
                continue
            own.add(src_row["entry_id"])
            mutated_own.add(src_row["entry_id"])
            prior_dests.add(dest)
            version, landed, carried = src_row["version"] + 1, src_row["entry_id"], src_row
        else:
            created = [(new_paths[row["entry_id"]], row["entry_id"]) for row in subtree]
            if refusal := await admit_created(
                session, tables, profile, membership_budget, needs.create, postures, created, own
            ):
                errors.append(refusal)
                continue
            landed = await _execute_copy(
                session,
                tables,
                profile,
                parameter_budget,
                membership_budget,
                subtree=subtree,
                src_row=src_row,
                dest=dest,
                dest_parent_id=parent_id,
                new_paths=new_paths,
                postures=postures,
                authority=authority,
                now=now,
                own=own,
                mutated_own=mutated_own,
            )
            prior_dests.add(dest)
            # The fallback only: a copy's destination is always re-read, so its row reports the hash the copy inserted.
            version, carried = 1, next(row for row in subtree if row["path"] == str(src))
        pending.append(_pending(dest, "created", carried, version, landed))
    if errors:
        if op == "move":
            errors = await _enrich_move_misses(
                session,
                entry,
                profile,
                membership_budget,
                operations,
                errors,
                mint,
                source_misses=source_misses,
                own=own,
            )
        return refused(op, *errors)
    finals = await final_rows(session, entry, profile, membership_budget, [str(p.path) for p in pending])
    rows = [observe_final(p, finals.get(str(p.path)), mint, hashed=True) for p in pending]
    return Rows[Change](ops=(op,), rows=rows, errors=warnings)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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
        if e.kind != ErrorKind.exists and isinstance(target := (e.data or {}).get("vfs.target"), str)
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
            if (error.data or {}).get("vfs.target") is not None:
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
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    src_row: RowMapping,
    dest: Path,
    dest_parent_id: str,
    postures: PostureRows,
    now: datetime,
    *,
    op: str,
    own: set[str],
    mutated_own: set[str],
) -> ResultError | None:
    """Reparent the root, rewrite descendants, bump both parents.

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
            version=entry.c.version + 1,
            updated_at=now,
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
    await move_postings(session, tables.segments, profile, membership_budget, root_move)
    old, new = src_row["path"], str(dest)
    if refused := await _rewrite_descendants(
        session, tables, profile, membership_budget, old, new, postures, own, mutated_own
    ):
        return refused
    # A create that held a moved row's lock committed rows the rewrite never saw; the move redrives to carry them.
    if src_row["kind"] == "directory":
        await left_nothing_live(session, entry, profile, parameter_budget, [old], f"{op}'s rewrite")
    await bump(session, entry, src_row["parent_id"])
    # Both parents bump even when identical — two increments, per the
    # conformance contract.
    await bump(session, entry, dest_parent_id)
    return None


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
    statement as its path.
    """
    if not rows:
        return
    stmt = (
        update(entry)
        .where(entry.c.entry_id == bindparam("b_id"))
        .values(path=bindparam("b_path"), everyone_level=bindparam("b_level"))
    )
    params = [
        {"b_id": row["b_id"], "b_path": row["b_path"], "b_level": label_of(postures, row["b_path"])} for row in rows
    ]
    await session.execute(stmt, params)


async def _rewrite_descendants(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    old_prefix: str,
    new_prefix: str,
    postures: PostureRows,
    own: set[str],
    mutated_own: set[str],
) -> ResultError | None:
    """Recompute descendant path caches under the moved prefix, collected live.

    Runs after the root claim, so a child committed inside the pre-claim
    window is carried. A late arrival whose rewritten path overflows the
    byte budget raises :class:`StaleSnapshot` instead of storing it —
    the redriven ladder then refuses the whole target honestly. The
    segment postings ride the same rewrite list, so they mirror the
    rewritten path caches inside this same transaction; the labels ride
    it too, from *postures*, the destination's posture. Every collected
    row is judged at the move's rung and every new path as a creation
    before any is rewritten; the ids it moves join *own* and *mutated_own*.
    """
    rewrites = await _descendant_rewrites(session, tables.entry, profile, old_prefix, new_prefix)
    if any(byte_length(r["b_path"]) > MAX_PATH_LENGTH for r in rewrites):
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
    moved_ids = [row["b_id"] for row in rewrites]
    own.update(moved_ids)
    mutated_own.update(moved_ids)
    return None


async def _execute_copy(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    subtree: list[RowMapping],
    src_row: RowMapping,
    dest: Path,
    dest_parent_id: str,
    new_paths: dict[str, str],
    postures: PostureRows,
    authority: Authority | None,
    now: datetime,
    own: set[str],
    mutated_own: set[str],
) -> str:
    """Mint the copied tree under a probed-empty destination, joining *own* and *mutated_own*, and return its root id.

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
    entry = tables.entry
    root_id = src_row["entry_id"]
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
    for chunk in chunked(values, rows_per_statement(parameter_budget, values)):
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
    text_lines, body_hashes = await _copy_bodies(session, tables, profile, membership_budget, subtree, id_map, now)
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
    own.update(id_map.values())
    mutated_own.update(id_map.values())
    return id_map[root_id]


async def _copy_bodies(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    subtree: list[RowMapping],
    id_map: dict[str, str],
    now: datetime,
) -> tuple[dict[str, int], dict[str, str]]:
    """Copy the subtree's bodies under the fresh ids, one bytes-bounded page in flight at a time.

    The content-bearing rows are cut by their recorded sizes under the
    blob page; each cut's bodies are read with the row's current
    version and hash and refused as stale when either differs from the
    metadata read — a rival wrote the source between the two reads, and
    the copy redrives whole rather than stamping a torn pair.
    """
    entry, content, blobs = tables.entry, tables.content, tables.blobs
    bearing = [row for row in subtree if row["kind"] != "directory"]
    observed = {row["entry_id"]: (row["version"], row["content_hash"]) for row in bearing}
    joined = tables.bodies_joined(content=True, data=True)
    content_col = (
        sql_cast(content.c.content, LargeBinary).label("content") if profile.content_bytes else content.c.content
    )
    text_lines: dict[str, int] = {}
    body_hashes: dict[str, str] = {}
    for cut in byte_chunked(bearing, lambda row: cast("int", row["size_bytes"]), BLOB_PAGE_BYTES):
        texts: list[dict[str, object]] = []
        binaries: list[dict[str, object]] = []
        for ids in chunked([row["entry_id"] for row in cut], membership_budget):
            stmt = (
                select(entry.c.entry_id, entry.c.version, entry.c.content_hash, content_col, blobs.c.data)
                .select_from(joined)
                .where(membership(entry.c.entry_id, ids, profile))
            )
            for row in await session.execute(stmt):
                if (row.version, row.content_hash) != observed[row.entry_id]:
                    raise StaleSnapshot(f"a rival write changed {row.entry_id} under the copy")
                dest_id = id_map[row.entry_id]
                if row.content is not None:
                    texts.append({"entry_id": dest_id, "created_at": now, "content": row.content})
                    if row.data is None:
                        if isinstance(row.content, bytes):
                            raw_bytes = row.content
                            text_lines[dest_id] = (
                                0 if not raw_bytes else raw_bytes.count(b"\n") + (0 if raw_bytes.endswith(b"\n") else 1)
                            )
                        else:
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
                content=sql_cast(bindparam("content", type_=LargeBinary()), Text),
            )
            for chunk in chunked(texts, membership_budget):
                await session.execute(raw_insert, list(chunk))
        else:
            await bulk_insert(session, content, texts)
        await bulk_insert(session, blobs, binaries)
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
    content_col = (
        sql_cast(content.c.content, LargeBinary).label("content") if profile.content_bytes else content.c.content
    )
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
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    src_full: RowMapping,
    occupant: RowMapping,
    dest: Path,
    authority: Authority | None,
    now: datetime,
    mint: VidMint,
) -> tuple[Literal["updated", "unchanged"], list[ResultError]] | ResultError:
    """Update *occupant* in place with *src_full*'s material and body, preserving identity and archiving history."""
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
        membership_budget,
        dest=str(dest),
        occupant=occupant,
        src_full=src_full,
        src_raw=src_raw,
        occ_body=occ_body,
        authority=authority,
        now=now,
        mint=mint,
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
                content=sql_cast(bindparam("content", type_=LargeBinary()), Text),
            )
            await session.execute(raw_insert, [{"entry_id": occ_id, "created_at": now, "content": src_content}])
        else:
            await bulk_insert(session, content, [{"entry_id": occ_id, "created_at": now, "content": src_content}])
    if src_data is not None:
        await bulk_insert(session, blobs, [{"entry_id": occ_id, "created_at": now, "data": src_data}])
    return "updated", pair_warnings
