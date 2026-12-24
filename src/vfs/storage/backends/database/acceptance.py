"""System-only body acceptance for ``DatabaseStorage`` — ``accept_body``.

Prepares one live file's authoritative body outside the writer lock,
measuring and classifying it under the per-call offload rule:

- Absent or tombstoned targets return ``not_found`` without touching
  any body table.
- Directories return ``wrong_kind("directory")``.
- Healthy files return ``status="unchanged"`` with zero writer
  transactions and zero warnings.
- Missing bodies, unhashed rows, and invalid-UTF-8 mismatches confirm
  across two read snapshots via :class:`BodyCheck` before returning
  non-retryable ``ErrorKind.integrity``; hash-matching invalid UTF-8
  returns non-retryable ``ErrorKind.unavailable`` immediately.
- Eligible mismatches enter a fresh writer transaction that locks both
  the live entry row and its authoritative body row under exact byte
  equality, completes the displaced version row with
  ``accepted_as_version = n + 1``, inserts the new live-body row under
  the ``system`` actor, updates ``vfs_entries`` while invalidating
  derived index and render state, deletes any stale ``vfs_content``
  rendering for bytes files, brings the fresh row to the accepted text or
  removes it with the rendering, and returns ``status="updated"`` beside
  the old integrity finding as a warning.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import LargeBinary, bindparam, delete, func, insert, literal_column, select, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.exc import SQLAlchemyError

from vfs.authority import Authority
from vfs.call_ids import current_call_id
from vfs.models import CONTENT_KINDS, Change
from vfs.models.fresh import FreshText
from vfs.models.rows import vid_at
from vfs.models.version import BodyMetrics, body_field, content_digest, line_count
from vfs.offload import offload_pool, offloaded_per_call
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified, refused, wrong_kind
from vfs.storage.backends.database.descent import tombstone_side
from vfs.storage.backends.database.dialects import StaleSnapshot, lock_rows
from vfs.storage.backends.database.fresh import derive, store_fresh
from vfs.storage.backends.database.integrity import UNDECODABLE_TEXT, BodyCheck, Finding, FindingReason, integrity_error
from vfs.storage.backends.database.revision import read_revision
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.session_changes import ChangeNote, notes_of
from vfs.storage.backends.database.versions import completed_fallback_row, live_version_row

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.media import Source
    from vfs.models.rows import VFSTables
    from vfs.paths import Path
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.fresh import Derived


_UNUSABLE_NUL: Final = "the stored text contains null bytes"
_UNUSABLE_AFFINITY: Final = "the stored text does not have text storage affinity"


class _PreparedBody(NamedTuple):
    raw_bytes: bytes
    text: str | None
    unusable: str | None
    metrics: BodyMetrics


class _Candidate(NamedTuple):
    entry_id: str
    path: Path
    version: int
    body_version: int | None
    source: Source
    old_hash: str
    raw_bytes: bytes
    text: str | None
    metrics: BodyMetrics
    kind: str
    mime_type: str | None
    executable: bool
    derived: Derived


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def accept_body_row(
    host: EngineHost,
    path: Path,
    *,
    run_read: Callable[
        [Callable[[AsyncSession], Awaitable[Rows[Change] | _Candidate]]], Awaitable[Rows[Change] | _Candidate]
    ],
    run_commit: Callable[[Callable[[AsyncSession], Awaitable[Rows[Change]]]], Awaitable[Rows[Change]]],
) -> Rows[Change]:
    """Prepare *path* outside the writer lock, then lock and commit only for those exact bytes."""
    if (refusal := await host.ensure_ready()) is not None:
        return refused("accept_body", refusal)

    check = BodyCheck(offload_pool())
    try:
        prepared = await run_read(lambda session: _prepare_acceptance(session, host, path, check))
    except (StaleSnapshot, SQLAlchemyError, OSError) as exc:
        return refused("accept_body", host.classify_failure(exc, context="accept_body"))
    if isinstance(prepared, Rows):
        return prepared

    await seam("accept_body:before-commit")
    committed = await run_commit(lambda session: _commit_acceptance(session, host, prepared))
    return host.take_advisories(committed)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _prepare_acceptance(
    session: AsyncSession,
    host: EngineHost,
    path: Path,
    check: BodyCheck,
) -> Rows[Change] | _Candidate:
    row = await _fetch_entry(session, host.tables, path)
    if row is None:
        return refused("accept_body", classified(ErrorKind.not_found, path))
    kind: str = row["kind"]
    if kind not in CONTENT_KINDS:
        return refused("accept_body", wrong_kind(kind, path))

    entry_id: str = row["entry_id"]
    version: int = row["version"]
    source: Source = row["source"]
    old_hash: str | None = row["content_hash"]
    vid = vid_at(host.mint, entry_id, version)
    field = body_field(source)

    raw, text_affinity = await _fetch_authoritative_body(session, host.tables, host.profile, entry_id, source)
    if raw is None or old_hash is None:
        reason: FindingReason = "missing" if raw is None else "unhashed"
        confirmed = await check.confirm(
            [
                Finding(
                    target=str(path),
                    vid=vid,
                    version=version,
                    expected=old_hash,
                    reason=reason,
                    actual=None,
                    body_field=field,
                )
            ]
        )
        return Rows[Change](ops=("accept_body",), errors=confirmed)

    [measured] = await offloaded_per_call(
        offload_pool(),
        [(raw, source == "text", text_affinity)],
        _measure_prepare,
        size=_prepare_size,
    )
    if measured.metrics.content_hash == old_hash:
        if measured.unusable is not None:
            return refused(
                "accept_body",
                classified(ErrorKind.unavailable, path, retryable=False, detail=measured.unusable),
            )
        obs = Change(
            path=path,
            kind="file",
            status="unchanged",
            version=version,
            vid=vid,
            content_hash=old_hash,
            size_bytes=measured.metrics.size_bytes,
        )
        return Rows[Change](ops=("accept_body",), rows=(obs,))

    if measured.unusable is not None:
        finding = Finding(
            target=str(path),
            vid=vid,
            version=version,
            expected=old_hash,
            reason="mismatch",
            actual=measured.metrics.content_hash,
            body_field=field,
        )
        confirmed = await check.confirm([finding])
        return Rows[Change](ops=("accept_body",), errors=confirmed)

    text = _accepted_text(path, source, measured.text, measured.metrics.content_hash)
    return _Candidate(
        entry_id=entry_id,
        path=path,
        version=version,
        body_version=row["body_version"],
        source=source,
        old_hash=old_hash,
        raw_bytes=measured.raw_bytes,
        text=measured.text,
        metrics=measured.metrics,
        kind=kind,
        mime_type=row["mime_type"],
        executable=bool(row["executable"]),
        derived=await derive(host.profile, [] if text is None else [text]),
    )


def _accepted_text(path: Path, source: Source, text: str | None, body_hash: str) -> FreshText | None:
    """The text an accepted body leaves its entry holding, or ``None`` for bytes, whose rendering it drops."""
    return None if source == "bytes" or text is None else FreshText(body_hash, None, path.ext, text)


async def _fetch_entry(session: AsyncSession, tables: VFSTables, path: Path) -> RowMapping | None:
    entry = tables.entry
    stmt = select(
        entry.c.entry_id,
        entry.c.kind,
        entry.c.version,
        entry.c.body_version,
        entry.c.source,
        entry.c.content_hash,
        entry.c.mime_type,
        entry.c.executable,
    ).where(
        tombstone_side(entry, trashed=False),
        entry.c.path == str(path),
    )
    return (await session.execute(stmt)).mappings().one_or_none()


async def _fetch_authoritative_body(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    entry_id: str,
    source: Source,
) -> tuple[str | bytes | None, bool]:
    if source == "bytes":
        blobs = tables.blobs
        stmt = select(blobs.c.data).where(blobs.c.entry_id == entry_id)
        return (await session.execute(stmt)).scalar_one_or_none(), True
    content = tables.content
    if profile.content_bytes:
        stmt = select(sql_cast(content.c.content, LargeBinary), func.typeof(content.c.content)).where(
            content.c.entry_id == entry_id
        )
        found = (await session.execute(stmt)).one_or_none()
        return (None, True) if found is None else (found[0], found[1] == "text")
    stmt = select(content.c.content).where(content.c.entry_id == entry_id)
    return (await session.execute(stmt)).scalar_one_or_none(), True


# ---------------------------------------------------------------------------
# Commit phase — byte-exact row locks and atomic advancement
# ---------------------------------------------------------------------------


async def _commit_acceptance(
    session: AsyncSession,
    host: EngineHost,
    candidate: _Candidate,
) -> Rows[Change]:
    tables, profile = host.tables, host.profile
    if not await _lock_entry(session, tables, candidate):
        return refused("accept_body", _conflict(candidate.path))
    if not await _lock_body(session, tables, profile, candidate):
        return refused("accept_body", _conflict(candidate.path))

    revision = await read_revision(session, tables)
    now = datetime.now(UTC)
    call_id = current_call_id()
    new_version = candidate.version + 1
    who = Authority.system()

    archived_version = await _record_versions(
        session, tables, candidate, new_version=new_version, who=who, revision=revision, now=now, call_id=call_id
    )
    await _update_entry(session, tables, candidate, new_version=new_version, now=now)
    if candidate.source == "bytes":
        await session.execute(delete(tables.content).where(tables.content.c.entry_id == candidate.entry_id))
    accepted = _accepted_text(candidate.path, candidate.source, candidate.text, candidate.metrics.content_hash)
    held = {candidate.entry_id: accepted}
    await store_fresh(session, tables, profile, host.membership_budget, held, candidate.derived)

    if (notes := notes_of(session)) is not None:
        notes.append(
            ChangeNote(
                "written",
                candidate.kind,
                candidate.entry_id,
                str(candidate.path),
                version_before=candidate.version,
                version_after=new_version,
                mime_before=candidate.mime_type,
                executable_before=candidate.executable,
            )
        )

    await seam("accept_body:after-history")

    field = body_field(candidate.source)
    archived_vid = vid_at(host.mint, candidate.entry_id, archived_version)
    finding = Finding(
        target=str(candidate.path),
        vid=archived_vid,
        version=archived_version,
        expected=candidate.old_hash,
        reason="mismatch",
        actual=candidate.metrics.content_hash,
        body_field=field,
    )
    obs = Change(
        path=candidate.path,
        kind="file",
        status="updated",
        version=new_version,
        vid=vid_at(host.mint, candidate.entry_id, new_version),
        content_hash=candidate.metrics.content_hash,
        size_bytes=candidate.metrics.size_bytes,
    )
    return Rows[Change](ops=("accept_body",), rows=(obs,), errors=[integrity_error(finding, severity=Severity.warning)])


async def _lock_entry(session: AsyncSession, tables: VFSTables, candidate: _Candidate) -> bool:
    entry = tables.entry
    body_ver_pred = (
        entry.c.body_version.is_(None)
        if candidate.body_version is None
        else entry.c.body_version == candidate.body_version
    )
    stmt = lock_rows(
        select(entry.c.entry_id).where(
            entry.c.entry_id == candidate.entry_id,
            tombstone_side(entry, trashed=False),
            entry.c.path == str(candidate.path),
            entry.c.version == candidate.version,
            body_ver_pred,
            entry.c.source == candidate.source,
            entry.c.content_hash == candidate.old_hash,
        )
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def _lock_body(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    candidate: _Candidate,
) -> bool:
    raw_param = bindparam("raw", value=candidate.raw_bytes, type_=LargeBinary())
    if candidate.source == "bytes":
        blobs = tables.blobs
        stmt = lock_rows(
            select(blobs.c.entry_id).where(blobs.c.entry_id == candidate.entry_id, blobs.c.data == raw_param)
        )
    else:
        content = tables.content
        if profile.body_slice == "blob_cast":
            where = (
                content.c.entry_id == candidate.entry_id,
                func.typeof(content.c.content) == "text",
                sql_cast(content.c.content, LargeBinary) == raw_param,
            )
        else:
            where = (
                content.c.entry_id == candidate.entry_id,
                func.convert_to(content.c.content, literal_column("'UTF8'"), type_=LargeBinary) == raw_param,
            )
        stmt = lock_rows(select(content.c.entry_id).where(*where))
    return (await session.execute(stmt)).scalar_one_or_none() is not None


async def _record_versions(
    session: AsyncSession,
    tables: VFSTables,
    candidate: _Candidate,
    *,
    new_version: int,
    who: Authority,
    revision: int,
    now: datetime,
    call_id: str | None = None,
) -> int:
    versions = tables.versions
    if candidate.body_version is not None:
        live_num = candidate.body_version
    else:
        found_live = (
            await session.execute(
                select(versions.c.version_number)
                .where(versions.c.entry_id == candidate.entry_id, versions.c.payload_kind == "live")
                .order_by(versions.c.version_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        live_num = int(found_live) if found_live is not None else candidate.version
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            update(versions)
            .where(versions.c.entry_id == candidate.entry_id, versions.c.version_number == live_num)
            .values(
                payload_kind="snapshot",
                content_hash=candidate.old_hash,
                size_bytes=candidate.metrics.size_bytes,
                lines=candidate.metrics.lines,
                source=candidate.source,
                content=candidate.text,
                version_diff=None,
                data=candidate.raw_bytes if candidate.source == "bytes" else None,
                accepted_as_version=new_version,
            )
        ),
    )
    if result.rowcount == 0:
        fallback = completed_fallback_row(
            candidate.entry_id,
            live_num,
            candidate.source,
            candidate.text,
            candidate.raw_bytes if candidate.source == "bytes" else None,
            candidate.old_hash,
            candidate.metrics.size_bytes,
            candidate.metrics.lines,
            who,
            revision,
            now,
        )
        fallback["accepted_as_version"] = new_version
        await session.execute(insert(versions).values(fallback))

    new_row = live_version_row(
        candidate.entry_id,
        new_version,
        source=candidate.source,
        content_hash=candidate.metrics.content_hash,
        lines=candidate.metrics.lines,
        size_bytes=candidate.metrics.size_bytes,
        who=who,
        revision=revision,
        now=now,
        lines_added=0 if candidate.source == "text" else None,
        lines_removed=0 if candidate.source == "text" else None,
        call_id=call_id,
    )
    await session.execute(insert(versions).values(new_row))
    return live_num


async def _update_entry(
    session: AsyncSession,
    tables: VFSTables,
    candidate: _Candidate,
    *,
    new_version: int,
    now: datetime,
) -> None:
    entry = tables.entry
    values: dict[str, Any] = {
        "version": new_version,
        "body_version": new_version,
        "content_hash": candidate.metrics.content_hash,
        "size_bytes": candidate.metrics.size_bytes,
        "lines": candidate.metrics.lines,
        "chunked": False,
        "encoded": False,
        "indexable": False,
        "indexed_epoch": None,
        "chunk_source_hash": None,
        "chunk_generation": None,
        "link_source_hash": None,
        "link_generation": None,
        "render_status": "pending" if candidate.source == "bytes" else None,
        "render_source_hash": None,
        "render_generation": None,
        "render_detail": None,
        "render_units": None,
        "media_width": None,
        "media_height": None,
        "updated_at": now,
    }
    await session.execute(update(entry).where(entry.c.entry_id == candidate.entry_id).values(**values))


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def _measure_prepare(item: tuple[str | bytes, bool, bool]) -> _PreparedBody:
    raw, is_text, text_affinity = item
    if not is_text:
        assert isinstance(raw, bytes)
        return _PreparedBody(raw, None, None, BodyMetrics(content_digest(raw), len(raw), 0))
    if isinstance(raw, bytes):
        digest = content_digest(raw)
        if not text_affinity:
            return _PreparedBody(raw, None, _UNUSABLE_AFFINITY, BodyMetrics(digest, len(raw), 0))
        try:
            text = raw.decode()
        except UnicodeDecodeError:
            return _PreparedBody(raw, None, UNDECODABLE_TEXT, BodyMetrics(digest, len(raw), 0))
        if "\x00" in text:
            return _PreparedBody(raw, None, _UNUSABLE_NUL, BodyMetrics(digest, len(raw), 0))
        return _PreparedBody(raw, text, None, BodyMetrics(digest, len(raw), line_count(text)))
    raw_bytes = raw.encode()
    unusable = _UNUSABLE_NUL if "\x00" in raw else None
    lines = 0 if unusable is not None else line_count(raw)
    return _PreparedBody(
        raw_bytes,
        None if unusable is not None else raw,
        unusable,
        BodyMetrics(content_digest(raw_bytes), len(raw_bytes), lines),
    )


def _prepare_size(item: tuple[str | bytes, bool, bool]) -> int:
    return len(item[0])


def _conflict(path: Path) -> ResultError:
    return classified(
        ErrorKind.conflict,
        path,
        detail="the file changed while accept_body was preparing; inspect the body again",
    )
