"""The point reads, ``read`` and ``stat``: one bounded fetch, the descent ladder, and the rows past every refusal.

A whole read hands each admitted body to the :class:`BodyCheck`. A
ranged read on a tuned profile cuts each body in the point select,
proves completeness with a SQL probe, and hands admitted rows to
:meth:`BodyCheck.screen_ranged`: structural faults are caught at any
offset, complete windows are verified against the recorded hash, and
proper partial slices are served unverified with ``range_verified=False``.
On the generic floor, which declares no slice, a ranged read serves the
ordinary checked read and cuts it, keeping its verification verdict::

    await read_rows(
        session,
        tables,
        profile,
        budget,
        targets,
        None,
        mint=mint,
        span=ByteRange(0, 4096),
    )
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from sqlalchemy import LargeBinary, func
from sqlalchemy import cast as sql_cast

from vfs.deadline import ReadBudget, current_read_budget, current_verb_ceilings, is_internal_read
from vfs.models import RENDERED_STATUSES, EntryRow
from vfs.models.media import FAILURE_STATUSES
from vfs.paths import TRASH_ROOT, Path, address_of
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified, refused, wrong_kind
from vfs.storage import slicing
from vfs.storage.backends.database.descent import rows_by_path
from vfs.storage.backends.database.reads import (
    BODY_FIELDS,
    BODY_PRESENT,
    CONTENT_KINDS,
    effective_columns,
    mappings_by_path,
    observe_for,
    road_observation,
    screen,
)
from vfs.storage.backends.database.rights import RIGHTS_FIELDS, denied
from vfs.storage.backends.database.slices import SQL_INT_MAX
from vfs.storage.slicing import (
    RANGE_FIELDS,
    cut_row,
    one_body_violation,
    range_violation,
    slice_rows,
    snap_text,
    text_window,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import ColumnElement

    from vfs.models.rows import VFSTables
    from vfs.ops import ByteRange
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.integrity import BodyCheck
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

# ---------------------------------------------------------------------------
# Point reads — read and stat
# ---------------------------------------------------------------------------


async def read_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    columns: frozenset[str] | None,
    view: Visibility | None = None,
    *,
    mint: VidMint,
    check: BodyCheck | None = None,
    span: ByteRange | None = None,
) -> Rows[EntryRow]:
    """Each target's row and body; a *span* serves each body's slice with its three range fields.

    A *span* beside a projection of both bodies, or of neither, is refused
    as ``invalid``. On a profile with no ``body_slice`` the span cuts the
    ordinary read, checked as a whole read is.
    """
    if span is not None and (problem := _range_problem(span, columns)) is not None:
        return refused("read", classified(ErrorKind.invalid, detail=problem))
    if span is not None and profile.body_slice is None:
        added_source = check is not None and columns is not None and "source" not in columns
        asked_columns = columns | {"source"} if added_source and columns is not None else columns
        whole = await read_rows(
            session, tables, profile, membership_budget, targets, asked_columns, view, mint=mint, check=check
        )
        return slice_rows(whole, span, checked=check is not None, strip_source=added_source)
    fetched = effective_columns(columns, content=True)
    budget: ReadBudget | None = None
    if not is_internal_read():
        budget = current_read_budget()
        if budget is None and (byte_cap := current_verb_ceilings().read_bytes) is not None and len(targets) > 1:
            budget = ReadBudget(limit=byte_cap)
    staged: ReadBudget | None = None
    cut_warning: list[ResultError] = []
    read_targets: Sequence[Path] = targets
    if budget is not None and (fetched & BODY_FIELDS):
        staged = ReadBudget(limit=budget.limit, used=budget.used, truncated=budget.truncated)
        read_targets, truncated = await _cap_batch_targets(
            session, tables, profile, membership_budget, targets, fetched, staged, view, span=span
        )
        if truncated:
            detail = (
                f"batch read reached the {staged.limit}-byte wire ceiling; "
                "read remaining paths in smaller batches or with range"
            )
            cut_warning.append(
                classified(
                    ErrorKind.truncated,
                    severity=Severity.warning,
                    detail=detail,
                    data={"read_bytes": staged.limit},
                )
            )
    if not read_targets:
        if staged is not None:
            assert budget is not None
            budget.used, budget.truncated = staged.used, staged.truncated
        return Rows[EntryRow](ops=("read",), rows=[], errors=cut_warning)
    rows, errors = await _point_rows(
        session,
        tables,
        profile,
        membership_budget,
        read_targets,
        fetched,
        content_only=True,
        view=view,
        mint=mint,
        check=check,
        span=span,
    )
    if staged is not None:
        assert budget is not None
        budget.used, budget.truncated = staged.used, staged.truncated
    if "content" in fetched:
        rows, notes = render_notes(rows)
        errors = [*errors, *notes]
    if span is not None:
        # An empty rendering is supplied after the cut; it is a delivered body, so it carries its bounds.
        rows = [
            cut_row(row, span, account=False) if row.content == "" and "range_start" not in row.populated else row
            for row in rows
        ]
    return Rows[EntryRow](ops=("read",), rows=rows, errors=[*errors, *cut_warning])


async def stat_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    columns: frozenset[str] | None,
    view: Visibility | None = None,
    *,
    mint: VidMint,
) -> Rows[EntryRow]:
    fetched = effective_columns(columns, content=False)
    rows, errors = await _point_rows(
        session, tables, profile, membership_budget, targets, fetched, content_only=False, view=view, mint=mint
    )
    return Rows[EntryRow](ops=("stat",), rows=rows, errors=errors)


async def _point_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    fetched: frozenset[str],
    *,
    content_only: bool,
    view: Visibility | None = None,
    mint: VidMint,
    check: BodyCheck | None = None,
    span: ByteRange | None = None,
) -> tuple[list[EntryRow], list[ResultError]]:
    """Fetch, classify, and observe *targets* one row at a time, in order.

    A road directory answers as a bare name to ``stat`` and as a
    directory to ``read`` (``wrong_kind``, as any directory would); a
    row the caller holds only ``list`` on answers bare to ``stat`` and
    ``permission_denied`` to ``read``. A *check* sees the rows past every
    refusal before any is observed, for both whole and ranged reads.
    """
    judged, checked = view is not None, check is not None
    found = await mappings_by_path(
        session,
        tables,
        profile,
        membership_budget,
        targets,
        fetched,
        with_entry_id=False,
        judged=judged,
        checked=checked,
        span=span,
        view=view,
    )
    shown, road, missing = await screen(session, tables, profile, membership_budget, targets, found, view)
    rows: list[EntryRow] = []
    errors: list[ResultError] = []
    passed: list[tuple[str, RowMapping]] = []
    for target in targets:
        mapping = shown.get(target)
        if mapping is None:
            # The trash view's head is a directory by synthesis, as a road directory is.
            if target in road or target == TRASH_ROOT:
                if content_only:
                    errors.append(wrong_kind("directory", target))
                else:
                    rows.append(road_observation(target))
                continue
            errors.append(missing[target])
            continue
        kind = mapping["kind"]
        if content_only and kind not in CONTENT_KINDS:
            errors.append(wrong_kind(kind, target))
            continue
        if content_only and view is not None and not view.reads(mapping):
            # A row the caller may name but not read: the refusal confirms only what a listing shows.
            errors.append(denied(target))
            continue
        passed.append((target, mapping))
    if span is not None:
        if check is not None:
            ranged = await check.screen_ranged(
                passed,
                fetched,
                span,
                mint,
                session=session,
                tables=tables,
                profile=profile,
                membership_budget=membership_budget,
            )
            rejected, notes, verified, salvaged_text = ranged
        else:
            rejected, notes, verified, salvaged_text = frozenset(), [], frozenset(), {}
        kept = [(target, mapping) for target, mapping in passed if target not in rejected]
        cut = _cut_rows(kept, fetched, span, view, mint, errors, verified=verified, salvaged_text=salvaged_text)
        return [*rows, *cut], [*errors, *notes]
    rejected, notes, served = (frozenset(), [], {}) if check is None else await check.screen(passed, mint)
    rows.extend(observe_for(view, served.get(t, m), fetched, mint) for t, m in passed if t not in rejected)
    return rows, [*errors, *notes]


def render_notes(rows: Sequence[EntryRow]) -> tuple[list[EntryRow], list[ResultError]]:
    """What a read says about a bytes-sourced row's text, by its render status.

    The text is a rendering, so a status that left no content row is
    reported beside the row rather than invented: pending is a
    transient absence (run ``rebuild``), a failure is a permanent one
    naming its reason, and an empty rendering is the empty string. A
    cut rendering is served with an info note. Text rows pass untouched.
    """
    shown: list[EntryRow] = []
    notes: list[ResultError] = []
    for row in rows:
        status = row.render_status
        if row.source == "text" or status in (None, "ok"):
            shown.append(row)
            continue
        if status == "empty":
            shown.append(row.model_copy(update={"content": ""}))
            continue
        shown.append(row)
        if status == "pending":
            detail = "the binary awaits a rendering; run rebuild"
            kind, severity, retryable = ErrorKind.unavailable, Severity.warning, True
        elif status in RENDERED_STATUSES:
            detail = f"the rendering was cut short ({status})"
            kind, severity, retryable = ErrorKind.truncated, Severity.info, False
        else:
            assert status in FAILURE_STATUSES
            detail = f"no text rendering ({status})"
            kind, severity, retryable = ErrorKind.unsupported, Severity.warning, False
        notes.append(
            classified(
                kind, row.path, severity=severity, retryable=retryable, detail=detail, data={"render_status": status}
            )
        )
    return shown, notes


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _cut_rows(
    passed: Sequence[tuple[str, RowMapping]],
    fetched: frozenset[str],
    span: ByteRange,
    view: Visibility | None,
    mint: VidMint,
    errors: list[ResultError],
    *,
    verified: frozenset[str] = frozenset(),
    salvaged_text: Mapping[str, str] | None = None,
) -> list[EntryRow]:
    """Each admitted row with its body's slice; a source text window that is not UTF-8 is refused into *errors*.

    A rendering that is not UTF-8 is served without its text and with a warning, as a whole read serves it.
    """
    rows: list[EntryRow] = []
    seen: set[int] = set()
    salvaged = salvaged_text or {}
    for target, mapping in passed:
        values: dict[str, Any] = dict(mapping)
        delivered = mapping[BODY_PRESENT] is not None
        first = id(mapping) not in seen
        seen.add(id(mapping))
        if "data" in fetched:
            raw_data = mapping["data"] or b""
            body = slicing.served_window(raw_data) if (delivered and first) else raw_data
            start = span.offset
            values["data"] = body if delivered else None
        else:
            raw_text = mapping["content"] or b""
            window = slicing.served_window(raw_text) if (delivered and first) else raw_text
            if target in salvaged:
                snapped = snap_text(salvaged[target].encode(), 0, *span)
                body, start = snapped.body, snapped.start
                values["content"] = body.decode()
            else:
                snapped = snap_text(window, text_window(*span, SQL_INT_MAX).offset, *span)
                body, start = snapped.body, snapped.start
                values["content"] = None
                try:
                    values["content"] = body.decode() if delivered else None
                except UnicodeDecodeError:
                    source = mapping["source"] == "text"
                    detail = "the stored text is not UTF-8" if source else "the stored rendering is not UTF-8"
                    severity = Severity.error if source else Severity.warning
                    errors.append(
                        classified(ErrorKind.unavailable, Path._brand(target), severity=severity, detail=detail)
                    )
                    if source:
                        continue
                    delivered = False
        values |= (
            {"range_start": start, "range_length": len(body), "range_verified": target in verified} if delivered else {}
        )
        mask = fetched | RANGE_FIELDS if delivered else fetched
        rows.append(observe_for(view, cast("RowMapping", values), mask, mint))
    return rows


def _range_problem(span: ByteRange, columns: frozenset[str] | None) -> str | None:
    """Why a direct ranged read is refused, in the words the kernel's gate uses; ``None`` when it may run."""
    if (problem := range_violation(span, SQL_INT_MAX)) is not None:
        return f"read range {problem}"
    if (problem := one_body_violation(columns)) is not None:
        return f"read range: {problem}"
    return None


