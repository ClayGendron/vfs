"""The read's check: every whole body a read serves is compared with the hash recorded on its row.

A body fails for one of three reasons: ``missing`` (the left join found
no body row; both body columns are ``NOT NULL``, so a ``NULL`` there
means no row), ``unhashed`` (the row records no hash) or ``mismatch``.
A failure is believed only when two reads in two transactions report
the same finding, target, vid, hashes and reason alike: the first
sighting raises :class:`StaleSnapshot`, the retry layer runs the call
again in a fresh session, and the :class:`BodyCheck`, made once a call
outside that loop, remembers what it saw.

    check = BodyCheck(offload_pool())
    screened = await check.screen(passed, mint)    # raises StaleSnapshot on a new finding

What is checked: a text row's ``content`` and a bytes row's ``data``.
A bytes row's ``content`` is its rendering, which has no hash of its
own. Where the profile declares ``content_bytes`` the text arrives as
its stored bytes, is hashed as stored and decoded once here. A
rendering is decoded and never hashed, whatever else the read
projects, and counted toward the offload threshold at its length,
since its decode is the loop's work; one that is not UTF-8 is served
without its text and a warning, unless the row is refused for its
body. A text body that meets its hash and is not UTF-8 is refused as
``vfs.unavailable``, never retryable, since a second read has nothing
to confirm. The hashing follows the per-call offload rule, and a row
refused for its kind or its rights never reaches here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from vfs.models import content_digest
from vfs.offload import offloaded_per_call
from vfs.paths import Path
from vfs.results import ErrorKind, Severity, classified
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.reads import BODY_PRESENT, content_for_entries, vid_of
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.slices import SOURCE_ENDS, SQL_INT_MAX
from vfs.storage.slicing import snap_text, text_window

if TYPE_CHECKING:
    from collections.abc import Sequence
    from concurrent.futures import Executor

    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import EntryId, VFSTables
    from vfs.ops import ByteRange
    from vfs.results import ResultError
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.vid import Vid, VidMint

# The detail each reason's error carries: a fixed phrase, never a byte of the body.
REASON_DETAILS: Final[dict[str, str]] = {
    "mismatch": "the body does not match its recorded hash",
    "missing": "the body is missing",
    "unhashed": "no hash is recorded for the body",
    "chain": "the stored version chain is invalid",
}

_UNDECODABLE_TEXT: Final = "the stored text is not UTF-8"
_UNDECODABLE_RENDERING: Final = "the stored rendering is not UTF-8"
_SALVAGEABLE: Final = frozenset({"mismatch", "unhashed"})


class Finding(NamedTuple):
    """One sighting of a fault: the target, the row's vid and version, the hashes, the reason and the body field."""

    target: str
    vid: Vid
    version: int
    expected: str | None
    reason: str
    actual: str | None
    body: str


class Screened(NamedTuple):
    """The check's answer: the refused targets, the errors to report, and each row to serve in place of its fetch."""

    refused: frozenset[str]
    errors: list[ResultError]
    served: dict[str, RowMapping]


class RangedScreened(NamedTuple):
    """The ranged check's answer: refused targets, errors/warnings, verified targets, and full salvage text."""

    refused: frozenset[str]
    errors: list[ResultError]
    verified: frozenset[str]
    salvaged_text: dict[str, str]


class CheckedItems(NamedTuple):
    """Per-item body check output before cross-page confirmation."""

    refused: frozenset[int]
    findings: list[Finding]
    salvaged_findings: frozenset[int]
    errors: list[ResultError]
    served: dict[int, RowMapping]


class _Digested(NamedTuple):
    digest: str | None
    text: str | None
    decodes: bool


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------


