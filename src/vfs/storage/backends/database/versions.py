"""The version mint — the write and copy paths' one history writer.

Every file created, copied or replaced records a body-start row in
``vfs_versions`` credited to the authority that wrote that body, with
its edit timestamp, body source (``text`` or ``bytes``) and, for text
bodies, its line diff size (``lines_added``, ``lines_removed``).

A live body is stored once — in ``vfs_content`` or ``vfs_blobs``, never
duplicated in ``vfs_versions``: its ``vfs_versions`` row carries
``payload_kind="live"`` and null payloads, and ``vfs_entries.body_version``
points directly at its ``version_number``. When a later write, edit, append
or arbitration clobber replaces that body (or switches its source between
text and bytes), the mint runs under the held entry locks before the live
body tables are overwritten:

- It reads the pre-image body (reusing ``base.content`` / ``base.data``
  when already in hand, otherwise fetching in bytes-bounded pages).
- It completes the prior ``(entry_id, body_version)`` row in place with the
  replaced body (``payload_kind="snapshot"`` or ``"tail"``) and its measured
  metrics (recomputing the hash from the pre-image bytes if the live row
  ever lacked one), preserving that row's original version label, writer,
  subjects, timestamp and diff stats.
- It inserts the new ``payload_kind="live"`` row under the entry's new
  version, credited to the replacing authority with its subjects and
  computed text diff stats.

Directories mint nothing. Metadata-only updates, moves, ``chmod``,
deletes, restores and unchanged writes mint nothing and leave the
live-body row at its original body-start label.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, NamedTuple, cast

from sqlalchemy import bindparam, column, insert, select, update, values
from sqlalchemy import cast as sql_cast

from vfs.authority import Authority
from vfs.batching import byte_chunked
from vfs.call_ids import current_call_id
from vfs.models.entry import CONTENT_KINDS
from vfs.models.rows import vid_at
from vfs.models.version import MEASURE_OFFLOAD_BYTES, BodyField, PayloadKind, body_field, content_digest, line_count
from vfs.models.versioning import SNAPSHOT_INTERVAL, diff_line_count, line_diff_stats_batch
from vfs.offload import call_offloaded, offload_pool, offloaded_per_call
from vfs.results import ResultError, Severity
from vfs.storage.backends.database.authorized import ATTEMPT_KEY
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.dialects import (
    BLOB_PAGE_BYTES,
    chunked,
    raw_content,
    raw_text_bind,
    statement_budget,
    supports_values_update,
)
from vfs.storage.backends.database.integrity import Finding, FindingReason, integrity_error
from vfs.storage.backends.database.membership import membership, pair_select_statements
from vfs.storage.backends.database.revision import read_revision

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from sqlalchemy import Table, Update
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.media import Source
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.staging import StagedEntry
    from vfs.vid import Vid, VidMint


class _RawMetrics(NamedTuple):
    digest: str
    size_bytes: int
    lines: int
    decoded: str | None


class _DiffCandidate(NamedTuple):
    entry_id: str
    old: str
    new: str
    total_bytes: int


@dataclass
class _ArchiveQueue:
    """Buffers archived version completions and missing-head fallbacks for one page or replacing copy."""

    text_completions: list[dict[str, object]] = field(default_factory=list)
    binary_completions: list[dict[str, object]] = field(default_factory=list)
    fallback_texts: list[dict[str, object]] = field(default_factory=list)
    fallback_binaries: list[dict[str, object]] = field(default_factory=list)

    def archive(
        self,
        archived_version: int,
        entry_id: str,
        old_source: Source,
        content_hash: str,
        *,
        size_bytes: int,
        lines: int,
        stored_content: str | bytes | None,
        stored_data: bytes | None,
        payload_kind: PayloadKind = "snapshot",
    ) -> None:
        completion: dict[str, object] = {
            "b_entry_id": entry_id,
            "b_version_number": archived_version,
            "u_payload_kind": payload_kind,
            "u_content_hash": content_hash,
            "u_lines": lines,
            "u_size_bytes": size_bytes,
            "u_content": stored_content,
            "u_data": stored_data,
        }
        (self.binary_completions if old_source == "bytes" else self.text_completions).append(completion)

    async def apply(
        self,
        session: AsyncSession,
        tables: VFSTables,
        profile: DialectProfile,
        membership_budget: int,
        *,
        who: Authority,
        revision: int,
        now: datetime,
    ) -> None:
        """Apply queued completions in place and insert fallback rows where a head row was missing."""
        await _apply_completions(
            session,
            tables,
            profile,
            membership_budget,
            self.text_completions,
            self.binary_completions,
            who=who,
            revision=revision,
            now=now,
            fallback_texts=self.fallback_texts,
            fallback_binaries=self.fallback_binaries,
        )
        await _insert_fallback_texts(session, tables, profile, membership_budget, self.fallback_texts)
        for page in byte_chunked(self.fallback_binaries, _blob_size, BLOB_PAGE_BYTES):
            await bulk_insert(session, tables.versions, page)


# ---------------------------------------------------------------------------
# The mint
# ---------------------------------------------------------------------------


def live_version_row(
    entry_id: str,
    number: int,
    *,
    source: Source,
    content_hash: str,
    lines: int,
    size_bytes: int,
    who: Authority,
    revision: int,
    now: datetime,
    lines_added: int | None,
    lines_removed: int | None,
    call_id: str | None = None,
) -> dict[str, object]:
    """One live-body row: attribution, metrics and diff stats, zero duplicated body bytes."""
    return _version_row(
        entry_id,
        number,
        payload_kind="live",
        source=source,
        content_hash=content_hash,
        lines=lines,
        size_bytes=size_bytes,
        who=who,
        revision=revision,
        now=now,
        lines_added=lines_added,
        lines_removed=lines_removed,
        call_id=call_id,
    )


def completed_fallback_row(
    entry_id: str,
    number: int,
    source: Source,
    text: str | bytes | None,
    data: bytes | None,
    content_hash: str,
    size_bytes: int,
    lines: int,
    who: Authority,
    revision: int,
    now: datetime,
    *,
    payload_kind: PayloadKind = "snapshot",
) -> dict[str, object]:
    """Fallback archived row when a replaced entry lacked an existing live-body row."""
    return _version_row(
        entry_id,
        number,
        payload_kind=payload_kind,
        source=source,
        content_hash=content_hash,
        lines=lines,
        size_bytes=size_bytes,
        who=who,
        revision=revision,
        now=now,
        content=None if source == "bytes" else text,
        data=data if source == "bytes" else None,
    )


async def mint_versions(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    ordered: Sequence[StagedEntry],
    *,
    fresh_ids: frozenset[str],
    authority: Authority | None,
    now: datetime,
    mint: VidMint,
) -> tuple[frozenset[str], list[ResultError]]:
    """Record body-start version rows for created/replaced files; returns ``(minted_entry_ids, integrity_warnings)``."""
    files = [s for s in ordered if s.kind in CONTENT_KINDS]
    if not files:
        return frozenset(), []
    who = Authority.system() if authority is None else authority
    call_id = current_call_id()
    revision = await _grant_revision(session, tables)
    created = [s for s in files if s.entry_id in fresh_ids]
    replaced = [s for s in files if s.entry_id not in fresh_ids]
    minted_ids: set[str] = set()
    await _mint_created(session, tables, created, who=who, revision=revision, now=now, call_id=call_id)
    minted_ids.update(s.entry_id for s in created)
    warnings: list[ResultError] = []
    if replaced:
        replaced_ids, warnings = await _mint_replaced(
            session,
            tables,
            profile,
            membership_budget,
            replaced,
            who=who,
            revision=revision,
            now=now,
            mint=mint,
            call_id=call_id,
        )
        minted_ids.update(replaced_ids)
    return frozenset(minted_ids), warnings


async def mint_copied_versions(
    session: AsyncSession,
    tables: VFSTables,
    subtree: Sequence[RowMapping],
    id_map: Mapping[str, str],
    *,
    authority: Authority | None,
    now: datetime,
    text_lines: Mapping[str, int],
    body_hashes: Mapping[str, str],
) -> int:
    """Insert v1 live-body attribution rows for every copied file in *subtree*; the count minted."""
    bearing = [row for row in subtree if row["kind"] in CONTENT_KINDS]
    if not bearing:
        return 0
    who = Authority.system() if authority is None else authority
    call_id = current_call_id()
    revision = await _grant_revision(session, tables)
    rows: list[dict[str, object]] = []
    subjects: list[dict[str, object]] = []
    for row in bearing:
        dest_id = id_map[row["entry_id"]]
        source: Source = row["source"]
        digest = body_hashes.get(dest_id) or row["content_hash"] or content_digest(b"")
        added = text_lines.get(dest_id) if source == "text" else None
        removed = 0 if source == "text" and added is not None else None
        rows.append(
            live_version_row(
                dest_id,
                1,
                source=source,
                content_hash=digest,
                lines=row["lines"],
                size_bytes=row["size_bytes"],
                who=who,
                revision=revision,
                now=now,
                lines_added=added,
                lines_removed=removed,
                call_id=call_id,
            )
        )
        subjects.extend(_subject_rows(dest_id, 1, who))
    await bulk_insert(session, tables.versions, rows)
    await bulk_insert(session, tables.version_subjects, subjects)
    return len(rows)


async def digest_raw(raw: str | bytes) -> str:
    """Compute ``content_digest(raw)``, offloading bodies at or past ``MEASURE_OFFLOAD_BYTES``."""
    if len(raw) < MEASURE_OFFLOAD_BYTES:
        return content_digest(raw)
    return await call_offloaded(offload_pool(), partial(content_digest, raw))


async def mint_replaced_copy_version(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    dest: str,
    occupant: RowMapping,
    src_full: RowMapping,
    src_raw: str | bytes | None,
    occ_body: tuple[str | bytes | None, bytes | None] | None,
    authority: Authority | None,
    now: datetime,
    mint: VidMint,
) -> tuple[bool, list[ResultError]]:
    """Archive *occupant*'s displaced body and open a live-body version row for a replacing copy."""
    who = Authority.system() if authority is None else authority
    call_id = current_call_id()
    revision = await _grant_revision(session, tables)
    occ_id: str = occupant["entry_id"]
    old_version: int = occupant["version"]
    live_num: int | None = occupant["body_version"]
    if live_num is None:
        recovered = await _damaged_live_versions(session, tables, profile, membership_budget, [occ_id])
        archived_version = recovered.get(occ_id, old_version)
    else:
        archived_version = live_num
    if occ_body is None:
        (_, occ_text, occ_data) = (await _read_pre_images(session, tables, profile, [occ_id]))[0]
    else:
        occ_text, occ_data = occ_body
    old_source: Source = occupant["source"]
    new_source: Source = src_full["source"]
    field = body_field(old_source)
    occ_raw: str | bytes | None = occ_data if old_source == "bytes" else occ_text
    recorded_hash: str | None = occupant["content_hash"]
    src_actual_digest = await digest_raw(src_raw) if src_raw is not None else None
    src_decoded: str | None = None
    if new_source == "text" and src_raw is not None:
        if isinstance(src_raw, bytes):
            try:
                src_decoded = src_raw.decode()
            except UnicodeDecodeError:
                src_decoded = None
        else:
            src_decoded = src_raw

    warnings: list[ResultError] = []
    queue = _ArchiveQueue()
    occ_decoded: str | None = None
    occ_size = 0
    occ_lines = 0
    stored_content: str | bytes | None = None
    stored_data: bytes | None = None

    if occ_raw is None:
        warnings.append(
            _archive_warning(
                dest,
                vid_at(mint, occ_id, archived_version),
                archived_version,
                recorded_hash,
                "missing",
                None,
                field,
            )
        )
        archived_hash = recorded_hash if recorded_hash is not None else content_digest(b"")
    else:
        m = (await offloaded_per_call(offload_pool(), [(occ_raw, old_source == "text")], _measure_raw, size=_raw_size))[
            0
        ]
        occ_size, occ_lines, occ_decoded = m.size_bytes, m.lines, m.decoded
        archived_hash, healthy, warning = _classify_pre_image(
            dest, mint, occ_id, archived_version, recorded_hash, m.digest, field
        )
        if warning is not None:
            warnings.append(warning)
        elif (
            healthy
            and live_num is not None
            and old_source == new_source
            and src_actual_digest is not None
            and src_full["content_hash"] == src_actual_digest
            and m.digest == src_actual_digest
        ):
            return False, []
        stored_content, stored_data = _snapshot_payload(old_source, occ_raw, occ_decoded, profile)

    queue.archive(
        archived_version,
        occ_id,
        old_source,
        archived_hash,
        size_bytes=occ_size,
        lines=occ_lines,
        stored_content=stored_content,
        stored_data=stored_data,
    )
    diff_candidates: list[_DiffCandidate] = []
    if old_source == "text" and new_source == "text" and occ_decoded is not None and src_decoded is not None:
        diff_candidates.append(_DiffCandidate(occ_id, occ_decoded, src_decoded, occ_size + src_full["size_bytes"]))
    diff_stats = await _compute_diff_stats(diff_candidates)
    added, removed = diff_stats.get(occ_id, (None, None))
    new_version = old_version + 1
    new_hash = src_full["content_hash"] or src_actual_digest or content_digest(b"")
    live_row = live_version_row(
        occ_id,
        new_version,
        source=new_source,
        content_hash=new_hash,
        lines=src_full["lines"],
        size_bytes=src_full["size_bytes"],
        who=who,
        revision=revision,
        now=now,
        lines_added=added,
        lines_removed=removed,
        call_id=call_id,
    )
    await queue.apply(session, tables, profile, membership_budget, who=who, revision=revision, now=now)
    await bulk_insert(session, tables.versions, [live_row])
    await bulk_insert(session, tables.version_subjects, _subject_rows(occ_id, new_version, who))
    return True, warnings


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _mint_created(
    session: AsyncSession,
    tables: VFSTables,
    created: Sequence[StagedEntry],
    *,
    who: Authority,
    revision: int,
    now: datetime,
    call_id: str | None = None,
) -> int:
    """Insert v1 live-body rows for newly created files; zero body bytes stored."""
    if not created:
        return 0
    rows: list[dict[str, object]] = []
    subjects: list[dict[str, object]] = []
    for staged in created:
        assert staged.content_hash is not None
        added = diff_line_count(staged.content or "") if staged.source == "text" else None
        removed = 0 if staged.source == "text" else None
        rows.append(
            live_version_row(
                staged.entry_id,
                staged.version,
                source=staged.source,
                content_hash=staged.content_hash,
                lines=staged.lines,
                size_bytes=staged.size_bytes,
                who=who,
                revision=revision,
                now=now,
                lines_added=added,
                lines_removed=removed,
                call_id=call_id,
            )
        )
        subjects.extend(_subject_rows(staged.entry_id, staged.version, who))
    await bulk_insert(session, tables.versions, rows)
    await bulk_insert(session, tables.version_subjects, subjects)
    return len(rows)


