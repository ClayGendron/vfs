"""Write-family statement builders for ``DatabaseStorage`` — write, edit, mkdir.

Plan-then-execute — stage against a copy, commit only a clean plan:
one ``path IN`` select fetches committed state for the batch's targets
and ancestors, a pure staging pass replays the POSIX parent/site gates
against committed-plus-staged state and accumulates classified per-entry
errors, and only an error-free plan executes — a failed batch runs no
mutation statement at all. The staging half lives in ``staging.py``
(``WritePlan`` and ``StagedEntry``); this module owns the read that seeds
it and the execution that drains it. Execution is a handful of bulk Core
statements in pinned order: entry inserts layered parents-before-children
(chunked by the dialect's parameter budget), guarded material updates
attributed from their own statements, content delete-then-insert, and
guarded parent bumps — every bump proves its parent still lives at the
planned address, so a create under a concurrently relocated or destroyed
directory aborts whole and redrives instead of committing a torn path
cache. A Postgres file write runs at READ COMMITTED: a create waits for
a sibling's bump of their parent and re-checks the guard on its row.
Every function takes the op's live ``AsyncSession`` and never begins or
commits — the protocol method in ``backend.py`` owns its transaction.

A deleted row stays at its path and holds no name. The snapshot reads
the live side alone, so a name that holds only deleted rows is free to
the plan (``staging.py``): a write there makes a new row, and no write
brings a deleted row back. A refusal that blames a path holding no live
row asks the deleted side for the trashed hint. Every parent bump also
proves its parent is live: a parent deleted mid-window misses the guard
and the batch redrives into an honest refusal.

Concurrent create arbitration follows the dialect's declared mode:
``upsert`` rides ``ON CONFLICT`` on the ``(parent_id, name_generation,
name)`` key, where a new row's generation is 0, so it meets a live rival alone;
``catch_retry`` inserts each chunk under its own savepoint and re-runs
only a conflicted chunk row-by-row. Versions are per-entry monotone values —
creation mints 1, every material write adds exactly one, and a parent
bump adds one, all against the row's own current value. There is no
per-mount counter, and no two entries' versions are comparable.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

from sqlalchemy import (
    Boolean,
    DateTime,
    Integer,
    bindparam,
    column,
    delete,
    func,
    insert,
    select,
    update,
    values,
)
from sqlalchemy import cast as sql_cast
from sqlalchemy.exc import IntegrityError

from vfs.authority import owner_for
from vfs.batching import byte_chunked
from vfs.models import (
    CONTENT_KINDS,
    BodyMetrics,
    Change,
    Entry,
    encoded_at_creation,
    measure_body,
)
from vfs.models.fresh import FreshText
from vfs.models.rows import ULIDKey, vid_at
from vfs.offload import offloaded_per_call
from vfs.results import ErrorKind, ResultError, Rows, classified, refused, stale_vid, wrong_kind
from vfs.storage.backends.database.authorized import admit, admit_staged, admit_targets, judging
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.descent import (
    hinted,
    miss_errors,
    rows_by_path,
    targets_with_ancestors,
    tombstone_side,
)
from vfs.storage.backends.database.dialects import (
    BLOB_PAGE_BYTES,
    StaleSnapshot,
    chunked,
    raw_content,
    rows_per_statement,
    statement_budget,
    supports_values_update,
    upsert_constructor,
)
from vfs.storage.backends.database.edges import insert_fs_rows
from vfs.storage.backends.database.fresh import store_fresh
from vfs.storage.backends.database.labels import labels_for
from vfs.storage.backends.database.membership import locked_lookup, membership
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.segments import insert_postings
from vfs.storage.backends.database.serialized import observe_settled, observe_staged
from vfs.storage.backends.database.session_changes import ChangeNote, notes_of
from vfs.storage.backends.database.staging import (
    RIVAL_COLUMNS,
    StagedEntry,
    WritePlan,
    occupant_exists,
    required_refusal,
)
from vfs.storage.backends.database.versions import mint_versions
from vfs.storage.backends.database.write_checks import (
    VerifiedBase,
    append_base_healthy,
    append_source_change_refusal,
    prove_unchanged,
    stage_edits,
    verify_append_base,
)
from vfs.storage.editing import appended
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from concurrent.futures import Executor

    from sqlalchemy import Column, ColumnElement, FromClause, Select, Table, Update
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models.rows import VFSTables
    from vfs.ops import Rung
    from vfs.paths import Path
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.fresh import Derived
    from vfs.storage.backends.database.integrity import BodyCheck
    from vfs.storage.replace import EditOperation
    from vfs.vid import Vid, VidMint, VidOrAbsent

# The refusal of a content-kind write that carries no body to measure.
BODILESS_DETAIL: Final = "a file write needs a body: content or data"

# Columns an overwrite clobbers when arbitration lands on a live rival's row: identity stays, version
# increments SQL-side, material state is ours.
_CLOBBER_COLUMNS: Final[tuple[str, ...]] = (
    "kind",
    "content_hash",
    "mime_type",
    "ext",
    "lines",
    "size_bytes",
    "chunked",
    "encoded",
    "indexable",
    "source",
    "render_status",
    "render_source_hash",
    "render_generation",
    "render_detail",
    "render_units",
    "media_width",
    "media_height",
    "updated_at",
)


# ---------------------------------------------------------------------------
# Write-family builders
# ---------------------------------------------------------------------------


def bodiless_refusals(entries: Sequence[Entry]) -> list[ResultError]:
    """Return an invalid refusal for every file entry in *entries* that carries no body."""
    return [
        classified(ErrorKind.invalid, entry.path, detail=BODILESS_DETAIL)
        for entry in entries
        if entry.kind in CONTENT_KINDS and _body(entry) is None
    ]


async def measured_entries(entries: list[Entry], executor: Executor) -> tuple[list[Entry], list[ResultError]]:
    """*entries* with each body's hash, size and lines measured here, and every bodiless file's refusal.

    The body is ``data`` when present, else ``content``; a bytes entry
    with no ``data`` is bodiless, since a bytes row's text is a rendering
    only storage makes. Whatever metrics an entry carries are replaced.
    Each entry is copied before any body is read, so a body the caller
    changes while the hop runs is never stored under another's hash.
    The loop measures at most ``MEASURE_OFFLOAD_BYTES`` per call: below
    that total every body is hashed inline, at or above it every body of
    the call is hashed in one offloaded hop.
    """
    snapshots = [entry.model_copy() for entry in entries]
    if refusals := bodiless_refusals(snapshots):
        return [], refusals
    bodies = [(index, body) for index, entry in enumerate(snapshots) if (body := _body(entry)) is not None]
    metrics = await offloaded_per_call(executor, [body for _, body in bodies], measure_body, size=len)
    for (index, _), found in zip(bodies, metrics, strict=True):
        snap = snapshots[index]
        snap.__dict__["content_hash"] = found.content_hash
        snap.__dict__["size_bytes"] = found.size_bytes
        snap.__dict__["lines"] = found.lines
        snap.__pydantic_fields_set__.update(("content_hash", "size_bytes", "lines"))
    return snapshots, []


async def write_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    entries: list[Entry],
    overwrite: bool,
    parents: bool,
    authority: Authority | None,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
    derived: Derived | None = None,
) -> Rows[Change]:
    """Adjudicate and apply a batch of entry writes as a set.

    One snapshot read seeds the plan, then every entry runs the gate
    ladder — key-byte budget, POSIX parent rule, site check — against
    committed-plus-staged state, so entries may rely on parents minted
    earlier in the same batch. Directories route through ``put_dir``
    (an existing directory is "unchanged", or ``exists`` when
    ``overwrite`` is false; a file at the site is ``wrong_kind``);
    files route through ``put_file`` (an occupied site is ``exists``
    when ``overwrite`` is false, whatever its kind; otherwise a
    directory at the site is ``wrong_kind``).
    A file that already holds its entry's body is "unchanged" and is
    not written. Any error fails the whole batch before a statement runs. Its
    entries are already measured by :func:`measured_entries`; it stores
    the metrics it is handed.

    *if_vids* maps a file's path to the vid its caller requires there,
    or to the mark ``ABSENT``. A file with another vid is ``conflict``,
    judged from the snapshot at no statement; a marked file only
    creates; and a path with no key is replaced as a plain write
    replaces it.

    *derived* holds what the entries' texts give their fresh rows, made
    before the transaction opened; a text it does not cover is derived
    where it is stored.
    """
    committed = await _fetch_committed(session, tables, profile, membership_budget, {entry.path for entry in entries})
    plan = WritePlan(
        committed, authority=authority, budget=profile.key_byte_budget, mint=mint, read_rights=judging(session, "read")
    )
    expected = if_vids or {}
    for entry in entries:
        if entry.kind == "directory":
            status = plan.put_dir(entry.path, parents=parents, exclusive=not overwrite)
        else:
            status = plan.put_file(
                entry.path,
                kind=entry.kind,
                content=entry.content,
                content_hash=entry.content_hash,
                size_bytes=entry.size_bytes,
                lines=entry.lines,
                mime_type=entry.mime_type,
                overwrite=overwrite,
                parents=parents,
                owner_id=entry.owner_id,
                data=entry.data,
                source=entry.source,
                expected=expected.get(entry.path),
                executable=entry.executable,
            )
        if status is not None:
            plan.pending.append((entry.path, status))
    return await _finish(
        session,
        tables,
        profile,
        parameter_budget,
        membership_budget,
        plan,
        op="write",
        overwrite=overwrite,
        derived=derived,
    )


async def mkdir_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    path: Path,
    parents: bool,
    exist_ok: bool,
    authority: Authority | None,
    mint: VidMint,
) -> Rows[Change]:
    """Create one directory with POSIX mkdir semantics.

    An occupied site is ``exists`` whatever its kind — ``ENOTDIR`` is a
    path-prefix error, never the target's — and ``exist_ok`` forgives a
    directory occupant only, matching ``pathlib.Path.mkdir``. The forgiven
    arm still runs ``_finish`` so the change equals a post-commit
    stat. With ``parents``, the minted ancestor chain reports alongside
    the target, shallowest first. A name that holds only deleted rows is
    free: the directory is made beside them.
    """
    committed = await _fetch_committed(session, tables, profile, membership_budget, {path})
    plan = WritePlan(
        committed, authority=authority, budget=profile.key_byte_budget, mint=mint, read_rights=judging(session, "read")
    )
    if not plan.within_namespace(path):
        return refused("mkdir", *plan.errors)
    occupant = plan.kind_of(path)
    if occupant is not None:
        if exist_ok and occupant == "directory":
            plan.pending.append((path, "unchanged"))
            return await _finish(
                session, tables, profile, parameter_budget, membership_budget, plan, op="mkdir", overwrite=False
            )
        return refused("mkdir", plan.occupied(path))
    if not plan.within_budget(path) or not plan.parent_gate(path, parents=parents, target=path):
        errors = await hinted(session, tables.entry, plan.errors, profile, membership_budget)
        return refused("mkdir", *errors)
    minted = plan.mint_chain(path)
    plan.stage_create(path, kind="directory")
    plan.pending.extend((p, "created") for p in (*minted, path))
    return await _finish(
        session, tables, profile, parameter_budget, membership_budget, plan, op="mkdir", overwrite=False
    )


async def edit_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    edits: list[EditOperation],
    targets: Sequence[Path],
    authority: Authority | None,
    executor: Executor,
    if_vids: Mapping[Path, VidOrAbsent] | None = None,
    mint: VidMint,
    check: BodyCheck,
) -> Rows[Change]:
    """Apply the same edit sequence to every target's content after verifying each pre-image.

    A single-target edit locks its live row before reading its body so concurrent edits
    of one file serialize; a multi-target edit takes no lock first.
    """
    if len(targets) == 1:
        await seam("write:before-snapshot")
        await _lock_live_path(session, tables.entry, targets[0], profile)
        live = await _fetch_committed(
            session, tables, profile, membership_budget, set(targets), with_content=True, before_snapshot=False
        )
    else:
        live = await _fetch_committed(session, tables, profile, membership_budget, set(targets), with_content=True)
    admit_targets(session, "edit", live, targets)
    missing = await miss_errors(session, tables.entry, targets, live, profile, membership_budget)
    plan = WritePlan(
        live, authority=authority, budget=profile.key_byte_budget, mint=mint, read_rights=judging(session, "read")
    )
    required = if_vids or {}
    await stage_edits(plan, live, missing, targets, edits, required, executor, check)
    return await _finish(session, tables, profile, parameter_budget, membership_budget, plan, op="edit", overwrite=True)


async def append_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    *,
    entry: Entry,
    expected: VidOrAbsent | None,
    parents: bool,
    authority: Authority | None,
    executor: Executor,
    primary: Rung,
    mint: VidMint,
    check: BodyCheck,
) -> Rows[Change]:
    """Add *entry*'s body to the end of the file at its path, verifying the locked base first.

    An append that would flip another owner's text file into a bytes file requires ``contribute``
    and is refused before verifying or joining the stored body.
    """
    target = entry.path
    body = _body(entry)
    assert body is not None  # measured_entries refused a file with no body
    locked = await _lock_live_path(session, tables.entry, target, profile)
    if locked is not None and locked["kind"] in CONTENT_KINDS and expected != ABSENT:
        admit(judging(session, primary), [locked])
        if (source_refusal := append_source_change_refusal(session, target, locked, body)) is not None:
            return refused("write", source_refusal)
    committed = await _fetch_committed(session, tables, profile, membership_budget, {target}, with_data=True)
    plan = WritePlan(
        committed, authority=authority, budget=profile.key_byte_budget, mint=mint, read_rights=judging(session, "read")
    )
    kind, mime_type = entry.kind, entry.mime_type
    metrics = BodyMetrics(entry.content_hash or "", entry.size_bytes, entry.lines)
    row = committed.get(str(target))
    if locked is None and row is not None:
        raise StaleSnapshot(f"a rival created {target} before append read")
    verified_base: VerifiedBase | None = None
    if row is not None and row["kind"] in CONTENT_KINDS and expected != ABSENT:
        stale = required_refusal(mint, target, row, expected)
        if stale is not None:
            if len(body) > 0 or not await append_base_healthy(row, target, mint, check):
                return refused("write", stale)
            verified_base = VerifiedBase(
                body=(
                    row["data"]
                    if row["source"] == "bytes"
                    else (row["content"].decode() if isinstance(row["content"], bytes) else row["content"])
                ),
                size_bytes=int(row["size_bytes"] or 0),
                lines=0,
            )
        else:
            checked_base = await verify_append_base(row, target, mint, check)
            if isinstance(checked_base, list):
                return refused("write", *checked_base)
            verified_base = checked_base
        body = appended(verified_base.body, body)
        kind, mime_type = row["kind"], row["mime_type"]
        (metrics,) = await offloaded_per_call(executor, [body], measure_body, size=len)
    text = isinstance(body, str)
    status = plan.put_file(
        target,
        kind=kind,
        content=body if text else None,
        content_hash=metrics.content_hash,
        size_bytes=metrics.size_bytes,
        lines=metrics.lines,
        mime_type=mime_type,
        overwrite=True,
        parents=parents,
        owner_id=entry.owner_id,
        data=None if text else body,
        source="text" if text else "bytes",
        expected=expected,
    )
    if status is not None:
        if verified_base is not None and target in plan.staged:
            plan.verify_base(
                target,
                body=verified_base.body,
                size_bytes=verified_base.size_bytes,
                lines=verified_base.lines,
                is_append=True,
            )
        plan.pending.append((target, status))
    result = await _finish(
        session,
        tables,
        profile,
        parameter_budget,
        membership_budget,
        plan,
        op="write",
        overwrite=False,
        primary=primary,
    )
    if any(
        error.kind == ErrorKind.exists or (error.kind == ErrorKind.conflict and error.retryable)
        for error in result.errors
    ):
        raise StaleSnapshot(f"a rival wrote {target} while it was appended to")
    return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _lock_live_path(
    session: AsyncSession, entry: Table, target: Path, profile: DialectProfile
) -> RowMapping | None:
    """Lock the live entry row at *target* before reading its body and return its metadata."""
    cols = (
        entry.c.entry_id,
        entry.c.path,
        entry.c.kind,
        entry.c.source,
        entry.c.owner_id,
        entry.c.everyone_level,
    )
    lock = locked_lookup(entry.c.path, [str(target)], cols, profile)
    return (await session.execute(lock.where(tombstone_side(entry, trashed=False)))).mappings().one_or_none()


async def _fetch_committed(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: set[Path],
    *,
    with_content: bool = False,
    with_data: bool = False,
    before_snapshot: bool = True,
) -> dict[str, RowMapping]:
    """One bounded fetch of the live rows seeds the plan: targets, ancestors, the root.

    *with_content* joins each row's text, and *with_data* its bytes body beside the text.
    """
    if before_snapshot:
        await seam("write:before-snapshot")
    entry = tables.entry
    columns: list[ColumnElement[Any]] = [
        entry.c.entry_id,
        entry.c.path,
        entry.c.kind,
        entry.c.version,
        entry.c.body_version,
        entry.c.ext,
        entry.c.mime_type,
        entry.c.owner_id,
        entry.c.everyone_level,
        entry.c.source,
        entry.c.size_bytes,
        entry.c.content_hash,
        entry.c.executable,
    ]
    source: FromClause | None = None
    content_col = raw_content(tables.content.c.content, profile)
    if with_data:
        columns += [content_col, tables.blobs.c.data]
        source = tables.bodies_joined(content=True, data=True)
    elif with_content:
        columns.append(content_col)
        source = tables.content_joined()
    paths = targets_with_ancestors(targets)
    return await rows_by_path(session, entry, paths, columns, profile, membership_budget, side="live", source=source)


async def _finish(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    plan: WritePlan,
    *,
    op: Literal["write", "edit", "mkdir"],
    overwrite: bool,
    primary: Rung | None = None,
    derived: Derived | None = None,
) -> Rows[Change]:
    """Execute an error-free plan and assemble the batch's rows.

    *primary* is the rung a staged update is judged at, where it is not the verb's own.
    """
    admit_staged(session, op, plan, primary)
    # After the rights check on purpose: "unchanged" tells a caller its body
    # equals the stored one, so only a caller who may change the row hears it.
    proven = await prove_unchanged(session, tables, profile, membership_budget, plan)
    plan.settle(proven=proven)
    if plan.errors:
        return refused(op, *await hinted(session, tables.entry, plan.errors, profile, membership_budget))
    # The guard's window: snapshot read and staging behind us, no
    # mutation statement run yet. Tests stage rival commits here.
    await seam("write:before-apply")
    late, warnings = await _apply(
        session, tables, profile, parameter_budget, membership_budget, plan, overwrite=overwrite, derived=derived
    )
    if late:
        return refused(op, *late)
    if (notes := notes_of(session)) is not None:
        notes.extend(_staged_notes(plan))
    rows: list[Change] = []
    for path, status in plan.pending:
        staged = plan.staged.get(path)
        if staged is not None:
            if staged.persistence == "adopt":
                status = "unchanged"
            rows.append(observe_staged(path, status, staged, plan.mint))
        else:
            row = plan.committed[str(path)]
            version = plan.bump_versions.get(str(path), row["version"])
            rows.append(observe_settled(path, status, row, version, plan.mint))
    return Rows[Change](ops=(op,), rows=rows, errors=warnings)


async def _apply(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    plan: WritePlan,
    *,
    overwrite: bool,
    derived: Derived | None = None,
) -> tuple[list[ResultError], list[ResultError]]:
    """Run the pinned statement sequence; returns ``(fatal_errors, integrity_warnings)``."""
    if not plan.staged:
        return [], []
    now = datetime.now(UTC)
    ordered = sorted(plan.staged.values(), key=lambda s: str(s.path))
    creates = [s for s in ordered if s.persistence == "insert"]
    minted = frozenset(staged.entry_id for staged in creates)
    labels = await labels_for(session, tables, profile, membership_budget, [str(s.path) for s in creates])
    if errors := await _insert_creates(
        session, tables.entry, profile, parameter_budget, creates, plan, labels, overwrite=overwrite, now=now
    ):
        return errors, []
    fresh = [staged for staged in creates if staged.entry_id in minted]
    await insert_postings(session, tables.segments, [(staged.entry_id, str(staged.path)) for staged in fresh])
    await insert_fs_rows(session, tables.edges, [(plan.parent_id_of(staged), staged.entry_id) for staged in fresh])
    updates = [s for s in ordered if s.persistence == "update"]
    if errors := await _update_materials(
        session, tables.entry, profile, parameter_budget, membership_budget, updates, now=now, mint=plan.mint
    ):
        return errors, []
    fresh_ids = frozenset(staged.entry_id for staged in fresh)
    minted_ids, warnings = await mint_versions(
        session,
        tables,
        profile,
        membership_budget,
        ordered,
        fresh_ids=fresh_ids,
        authority=plan.authority,
        now=now,
        mint=plan.mint,
    )
    repair_ids = [s.entry_id for s in updates if _same_body_candidate(s) and s.entry_id in minted_ids]
    for chunk in chunked(repair_ids, membership_budget):
        await session.execute(
            update(tables.entry)
            .where(membership(tables.entry.c.entry_id, chunk, profile))
            .values(body_version=tables.entry.c.version)
        )
    page = _BlobPage(BLOB_PAGE_BYTES, _blob_row_size)
    await _replace_bodies(
        session, tables, profile, membership_budget, ordered, now, page, fresh_ids=fresh_ids, derived=derived
    )
    bump_errors = await _bump_parents(session, tables.entry, profile, parameter_budget, membership_budget, plan)
    return bump_errors, ([] if bump_errors else warnings)


def _staged_notes(plan: WritePlan) -> list[ChangeNote]:
    """A note for each row the applied *plan* made or wrote over, a parent before what was made beneath it.

    An adopted row is another caller's and has no note, and a staged update that left its row as it was is
    no longer staged.
    """
    notes: list[ChangeNote] = []
    for staged in sorted(plan.staged.values(), key=lambda s: str(s.path)):
        if staged.persistence == "insert":
            made = ChangeNote("made", staged.kind, staged.entry_id, str(staged.path), version_after=staged.version)
            notes.append(made)
        elif staged.persistence == "update":
            base = staged.base
            assert base is not None
            notes.append(
                ChangeNote(
                    "written",
                    staged.kind,
                    staged.entry_id,
                    str(staged.path),
                    version_before=base.version,
                    version_after=staged.version,
                    mime_before=base.mime_type,
                    executable_before=base.executable,
                )
            )
    return notes


async def _insert_creates(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    creates: list[StagedEntry],
    plan: WritePlan,
    labels: Mapping[str, int],
    *,
    overwrite: bool,
    now: datetime,
) -> list[ResultError]:
    """Bulk-insert created rows, parents before children, arbitrating conflicts.

    Identity is minted at staging, so rows are fully wired client-side;
    the layers exist to learn each depth's arbitration outcome before its
    children commit to a parent that may have lost. *labels* holds each
    created path's everyone level, stamped with the row.
    """
    if not creates:
        return []
    by_depth: dict[int, list[StagedEntry]] = {}
    for staged in creates:
        by_depth.setdefault(staged.path.depth, []).append(staged)
    for depth in sorted(by_depth):
        layer = by_depth[depth]
        rows = [_entry_values(s, plan.parent_id_of(s), plan.authority, now, labels[str(s.path)]) for s in layer]
        per_statement = rows_per_statement(parameter_budget, rows)
        if profile.arbitration == "upsert":
            errors = await _upsert_layer(
                session, entry, profile, layer, rows, per_statement, overwrite=overwrite, mint=plan.mint
            )
        else:
            errors = await _catch_retry_layer(
                session, entry, layer, rows, per_statement, overwrite=overwrite, mint=plan.mint
            )
        if errors:
            # Fail fast: children of an unresolved parent cannot be wired.
            return errors
    return []


async def _upsert_layer(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    layer: list[StagedEntry],
    rows: list[dict[str, object]],
    per_statement: int,
    *,
    overwrite: bool,
    mint: VidMint,
) -> list[ResultError]:
    """``ON CONFLICT DO NOTHING`` arbitration on ``(parent_id, name_generation, name)``.

    A row missing from RETURNING lost arbitration to an existing occupant:
    directories adopt a directory rival, exclusive creates report ``exists``,
    file-over-directory reports ``wrong_kind``, and file-over-file redrives
    via :class:`StaleSnapshot` so the next attempt sees the rival's true
    rights, version, and recorded hash before replacing it.
    """
    constructor = upsert_constructor(profile)
    stmt = (
        constructor(entry)
        .on_conflict_do_nothing(index_elements=["parent_id", "name_generation", "name"])
        .returning(entry.c.entry_id, entry.c.path, entry.c.version)
        .execution_options(insertmanyvalues_page_size=per_statement)
    )
    pairs = list(zip(layer, rows, strict=True))
    errors: list[ResultError] = []
    for chunk in chunked(pairs, per_statement):
        try:
            async with session.begin_nested():
                result = await session.execute(stmt, [r for _, r in chunk])
                returned = {mapping["path"]: mapping for mapping in result.mappings()}
        except IntegrityError:
            errors.extend(
                await _resolve_rows(
                    session, entry, [s for s, _ in chunk], [r for _, r in chunk], overwrite=overwrite, mint=mint
                )
            )
            continue
        for staged, row_values in chunk:
            won = returned.get(str(staged.path))
            if won is not None:
                staged.entry_id = won["entry_id"]
                staged.version = won["version"]
            else:
                clobber = staged.kind != "directory" and overwrite and not staged.exclusive
                loss = await _classify_arbitration_loss(session, entry, staged, row_values, clobber=clobber, mint=mint)
                if loss is not None:
                    errors.append(loss)
    return errors


async def _classify_arbitration_loss(
    session: AsyncSession,
    entry: Table,
    staged: StagedEntry,
    row_values: dict[str, object],
    *,
    clobber: bool,
    mint: VidMint,
) -> ResultError | None:
    """Probe the occupant that beat *staged*; classify, adopt, or redrive."""
    occupant = (await session.execute(_occupant_query(entry, row_values))).one_or_none()
    if occupant is None:
        raise StaleSnapshot(f"the rival that beat {staged.path} is not observable from this snapshot")
    if occupant.path != str(staged.path):
        return _incoherent_row(staged.path)
    if staged.kind == "directory" and occupant.kind == "directory":
        staged.adopt(occupant.entry_id, occupant.version)
        return None
    if clobber:
        if occupant.kind == "directory":
            return wrong_kind("directory", staged.path, target=staged.path)
        raise StaleSnapshot(f"a rival created {staged.path} before this write")
    return occupant_exists(staged.path, occupant._mapping, mint, judging(session, "read"))


def _occupant_query(entry: Table, row_values: Mapping[str, object]) -> Select[Any]:
    """The live row that holds the name a create lost: its identity, its address and what an ``exists`` names.

    Only a live row holds a name, so the live term keeps the deleted rows at the name out of the probe.
    """
    columns = tuple(entry.c[name] for name in RIVAL_COLUMNS)
    return select(*columns).where(
        entry.c.parent_id == row_values["parent_id"],
        entry.c.name == row_values["name"],
        tombstone_side(entry, trashed=False),
    )


def _incoherent_row(path: Path) -> ResultError:
    """The arbitration refusal for a row whose stored address contradicts the request.

    Retryable by declaration: the caller raced ordinary traffic as far as
    it can know; the squatting row is a defect decisions upstream repair.
    """
    detail = "the address is held by a row this write may not adopt"
    return classified(ErrorKind.conflict, path, retryable=True, detail=detail)


async def _catch_retry_layer(
    session: AsyncSession,
    entry: Table,
    layer: list[StagedEntry],
    rows: list[dict[str, object]],
    per_statement: int,
    *,
    overwrite: bool,
    mint: VidMint,
) -> list[ResultError]:
    """Portable arbitration: savepoint per chunk, conflicted chunks re-run row-wise.

    Each budget-sized chunk goes through ``bulk_insert`` (the dialect's
    declared bulk mode) under its own savepoint, so a conflict rolls
    back and re-drives only its chunk — O(conflicted chunks), never
    O(layer); the driver's executemany and Core's pages fail the chunk
    the same way. Identity is minted at
    staging, so a clean insert learns nothing back.
    """
    errors: list[ResultError] = []
    for chunk in chunked(list(zip(layer, rows, strict=True)), per_statement):
        chunk_rows = [values for _, values in chunk]
        try:
            async with session.begin_nested():
                await bulk_insert(session, entry, chunk_rows)
        except IntegrityError:
            resolved = await _resolve_rows(
                session, entry, [s for s, _ in chunk], chunk_rows, overwrite=overwrite, mint=mint
            )
            errors.extend(resolved)
    return errors


async def _resolve_rows(
    session: AsyncSession,
    entry: Table,
    layer: list[StagedEntry],
    rows: list[dict[str, object]],
    *,
    overwrite: bool,
    mint: VidMint,
) -> list[ResultError]:
    """Re-run a conflicted chunk row-at-a-time, each insert in its own savepoint.

    The occupant probe compares the matched row's stored path to the
    requested path before any adoption: an incoherent row (a legacy torn
    ghost squatting the address) classifies a retryable ``conflict`` and
    is never absorbed into. A vanished occupant raises
    :class:`StaleSnapshot` — rolled back since, or hidden by a snapshot,
    and a fresh attempt resolves the race honestly either way. A directory
    losing to a directory at the matching address adopts it silently.
    """
    errors: list[ResultError] = []
    for staged, row_values in zip(layer, rows, strict=True):
        try:
            async with session.begin_nested():
                await session.execute(insert(entry).values(**row_values))
            continue
        except IntegrityError:
            pass
        occupant = (await session.execute(_occupant_query(entry, row_values))).one_or_none()
        if occupant is None:
            raise StaleSnapshot(f"the rival that beat {staged.path} is not observable from this snapshot")
        if occupant.path != str(staged.path):
            errors.append(_incoherent_row(staged.path))
        elif staged.kind == "directory" and occupant.kind == "directory":
            staged.adopt(occupant.entry_id, occupant.version)
        elif staged.kind != "directory" and overwrite and not staged.exclusive and occupant.kind != "directory":
            raise StaleSnapshot(f"a rival created {staged.path} before this write")
        elif staged.kind != "directory" and overwrite and not staged.exclusive:
            errors.append(wrong_kind("directory", staged.path, target=staged.path))
        else:
            errors.append(occupant_exists(staged.path, occupant._mapping, mint, judging(session, "read")))
    return errors


async def _update_materials(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    updates: list[StagedEntry],
    *,
    now: datetime,
    mint: VidMint,
) -> list[ResultError]:
    """Material updates with the version-and-path guard, attributed from the statement.

    The guarded arm writes ``base + 1`` under ``WHERE version = base AND
    path = path-at-snapshot`` and learns which rows its own statement
    matched — never from a re-read of the post-image, which cannot tell
    our one increment from a rival's at READ COMMITTED. The path
    predicate closes the ancestor-relocation escape: subtree rewrites
    bump no descendant versions, so a version guard alone reports
    success at an address that no longer exists. The ladder, selected
    from what the live dialect models: a set-based VALUES join whose
    RETURNING set is the success set; an executemany whose sane
    aggregate rowcount proves every guard matched (each statement
    matches at most one row via the unique ``entry_id`` index — the
    upstream staging layer stages one row per entry_id, never
    duplicates within a batch), rolled back to a savepoint and
    re-driven row-by-row on mismatch; per-row execution attributed by
    each statement's own rowcount; or a classified refusal — an
    unverifiable guarded write never proceeds. A guard miss classifies
    per the dialect's declared ``guard_miss`` mode: an honest re-probe
    (``not_found`` vs ``conflict``), or a whole-method redrive, on Postgres
    and wherever the probe would lie.

    Every arm also proves the row is live. A delete rewrites no path and
    bumps no descendant, so a child's row deleted with its parent inside
    the window would pass a version-and-path guard alone.
    """
    if not updates:
        return []
    dialect = session.get_bind().dialect
    set_based = supports_values_update(profile, dialect)
    if set_based:
        matched = await _values_update(session, entry, parameter_budget, membership_budget, updates, now=now)
        missed = [s for s in updates if s.entry_id not in matched]
        return await _classify_guard_misses(session, entry, profile, membership_budget, missed, mint)
    if dialect.supports_sane_multi_rowcount:
        return await _guarded_by_aggregate(session, entry, profile, membership_budget, updates, now=now, mint=mint)
    if dialect.supports_sane_rowcount:
        return await _guarded_by_rowcount(session, entry, profile, membership_budget, updates, now=now, mint=mint)
    detail = f"guarded updates cannot be verified on {profile.name}: no UPDATE RETURNING, no sane rowcount"
    return [classified(ErrorKind.unsupported, detail=detail)]


async def _values_update(
    session: AsyncSession,
    entry: Table,
    parameter_budget: int,
    membership_budget: int,
    staged: list[StagedEntry],
    *,
    now: datetime,
) -> dict[str, int]:
    """Set-based guarded material update over a VALUES join, RETURNING what it matched.

    One tuple per staged row joins the entry table on ``entry_id``,
    ``path``, and ``version = base`` on the live side; the returned
    ``entry_id`` set is exactly the rows this statement touched. Chunked
    by the tighter of the membership budget and the per-tuple bind cost,
    so a 10,000-entry batch stays batch-native and bounded on every
    engine.
    """
    rows = []
    for entry_row in staged:
        material = _material_values(entry_row, now)
        ordered = tuple(material[name] for name in _CLOBBER_COLUMNS)
        address = (
            entry_row.entry_id,
            entry_row.base.version if entry_row.base is not None else None,
            entry_row.version,
            _target_body_version(entry_row),
            str(entry_row.path),
        )
        rows.append((*address, entry_row.executable, *ordered))
    per_statement = (
        1
        if len(rows) == 1
        else statement_budget(
            lambda probe: _values_update_stmt(entry, probe),
            rows[0],
            session.get_bind().dialect,
            parameter_budget=parameter_budget,
            row_width=len(rows[0]),
            row_cap=membership_budget,
        )
    )
    matched: dict[str, int] = {}
    for chunk in chunked(rows, per_statement):
        result = await session.execute(_values_update_stmt(entry, chunk))
        matched.update({mapping["entry_id"]: mapping["version"] for mapping in result.mappings()})
    return matched


def _values_update_stmt(entry: Table, rows: Sequence[tuple[object, ...]]) -> Update:
    """One guarded material-update VALUES join over staged *rows*."""
    incoming = values(
        column("v_id", entry.c.entry_id.type),
        column("v_base", entry.c.version.type),
        column("v_ver", entry.c.version.type),
        column("v_body_ver", entry.c.body_version.type),
        column("v_path", entry.c.path.type),
        column("v_executable", entry.c.executable.type),
        *(column(f"v_{name}", entry.c[name].type) for name in _CLOBBER_COLUMNS),
        name="incoming",
    ).data(list(rows))
    set_: dict[str, Any] = {name: _typed_cell(incoming.c[f"v_{name}"], entry.c[name]) for name in _CLOBBER_COLUMNS}
    # A row that states no bit carries NULL here and keeps the stored one; the NOT NULL column is never offered NULL.
    set_["executable"] = func.coalesce(_typed_cell(incoming.c.v_executable, entry.c.executable), entry.c.executable)
    set_["version"] = incoming.c.v_ver
    set_["body_version"] = _typed_cell(incoming.c.v_body_ver, entry.c.body_version)
    where = [
        entry.c.entry_id == incoming.c.v_id,
        entry.c.path == incoming.c.v_path,
        tombstone_side(entry, trashed=False),
        entry.c.version == incoming.c.v_base,
    ]
    return update(entry).where(*where).values(**set_).returning(entry.c.entry_id, entry.c.version)


def _typed_cell(cell: ColumnElement[Any], target: Column[Any]) -> ColumnElement[Any]:
    """An all-NULL VALUES column has no type and Postgres infers text; every non-text target refuses it.

    A render stamp is NULL on every text row, so an all-NULL column is
    the steady case, not an edge: a timestamp, an integer and a flag each
    take the cast, and a text target never needs one.
    """
    return sql_cast(cell, target.type) if isinstance(target.type, (Integer, DateTime, Boolean, ULIDKey)) else cell


async def _guarded_by_aggregate(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    guarded: list[StagedEntry],
    *,
    now: datetime,
    mint: VidMint,
) -> list[ResultError]:
    """Executemany fast path: an aggregate rowcount of N proves N guards matched.

    On mismatch the savepoint rolls back — guarded updates are not
    idempotent, so attribution must not re-run them over applied state.
    A redrive-mode dialect raises :class:`StaleSnapshot` right here (per-row
    blame would be built on an unreliable probe); everywhere else the
    per-row floor re-drives for exact blame.
    """
    params = [_guarded_params(s, now) for s in guarded]
    nested = await session.begin_nested()
    result = cast("CursorResult[Any]", await session.execute(_guarded_stmt(entry), params))
    if result.rowcount == len(params):
        await nested.commit()
        return []
    await nested.rollback()
    if profile.guard_miss == "redrive":
        raise StaleSnapshot(f"{len(params) - result.rowcount} guarded update(s) missed their snapshot")
    return await _guarded_by_rowcount(session, entry, profile, membership_budget, guarded, now=now, mint=mint)


async def _guarded_by_rowcount(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    guarded: list[StagedEntry],
    *,
    now: datetime,
    mint: VidMint,
) -> list[ResultError]:
    """The per-row floor: each statement's own rowcount is the evidence.

    SQLAlchemy's own choice when a version guard must be verified without
    RETURNING — one row per statement, bounded trivially.
    """
    stmt = _guarded_stmt(entry)
    missed: list[StagedEntry] = []
    for staged in guarded:
        result = cast("CursorResult[Any]", await session.execute(stmt, _guarded_params(staged, now)))
        if result.rowcount == 0:
            missed.append(staged)
    return await _classify_guard_misses(session, entry, profile, membership_budget, missed, mint)


async def _classify_guard_misses(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    missed: list[StagedEntry],
    mint: VidMint,
) -> list[ResultError]:
    """Interpret zero-row guard outcomes per the dialect's declared mode.

    ``redrive``: the probe would lie about current state, so the whole
    method retries from a fresh snapshot. ``reprobe``: one chunked
    re-probe by id splits honest ``not_found`` (the row is gone) from
    ``conflict`` (the row moved past the snapshot — version or address),
    which names the version the row is at now. A row still at its path
    that already holds the staged body retries too: the rival wrote
    the same body, and the fresh plan answers ``unchanged``.
    """
    if not missed:
        return []
    if profile.guard_miss == "redrive":
        raise StaleSnapshot(f"{len(missed)} guarded update(s) missed their snapshot")
    present: dict[str, Any] = {}
    columns = (entry.c.entry_id, entry.c.path, entry.c.version, entry.c.content_hash)
    for chunk in chunked([s.entry_id for s in missed], membership_budget):
        found = await session.execute(select(*columns).where(membership(entry.c.entry_id, chunk, profile)))
        present.update((row.entry_id, row) for row in found)
    errors: list[ResultError] = []
    for staged in missed:
        current = present.get(staged.entry_id)
        if current is None:
            errors.append(classified(ErrorKind.not_found, staged.path))
        elif current.path == str(staged.path) and current.content_hash == staged.content_hash:
            raise StaleSnapshot(f"a rival wrote the body staged for {staged.path}")
        else:
            standing = (current.version, vid_at(mint, staged.entry_id, current.version))
            errors.append(_conflict(staged, standing if current.path == str(staged.path) else None))
    return errors


def _guarded_stmt(entry: Table) -> Update:
    material = {name: bindparam(f"b_{name}") for name in _CLOBBER_COLUMNS}
    return (
        update(entry)
        .where(
            entry.c.entry_id == bindparam("b_id"),
            entry.c.version == bindparam("b_base"),
            entry.c.path == bindparam("b_path"),
            tombstone_side(entry, trashed=False),
        )
        .values(
            **material, executable=_stated_bit(entry), version=bindparam("b_ver"), body_version=bindparam("b_body_ver")
        )
    )


def _stated_bit(entry: Table) -> ColumnElement[Any]:
    """The executable bit an update stores: the one its entry states, or the row's own where it states none."""
    return func.coalesce(bindparam("b_executable", type_=Boolean), entry.c.executable)


