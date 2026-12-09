"""The version mint — the write and copy paths' one history writer.

Every file created, copied or replaced records a body-start row in
``vfs_versions`` credited to the authority that wrote that body, with
its edit timestamp, body source (``text`` or ``bytes``) and, for text
bodies, its line diff size (``lines_added``, ``lines_removed``).

A live body is stored once — in ``vfs_content`` or ``vfs_blobs``, never
duplicated in ``vfs_versions``: its ``vfs_versions`` row carries
``body_is_live=True``, ``is_snapshot=True`` and null payloads. When a
later write, edit, append or arbitration clobber replaces that body (or
switches its source between text and bytes), the mint runs under the
held entry locks before the live body tables are overwritten:

- It reads the pre-image body (reusing ``base_content`` / ``base_data``
  when already in hand, otherwise fetching in bytes-bounded pages).
- It completes the prior ``body_is_live=True`` row in place with the
  replaced body and its measured metrics (recomputing the hash from the
  pre-image bytes if the live row ever lacked one), preserving that
  row's original version label, writer, subjects, timestamp and diff
  stats.
- It inserts the new ``body_is_live=True`` row under the entry's new
  version, credited to the replacing authority with its subjects and
  computed text diff stats.

Directories mint nothing. Metadata-only updates, moves, ``chmod``,
deletes, restores and unchanged writes mint nothing and leave the
live-body row at its original body-start label.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from sqlalchemy import bindparam, select, update

from vfs.authority import Authority
from vfs.batching import byte_chunked
from vfs.models.entry import CONTENT_KINDS
from vfs.models.version import content_digest, measure_bytes, measure_text
from vfs.models.versioning import line_diff_stats
from vfs.offload import offload_pool, offloaded_per_call
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.dialects import BLOB_PAGE_BYTES, chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.revision import read_revision

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.media import Source
    from vfs.models.rows import VFSTables
    from vfs.models.version import BodyMetrics
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.staging import StagedEntry

# Combined UTF-8 byte ceiling (old + new) above which a text replacement
# skips diff-stat calculation and stores None so huge files never stall a batch.
DIFF_STATS_MAX_BYTES: Final = 1_048_576


# ---------------------------------------------------------------------------
# The mint
# ---------------------------------------------------------------------------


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
) -> int:
    """Record body-start version rows for every file created or replaced in *ordered*; the count minted."""
    files = [s for s in ordered if s.kind in CONTENT_KINDS]
    if not files:
        return 0
    who = Authority.system() if authority is None else authority
    revision = await read_revision(session, tables)
    created = [s for s in files if s.entry_id in fresh_ids]
    replaced = [s for s in files if s.entry_id not in fresh_ids]
    minted = await _mint_created(session, tables, created, who=who, revision=revision, now=now)
    if replaced:
        minted += await _mint_replaced(
            session, tables, profile, membership_budget, replaced, who=who, revision=revision, now=now
        )
    return minted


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
    revision = await read_revision(session, tables)
    rows: list[dict[str, object]] = []
    subjects: list[dict[str, object]] = []
    for row in bearing:
        dest_id = id_map[row["entry_id"]]
        source: Source = row["source"]
        digest = body_hashes.get(dest_id) or row["content_hash"] or content_digest(b"")
        added = text_lines.get(dest_id) if source == "text" else None
        removed = 0 if source == "text" and added is not None else None
        rows.append(
            _live_row(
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
            )
        )
        subjects.extend(_subject_rows(dest_id, 1, who))
    await bulk_insert(session, tables.versions, rows)
    await bulk_insert(session, tables.version_subjects, subjects)
    return len(rows)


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
) -> int:
    """Insert v1 live-body rows for newly created files; zero body bytes stored."""
    if not created:
        return 0
    rows: list[dict[str, object]] = []
    subjects: list[dict[str, object]] = []
    for staged in created:
        digest = staged.content_hash or content_digest(
            staged.data if staged.source == "bytes" and staged.data is not None else (staged.content or "")
        )
        added = len((staged.content or "").splitlines(keepends=True)) if staged.source == "text" else None
        removed = 0 if staged.source == "text" else None
        rows.append(
            _live_row(
                staged.entry_id,
                staged.version,
                source=staged.source,
                content_hash=digest,
                lines=staged.lines,
                size_bytes=staged.size_bytes,
                who=who,
                revision=revision,
                now=now,
                lines_added=added,
                lines_removed=removed,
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
) -> int:
    """Complete prior live-body rows in place and open new live-body rows for *replaced*."""
    by_id = {staged.entry_id: staged for staged in replaced}
    ordered = [by_id[entry_id] for entry_id in sorted(by_id)]
    live_versions = await _live_version_numbers(
        session, tables, profile, membership_budget, [s.entry_id for s in ordered]
    )
    in_hand = [s for s in ordered if s.base_content is not None or s.base_data is not None]
    held = [(s.entry_id, s.base_content, s.base_data) for s in in_hand]
    minted = await _mint_replaced_page(session, tables, held, by_id, live_versions, who=who, revision=revision, now=now)
    unread = [s for s in ordered if s.base_content is None and s.base_data is None]
    for page in byte_chunked(unread, _pre_image_size, BLOB_PAGE_BYTES):
        for ids in chunked([staged.entry_id for staged in page], membership_budget):
            bodies = await _read_pre_images(session, tables, profile, ids)
            minted += await _mint_replaced_page(
                session, tables, bodies, by_id, live_versions, who=who, revision=revision, now=now
            )
    return minted


async def _live_version_numbers(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
) -> dict[str, int]:
    """Return ``entry_id -> version_number`` for each existing ``body_is_live=True`` row."""
    versions = tables.versions
    found: dict[str, int] = {}
    for ids in chunked(entry_ids, membership_budget):
        stmt = select(versions.c.entry_id, versions.c.version_number).where(
            membership(versions.c.entry_id, ids, profile),
            versions.c.body_is_live.is_(True),
        )
        for row in await session.execute(stmt):
            found[row.entry_id] = row.version_number
    return found


async def _read_pre_images(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    ids: Sequence[str],
) -> list[tuple[str, str | None, bytes | None]]:
    """Read one page of pre-image bodies from the live body tables."""
    entry, content, blobs = tables.entry, tables.content, tables.blobs
    stmt = (
        select(entry.c.entry_id, content.c.content, blobs.c.data)
        .select_from(tables.bodies_joined(content=True, data=True))
        .where(membership(entry.c.entry_id, ids, profile))
    )
    return [(row.entry_id, row.content, row.data) for row in await session.execute(stmt)]


async def _mint_replaced_page(
    session: AsyncSession,
    tables: VFSTables,
    bodies: Sequence[tuple[str, str | None, bytes | None]],
    by_id: Mapping[str, StagedEntry],
    live_versions: Mapping[str, int],
    *,
    who: Authority,
    revision: int,
    now: datetime,
) -> int:
    """Complete replaced live-body rows and insert new live-body rows for one page of *bodies*."""
    if not bodies:
        return 0
    clear_only: list[dict[str, object]] = []
    text_completions: list[dict[str, object]] = []
    binary_completions: list[dict[str, object]] = []
    fallback_texts: list[dict[str, object]] = []
    fallback_binaries: list[dict[str, object]] = []
    new_live_entries: list[tuple[StagedEntry, str | None, bool]] = []
    diff_candidates: dict[str, tuple[str, str]] = {}

    for entry_id, text, data in bodies:
        staged = by_id[entry_id]
        live_num = live_versions.get(entry_id)
        if text is None and data is None:
            # Missing body row out of band: clear prior live flag and open the new live row.
            if live_num is not None:
                clear_only.append({"b_entry_id": entry_id, "b_version_number": live_num})
            new_live_entries.append((staged, None, False))
            continue

        old_source: Source = "bytes" if data is not None else "text"
        metrics = measure_bytes(data, text) if data is not None else measure_text(text or "")
        if old_source == staged.source and metrics.content_hash == staged.content_hash:
            continue

        if live_num is not None:
            completion: dict[str, object] = {
                "b_entry_id": entry_id,
                "b_version_number": live_num,
                "u_content_hash": metrics.content_hash,
                "u_lines": metrics.lines,
                "u_size_bytes": metrics.size_bytes,
                "u_content": None if data is not None else text,
                "u_data": data,
            }
            (binary_completions if data is not None else text_completions).append(completion)
        else:
            fallback = _completed_fallback_row(
                entry_id, staged.version - 1, old_source, text, data, metrics, who, revision, now
            )
            (fallback_binaries if data is not None else fallback_texts).append(fallback)

        can_diff = (
            old_source == "text"
            and staged.source == "text"
            and text is not None
            and staged.content is not None
            and metrics.size_bytes + staged.size_bytes <= DIFF_STATS_MAX_BYTES
        )
        if can_diff:
            assert text is not None and staged.content is not None
            diff_candidates[entry_id] = (text, staged.content)
        new_live_entries.append((staged, text if can_diff else None, can_diff))

    diff_stats = await _compute_diff_stats(diff_candidates)
    new_live_rows: list[dict[str, object]] = []
    subjects: list[dict[str, object]] = []
    for staged, _, _ in new_live_entries:
        added, removed = diff_stats.get(staged.entry_id, (None, None))
        digest = staged.content_hash or content_digest(
            staged.data if staged.source == "bytes" and staged.data is not None else (staged.content or "")
        )
        new_live_rows.append(
            _live_row(
                staged.entry_id,
                staged.version,
                source=staged.source,
                content_hash=digest,
                lines=staged.lines,
                size_bytes=staged.size_bytes,
                who=who,
                revision=revision,
                now=now,
                lines_added=added,
                lines_removed=removed,
            )
        )
        subjects.extend(_subject_rows(staged.entry_id, staged.version, who))

    await _apply_completions(session, tables, clear_only, text_completions, binary_completions)
    await bulk_insert(session, tables.versions, fallback_texts)
    for page in byte_chunked(fallback_binaries, _blob_size, BLOB_PAGE_BYTES):
        await bulk_insert(session, tables.versions, page)
    await bulk_insert(session, tables.versions, new_live_rows)
    await bulk_insert(session, tables.version_subjects, subjects)
    return len(new_live_rows)


async def _apply_completions(
    session: AsyncSession,
    tables: VFSTables,
    clear_only: Sequence[dict[str, object]],
    text_completions: Sequence[dict[str, object]],
    binary_completions: Sequence[dict[str, object]],
) -> None:
    """Update completed live-body rows in place in bounded batches."""
    versions = tables.versions
    if clear_only:
        clear_stmt = (
            update(versions)
            .where(
                versions.c.entry_id == bindparam("b_entry_id"),
                versions.c.version_number == bindparam("b_version_number"),
            )
            .values(body_is_live=False)
        )
        await session.execute(clear_stmt, list(clear_only))
    if not text_completions and not binary_completions:
        return
    fill_stmt = (
        update(versions)
        .where(
            versions.c.entry_id == bindparam("b_entry_id"),
            versions.c.version_number == bindparam("b_version_number"),
        )
        .values(
            body_is_live=False,
            content_hash=bindparam("u_content_hash"),
            lines=bindparam("u_lines"),
            size_bytes=bindparam("u_size_bytes"),
            content=bindparam("u_content"),
            data=bindparam("u_data"),
        )
    )
    if text_completions:
        await session.execute(fill_stmt, list(text_completions))
    for page in byte_chunked(binary_completions, _completion_blob_size, BLOB_PAGE_BYTES):
        await session.execute(fill_stmt, list(page))


async def _compute_diff_stats(candidates: Mapping[str, tuple[str, str]]) -> dict[str, tuple[int, int]]:
    """Compute ``(lines_added, lines_removed)`` for text replacement pairs, offloading heavy diffs."""
    if not candidates:
        return {}
    out: dict[str, tuple[int, int]] = {}
    heavy_ids: list[str] = []
    heavy_pairs: list[tuple[str, str]] = []
    for entry_id, (old, new) in candidates.items():
        if _is_fast_diff(old, new):
            out[entry_id] = line_diff_stats(old, new)
        else:
            heavy_ids.append(entry_id)
            heavy_pairs.append((old, new))
    if heavy_pairs:
        results = await offloaded_per_call(offload_pool(), heavy_pairs, _diff_pair, size=_pair_size)
        out.update(zip(heavy_ids, results, strict=True))
    return out


def _is_fast_diff(old: str, new: str) -> bool:
    """True when ``line_diff_stats`` takes its O(1) prefix/empty shortcut without ``SequenceMatcher``."""
    if old == new or not old or not new:
        return True
    if new.startswith(old):
        tail = new[len(old) :]
        return old.endswith("\n") or (not old.endswith("\r") and not tail.startswith("\r"))
    return False


def _diff_pair(pair: tuple[str, str]) -> tuple[int, int]:
    return line_diff_stats(pair[0], pair[1])


def _pair_size(pair: tuple[str, str]) -> int:
    return len(pair[0]) + len(pair[1])


def _live_row(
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
) -> dict[str, object]:
    """One live-body row: attribution, metrics and diff stats, zero duplicated body bytes."""
    return {
        "entry_id": entry_id,
        "version_number": number,
        "is_snapshot": True,
        "content_hash": content_hash,
        "lines": lines,
        "size_bytes": size_bytes,
        "actor": who.actor.sub,
        "provenance": who.provenance,
        "source_identity": who.source_identity,
        "grant_revision": revision,
        "created_at": now,
        "source": source,
        "body_is_live": True,
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "content": None,
        "version_diff": None,
        "data": None,
    }


def _completed_fallback_row(
    entry_id: str,
    number: int,
    source: Source,
    text: str | None,
    data: bytes | None,
    metrics: BodyMetrics,
    who: Authority,
    revision: int,
    now: datetime,
) -> dict[str, object]:
    """Fallback snapshot row when a replaced entry lacked an existing live-body row."""
    return {
        "entry_id": entry_id,
        "version_number": number,
        "is_snapshot": True,
        "content_hash": metrics.content_hash,
        "lines": metrics.lines,
        "size_bytes": metrics.size_bytes,
        "actor": who.actor.sub,
        "provenance": who.provenance,
        "source_identity": who.source_identity,
        "grant_revision": revision,
        "created_at": now,
        "source": source,
        "body_is_live": False,
        "lines_added": None,
        "lines_removed": None,
        "content": None if data is not None else text,
        "version_diff": None,
        "data": data,
    }


def _subject_rows(entry_id: str, number: int, who: Authority) -> list[dict[str, object]]:
    """One side-table row per subject the write was done for; none under the system actor."""
    return [
        {"entry_id": entry_id, "version_number": number, "principal_id": principal} for principal in who.subject_names
    ]


def _pre_image_size(staged: StagedEntry) -> int:
    """What a replaced body costs a read page: its size at snapshot, or a whole page when the snapshot never saw it."""
    return BLOB_PAGE_BYTES if staged.base_size_bytes is None else staged.base_size_bytes


def _blob_size(row: Mapping[str, object]) -> int:
    data = row["data"]
    assert isinstance(data, bytes)
    return len(data)


def _completion_blob_size(row: Mapping[str, object]) -> int:
    data = row["u_data"]
    assert isinstance(data, bytes)
    return len(data)