async def _mint_replaced(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    replaced: Sequence[StagedEntry],
    *,
    who: Authority,
    revision: int,
    now: datetime,
    mint: VidMint,
    call_id: str | None = None,
) -> tuple[set[str], list[ResultError]]:
    """Complete prior live-body rows in place and open new live-body rows for *replaced*."""
    by_id = {staged.entry_id: staged for staged in replaced}
    ordered = [by_id[entry_id] for entry_id in sorted(by_id)]
    in_hand = [s for s in ordered if s.base is not None and (s.base.content is not None or s.base.data is not None)]
    minted_ids: set[str] = set()
    warnings: list[ResultError] = []
    for page in byte_chunked(in_hand, _pre_image_size, BLOB_PAGE_BYTES):
        for slice_entries in chunked(page, membership_budget):
            held: list[tuple[str, str | bytes | None, bytes | None]] = [
                (s.entry_id, s.base.content, s.base.data) for s in slice_entries if s.base is not None
            ]
            added_ids, page_warnings = await _mint_replaced_page(
                session,
                tables,
                profile,
                membership_budget,
                held,
                by_id,
                who=who,
                revision=revision,
                now=now,
                mint=mint,
                call_id=call_id,
            )
            minted_ids.update(added_ids)
            warnings.extend(page_warnings)
    unread = [s for s in ordered if s.base is None or (s.base.content is None and s.base.data is None)]
    for page in byte_chunked(unread, _pre_image_size, BLOB_PAGE_BYTES):
        for slice_entries in chunked(page, membership_budget):
            sources = {staged.base.source if staged.base is not None else None for staged in slice_entries}
            only_source = next(iter(sources)) if len(sources) == 1 else None
            ids = [staged.entry_id for staged in slice_entries]
            bodies = await _read_pre_images(session, tables, profile, ids, source=only_source)
            added_ids, page_warnings = await _mint_replaced_page(
                session,
                tables,
                profile,
                membership_budget,
                bodies,
                by_id,
                who=who,
                revision=revision,
                now=now,
                mint=mint,
                call_id=call_id,
            )
            minted_ids.update(added_ids)
            warnings.extend(page_warnings)
    return minted_ids, warnings


