"""Write-side integrity verification: edit pre-images, append bases, and apparent no-op proofs.

Keeps edit staging, append base verification, and byte-paged unchanged
proofs out of ``writes.py`` so each write verb verifies what it builds on
and never launders a corrupted body under a fresh hash.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, NamedTuple

from sqlalchemy import select

from vfs.batching import byte_chunked
from vfs.deadline import current_verb_ceilings
from vfs.models import CONTENT_KINDS, Entry, content_digest
from vfs.models.rows import vid_at
from vfs.models.version import line_count
from vfs.offload import call_offloaded
from vfs.ops import VERB_RUNGS
from vfs.results import ErrorKind, ResultError, classified, wrong_kind
from vfs.storage.backends.database.authorized import ATTEMPT_KEY, judging
from vfs.storage.backends.database.dialects import BLOB_PAGE_BYTES, chunked, raw_content
from vfs.storage.backends.database.integrity import UNDECODABLE_TEXT, BodyCheck, Finding
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.rights import denied
from vfs.storage.backends.database.staging import StagedEntry, WritePlan, required_refusal, same_material
from vfs.storage.editing import applied_text, validated_edit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from concurrent.futures import Executor

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.paths import Path
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.replace import EditOperation
    from vfs.vid import VidMint, VidOrAbsent


class VerifiedBase(NamedTuple):
    """A pre-image body verified against its recorded hash, with its byte size and stored line count."""

    body: str | bytes
    size_bytes: int
    lines: int


class _EditWorkResult(NamedTuple):
    findings: list[Finding]
    decode_errors: list[ResultError]
    edit_errors: list[ResultError]
    bases: dict[Path, VerifiedBase]
    finals: dict[Path, Entry]


# ---------------------------------------------------------------------------
# Edit verification & staging (single worker hop)
# ---------------------------------------------------------------------------


async def stage_edits(
    plan: WritePlan,
    live: Mapping[str, RowMapping],
    missing: Mapping[Path, ResultError],
    targets: Sequence[Path],
    edits: Sequence[EditOperation],
    required: Mapping[Path, VidOrAbsent],
    executor: Executor,
    check: BodyCheck,
) -> None:
    """Verify every distinct eligible edit target and stage sequential edits in one worker hop."""
    eligible: list[Path] = []
    distinct_rows: dict[Path, RowMapping] = {}
    for target in targets:
        row = live.get(str(target))
        if row is None:
            plan.errors.append(missing[target])
            continue
        if (refusal := required_refusal(plan.mint, target, row, required.get(target))) is not None:
            plan.errors.append(refusal)
            continue
        if row["kind"] not in CONTENT_KINDS:
            plan.errors.append(wrong_kind(row["kind"], target))
            continue
        if row["source"] == "bytes":
            plan.errors.append(
                classified(ErrorKind.wrong_kind, target, detail="binary body; replace the bytes through write")
            )
            continue
        eligible.append(target)
        distinct_rows.setdefault(target, row)

    if plan.errors or not eligible:
        return

    max_edit_bytes = current_verb_ceilings().edit_bytes
    work = await call_offloaded(
        executor,
        partial(_verify_and_apply_edits, distinct_rows, eligible, edits, plan.mint, max_edit_bytes),
    )
    if work.findings or work.decode_errors:
        confirmed = await check.confirm(work.findings) if work.findings else []
        by_path = {err.path: err for err in (*confirmed, *work.decode_errors) if err.path is not None}
        plan.errors.extend(by_path[target] for target in distinct_rows if target in by_path)
        return
    if work.edit_errors:
        plan.errors.extend(work.edit_errors)
        return

    for target, edited in work.finals.items():
        row = distinct_rows[target]
        base = work.bases[target]
        plan.stage_update(
            target,
            kind=edited.kind,
            content=edited.content,
            content_hash=edited.content_hash,
            size_bytes=edited.size_bytes,
            lines=edited.lines,
            mime_type=row["mime_type"],
            owner_id=row["owner_id"],
        )
        plan.verify_base(target, body=base.body, size_bytes=base.size_bytes, lines=base.lines)
    for target in eligible:
        plan.pending.append((target, "updated"))


def _verify_and_apply_edits(
    distinct_rows: Mapping[Path, RowMapping],
    eligible: Sequence[Path],
    edits: Sequence[EditOperation],
    mint: VidMint,
    max_edit_bytes: int | None = None,
) -> _EditWorkResult:
    """Verify each distinct text pre-image once, then apply edits sequentially and measure each final text once."""
    findings: list[Finding] = []
    decode_errors: list[ResultError] = []
    bases: dict[Path, VerifiedBase] = {}
    for target, row in distinct_rows.items():
        raw = row["content"]
        recorded = row["content_hash"]
        vid = vid_at(mint, row["entry_id"], row["version"])
        if raw is None:
            findings.append(
                Finding(
                    target=str(target),
                    vid=vid,
                    version=row["version"],
                    expected=recorded,
                    reason="missing",
                    actual=None,
                    body_field="content",
                )
            )
            continue
        if recorded is None:
            findings.append(
                Finding(
                    target=str(target),
                    vid=vid,
                    version=row["version"],
                    expected=None,
                    reason="unhashed",
                    actual=None,
                    body_field="content",
                )
            )
            continue
        actual = content_digest(raw)
        if actual != recorded:
            findings.append(
                Finding(
                    target=str(target),
                    vid=vid,
                    version=row["version"],
                    expected=recorded,
                    reason="mismatch",
                    actual=actual,
                    body_field="content",
                )
            )
            continue
        if isinstance(raw, bytes):
            try:
                text = raw.decode()
            except UnicodeDecodeError:
                decode_errors.append(
                    classified(ErrorKind.unavailable, target, retryable=False, detail=UNDECODABLE_TEXT)
                )
                continue
            size_bytes = len(raw)
        else:
            text = raw
            size_bytes = len(text.encode())
        bases[target] = VerifiedBase(body=text, size_bytes=size_bytes, lines=line_count(text))

    if findings or decode_errors:
        return _EditWorkResult(findings, decode_errors, [], {}, {})

    current_text: dict[Path, str] = {}
    for target, base in bases.items():
        assert isinstance(base.body, str)
        current_text[target] = base.body
    edit_errors: list[ResultError] = []
    for target in eligible:
        updated = applied_text(
            target,
            kind=distinct_rows[target]["kind"],
            content=current_text[target],
            edits=edits,
            max_bytes=max_edit_bytes,
        )
        if isinstance(updated, ResultError):
            edit_errors.append(updated)
            continue
        current_text[target] = updated
    if edit_errors:
        return _EditWorkResult([], [], edit_errors, {}, {})

    finals: dict[Path, Entry] = {}
    for target, text in current_text.items():
        validated = validated_edit(target, kind=distinct_rows[target]["kind"], content=text)
        if isinstance(validated, ResultError):
            edit_errors.append(validated)
            continue
        finals[target] = validated
    return _EditWorkResult([], [], edit_errors, bases, finals)


# ---------------------------------------------------------------------------
# Append base verification
# ---------------------------------------------------------------------------


async def verify_append_base(
    row: RowMapping, target: Path, mint: VidMint, check: BodyCheck
) -> VerifiedBase | list[ResultError]:
    """Verify the locked live file's authoritative body before extending it by append.

    Returns a :class:`VerifiedBase` when healthy, or confirmed refusal errors.
    """
    checked = await check.check_items([(0, str(target), row)], mint)
    if checked.findings:
        return await check.confirm(checked.findings)
    if checked.errors:
        return checked.errors
    served = checked.served.get(0, row)
    if row["source"] == "bytes":
        data = served["data"]
        assert isinstance(data, bytes)
        return VerifiedBase(body=data, size_bytes=len(data), lines=0)
    text = served["content"]
    assert isinstance(text, str)
    raw = row["content"]
    size_bytes = len(raw) if isinstance(raw, bytes) else len(text.encode())
    return VerifiedBase(body=text, size_bytes=size_bytes, lines=line_count(text))


async def append_base_healthy(row: RowMapping, target: Path, mint: VidMint, check: BodyCheck) -> bool:
    """Check whether *row*'s authoritative body matches its hash without redriving or disclosing damage."""
    checked = await check.check_items([(0, str(target), row)], mint)
    return not checked.findings and not checked.errors