def _guarded_params(staged: StagedEntry, now: datetime) -> dict[str, object]:
    guard = {
        "b_base": staged.base.version if staged.base is not None else None,
        "b_ver": staged.version,
        "b_body_ver": _target_body_version(staged),
        "b_path": str(staged.path),
    }
    return _update_params(staged, now) | guard


def _conflict(staged: StagedEntry, standing: tuple[int, Vid] | None) -> ResultError:
    """The ``conflict`` of a row that lost its guard to a rival, naming its version and vid while it stands at its path.

    A row the rival moved away is named by nothing: the row now at the
    path was never read, so a version or a vid would name the wrong one.
    """
    if staged.expected is not None and standing is not None:
        return stale_vid(staged.path, *standing)
    if staged.expected is not None:
        return stale_vid(staged.path, None, None)
    # Retryable where the caller required no vid: an identical retry
    # is judged against the rival's committed state and resolves honestly.
    data = None if standing is None else {"version": standing[0], "vid": standing[1]}
    return classified(ErrorKind.conflict, staged.path, retryable=True, detail="concurrent modification", data=data)


async def _replace_bodies(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    staged: list[StagedEntry],
    now: datetime,
    page: _BlobPage,
    *,
    fresh_ids: frozenset[str],
    derived: Derived | None = None,
) -> None:
    """Delete-then-insert the batch's body rows — portable, idempotent.

    Preexisting rows clear ``vfs_content`` unconditionally and clear
    ``vfs_blobs`` only when their prior source was not ``text`` (a text
    row holds no blob row; a bytes row clears both its blob and any
    rendering its stamp no longer vouches for). A row minted by this
    batch (*fresh_ids*) has no body to clear, so it skips both deletes.
    Text inserts page under the dialect's parameter budget inside
    ``bulk_insert``; blob inserts page by bytes in flight first, under
    *page* — the declared page metered raw, or the engine's packet
    metered as the driver sends it when that is tighter. Each text's
    fresh row lands with it, from *derived* where the call made it before
    its transaction; a bytes row holds no text yet, so it loses the row
    the text before it left.
    """
    bearing = [s for s in staged if s.kind in CONTENT_KINDS and (s.content is not None or s.data is not None)]
    if not bearing:
        return
    preexisting = [s for s in bearing if s.entry_id not in fresh_ids]
    content_clear = [s.entry_id for s in preexisting]
    blob_clear = [s.entry_id for s in preexisting if s.base is None or s.base.source != "text"]
    for body, ids in ((tables.content, content_clear), (tables.blobs, blob_clear)):
        for chunk in chunked(ids, membership_budget):
            await session.execute(delete(body).where(membership(body.c.entry_id, chunk, profile)))
    texts = [{"entry_id": s.entry_id, "created_at": now, "content": s.content} for s in bearing if s.data is None]
    await bulk_insert(session, tables.content, texts)
    blobs = [{"entry_id": s.entry_id, "created_at": now, "data": s.data} for s in bearing if s.data is not None]
    for rows in byte_chunked(blobs, page.size_of, page.budget):
        await bulk_insert(session, tables.blobs, rows)
    held = {s.entry_id: _fresh_text(s) for s in bearing}
    await store_fresh(session, tables, profile, membership_budget, held, derived, minted=fresh_ids)