async def _read_pre_images(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    ids: Sequence[str],
    *,
    source: Source | None = None,
) -> list[tuple[str, str | bytes | None, bytes | None]]:
    """Read one page of pre-image bodies from the live body tables (raw bytes for SQLite text)."""
    if source == "text":
        content = tables.content
        stmt = select(content.c.entry_id, raw_content(content.c.content, profile)).where(
            membership(content.c.entry_id, ids, profile)
        )
        found = {row.entry_id: row.content for row in await session.execute(stmt)}
        return [(entry_id, found.get(entry_id), None) for entry_id in ids]
    if source == "bytes":
        blobs = tables.blobs
        stmt = select(blobs.c.entry_id, blobs.c.data).where(membership(blobs.c.entry_id, ids, profile))
        found_blobs = {row.entry_id: row.data for row in await session.execute(stmt)}
        return [(entry_id, None, found_blobs.get(entry_id)) for entry_id in ids]
    entry, content, blobs = tables.entry, tables.content, tables.blobs
    content_col = raw_content(content.c.content, profile)
    stmt = (
        select(entry.c.entry_id, content_col, blobs.c.data)
        .select_from(tables.bodies_joined(content=True, data=True))
        .where(membership(entry.c.entry_id, ids, profile))
    )
    return [(row.entry_id, row.content, row.data) for row in await session.execute(stmt)]