async def _cap_batch_targets(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    fetched: frozenset[str],
    budget: ReadBudget,
    view: Visibility | None,
    *,
    span: ByteRange | None = None,
) -> tuple[list[Path], bool]:
    """Prefix of *targets* whose requested body bytes fit *budget*, judging exact rows without body transfer."""
    entry = tables.entry
    want_content = "content" in fetched
    want_data = "data" in fetched
    columns: list[ColumnElement[Any]] = [entry.c.path, entry.c.kind, entry.c.deleted_at]
    if view is not None:
        columns.extend(entry.c[field] for field in sorted(RIGHTS_FIELDS))
    length_fn = getattr(func, profile.stored_length)
    if want_content:
        content_col: ColumnElement[Any] = (
            sql_cast(tables.content.c.content, LargeBinary) if profile.content_bytes else tables.content.c.content
        )
        columns.append(length_fn(content_col).label("content_bytes"))
    if want_data:
        columns.append(length_fn(tables.blobs.c.data).label("blob_bytes"))
    source = tables.bodies_joined(content=want_content, data=want_data)
    addresses = {str(target): address_of(str(target)) for target in targets}
    live_paths = [addr.stored for addr in addresses.values() if not addr.trashed]
    trash_paths = [addr.stored for addr in addresses.values() if addr.trashed]
    live_rows = (
        await rows_by_path(session, entry, live_paths, columns, profile, membership_budget, side="live", source=source)
        if live_paths
        else {}
    )
    trash_rows = (
        await rows_by_path(
            session, entry, trash_paths, columns, profile, membership_budget, side="newest_deleted", source=source
        )
        if trash_paths
        else {}
    )
    kept: list[Path] = []
    for target in targets:
        addr = addresses[str(target)]
        mapping = (trash_rows if addr.trashed else live_rows).get(addr.stored)
        if (
            mapping is None
            or (mapping["deleted_at"] is not None) != addr.trashed
            or mapping["kind"] not in CONTENT_KINDS
            or (view is not None and not view.reads(mapping))
        ):
            kept.append(target)
            continue
        charged = _charged_body_bytes(
            mapping,
            want_content=want_content,
            want_data=want_data,
            span=span,
            body_slice=profile.body_slice,
        )
        if not budget.charge(charged):
            return kept, True
        kept.append(target)
    return kept, False


def _charged_body_bytes(
    mapping: RowMapping,
    *,
    want_content: bool,
    want_data: bool,
    span: ByteRange | None,
    body_slice: str | None,
) -> int:
    """Bytes a target loads for its requested body columns, bounded by *span* when ranged."""
    content_len = int(mapping["content_bytes"] or 0) if want_content else 0
    blob_len = int(mapping["blob_bytes"] or 0) if want_data else 0
    if span is None:
        return content_len + blob_len
    charged = 0
    if want_content and content_len > 0:
        if body_slice == "convert_to":
            charged += min(content_len, span.offset + span.length)
        else:
            charged += min(max(0, content_len - span.offset), span.length)
    if want_data and blob_len > 0:
        charged += min(max(0, blob_len - span.offset), span.length)
    return charged
