"""The ``Version`` model — one stored version of a file's content.

A version is entry-scoped metadata, not a namespace entry: its identity is
``(file, number)`` — mirroring the ``versions`` table's
``(entry_id, version_number)`` key. It carries no ``path`` or ``name`` and
is never placed in the namespace. ``number`` is the owning entry's
*version* stamped in the same write transaction — one per-entry sequence,
no separate counter. Rows are minted for material content writes
only, so a file's labels may gap where non-content changes (a move, a
metadata write) ticked the entry's version; gaps are expected, never an error.

Every version names who made it: the ``actor`` that did the work, the
``subjects`` it was done for (one principal name each; empty under the
system actor), the ``provenance`` of that authority, and the edge identity
it entered under. The pair of actor and subjects is kept apart on purpose,
so the record never loses who acted for whom. ``grant_revision`` names the
grants in force when the write ran.

A version records a *content state*, never an entry state: entry identity and
authored metadata (path, name, ext, mime_type) are current-entry facts with no
history — a rename or metadata write mints nothing, and the label gap is the
entire record that it happened. Reconstruction is self-contained over stored
rows; it consults nothing on the current entry.

:meth:`Version.create` is the single construction door for new versions:
snapshot-vs-diff is decided by :func:`vfs.models.versioning.create_version`,
and the metrics of the *full* version content are always passed explicitly —
a diff row stores the diff, so nothing here ever re-measures a stored
payload. :meth:`Version.reconstruct` walks stored rows in label order from
the nearest snapshot — each diff transforms the previous row's content,
whatever the label distance — and verifies the target's content hash.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Final, NamedTuple

from pydantic import BaseModel, ValidationInfo, field_validator, model_validator

from vfs.authority import Authority, Provenance  # noqa: TC001 — Pydantic needs Provenance at runtime
from vfs.models.media import Source  # noqa: TC001 — Pydantic needs Source at runtime
from vfs.models.versioning import create_version as create_version_record
from vfs.models.versioning import reconstruct_version
from vfs.paths import Path  # noqa: TC001 — Pydantic needs this at runtime for field resolution


def line_count(text: str) -> int:
    """The one line-count law: newlines plus the final line, zero for no text.

    Every stored ``lines`` column — a text entry's, a version's, a
    rendering's — is counted here, so the same text never carries two
    numbers.
    """
    return text.count("\n") + 1 if text else 0


# A body, or a write call's bodies in total, this large is measured (sha256, size, lines) on a
# worker thread: below it the hop costs more than the hash; above it the hash would hold the loop.
MEASURE_OFFLOAD_BYTES: Final = 100_000


class BodyMetrics(NamedTuple):
    """What a stored body measures: its digest, its byte size and its line count."""

    content_hash: str
    size_bytes: int
    lines: int


def content_digest(body: str | bytes) -> str:
    """The one spelling of a body's hash: the sha256 hex of its bytes, a text body taken as UTF-8.

    Every measure, a version's reconstruction and the read's check call it,
    so one body never hashes two ways.
    """
    return hashlib.sha256(body.encode() if isinstance(body, str) else body).hexdigest()


def measure_text(content: str) -> BodyMetrics:
    """The one body-measurement law for text: sha256 and size of the UTF-8 form, lines by :func:`line_count`.

    An entry's columns, a version row's metrics and the mint's "identical
    body" comparison are all measured here, so two bodies that hash equal
    under one of them hash equal under all of them.
    """
    encoded = content.encode()
    return BodyMetrics(content_digest(encoded), len(encoded), line_count(content))


def measure_bytes(data: bytes, rendering: str | None = None) -> BodyMetrics:
    """The same law for a bytes body: its own digest and size; its line count is its *rendering*'s."""
    return BodyMetrics(content_digest(data), len(data), line_count(rendering or ""))