async def _mint_replaced_page(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    bodies: Sequence[tuple[str, str | bytes | None, bytes | None]],
    by_id: Mapping[str, StagedEntry],
    *,
    who: Authority,
    revision: int,
    now: datetime,
    mint: VidMint,
    call_id: str | None = None,
) -> tuple[list[str], list[ResultError]]:
    """Complete replaced live-body rows and insert new live-body rows for one page of *bodies*."""
    queue = _ArchiveQueue()
    new_live_entries: list[StagedEntry] = []
    diff_candidates: list[_DiffCandidate] = []
    warnings: list[ResultError] = []

    to_measure: list[tuple[str, str | bytes, bool]] = []
    for entry_id, text_val, data_val in bodies:
        staged = by_id[entry_id]
        base = staged.base
        base_source = base.source if base is not None else None
        old_source: Source = base_source or ("bytes" if data_val is not None else "text")
        raw_body: str | bytes | None = data_val if old_source == "bytes" else text_val
        if raw_body is not None and not (base is not None and base.verified):
            to_measure.append((entry_id, raw_body, old_source == "text"))

    measured_by_id: dict[str, _RawMetrics] = {}
    if to_measure:
        work = [(raw_body, is_text) for _, raw_body, is_text in to_measure]
        outcomes = await offloaded_per_call(offload_pool(), work, _measure_raw, size=_raw_size)
        measured_by_id = {entry_id: outcome for (entry_id, _, _), outcome in zip(to_measure, outcomes, strict=True)}

    damaged_ids = [
        entry_id for entry_id, _, _ in bodies if (base := by_id[entry_id].base) is None or base.body_version is None
    ]
    recovered_live = (
        await _damaged_live_versions(session, tables, profile, membership_budget, damaged_ids) if damaged_ids else {}
    )

    for entry_id, text_val, data_val in bodies:
        staged = by_id[entry_id]
        base = staged.base
        live_num = base.body_version if base is not None else None
        old_version = base.version if base is not None else staged.version - 1
        archived_version = live_num if live_num is not None else recovered_live.get(entry_id, old_version)
        old_source = (base.source if base is not None else None) or ("bytes" if data_val is not None else "text")
        field = body_field(old_source)
        raw_body = data_val if old_source == "bytes" else text_val
        recorded_hash = base.content_hash if base is not None else None

        if raw_body is None:
            warnings.append(
                _archive_warning(
                    str(staged.path),
                    vid_at(mint, entry_id, archived_version),
                    archived_version,
                    recorded_hash,
                    "missing",
                    None,
                    field,
                )
            )
            archived_hash = recorded_hash if recorded_hash is not None else content_digest(b"")
            queue.archive(
                archived_version,
                entry_id,
                old_source,
                archived_hash,
                size_bytes=0,
                lines=0,
                stored_content=None,
                stored_data=None,
            )
            new_live_entries.append(staged)
            continue

        if base is not None and base.verified and recorded_hash is not None:
            m = _RawMetrics(
                recorded_hash,
                base.size_bytes or 0,
                base.lines or 0,
                text_val if isinstance(text_val, str) else None,
            )
        else:
            m = measured_by_id[entry_id]

        archived_hash, healthy, warning = _classify_pre_image(
            str(staged.path), mint, entry_id, archived_version, recorded_hash, m.digest, field
        )
        if warning is not None:
            warnings.append(warning)
        elif healthy and live_num is not None and old_source == staged.source and m.digest == staged.content_hash:
            continue

        stored_content, stored_data, payload_kind = await _select_archived_payload(
            session,
            tables,
            profile,
            entry_id,
            staged,
            live_num,
            old_source,
            raw_body,
            m,
            healthy=healthy,
        )
        queue.archive(
            archived_version,
            entry_id,
            old_source,
            archived_hash,
            size_bytes=m.size_bytes,
            lines=m.lines,
            stored_content=stored_content,
            stored_data=stored_data,
            payload_kind=payload_kind,
        )
        if old_source == "text" and staged.source == "text" and m.decoded is not None and staged.content is not None:
            diff_candidates.append(
                _DiffCandidate(entry_id, m.decoded, staged.content, m.size_bytes + staged.size_bytes)
            )
        new_live_entries.append(staged)

    diff_stats = await _compute_diff_stats(diff_candidates)
    new_live_rows: list[dict[str, object]] = []
    subjects: list[dict[str, object]] = []
    for staged in new_live_entries:
        assert staged.content_hash is not None
        added, removed = diff_stats.get(staged.entry_id, (None, None))
        new_live_rows.append(
            live_version_row(
                staged.entry_id,
                staged.version,
                source=staged.source,
                content_hash=staged.content_hash,
                lines=staged.lines,
                size_bytes=staged.size_bytes,
                who=who,
                revision=revision,
                now=now,
                lines_added=added,
                lines_removed=removed,
                call_id=call_id,
            )
        )
        subjects.extend(_subject_rows(staged.entry_id, staged.version, who))

    await queue.apply(session, tables, profile, membership_budget, who=who, revision=revision, now=now)
    await bulk_insert(session, tables.versions, new_live_rows)
    await bulk_insert(session, tables.version_subjects, subjects)
    return [staged.entry_id for staged in new_live_entries], warnings


