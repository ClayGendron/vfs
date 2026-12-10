"""History statement builders for ``DatabaseStorage`` — ``versions``.

Body-free, set-based version paging over ``vfs_versions`` and
``vfs_version_subjects``. Never joins ``vfs_content`` or ``vfs_blobs``,
never selects payload columns (``content``, ``version_diff``, ``data``),
and admits every live target at ``read`` before reading any history or
subject row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import and_, column, func, or_, select, true, tuple_, values

from vfs.models import CONTENT_KINDS, VersionRow
from vfs.models.rows import ULIDKey, vid_at
from vfs.paths import Path, address_of
from vfs.results import (
    HISTORY_BATCH_PAGE_ROWS,
    HISTORY_PAGE_ROWS,
    ErrorKind,
    ResultError,
    Versions,
    classified,
    refused,
    wrong_kind,
)
from vfs.storage.backends.database.dialects import arm_budget, chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.reads import ALWAYS_ON_FIELDS, mappings_by_path, screen
from vfs.vid import parse_version_key

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

FOREIGN_VERSION_KEY_DETAIL: Final = "version key belongs to another file; start again"
"""Detail reported when an ``after`` key names another entry or mount."""
_INT_CEILING: Final = 2**31 - 1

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

    unique = list(dict.fromkeys(targets))
    if not unique:
        return Versions(ops=("versions",))

    live_targets = [target for target in unique if not address_of(str(target)).trashed]
    shown: dict[str, RowMapping] = {}
    road: set[str] = set()
    misses: dict[Path, ResultError] = {}
    if live_targets:
        found = await mappings_by_path(
            session,
            tables,
            profile,
            membership_budget,
            live_targets,
            ALWAYS_ON_FIELDS,
            with_entry_id=True,
            judged=view is not None,
        )
        shown, road, misses = await screen(session, tables, profile, membership_budget, live_targets, found, view)

    errors: list[ResultError] = []
    admitted: list[tuple[Path, str]] = []
    for target in unique:
        key = str(target)
        if address_of(key).trashed:
            errors.append(classified(ErrorKind.not_found, target))
            continue
        if target in misses:
            errors.append(misses[target])
            continue
        if key in road:
            errors.append(wrong_kind("directory", target))
            continue
        mapping = shown[key]
        if mapping["kind"] not in CONTENT_KINDS:
            errors.append(wrong_kind(mapping["kind"], target))
            continue
        if view is not None and not view.reads(mapping):
            errors.append(classified(ErrorKind.permission_denied, target))
            continue
        entry_id: str = mapping["entry_id"]
        if parsed_after is not None:
            boundary_version, boundary_vid = parsed_after
            if vid_at(mint, entry_id, boundary_version) != boundary_vid:
                errors.append(classified(ErrorKind.invalid, target, detail=FOREIGN_VERSION_KEY_DETAIL))
                continue
        admitted.append((target, entry_id))

    if not admitted:
        return Versions(ops=("versions",), errors=errors)

    boundary_num = None if parsed_after is None else parsed_after[0]
    fetched = await _fetch_version_metadata(
        session,
        tables,
        profile,
        membership_budget,
        admitted,
        page_size=page_size,
        boundary_version=boundary_num,
    )

    emitted: list[tuple[Path, str, RowMapping]] = []
    next_versions: dict[Path, str] = {}
    for target, entry_id in admitted:
        entry_rows = fetched.get(entry_id, [])
        has_more = len(entry_rows) > page_size
        page = entry_rows[:page_size]
        emitted.extend((target, entry_id, row) for row in page)
        if has_more and page:
            last = page[-1]
            last_num: int = last["version_number"]
            next_versions[target] = f"{last_num}.{vid_at(mint, entry_id, last_num)}"

    pairs = [(entry_id, int(row["version_number"])) for _, entry_id, row in emitted]
    subjects = await _fetch_subjects(session, tables, profile, parameter_budget, membership_budget, pairs)

    out_rows = tuple(_version_row(target, entry_id, row, subjects, mint) for target, entry_id, row in emitted)
    return Versions(ops=("versions",), rows=out_rows, errors=errors, next_versions=next_versions)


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
        isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > _INT_CEILING
    ):
        return classified(ErrorKind.invalid, detail=f"versions limit must be an integer >= 1 and <= {_INT_CEILING}")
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


def batch_version_meta_statement(
    tables: VFSTables, profile: DialectProfile, ids: Sequence[str], *, page_size: int
) -> Any:
    """Build the bounded batch statement fetching up to ``page_size + 1`` newest versions per entry."""
    versions = tables.versions
    cols = _meta_columns(tables)
    if profile.name == "postgresql":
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


async def _fetch_version_metadata(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    admitted: Sequence[tuple[Path, str]],
    *,
    page_size: int,
    boundary_version: int | None,
) -> dict[str, list[RowMapping]]:
    """Fetch up to ``page_size + 1`` body-free version rows per admitted entry, newest first."""
    versions = tables.versions
    cols = _meta_columns(tables)
    grouped: dict[str, list[RowMapping]] = {}
    if len(admitted) == 1:
        _, entry_id = admitted[0]
        stmt = select(*cols).where(versions.c.entry_id == entry_id)
        if boundary_version is not None:
            stmt = stmt.where(versions.c.version_number < boundary_version)
        stmt = stmt.order_by(versions.c.version_number.desc()).limit(page_size + 1)
        grouped[entry_id] = list((await session.execute(stmt)).mappings())
        return grouped

    entry_ids = [entry_id for _, entry_id in admitted]
    for ids in chunked(entry_ids, membership_budget):
        batch_stmt = batch_version_meta_statement(tables, profile, ids, page_size=page_size)
        for row in (await session.execute(batch_stmt)).mappings():
            grouped.setdefault(row["entry_id"], []).append(row)
    return grouped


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
    if profile.tuple_in:
        slice_size = max(1, min(membership_budget, parameter_budget // 2))
        for chunk in chunked(unique_pairs, slice_size):
            stmt = (
                select(subjects.c.entry_id, subjects.c.version_number, subjects.c.principal_id)
                .where(tuple_(subjects.c.entry_id, subjects.c.version_number).in_(list(chunk)))
                .order_by(subjects.c.entry_id, subjects.c.version_number, subjects.c.principal_id)
            )
            for row in await session.execute(stmt):
                found.setdefault((row.entry_id, row.version_number), []).append(row.principal_id)
    else:
        slice_size = max(1, arm_budget(profile, parameter_budget, 2))
        for chunk in chunked(unique_pairs, slice_size):
            pred = or_(*(and_(subjects.c.entry_id == eid, subjects.c.version_number == num) for eid, num in chunk))
            stmt = (
                select(subjects.c.entry_id, subjects.c.version_number, subjects.c.principal_id)
                .where(pred)
                .order_by(subjects.c.entry_id, subjects.c.version_number, subjects.c.principal_id)
            )
            for row in await session.execute(stmt):
                found.setdefault((row.entry_id, row.version_number), []).append(row.principal_id)
    return {pair: tuple(principals) for pair, principals in found.items()}