def _fresh_text(staged: StagedEntry) -> FreshText | None:
    """The text *staged* leaves its entry holding, or ``None`` for bytes, whose text a later pass renders."""
    if staged.data is not None or staged.content is None or staged.content_hash is None:
        return None
    return FreshText(staged.content_hash, None, staged.ext, staged.content)


class _BlobPage(NamedTuple):
    """How blob inserts page: the byte budget per statement and the meter that charges a row against it."""

    budget: int
    size_of: Callable[[Mapping[str, object]], int]


def _blob_row_size(row: Mapping[str, object]) -> int:
    data = row["data"]
    assert isinstance(data, bytes)
    return len(data)


async def _bump_parents(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    plan: WritePlan,
) -> list[ResultError]:
    """Guarded SQL-side increments: every bump proves its parent's address.

    The bump set is derived here, from the staged rows' final states —
    never at staging, where arbitration (absorb, adopt) can silently
    invalidate it — so a parent acquired by adoption is affirmed like any
    committed parent, from the identity the staged entry carries.
    ``version = version + 1`` under ``WHERE entry_id AND path-at-snapshot
    AND deleted_at IS NULL`` still composes with rival bumps, while a
    parent a rival relocated, tombstoned or destroyed mid-window — move,
    delete, and purge are one failure mode here — misses the guard. The
    predicate is the path and the tombstone, not ``parent_id``: a
    grandparent's relocation rewrites only descendant paths, and a
    delete leaves every path in place, so each must miss on its own. Rowcount is verified per chunk against the
    chunk's pair count; any shortfall raises :class:`StaleSnapshot`, so
    the whole batch — the torn creates are uncommitted inserts in this
    same transaction — rolls back and the method redrives from a fresh
    snapshot. The read-back covers every pending row this pass bumped —
    "unchanged" occupants and adopted parents alike — because their
    observations must equal a post-commit stat of their paths.
    """
    bumps = plan.derive_bumps()
    if not bumps:
        return []
    pairs = [(bumps[path], path) for path in sorted(bumps)]
    dialect = session.get_bind().dialect
    if supports_values_update(profile, dialect):
        await _bump_by_values(session, entry, parameter_budget, membership_budget, pairs)
    elif dialect.supports_sane_multi_rowcount or dialect.supports_sane_rowcount:
        per_row = not dialect.supports_sane_multi_rowcount
        await _bump_by_rowcount(session, entry, membership_budget, pairs, per_row=per_row)
    else:
        detail = f"guarded parent bumps cannot be verified on {profile.name}: no UPDATE RETURNING, no sane rowcount"
        return [classified(ErrorKind.unsupported, detail=detail)]
    needed: set[str] = set()
    for path, _ in plan.pending:
        staged = plan.staged.get(path)
        if staged is None:
            if str(path) in bumps:
                needed.add(str(path))
        elif staged.persistence == "adopt" and str(staged.path) in bumps:
            needed.add(str(staged.path))
    if not needed:
        return []
    ids = [bumps[path] for path in sorted(needed)]
    plan.bump_versions = {}
    for chunk in chunked(ids, membership_budget):
        result = await session.execute(
            select(entry.c.path, entry.c.version).where(membership(entry.c.entry_id, chunk, profile))
        )
        plan.bump_versions.update({row.path: row.version for row in result})
    for staged in plan.staged.values():
        if staged.persistence == "adopt" and (bumped := plan.bump_versions.get(str(staged.path))) is not None:
            staged.version = bumped
    return []