async def _recent_archived_meta(
    session: AsyncSession, tables: VFSTables, entry_id: str, live_num: int
) -> list[RowMapping]:
    """Fetch up to ``SNAPSHOT_INTERVAL`` archived metadata rows below *live_num* in descending order."""
    v = tables.versions
    stmt = (
        select(
            v.c.version_number,
            v.c.payload_kind,
            v.c.source,
            v.c.size_bytes,
            v.c.content_hash,
            v.c.content.is_not(None).label("has_content"),
            v.c.data.is_not(None).label("has_data"),
            v.c.accepted_as_version.is_(None).label("not_accepted"),
        )
        .where(v.c.entry_id == entry_id, v.c.payload_kind != "live", v.c.version_number < live_num)
        .order_by(v.c.version_number.desc())
        .limit(SNAPSHOT_INTERVAL - 1)
    )
    return list((await session.execute(stmt)).mappings())


def _tail_anchor(
    recent: Sequence[Mapping[Any, Any]], old_source: Source, live_size: int
) -> tuple[int, str, list[tuple[int, int]]] | None:
    """Return ``(prev_size, prev_hash, chain_steps)`` when *recent* holds a valid anchor within the interval."""
    if not recent:
        return None
    prev = recent[0]
    prev_size = int(prev["size_bytes"])
    if prev["source"] != old_source or prev_size < 0 or prev_size > live_size:
        return None
    payload_flag = "has_data" if old_source == "bytes" else "has_content"
    steps_desc: list[tuple[int, int]] = []
    upper_size = live_size
    for row in recent[: SNAPSHOT_INTERVAL - 1]:
        row_size = int(row["size_bytes"])
        if (
            row["source"] != old_source
            or not row["not_accepted"]
            or not row[payload_flag]
            or row_size < 0
            or row_size > upper_size
        ):
            return None
        upper_size = row_size
        steps_desc.append((int(row["version_number"]), row_size))
        kind = row["payload_kind"]
        if kind == "snapshot":
            steps_desc.reverse()
            return (prev_size, str(prev["content_hash"]), steps_desc)
        if kind != "tail":
            return None
    return None


async def _fetch_chain_payloads(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    entry_id: str,
    anchor_vnum: int,
    prev_vnum: int,
    source: Source,
) -> dict[int, object]:
    """Fetch stored payloads for archived rows in ``[anchor_vnum, prev_vnum]``."""
    v = tables.versions
    body_col = v.c.data.label("body") if source == "bytes" else raw_content(v.c.content, profile, label="body")
    stmt = (
        select(v.c.version_number, body_col)
        .where(
            v.c.entry_id == entry_id,
            v.c.payload_kind != "live",
            v.c.version_number >= anchor_vnum,
            v.c.version_number <= prev_vnum,
        )
        .order_by(v.c.version_number.asc())
    )
    return {int(row.version_number): row.body for row in await session.execute(stmt) if row.body is not None}