class BodyCheck:
    """One read call's check, kept across the redrive so a finding is reported only on its second sighting."""

    def __init__(self, executor: Executor, *, salvage: bool = False) -> None:
        self._executor = executor
        self._salvage = salvage
        self._seen: set[Finding] = set()

    async def screen(self, passed: Sequence[tuple[str, RowMapping]], mint: VidMint) -> Screened:
        """Check each body *passed* serves; raise :class:`StaleSnapshot` when any finding is new.

        *passed* holds the targets past every refusal, with their rows,
        in target order; a target named twice is hashed once.
        """
        rows = dict(passed)
        findings: dict[str, Finding] = {}
        hashed: dict[str, tuple[str | bytes, bool]] = {}
        fields: dict[str, str] = {}
        unhashed_text: dict[str, bytes] = {}
        renderings: dict[str, bytes] = {}
        for target, mapping in rows.items():
            if mapping.get("source") == "bytes" and isinstance(mapping.get("content"), bytes):
                renderings[target] = mapping["content"]
            field = _checked_field(mapping)
            if field is None:
                continue
            body, recorded = mapping[field], mapping["content_hash"]
            if body is None or recorded is None:
                reason = "missing" if body is None else "unhashed"
                findings[target] = _finding(mint, target, mapping, reason, None, field)
                if self._salvage and reason == "unhashed" and field == "content" and isinstance(body, bytes):
                    unhashed_text[target] = body
            else:
                hashed[target], fields[target] = (body, field == "content"), field
        items = [(body, decode, True, self._salvage) for body, decode in hashed.values()]
        items += [(body, True, False, True) for body in unhashed_text.values()]
        items += [(body, True, False, False) for body in renderings.values()]
        digested = await offloaded_per_call(self._executor, items, _digested, size=_size)
        n_hashed = len(hashed)
        n_unhashed = len(unhashed_text)
        checked = dict(zip(hashed, digested[:n_hashed], strict=True))
        decoded_unhashed = dict(zip(unhashed_text, digested[n_hashed : n_hashed + n_unhashed], strict=True))
        rendered = dict(zip(renderings, digested[n_hashed + n_unhashed :], strict=True))
        refused: set[str] = set()
        errors: list[ResultError] = []
        served: dict[str, RowMapping] = {
            target: _with_content(rows[target], outcome.text) for target, outcome in decoded_unhashed.items()
        }
        for target in hashed:
            outcome, mapping = checked[target], rows[target]
            if outcome.digest != mapping["content_hash"]:
                findings[target] = _finding(mint, target, mapping, "mismatch", outcome.digest, fields[target])
                if self._salvage and outcome.text is not None:
                    served[target] = _with_content(mapping, outcome.text)
            elif not outcome.decodes:
                if self._salvage:
                    served[target] = _with_content(mapping, outcome.text)
                    errors.append(
                        classified(
                            ErrorKind.unavailable,
                            Path._brand(target),
                            severity=Severity.warning,
                            retryable=False,
                            detail=_UNDECODABLE_TEXT,
                        )
                    )
                else:
                    refused.add(target)
                    errors.append(
                        classified(
                            ErrorKind.unavailable, Path._brand(target), retryable=False, detail=_UNDECODABLE_TEXT
                        )
                    )
            elif outcome.text is not None:
                served[target] = _with_content(mapping, outcome.text)
        confirmed = await self.confirm(list(findings.values()))
        refused |= {
            target for target, finding in findings.items() if not (self._salvage and finding.reason in _SALVAGEABLE)
        }
        for target in renderings:
            if target in refused:
                continue
            outcome = rendered[target]
            served[target] = _with_content(served.get(target, rows[target]), outcome.text)
            if not outcome.decodes:
                detail = _UNDECODABLE_RENDERING
                errors.append(
                    classified(ErrorKind.unavailable, Path._brand(target), severity=Severity.warning, detail=detail)
                )
        errors.extend(confirmed)
        return Screened(frozenset(refused), errors, served)

    async def screen_ranged(
        self,
        passed: Sequence[tuple[str, RowMapping]],
        fetched: frozenset[str],
        span: ByteRange,
        mint: VidMint,
        *,
        session: AsyncSession,
        tables: VFSTables,
        profile: DialectProfile,
        membership_budget: int,
    ) -> RangedScreened:
        """Check native ranged rows: structural faults on any range, full hashes if complete, and text salvage."""
        rows = dict(passed)
        projected = "data" if "data" in fetched else "content"
        expected_source = "bytes" if projected == "data" else "text"
        is_text = projected == "content"
        window_base = text_window(*span, SQL_INT_MAX).offset if is_text else span.offset

        findings: dict[str, Finding] = {}
        hashed: dict[str, tuple[str | bytes, bool]] = {}
        unhashed_text: dict[str, bytes] = {}
        malformed_hashed: dict[str, EntryId] = {}
        malformed_unhashed: dict[str, EntryId] = {}
        refused: set[str] = set()
        errors: list[ResultError] = []
        verified: set[str] = set()
        salvaged_text: dict[str, str] = {}

        for target, mapping in rows.items():
            if mapping.get("source") != expected_source:
                continue
            body_id = mapping[BODY_PRESENT]
            if body_id is None:
                findings[target] = _finding(mint, target, mapping, "missing", None, projected)
                continue
            raw_window: bytes = mapping[projected] or b""
            recorded = mapping["content_hash"]
            is_complete = bool(mapping[SOURCE_ENDS])
            if recorded is None:
                findings[target] = _finding(mint, target, mapping, "unhashed", None, projected)
                if not self._salvage or not is_text:
                    continue
                if is_complete:
                    unhashed_text[target] = raw_window
                else:
                    try:
                        snap_text(raw_window, window_base, *span).body.decode()
                    except UnicodeDecodeError:
                        malformed_unhashed[target] = body_id
                continue
            if is_complete:
                hashed[target] = (raw_window, is_text)
                continue
            if is_text:
                try:
                    snap_text(raw_window, window_base, *span).body.decode()
                except UnicodeDecodeError:
                    if self._salvage:
                        malformed_hashed[target] = body_id
                    else:
                        refused.add(target)
                        errors.append(
                            classified(
                                ErrorKind.unavailable, Path._brand(target), retryable=False, detail=_UNDECODABLE_TEXT
                            )
                        )

        if malformed_hashed or malformed_unhashed:
            wanted_ids = [*malformed_hashed.values(), *malformed_unhashed.values()]
            full_bodies = await content_for_entries(session, tables, profile, membership_budget, wanted_ids)
            for target, entry_id in malformed_hashed.items():
                if entry_id not in full_bodies:
                    findings[target] = _finding(mint, target, rows[target], "missing", None, projected)
                else:
                    full_body = full_bodies[entry_id]
                    hashed[target] = (full_body.encode() if isinstance(full_body, str) else full_body, True)
            for target, entry_id in malformed_unhashed.items():
                if entry_id not in full_bodies:
                    findings[target] = _finding(mint, target, rows[target], "missing", None, projected)
                else:
                    full_body = full_bodies[entry_id]
                    unhashed_text[target] = full_body.encode() if isinstance(full_body, str) else full_body

        items = [(body, decode, True, self._salvage) for body, decode in hashed.values()]
        items += [(body, True, False, True) for body in unhashed_text.values()]
        digested = await offloaded_per_call(self._executor, items, _digested, size=_size) if items else []
        n_hashed = len(hashed)
        checked = dict(zip(hashed, digested[:n_hashed], strict=True))
        decoded_unhashed = dict(zip(unhashed_text, digested[n_hashed:], strict=True))

        for target, outcome in decoded_unhashed.items():
            salvaged_text[target] = cast("str", outcome.text)

        for target in hashed:
            outcome, mapping = checked[target], rows[target]
            if outcome.digest != mapping["content_hash"]:
                findings[target] = _finding(mint, target, mapping, "mismatch", outcome.digest, projected)
                if self._salvage and outcome.text is not None:
                    salvaged_text[target] = outcome.text
            elif not outcome.decodes:
                if self._salvage:
                    salvaged_text[target] = cast("str", outcome.text)
                    errors.append(
                        classified(
                            ErrorKind.unavailable,
                            Path._brand(target),
                            severity=Severity.warning,
                            retryable=False,
                            detail=_UNDECODABLE_TEXT,
                        )
                    )
                else:
                    refused.add(target)
                    errors.append(
                        classified(
                            ErrorKind.unavailable, Path._brand(target), retryable=False, detail=_UNDECODABLE_TEXT
                        )
                    )
            else:
                verified.add(target)
                if target in malformed_hashed:
                    salvaged_text[target] = cast("str", outcome.text)

        confirmed = await self.confirm(list(findings.values()))
        refused |= {
            target for target, finding in findings.items() if not (self._salvage and finding.reason in _SALVAGEABLE)
        }
        errors.extend(confirmed)
        return RangedScreened(frozenset(refused), errors, frozenset(verified), salvaged_text)

    async def check_items(
        self,
        items: Sequence[tuple[int, str, RowMapping]],
        mint: VidMint,
        *,
        salvaged: frozenset[int] = frozenset(),
    ) -> CheckedItems:
        """Hash and decode each ``(item_id, target, mapping)`` without path deduplication or raising.

        Callers that span multiple body pages or duplicate paths at
        different versions accumulate the returned findings and call
        :meth:`confirm` once per attempt.
        """
        findings: list[Finding] = []
        salvaged_findings: set[int] = set()
        hashed: dict[int, tuple[str, RowMapping, str | bytes, str, bool]] = {}
        unhashed_text: dict[int, tuple[RowMapping, bytes]] = {}
        refused: set[int] = set()
        errors: list[ResultError] = []
        served: dict[int, RowMapping] = {}
        for item_id, target, mapping in items:
            is_salvage = self._salvage or item_id in salvaged
            field = "content" if mapping["source"] == "text" else "data"
            body, recorded = mapping[field], mapping["content_hash"]
            if body is None or recorded is None:
                reason = "missing" if body is None else "unhashed"
                if is_salvage and reason in _SALVAGEABLE:
                    salvaged_findings.add(len(findings))
                    if field == "content" and isinstance(body, bytes):
                        unhashed_text[item_id] = (mapping, body)
                else:
                    refused.add(item_id)
                findings.append(_finding(mint, target, mapping, reason, None, field))
            else:
                hashed[item_id] = (target, mapping, body, field, is_salvage)
        work = [(body, field == "content", True, is_salvage) for _, _, body, field, is_salvage in hashed.values()]
        work += [(body, True, False, True) for _, body in unhashed_text.values()]
        digested = await offloaded_per_call(self._executor, work, _digested, size=_size)
        n_hashed = len(hashed)
        for (item_id, (mapping, _body)), outcome in zip(unhashed_text.items(), digested[n_hashed:], strict=True):
            served[item_id] = _with_content(mapping, outcome.text)
        for (item_id, (target, mapping, _body, field, is_salvage)), outcome in zip(
            hashed.items(), digested[:n_hashed], strict=True
        ):
            if outcome.digest != mapping["content_hash"]:
                if is_salvage:
                    salvaged_findings.add(len(findings))
                    if outcome.text is not None:
                        served[item_id] = _with_content(mapping, outcome.text)
                else:
                    refused.add(item_id)
                findings.append(_finding(mint, target, mapping, "mismatch", outcome.digest, field))
            elif not outcome.decodes:
                if is_salvage:
                    served[item_id] = _with_content(mapping, outcome.text)
                    errors.append(
                        classified(
                            ErrorKind.unavailable,
                            Path._brand(target),
                            severity=Severity.warning,
                            retryable=False,
                            detail=_UNDECODABLE_TEXT,
                        )
                    )
                else:
                    refused.add(item_id)
                    errors.append(
                        classified(
                            ErrorKind.unavailable, Path._brand(target), retryable=False, detail=_UNDECODABLE_TEXT
                        )
                    )
            elif outcome.text is not None:
                served[item_id] = _with_content(mapping, outcome.text)
        return CheckedItems(frozenset(refused), findings, frozenset(salvaged_findings), errors, served)

    async def confirm(
        self, findings: Sequence[Finding], *, salvaged: frozenset[int] = frozenset()
    ) -> list[ResultError]:
        """Raise :class:`StaleSnapshot` when any finding is new; return refusals or warnings once confirmed."""
        unseen = set(findings) - self._seen
        if unseen:
            self._seen |= unseen
            await seam("read:before-confirm")
            raise StaleSnapshot("a body failed its hash; confirming")
        return [
            _refusal(
                finding,
                severity=Severity.warning
                if (self._salvage or idx in salvaged) and finding.reason in _SALVAGEABLE
                else Severity.error,
            )
            for idx, finding in enumerate(findings)
        ]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _finding(mint: VidMint, target: str, mapping: RowMapping, reason: str, actual: str | None, field: str) -> Finding:
    vid = vid_of(mint, mapping)
    return Finding(target, vid, mapping["version"], mapping["content_hash"], reason, actual, field)