async def _bump_by_values(
    session: AsyncSession,
    entry: Table,
    parameter_budget: int,
    membership_budget: int,
    pairs: list[tuple[str, str]],
) -> None:
    """Set-based guarded bump over a VALUES join; RETURNING is the proof."""
    per_statement = (
        1
        if len(pairs) == 1
        else statement_budget(
            lambda probe: _bump_values_stmt(entry, probe),
            pairs[0],
            session.get_bind().dialect,
            parameter_budget=parameter_budget,
            row_width=len(pairs[0]),
            row_cap=membership_budget,
        )
    )
    for chunk in chunked(pairs, per_statement):
        stmt = _bump_values_stmt(entry, chunk)
        matched = len((await session.execute(stmt)).all())
        if matched != len(chunk):
            raise StaleSnapshot(f"{len(chunk) - matched} parent(s) were relocated or destroyed mid-batch")


def _bump_values_stmt(entry: Table, pairs: Sequence[tuple[str, str]]) -> Update:
    """One guarded-bump VALUES join over *pairs* of ``(entry_id, path)``."""
    incoming = values(
        column("v_id", entry.c.entry_id.type),
        column("v_path", entry.c.path.type),
        name="incoming",
    ).data(list(pairs))
    return (
        update(entry)
        .where(entry.c.entry_id == incoming.c.v_id, entry.c.path == incoming.c.v_path, entry.c.deleted_at.is_(None))
        .values(version=entry.c.version + 1)
        .returning(entry.c.entry_id)
    )