def _prove_and_slice_tail(
    raw_body: str | bytes,
    *,
    is_text: bool,
    prev_size: int,
    prev_hash: str,
    chain_steps: Sequence[tuple[int, int]],
    payloads: Mapping[int, object],
    want_bytes: bool,
) -> tuple[str | bytes | None, bytes | None] | None:
    """Prove every row in *chain_steps* matches *raw_body*'s prefix and return the stored tail slice."""
    occ_bytes = raw_body.encode() if isinstance(raw_body, str) else raw_body
    if not chain_steps or prev_size > len(occ_bytes):
        return None
    expect_bytes = not is_text or want_bytes
    mv = memoryview(occ_bytes)
    offset = 0
    for vnum, end_size in chain_steps:
        piece = payloads.get(vnum)
        expected_len = end_size - offset
        if expect_bytes:
            if not isinstance(piece, bytes):
                return None
            piece_bytes = piece
        else:
            if not isinstance(piece, str) or len(piece) > expected_len or 4 * len(piece) < expected_len:
                return None
            piece_bytes = piece.encode()
        if len(piece_bytes) != expected_len or mv[offset:end_size] != piece_bytes:
            return None
        offset = end_size
    if offset != prev_size or hashlib.sha256(mv[:prev_size]).hexdigest() != prev_hash:
        return None
    tail_bytes = occ_bytes[prev_size:]
    if not is_text:
        return None, tail_bytes
    try:
        tail_text = tail_bytes.decode()
    except UnicodeDecodeError:
        return None
    return (tail_bytes if want_bytes else tail_text), None


def _classify_pre_image(
    target: str,
    mint: VidMint,
    entry_id: str,
    archived_version: int,
    recorded_hash: str | None,
    actual_digest: str,
    field: BodyField,
) -> tuple[str, bool, ResultError | None]:
    """Compare a pre-image body's actual digest to its recorded hash; returns ``(archived_hash, healthy, warning)``."""
    if recorded_hash is None:
        return (
            actual_digest,
            False,
            _archive_warning(
                target, vid_at(mint, entry_id, archived_version), archived_version, None, "unhashed", None, field
            ),
        )
    if actual_digest != recorded_hash:
        return (
            recorded_hash,
            False,
            _archive_warning(
                target,
                vid_at(mint, entry_id, archived_version),
                archived_version,
                recorded_hash,
                "mismatch",
                actual_digest,
                field,
            ),
        )
    return recorded_hash, True, None


def _snapshot_payload(
    old_source: Source, raw_body: str | bytes, decoded: str | None, profile: DialectProfile
) -> tuple[str | bytes | None, bytes | None]:
    """Shape a full pre-image body into the ``(content, data)`` pair stored on a snapshot version row."""
    if old_source == "bytes":
        assert isinstance(raw_body, bytes)
        return None, raw_body
    if profile.content_bytes:
        return (raw_body.encode() if isinstance(raw_body, str) else raw_body), None
    return decoded, None


async def _select_archived_payload(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    entry_id: str,
    staged: StagedEntry,
    live_num: int | None,
    old_source: Source,
    raw_body: str | bytes,
    metrics: _RawMetrics,
    *,
    healthy: bool,
) -> tuple[str | bytes | None, bytes | None, PayloadKind]:
    """Choose between an append-tail slice and a full snapshot payload for a replaced body."""
    if healthy and staged.is_append and live_num is not None and live_num > 1 and old_source == staged.source:
        recent = await _recent_archived_meta(session, tables, entry_id, live_num)
        anchor = _tail_anchor(recent, old_source, metrics.size_bytes)
        if anchor is not None:
            prev_size, prev_hash, chain_steps = anchor
            payloads = await _fetch_chain_payloads(
                session, tables, profile, entry_id, chain_steps[0][0], chain_steps[-1][0], old_source
            )
            work = partial(
                _prove_and_slice_tail,
                raw_body,
                is_text=old_source == "text",
                prev_size=prev_size,
                prev_hash=prev_hash,
                chain_steps=chain_steps,
                payloads=payloads,
                want_bytes=profile.content_bytes,
            )
            sliced = (
                await call_offloaded(offload_pool(), work) if metrics.size_bytes >= MEASURE_OFFLOAD_BYTES else work()
            )
            if sliced is not None:
                return sliced[0], sliced[1], "tail"
    stored_content, stored_data = _snapshot_payload(old_source, raw_body, metrics.decoded, profile)
    return stored_content, stored_data, "snapshot"


async def _damaged_live_versions(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
) -> dict[str, int]:
    """Slow-path recovery of existing ``payload_kind='live'`` rows for damaged entries lacking ``body_version``."""
    v = tables.versions
    out: dict[str, int] = {}
    for chunk in chunked(entry_ids, membership_budget):
        stmt = select(v.c.entry_id, v.c.version_number).where(
            membership(v.c.entry_id, chunk, profile), v.c.payload_kind == "live"
        )
        for row in await session.execute(stmt):
            prev = out.get(row.entry_id)
            if prev is None or row.version_number > prev:
                out[row.entry_id] = int(row.version_number)
    return out