def _checked_field(mapping: RowMapping) -> str | None:
    """The body field the row's hash vouches for, when the read fetched it: a text row's content, a bytes row's data."""
    if mapping.get("source") == "text" and "content" in mapping:
        return "content"
    if mapping.get("source") == "bytes" and "data" in mapping:
        return "data"
    return None


def _digested(item: tuple[str | bytes, bool, bool, bool]) -> _Digested:
    """The body's digest, when it is hashed, and for text that arrived as bytes its strict decode, taken after."""
    body, decode, hashes, salvage = item
    digest = content_digest(body) if hashes else None
    if not (decode and isinstance(body, bytes)):
        return _Digested(digest, None, True)
    try:
        return _Digested(digest, body.decode(), True)
    except UnicodeDecodeError:
        return _Digested(digest, body.decode(errors="replace") if salvage else None, False)


def _size(item: tuple[str | bytes, bool, bool, bool]) -> int:
    return len(item[0])


def _with_content(mapping: RowMapping, text: str | None) -> RowMapping:
    return cast("RowMapping", {**mapping, "content": text})


def _refusal(finding: Finding, *, severity: Severity = Severity.error) -> ResultError:
    data: dict[str, Any] = {
        "reason": finding.reason,
        "expected_hash": finding.expected,
        "actual_hash": finding.actual,
        "body": finding.body,
        "version": finding.version,
        "vid": finding.vid,
    }
    return classified(
        ErrorKind.integrity,
        Path._brand(finding.target),
        severity=severity,
        retryable=False,
        detail=REASON_DETAILS[finding.reason],
        data=data,
    )