class Version(BaseModel):
    """One version row, addressed by its owning file + version number.

    ``file`` references the owning file by its path — a reference, not this
    version's own address. Exactly one stored payload is present when
    ``body_is_live`` is ``False``: a snapshot's full ``content`` or ``data``,
    an append tail's added slice in ``content`` or ``data`` with
    ``is_snapshot=False`` and ``version_diff=None``, or a unified
    ``version_diff``. ``content_hash``/``size_bytes``/``lines`` always
    describe the *full* content of this version — never just a stored diff
    or tail slice.
    """

    file: Path
    number: int
    is_snapshot: bool
    content: str | None = None
    version_diff: str | None = None
    data: bytes | None = None
    content_hash: str
    lines: int = 0
    size_bytes: int = 0
    actor: str | None = None
    subjects: tuple[str, ...] = ()
    provenance: Provenance | None = None
    source_identity: str | None = None
    grant_revision: int | None = None
    created_at: datetime | None = None
    source: Source = "text"
    body_is_live: bool = False
    lines_added: int | None = None
    lines_removed: int | None = None
    accepted_as_version: int | None = None

    @field_validator("content", "version_diff")
    @classmethod
    def _reject_null_bytes(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Reject null bytes in stored text — they are invalid in SQL text columns."""
        if isinstance(value, str) and "\x00" in value:
            msg = f"{info.field_name} contains null bytes"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _validate_shape(self) -> Version:
        if self.file == "/":
            msg = "file must reference a file, not the root"
            raise ValueError(msg)
        if self.number < 1:
            msg = f"number must be >= 1, got {self.number}"
            raise ValueError(msg)
        if self.content is not None and self.version_diff is not None:
            msg = "Version rows must not set both content and version_diff"
            raise ValueError(msg)
        if self.data is not None and (self.content is not None or self.version_diff is not None):
            msg = "Version rows must not set data beside content or version_diff"
            raise ValueError(msg)
        if self.body_is_live:
            if not self.is_snapshot:
                msg = "a live-body version row must have is_snapshot=True"
                raise ValueError(msg)
            if self.content is not None or self.version_diff is not None or self.data is not None:
                msg = "a live-body version row must not carry a stored payload"
                raise ValueError(msg)
        return self

    @classmethod
    def create(
        cls,
        *,
        file: Path,
        number: int,
        version_content: str,
        prev_content: str | None,
        authority: Authority | None,
        force_snapshot: bool = False,
        grant_revision: int | None = None,
    ) -> Version:
        """Construct the stored row for *version_content* — the one construction door.

        Snapshot-vs-diff is decided by the versioning provider; the metrics are
        measured here from the full content and stored explicitly. Attribution
        comes from *authority* whole: its actor, its subjects, its provenance
        and its source identity; ``None`` records nothing. *grant_revision*
        is the grant revision the write ran under.
        """
        record = create_version_record(
            prev_content=prev_content,
            version_content=version_content,
            version_number=number,
            force_snapshot=force_snapshot,
        )
        metrics = measure_text(version_content)
        return cls(
            file=file,
            number=number,
            is_snapshot=record.is_snapshot,
            content=record.content,
            version_diff=record.version_diff,
            content_hash=metrics.content_hash,
            size_bytes=metrics.size_bytes,
            lines=metrics.lines,
            actor=None if authority is None else authority.actor.sub,
            subjects=() if authority is None else authority.subject_names,
            provenance=None if authority is None else authority.provenance,
            source_identity=None if authority is None else authority.source_identity,
            grant_revision=grant_revision,
            created_at=datetime.now(UTC),
        )

    def stored_payload(self) -> str:
        """Return the snapshot text, append tail text, or diff payload this row stores."""
        if self.body_is_live:
            msg = f"Cannot read stored_payload on a live-body version row: {self.file} v{self.number}"
            raise ValueError(msg)
        payload = self.content if (self.is_snapshot or self.version_diff is None) else self.version_diff
        if payload is None:
            msg = f"Version row missing stored payload: {self.file} v{self.number}"
            raise ValueError(msg)
        return payload

    @classmethod
    def reconstruct(cls, versions: list[Version], target_version: int) -> str:
        """Reconstruct the full content of *target_version* from stored rows.

        Order-based, never dense-range: labels are the owning entry's per-entry version values and
        may gap where non-content changes ticked the sequence. Walks the stored
        rows labeled ≤ target in ascending order from the nearest snapshot,
        applying each append tail or diff to the previous row's content, then
        verifies the result against the target row's ``content_hash`` — the
        hash check, not numbering continuity, is what surfaces a lost
        intermediate row.
        """
        eligible = (row for row in versions if row.number <= target_version)
        ordered = sorted(eligible, key=lambda row: row.number)
        msg = f"Missing version row for v{target_version}"
        if not ordered:
            raise ValueError(msg)
        target_row = ordered[-1]
        if target_row.number != target_version:
            raise ValueError(msg)

        snapshot_index = next((i for i in range(len(ordered) - 1, -1, -1) if ordered[i].is_snapshot), None)
        if snapshot_index is None:
            msg = f"Missing snapshot for v{target_version}"
            raise ValueError(msg)

        reconstructed = ordered[snapshot_index].stored_payload()
        for row in ordered[snapshot_index + 1 :]:
            payload = row.stored_payload()
            if row.version_diff is None:
                reconstructed += payload
            else:
                reconstructed = reconstruct_version([(True, reconstructed), (False, payload)])
        expected_hash = target_row.content_hash
        actual_hash = content_digest(reconstructed)
        if actual_hash != expected_hash:
            msg = f"Hash mismatch for v{target_version}"
            raise ValueError(msg)
        return reconstructed