def _completion_values_stmt(versions: Table, rows: Sequence[tuple[object, ...]]) -> Update:
    """One set-based ``VALUES``-join completion ``UPDATE … RETURNING entry_id, version_number`` over *rows*."""
    incoming = values(
        column("v_eid", versions.c.entry_id.type),
        column("v_ver", versions.c.version_number.type),
        column("v_kind", versions.c.payload_kind.type),
        column("v_hash", versions.c.content_hash.type),
        column("v_lines", versions.c.lines.type),
        column("v_size", versions.c.size_bytes.type),
        column("v_content", versions.c.content.type),
        column("v_data", versions.c.data.type),
        name="incoming",
    ).data(list(rows))
    return (
        update(versions)
        .where(versions.c.entry_id == incoming.c.v_eid, versions.c.version_number == incoming.c.v_ver)
        .values(
            payload_kind=incoming.c.v_kind,
            content_hash=incoming.c.v_hash,
            lines=sql_cast(incoming.c.v_lines, versions.c.lines.type),
            size_bytes=sql_cast(incoming.c.v_size, versions.c.size_bytes.type),
            content=incoming.c.v_content,
            data=sql_cast(incoming.c.v_data, versions.c.data.type),
        )
        .returning(versions.c.entry_id, versions.c.version_number)
    )


def _completion_to_fallback(
    item: Mapping[str, object], source: Source, who: Authority, revision: int, now: datetime
) -> dict[str, object]:
    """Turn a completion whose ``vfs_versions`` head row was missing into a fallback insert row."""
    return completed_fallback_row(
        cast("str", item["b_entry_id"]),
        cast("int", item["b_version_number"]),
        source,
        cast("str | bytes | None", item["u_content"]),
        cast("bytes | None", item["u_data"]),
        cast("str", item["u_content_hash"]),
        cast("int", item["u_size_bytes"]),
        cast("int", item["u_lines"]),
        who,
        revision,
        now,
        payload_kind=cast("PayloadKind", item["u_payload_kind"]),
    )


async def _apply_completions(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    text_completions: Sequence[dict[str, object]],
    binary_completions: Sequence[dict[str, object]],
    *,
    who: Authority,
    revision: int,
    now: datetime,
    fallback_texts: list[dict[str, object]],
    fallback_binaries: list[dict[str, object]],
) -> None:
    """Update completed live-body rows in place in bounded batches, falling back if a head row was missing."""
    if not text_completions and not binary_completions:
        return
    versions = tables.versions
    dialect = session.get_bind().dialect
    parameter_budget = int(getattr(dialect, "insertmanyvalues_max_parameters", None) or 32_700)
    groups: list[tuple[Source, Sequence[dict[str, object]], Any, list[dict[str, object]]]] = [
        ("text", text_completions, _completion_text_size, fallback_texts),
        ("bytes", binary_completions, _completion_blob_size, fallback_binaries),
    ]
    if supports_values_update(profile, dialect):
        for source, items, size_fn, fallbacks in groups:
            if not items:
                continue
            for page in byte_chunked(items, size_fn, BLOB_PAGE_BYTES):
                tuples = [
                    (
                        item["b_entry_id"],
                        item["b_version_number"],
                        item["u_payload_kind"],
                        item["u_content_hash"],
                        item["u_lines"],
                        item["u_size_bytes"],
                        item["u_content"],
                        item["u_data"],
                    )
                    for item in page
                ]
                per_statement = (
                    1
                    if len(tuples) == 1
                    else statement_budget(
                        lambda probe: _completion_values_stmt(versions, probe),
                        tuples[0],
                        dialect,
                        parameter_budget=parameter_budget,
                        row_width=len(tuples[0]),
                        row_cap=membership_budget,
                    )
                )
                for chunk_items, chunk_tuples in zip(
                    chunked(page, per_statement), chunked(tuples, per_statement), strict=True
                ):
                    result = await session.execute(_completion_values_stmt(versions, chunk_tuples))
                    matched = {(row.entry_id, row.version_number) for row in result}
                    for item in chunk_items:
                        if (item["b_entry_id"], item["b_version_number"]) not in matched:
                            fallbacks.append(_completion_to_fallback(item, source, who, revision, now))
        return

    content_expr = raw_text_bind("u_content") if profile.content_bytes else bindparam("u_content")
    fill_stmt = (
        update(versions)
        .where(
            versions.c.entry_id == bindparam("b_entry_id"),
            versions.c.version_number == bindparam("b_version_number"),
        )
        .values(
            payload_kind=bindparam("u_payload_kind"),
            content_hash=bindparam("u_content_hash"),
            lines=bindparam("u_lines"),
            size_bytes=bindparam("u_size_bytes"),
            content=content_expr,
            data=bindparam("u_data"),
        )
    )
    multi_rowcount = bool(getattr(dialect, "supports_sane_multi_rowcount", False))
    single_rowcount = bool(getattr(dialect, "supports_sane_rowcount", False))
    for source, items, size_fn, fallbacks in groups:
        for page in byte_chunked(items, size_fn, BLOB_PAGE_BYTES):
            for chunk in chunked(page, membership_budget):
                batch = list(chunk)
                if not multi_rowcount and single_rowcount:
                    for item in batch:
                        res = cast("CursorResult[Any]", await session.execute(fill_stmt, item))
                        if res.rowcount == 0:
                            fallbacks.append(_completion_to_fallback(item, source, who, revision, now))
                    continue
                result = cast("CursorResult[Any]", await session.execute(fill_stmt, batch))
                if multi_rowcount and result.rowcount == len(batch):
                    continue
                if multi_rowcount and len(batch) == 1 and result.rowcount == 0:
                    fallbacks.append(_completion_to_fallback(batch[0], source, who, revision, now))
                    continue
                pairs = [(item["b_entry_id"], item["b_version_number"]) for item in batch]
                present: set[tuple[str, int]] = set()
                for probe in pair_select_statements(
                    versions.c.entry_id,
                    versions.c.version_number,
                    (versions.c.entry_id, versions.c.version_number),
                    profile,
                    parameter_budget,
                    membership_budget,
                    pairs,
                ):
                    for row in await session.execute(probe):
                        present.add((row.entry_id, row.version_number))
                for item in batch:
                    if (item["b_entry_id"], item["b_version_number"]) not in present:
                        fallbacks.append(_completion_to_fallback(item, source, who, revision, now))