async def _bump_by_rowcount(
    session: AsyncSession,
    entry: Table,
    membership_budget: int,
    pairs: list[tuple[str, str]],
    *,
    per_row: bool,
) -> None:
    """Guarded bump verified by rowcount — executemany aggregate, or the per-row floor."""
    stmt = (
        update(entry)
        .where(entry.c.entry_id == bindparam("b_id"), entry.c.path == bindparam("b_path"), entry.c.deleted_at.is_(None))
        .values(version=entry.c.version + 1)
    )
    for chunk in chunked(pairs, membership_budget):
        params = [{"b_id": entry_id, "b_path": path} for entry_id, path in chunk]
        if per_row:
            matched = 0
            for row_params in params:
                result = cast("CursorResult[Any]", await session.execute(stmt, row_params))
                matched += result.rowcount
        else:
            matched = cast("CursorResult[Any]", await session.execute(stmt, params)).rowcount
        if matched != len(params):
            raise StaleSnapshot(f"{len(params) - matched} parent(s) were relocated or destroyed mid-batch")


def _material_values(staged: StagedEntry, now: datetime) -> dict[str, object]:
    """The clobber-column values for *staged* — never the owner, which a row keeps from its creation.

    A write clears every render stamp: a bytes row starts over as pending, a text row carries no render
    state at all. The owner stays: an overwrite or an edit of another's row is a contribution to it, not a taking, so
    the floor it grants never moves to the last writer. ``encoded`` is
    :func:`~vfs.models.entry.encoded_at_creation` for the kind: a directory has nothing awaiting the gram
    index, a content row starts pending until a publish covers its grams.
    """
    return {
        "kind": staged.kind,
        "content_hash": staged.content_hash,
        "mime_type": staged.mime_type,
        "ext": staged.ext,
        "lines": staged.lines,
        "size_bytes": staged.size_bytes,
        "chunked": False,
        "encoded": encoded_at_creation(staged.kind),
        "indexable": False,
        "source": staged.source,
        "render_status": "pending" if staged.source == "bytes" else None,
        "render_source_hash": None,
        "render_generation": None,
        "render_detail": None,
        "render_units": None,
        "media_width": None,
        "media_height": None,
        "updated_at": now,
    }