def append_source_change_refusal(
    session: AsyncSession,
    target: Path,
    row: Mapping[Any, Any],
    body: str | bytes,
) -> ResultError | None:
    """Refuse an append that flips a text file to bytes unless the caller holds ``contribute`` (or owns it)."""
    if row["source"] != "text" or not isinstance(body, bytes):
        return None
    turns_to_bytes = b"\x00" in body
    if not turns_to_bytes:
        try:
            body.decode()
        except UnicodeDecodeError:
            turns_to_bytes = True
    if not turns_to_bytes:
        return None
    rights = judging(session, VERB_RUNGS["write"].primary)
    if rights is None or rights.admits(row["path"], row["owner_id"], row["everyone_level"]):
        return None
    if session.info[ATTEMPT_KEY].gate.authority.is_anonymous:
        return classified(ErrorKind.unauthenticated, target)
    return denied(target)


# ---------------------------------------------------------------------------
# Byte-paged proof of apparent no-op plain writes
# ---------------------------------------------------------------------------


async def prove_unchanged(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    plan: WritePlan,
) -> frozenset[Path]:
    """Return the staged updates whose actual stored bytes match their supplied payload.

    Candidates already verified by ``edit`` or ``append`` pass without a
    second fetch; plain-write candidates are paged by ``BLOB_PAGE_BYTES``
    and ``membership_budget`` and compared byte-for-byte.
    """
    proven: set[Path] = set()
    to_check: list[StagedEntry] = []
    for path, staged in plan.staged.items():
        if staged.persistence != "update":
            continue
        if not same_material(staged, plan.committed[str(path)]):
            continue
        if staged.base is not None and staged.base.verified:
            proven.add(path)
        else:
            to_check.append(staged)

    if not to_check:
        return frozenset(proven)

    entry, content, blobs = tables.entry, tables.content, tables.blobs
    content_col = raw_content(content.c.content, profile)
    joined = tables.bodies_joined(content=True, data=True)
    for page in byte_chunked(
        to_check, lambda s: int(s.base.size_bytes or 0) if s.base is not None else 0, BLOB_PAGE_BYTES
    ):
        by_id = {s.entry_id: s for s in page}
        for ids in chunked(list(by_id), membership_budget):
            stmt = (
                select(entry.c.entry_id, content_col, blobs.c.data)
                .select_from(joined)
                .where(membership(entry.c.entry_id, ids, profile))
            )
            for row in await session.execute(stmt):
                staged = by_id[row.entry_id]
                if _bytes_match(staged, row.content, row.data):
                    proven.add(staged.path)
    return frozenset(proven)


def _bytes_match(staged: StagedEntry, stored_content: str | bytes | None, stored_data: bytes | None) -> bool:
    """Whether the authoritative stored body is present and byte-equal to *staged*."""
    if staged.source == "bytes":
        return stored_data is not None and staged.data is not None and stored_data == staged.data
    if stored_content is None or staged.content is None:
        return False
    if isinstance(stored_content, bytes):
        return stored_content == staged.content.encode()
    return stored_content == staged.content