async def _insert_fallback_texts(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    fallback_texts: Sequence[dict[str, object]],
) -> None:
    if not fallback_texts:
        return
    if not profile.content_bytes:
        await bulk_insert(session, tables.versions, list(fallback_texts))
        return
    binds = {key: (raw_text_bind() if key == "content" else bindparam(key)) for key in fallback_texts[0]}
    stmt = insert(tables.versions).values(**binds)
    for page in byte_chunked(fallback_texts, _fallback_text_size, BLOB_PAGE_BYTES):
        for chunk in chunked(page, membership_budget):
            await session.execute(stmt, list(chunk))


async def _compute_diff_stats(
    candidates: Sequence[_DiffCandidate],
) -> dict[str, tuple[int | None, int | None]]:
    """Compute ``(lines_added, lines_removed)`` for text replacements, offloading heavy UTF-8 batches."""
    if not candidates:
        return {}
    pairs = [(c.old, c.new) for c in candidates]
    total_bytes = sum(c.total_bytes for c in candidates)
    if total_bytes >= MEASURE_OFFLOAD_BYTES:
        computed = await call_offloaded(offload_pool(), partial(line_diff_stats_batch, pairs))
    else:
        computed = line_diff_stats_batch(pairs)
    return {
        candidate.entry_id: ((None, None) if stats is None else stats)
        for candidate, stats in zip(candidates, computed, strict=True)
    }


def _version_row(
    entry_id: str,
    number: int,
    *,
    payload_kind: PayloadKind,
    source: Source,
    content_hash: str,
    lines: int,
    size_bytes: int,
    who: Authority,
    revision: int,
    now: datetime,
    lines_added: int | None = None,
    lines_removed: int | None = None,
    call_id: str | None = None,
    content: str | bytes | None = None,
    data: bytes | None = None,
) -> dict[str, object]:
    """One ``vfs_versions`` insert dict — shared by live rows and missing-head fallbacks."""
    return {
        "entry_id": entry_id,
        "version_number": number,
        "payload_kind": payload_kind,
        "content_hash": content_hash,
        "lines": lines,
        "size_bytes": size_bytes,
        "actor": who.actor.sub,
        "provenance": who.provenance,
        "source_identity": who.source_identity,
        "grant_revision": revision,
        "created_at": now,
        "source": source,
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "accepted_as_version": None,
        "call_id": call_id,
        "content": content,
        "version_diff": None,
        "data": data,
    }


def _archive_warning(
    target: str,
    vid: Vid,
    version: int,
    expected: str | None,
    reason: FindingReason,
    actual: str | None,
    field: BodyField,
) -> ResultError:
    """Build the integrity warning attached when a write or copy archives a damaged pre-image."""
    return integrity_error(
        Finding(
            target=target,
            vid=vid,
            version=version,
            expected=expected,
            reason=reason,
            actual=actual,
            body_field=field,
        ),
        severity=Severity.warning,
    )


def _measure_raw(item: tuple[str | bytes, bool]) -> _RawMetrics:
    raw, is_text = item
    digest = content_digest(raw)
    if not is_text:
        assert isinstance(raw, bytes)
        return _RawMetrics(digest, len(raw), 0, None)
    if isinstance(raw, bytes):
        try:
            decoded: str | None = raw.decode()
        except UnicodeDecodeError:
            decoded = None
        return _RawMetrics(digest, len(raw), line_count(raw), decoded)
    return _RawMetrics(digest, len(raw.encode()), line_count(raw), raw)


def _raw_size(item: tuple[str | bytes, bool]) -> int:
    return len(item[0])


def _fallback_text_size(row: Mapping[str, object]) -> int:
    value = row.get("content")
    return len(value) if isinstance(value, bytes) else 0


def _subject_rows(entry_id: str, number: int, who: Authority) -> list[dict[str, object]]:
    """One side-table row per subject the write was done for; none under the system actor."""
    return [
        {"entry_id": entry_id, "version_number": number, "principal_id": principal} for principal in who.subject_names
    ]


def _pre_image_size(staged: StagedEntry) -> int:
    """What a replaced body costs a read page: its size at snapshot, or a whole page when the snapshot never saw it."""
    return BLOB_PAGE_BYTES if staged.base is None or staged.base.size_bytes is None else staged.base.size_bytes


def _blob_size(row: Mapping[str, object]) -> int:
    data = row["data"]
    return len(data) if isinstance(data, bytes) else 0


def _completion_blob_size(row: Mapping[str, object]) -> int:
    data = row["u_data"]
    return len(data) if isinstance(data, bytes) else 0


def _completion_text_size(row: Mapping[str, object]) -> int:
    size = row["u_size_bytes"]
    assert isinstance(size, int)
    return size


async def _grant_revision(session: AsyncSession, tables: VFSTables) -> int:
    """Reuse the grant revision already read by a fenced gate when present, else read ``vfs_meta``."""
    attempt = session.info.get(ATTEMPT_KEY)
    if attempt is not None and attempt.basis is not None:
        return attempt.basis.revision
    return await read_revision(session, tables)