def _same_body_candidate(staged: StagedEntry) -> bool:
    """Whether *staged* appears to be a metadata-only overwrite with an unchanged body."""
    base = staged.base
    return (
        staged.persistence == "update"
        and base is not None
        and staged.source == base.source
        and staged.content_hash is not None
        and staged.content_hash == base.content_hash
        and base.body_version is not None
    )


def _target_body_version(staged: StagedEntry) -> int:
    """The ``body_version`` stamped during an update: preserve ``base.body_version`` for same-body metadata writes."""
    if _same_body_candidate(staged) and staged.base is not None and staged.base.body_version is not None:
        return staged.base.body_version
    return staged.version


def _entry_values(
    staged: StagedEntry, parent_id: str, authority: Authority | None, now: datetime, everyone_level: int
) -> dict[str, object]:
    return {
        "entry_id": staged.entry_id,
        "parent_id": parent_id,
        "path": str(staged.path),
        "name": staged.path.name,
        "version": staged.version,
        "body_version": staged.version if staged.kind != "directory" else None,
        "everyone_level": everyone_level,
        "created_at": now,
        "owner_id": owner_for(authority, staged.owner_id),
        "executable": bool(staged.executable),
    } | _material_values(staged, now)


def _update_params(staged: StagedEntry, now: datetime) -> dict[str, object]:
    material = _material_values(staged, now)
    stated = {"b_id": staged.entry_id, "b_executable": staged.executable}
    return stated | {f"b_{column}": material[column] for column in _CLOBBER_COLUMNS}


def _body(entry: Entry) -> str | bytes | None:
    """The body storage measures and stores for *entry*: its bytes, else its text, else ``None``."""
    if entry.data is not None:
        return entry.data
    if entry.source == "bytes":
        return None
    return entry.content
