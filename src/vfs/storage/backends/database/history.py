"""History statement builders for ``DatabaseStorage`` — ``versions``.

Body-free, set-based version paging over ``vfs_versions`` and
``vfs_version_subjects``. Never joins ``vfs_content`` or ``vfs_blobs``,
never selects payload columns (``content``, ``version_diff``, ``data``),
and admits every live target at ``read`` before reading any history or
subject row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import and_, column, func, select, true, values

from vfs.deadline import WALL_TIME_BUDGET, Deadline, current_row_ceiling, current_verb_ceilings
from vfs.models import VersionRow
from vfs.models.rows import ULIDKey, vid_at
from vfs.offload import wall_truncation
from vfs.results import (
    HISTORY_BATCH_PAGE_ROWS,
    HISTORY_PAGE_ROWS,
    ErrorKind,
    ResultError,
    Severity,
    Versions,
    classified,
    refused,
)
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership, pair_select_statements
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.reads import ALWAYS_ON_FIELDS, admit_live_files
from vfs.storage.backends.database.slices import SQL_INT_MAX
from vfs.vid import format_version_key, parse_version_key

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.paths import Path
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

FOREIGN_VERSION_KEY_DETAIL: Final = "version key belongs to another file; start again"
"""Detail reported when an ``after`` key names another entry or mount."""

_VERSION_ROW_MASK: Final[frozenset[str]] = frozenset(
    {
        "path",
        "kind",
        "version",
        "vid",
        "content_hash",
        "size_bytes",
        "source",
        "created_at",
        "actor",
        "provenance",
        "source_identity",
        "subjects",
        "grant_revision",
        "lines_added",
        "lines_removed",
    }
)


async def version_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    targets: Sequence[Path],
    *,
    is_batch: bool,
    after: str | None,
    limit: int | None,
    view: Visibility | None,
    mint: VidMint,
) -> Versions:
    """List body-start versions newest first for each live file in *targets*, with per-file continuation keys."""
    if (bad := _validate_direct(after=after, limit=limit, is_batch=is_batch)) is not None:
        return refused("versions", bad, answer=Versions)
    parsed_after = None if after is None else parse_version_key(after)
    page_size = limit if limit is not None else (HISTORY_BATCH_PAGE_ROWS if is_batch else HISTORY_PAGE_ROWS)
    if (vcap := current_verb_ceilings().versions_limit) is not None:
        page_size = min(page_size, vcap)
    cap = current_row_ceiling()
    deadline = Deadline.after(WALL_TIME_BUDGET)

    unique = list(dict.fromkeys(targets))
    if not unique:
        return Versions(ops=("versions",))

    admitted_rows, refusals = await admit_live_files(
        session, tables, profile, membership_budget, unique, ALWAYS_ON_FIELDS, view
    )

    errors: list[ResultError] = []
    admitted: list[tuple[Path, str]] = []
    for target in unique:
        if (refusal := refusals.get(target)) is not None:
            errors.append(refusal)
            continue
        entry_id: str = admitted_rows[target]["entry_id"]
        if parsed_after is not None:
            boundary_version, boundary_vid = parsed_after
            if vid_at(mint, entry_id, boundary_version) != boundary_vid:
                errors.append(classified(ErrorKind.invalid, target, detail=FOREIGN_VERSION_KEY_DETAIL))
                continue
        admitted.append((target, entry_id))

    if not admitted:
        return Versions(ops=("versions",), errors=errors)

    boundary_num = None if parsed_after is None else parsed_after[0]
    emitted, next_versions, capped, walled = await _collect_version_pages(
        session,
        tables,
        profile,
        membership_budget,
        admitted,
        page_size=page_size,
        boundary_version=boundary_num,
        mint=mint,
        row_limit=cap,
        deadline=deadline,
    )
    if walled:
        errors.append(wall_truncation("versions reached the wall-time budget; narrow paths or limit"))
    elif capped and cap is not None:
        errors.append(
            classified(
                ErrorKind.truncated,
                severity=Severity.warning,
                detail=f"versions reached the {cap}-row ceiling; narrow paths or limit",
            )
        )

    pairs = [(entry_id, int(row["version_number"])) for _, entry_id, row in emitted]
    subjects = await _fetch_subjects(session, tables, profile, parameter_budget, membership_budget, pairs)

    out_rows = tuple(_version_row(target, entry_id, row, subjects, mint) for target, entry_id, row in emitted)
    return Versions(ops=("versions",), rows=out_rows, errors=errors, next_versions=next_versions)


def batch_version_meta_statement(
    tables: VFSTables, profile: DialectProfile, ids: Sequence[str], *, page_size: int
) -> Any:
    """Build the bounded batch statement fetching up to ``page_size + 1`` newest versions per entry."""
    versions = tables.versions
    cols = _meta_columns(tables)
    if profile.target_seek == "lateral":
        req = values(column("eid", ULIDKey()), name="req").data([(eid,) for eid in ids])
        lateral = (
            select(*cols)
            .where(versions.c.entry_id == req.c.eid)
            .order_by(versions.c.version_number.desc())
            .limit(page_size + 1)
            .lateral("v")
        )
        return select(lateral).select_from(req.join(lateral, true()))

    entry = tables.entry
    v_floor = versions.alias("v_floor")
    cutoff = (
        select(v_floor.c.version_number)
        .where(v_floor.c.entry_id == entry.c.entry_id)
        .order_by(v_floor.c.version_number.desc())
        .offset(page_size)
        .limit(1)
        .scalar_subquery()
    )
    floors = (
        select(entry.c.entry_id.label("eid"), func.coalesce(cutoff, 1).label("floor_v"))
        .where(membership(entry.c.entry_id, ids, profile))
        .cte("floors")
        .prefix_with("MATERIALIZED", dialect="sqlite")
    )
    return (
        select(*cols)
        .select_from(
            pinned_join(
                floors,
                versions,
                and_(versions.c.entry_id == floors.c.eid, versions.c.version_number >= floors.c.floor_v),
                profile,
            )
        )
        .order_by(versions.c.entry_id, versions.c.version_number.desc())
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _validate_direct(*, after: str | None, limit: int | None, is_batch: bool) -> ResultError | None:
    if after is not None:
        if is_batch:
            return classified(ErrorKind.invalid, detail="after pages one file; it takes no paths")
        if parse_version_key(after) is None:
            return classified(ErrorKind.invalid, detail="versions after must be a version key '<version>.<vid>'")
    if limit is not None and (
        isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > SQL_INT_MAX
    ):
        return classified(ErrorKind.invalid, detail=f"versions limit must be an integer >= 1 and <= {SQL_INT_MAX}")
    return None


def _version_row(
    target: Path,
    entry_id: str,
    row: RowMapping,
    subjects: dict[tuple[str, int], tuple[str, ...]],
    mint: VidMint,
) -> VersionRow:
    accepted = row["accepted_as_version"]
    populated = _VERSION_ROW_MASK | {"accepted_as_version"} if accepted is not None else _VERSION_ROW_MASK
    payload: dict[str, Any] = {
        "path": target,
        "kind": "file",
        "version": row["version_number"],
        "vid": vid_at(mint, entry_id, row["version_number"]),
        "content_hash": row["content_hash"],
        "size_bytes": row["size_bytes"],
        "source": row["source"],
        "created_at": row["created_at"],
        "actor": row["actor"],
        "provenance": row["provenance"],
        "source_identity": row["source_identity"],
        "subjects": subjects.get((entry_id, int(row["version_number"])), ()),
        "grant_revision": row["grant_revision"],
        "lines_added": row["lines_added"],
        "lines_removed": row["lines_removed"],
        "populated": populated,
    }
    if accepted is not None:
        payload["accepted_as_version"] = accepted
    return VersionRow.model_validate(payload)


def _meta_columns(tables: VFSTables) -> tuple[Any, ...]:
    v = tables.versions
    return (
        v.c.entry_id,
        v.c.version_number,
        v.c.content_hash,
        v.c.size_bytes,
        v.c.source,
        v.c.created_at,
        v.c.actor,
        v.c.provenance,
        v.c.source_identity,
        v.c.grant_revision,
        v.c.lines_added,
        v.c.lines_removed,
        v.c.accepted_as_version,
    )


async def _collect_version_pages(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    admitted: Sequence[tuple[Path, str]],
    *,
    page_size: int,
    boundary_version: int | None,
    mint: VidMint,
    row_limit: int | None,
    deadline: Deadline,
) -> tuple[list[tuple[Path, str, RowMapping]], dict[Path, str], bool, bool]:
    """Fetch bounded version pages per admitted entry, stopping at *row_limit* or *deadline*."""
    versions = tables.versions
    cols = _meta_columns(tables)
    emitted: list[tuple[Path, str, RowMapping]] = []
    next_versions: dict[Path, str] = {}
    capped = False
    walled = False
    if len(admitted) == 1:
        if deadline.expired():
            return emitted, next_versions, False, True
        target, entry_id = admitted[0]
        effective = min(page_size, row_limit) if row_limit is not None else page_size
        stmt = select(*cols).where(versions.c.entry_id == entry_id)
        if boundary_version is not None:
            stmt = stmt.where(versions.c.version_number < boundary_version)
        stmt = stmt.order_by(versions.c.version_number.desc()).limit(effective + 1)
        entry_rows = list((await session.execute(stmt)).mappings())
        has_more = len(entry_rows) > effective
        page = entry_rows[:effective]
        emitted.extend((target, entry_id, row) for row in page)
        if has_more and page:
            last_num: int = page[-1]["version_number"]
            next_versions[target] = format_version_key(last_num, vid_at(mint, entry_id, last_num))
            if row_limit is not None and effective < page_size:
                capped = True
        return emitted, next_versions, capped, False

    per_chunk = membership_budget
    if row_limit is not None:
        per_chunk = min(membership_budget, max(1, row_limit // max(1, page_size + 1)))
    for group in chunked(admitted, per_chunk):
        if deadline.expired():
            walled = True
            break
        ids = [entry_id for _, entry_id in group]
        batch_stmt = batch_version_meta_statement(tables, profile, ids, page_size=page_size)
        grouped: dict[str, list[RowMapping]] = {}
        for row in (await session.execute(batch_stmt)).mappings():
            grouped.setdefault(row["entry_id"], []).append(row)
        for target, entry_id in group:
            entry_rows = grouped.get(entry_id, [])
            if not entry_rows:
                continue
            has_more = len(entry_rows) > page_size
            page = entry_rows[:page_size]
            if row_limit is not None and len(emitted) + len(page) > row_limit:
                remaining = max(0, row_limit - len(emitted))
                kept = page[:remaining]
                emitted.extend((target, entry_id, row) for row in kept)
                if kept:
                    last_num = kept[-1]["version_number"]
                    next_versions[target] = format_version_key(last_num, vid_at(mint, entry_id, last_num))
                capped = True
                break
            emitted.extend((target, entry_id, row) for row in page)
            if has_more and page:
                last_num = page[-1]["version_number"]
                next_versions[target] = format_version_key(last_num, vid_at(mint, entry_id, last_num))
        if capped:
            break
    return emitted, next_versions, capped, walled


async def _fetch_subjects(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    pairs: Sequence[tuple[str, int]],
) -> dict[tuple[str, int], tuple[str, ...]]:
    """Fetch sorted subjects only for emitted ``(entry_id, version_number)`` pairs."""
    if not pairs:
        return {}
    subjects = tables.version_subjects
    found: dict[tuple[str, int], list[str]] = {}
    unique_pairs = list(dict.fromkeys(pairs))
    cols = (subjects.c.entry_id, subjects.c.version_number, subjects.c.principal_id)
    for stmt in pair_select_statements(
        subjects.c.entry_id,
        subjects.c.version_number,
        cols,
        profile,
        parameter_budget,
        membership_budget,
        unique_pairs,
        order_by=cols,
    ):
        for row in await session.execute(stmt):
            found.setdefault((row.entry_id, row.version_number), []).append(row.principal_id)
    return {pair: tuple(principals) for pair, principals in found.items()}
