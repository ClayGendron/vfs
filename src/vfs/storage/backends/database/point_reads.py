"""The point reads, ``read`` and ``stat``: one bounded fetch, the descent ladder, and the rows past every refusal.

A whole read hands each admitted body to the :class:`BodyCheck`. A
ranged read on a tuned profile cuts each body in the point select and
snaps a text window to whole characters, as :mod:`vfs.storage.slicing`
says; it runs no check, since a slice cannot meet the whole body's hash.
On the generic floor, which declares no slice, a ranged read serves the
ordinary checked read and cuts it::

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

from typing import TYPE_CHECKING, Any, Final, cast

from sqlalchemy import LargeBinary, func, select
from sqlalchemy import cast as sql_cast

from vfs.models import RENDERED_STATUSES, EntryRow
from vfs.models.media import FAILURE_STATUSES
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified, refused, wrong_kind
from vfs.storage.backends.database.reads import (
    BODY_PRESENT,
    CONTENT_KINDS,
    effective_columns,
    mappings_by_path,
    observe_for,
    road_observation,
    screen,
)
from vfs.storage.backends.database.rights import denied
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
    from collections.abc import Sequence

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.ops import ByteRange
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.integrity import BodyCheck
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

_BOUNDED_META_COLUMNS: Final[frozenset[str]] = frozenset(
    {"path", "kind", "version", "vid", "source", "mime_type", "size_bytes", "content_hash"}
)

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
    """Each target's row and body; a *span* serves each body's slice with its two range fields.

    A *span* beside a projection of both bodies, or of neither, is refused
    as ``invalid``. On a profile with no ``body_slice`` the span cuts the
    ordinary read, checked as a whole read is.
    """
    if span is not None and (problem := _range_problem(span, columns)) is not None:
        return refused("read", classified(ErrorKind.invalid, detail=problem))
    if span is not None and profile.body_slice is None:
        whole = await read_rows(
            session, tables, profile, membership_budget, targets, columns, view, mint=mint, check=check
        )
        return slice_rows(whole, span)
    fetched = effective_columns(columns, content=True)
    rows, errors = await _point_rows(
        session,
        tables,
        profile,
        membership_budget,
        targets,
        fetched,
        content_only=True,
        view=view,
        mint=mint,
        check=check,
        span=span,
    )
    if "content" in fetched:
        rows, notes = render_notes(rows)
        errors = [*errors, *notes]
    if span is not None:
        # An empty rendering is supplied after the cut; it is a delivered body, so it carries its bounds.
        rows = [cut_row(row, span) if row.content == "" and "range_start" not in row.populated else row for row in rows]
    return Rows[EntryRow](ops=("read",), rows=rows, errors=errors)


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


async def read_bounded_row(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    target: Path,
    byte_budget: int,
    view: Visibility | None = None,
    *,
    mint: VidMint,
    check: BodyCheck | None = None,
) -> Rows[EntryRow]:
    """Read one target's source body only if its stored byte length fits within *byte_budget*.

    Fetches metadata alone (never ancestor bodies), verifies rights and size in the read
    snapshot, then selects only the target's own source body column guarded by an engine-native
    byte-length predicate in SQL so oversize bodies never reach the Python driver.
    """
    if isinstance(byte_budget, bool) or not isinstance(byte_budget, int) or byte_budget < 0:
        return refused(
            "read", classified(ErrorKind.invalid, target, detail="byte_budget must be a non-negative integer")
        )
    if profile.body_slice is None:
        return refused(
            "read",
            classified(ErrorKind.unsupported, target, detail="bounded resource read is unsupported on this dialect"),
        )
    found = await mappings_by_path(
        session,
        tables,
        profile,
        membership_budget,
        [target],
        _BOUNDED_META_COLUMNS,
        with_entry_id=True,
        judged=view is not None,
        checked=False,
    )
    shown, road, missing = await screen(session, tables, profile, membership_budget, [target], found, view)
    key = str(target)
    mapping = shown.get(key)
    if mapping is None:
        if key in road or target == TRASH_ROOT:
            return refused("read", wrong_kind("directory", target))
        return refused("read", missing[target])
    if mapping["kind"] not in CONTENT_KINDS:
        return refused("read", wrong_kind(mapping["kind"], target))
    if view is not None and not view.reads(mapping):
        return refused("read", denied(target))
    source = mapping["source"]
    size_bytes = mapping["size_bytes"]
    if source not in ("text", "bytes") or size_bytes is None or size_bytes < 0:
        return refused("read", classified(ErrorKind.unavailable, target, detail="resource metadata is incomplete"))
    if size_bytes > byte_budget:
        return refused(
            "read",
            classified(
                ErrorKind.budget_exhausted,
                target,
                detail=f"resource size {size_bytes} exceeds byte budget {byte_budget}",
                data={"size_bytes": size_bytes, "budget": byte_budget},
            ),
        )
    entry_id = mapping["entry_id"]
    if source == "bytes":
        col = tables.blobs.c.data
        length_expr = func.length(col) if profile.body_slice == "blob_cast" else func.octet_length(col)
        stmt = select(col.label("data")).where(tables.blobs.c.entry_id == entry_id, length_expr <= byte_budget)
        body_field = "data"
    else:
        col = tables.content.c.content
        length_expr = (
            func.length(sql_cast(col, LargeBinary)) if profile.body_slice == "blob_cast" else func.octet_length(col)
        )
        selected = sql_cast(col, LargeBinary).label("content") if profile.content_bytes else col.label("content")
        stmt = select(selected).where(tables.content.c.entry_id == entry_id, length_expr <= byte_budget)
        body_field = "content"
    body_row = (await session.execute(stmt)).mappings().first()
    if body_row is None:
        return refused(
            "read",
            classified(ErrorKind.unavailable, target, detail="resource body unavailable within byte budget"),
        )
    combined = cast("RowMapping", {**mapping, **body_row})
    fetched = _BOUNDED_META_COLUMNS | {body_field}
    rejected, notes, served = (frozenset(), [], {}) if check is None else await check.screen([(key, combined)], mint)
    if key in rejected:
        return Rows[EntryRow](ops=("read",), rows=[], errors=notes)
    return Rows[EntryRow](
        ops=("read",), rows=[observe_for(view, served.get(key, combined), fetched, mint)], errors=notes
    )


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
    ``permission_denied`` to ``read``. A *check* sees the rows past every refusal before any is observed;
    a *span* cuts each body in the select instead, and no check runs.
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
        checked=checked and span is None,
        span=span,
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
        # A body row that is gone answers as a whole read's check does, from the key the cut already selected.
        absent = [(target, mapping) for target, mapping in passed if _source_missing(mapping, fetched)]
        rejected, notes, _ = await check.screen(absent, mint) if check and absent else (frozenset(), [], {})
        kept = [(target, mapping) for target, mapping in passed if target not in rejected]
        return [*rows, *_cut_rows(kept, fetched, span, view, mint, errors)], [*errors, *notes]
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
        if row.source != "bytes" or status in (None, "ok"):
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
) -> list[EntryRow]:
    """Each admitted row with its body's slice; a source text window that is not UTF-8 is refused into *errors*.

    A rendering that is not UTF-8 is served without its text and with a warning, as a whole read serves it.
    """
    rows: list[EntryRow] = []
    for target, mapping in passed:
        values: dict[str, Any] = dict(mapping)
        delivered = mapping[BODY_PRESENT] is not None
        if "data" in fetched:
            body = mapping["data"] or b""
            start = span.offset
        else:
            snapped = snap_text(mapping["content"] or b"", text_window(*span, SQL_INT_MAX).offset, *span)
            body, start = snapped.body, snapped.start
            values["content"] = None
            try:
                values["content"] = body.decode() if delivered else None
            except UnicodeDecodeError:
                source = mapping["source"] == "text"
                detail = "the stored text is not UTF-8" if source else "the stored rendering is not UTF-8"
                severity = Severity.error if source else Severity.warning
                errors.append(classified(ErrorKind.unavailable, Path._brand(target), severity=severity, detail=detail))
                if source:
                    continue
                delivered = False
        if "data" in fetched:
            values["data"] = body if delivered else None
        values |= {"range_start": start, "range_length": len(body)} if delivered else {}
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


def _source_missing(mapping: RowMapping, fetched: frozenset[str]) -> bool:
    """Whether the projected body is the row's source and its body row is gone: a text's text, a bytes file's data."""
    source = "bytes" if "data" in fetched else "text"
    return mapping[BODY_PRESENT] is None and mapping["source"] == source
