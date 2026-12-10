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
a diff or append-tail row stores only its delta, so nothing here ever
re-measures a stored payload. Each row carries an explicit ``payload_kind``
(``live``, ``snapshot``, ``diff``, or ``tail``).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Final, Literal, NamedTuple

from pydantic import BaseModel, ValidationInfo, field_validator, model_validator

from vfs.authority import Authority, Provenance  # noqa: TC001 — Pydantic needs Provenance at runtime
from vfs.models.media import Source  # noqa: TC001 — Pydantic needs Source at runtime
from vfs.models.versioning import create_version as create_version_record
from vfs.paths import Path  # noqa: TC001 — Pydantic needs this at runtime for field resolution

PayloadKind = Literal["live", "snapshot", "diff", "tail"]
"""Closed vocabulary naming what a ``vfs_versions`` row holds."""

PAYLOAD_KINDS: Final[frozenset[str]] = frozenset({"live", "snapshot", "diff", "tail"})
"""All valid ``vfs_versions.payload_kind`` values."""


BodyField = Literal["content", "data"]
"""The authoritative body column name for a row: ``"content"`` for text, ``"data"`` for bytes."""


def body_field(source: str | None) -> BodyField:
    """Authoritative body column for *source*: ``"content"`` for text, ``"data"`` for bytes."""
    return "content" if source == "text" else "data"


def line_count(text: str | bytes) -> int:
    """Stored-column line-count law: newlines plus the final line, zero for empty.

    Every stored ``lines`` column — a text entry's, a version's, a
    rendering's — is counted here, so the same text never carries two
    numbers. Diff statistics (``lines_added``, ``lines_removed``) use the
    newline-terminated :func:`~vfs.models.versioning.diff_line_count` law.
    """
    if not text:
        return 0
    if isinstance(text, bytes):
        return text.count(b"\n") + 1
    return text.count("\n") + 1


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


def measure_body(body: str | bytes) -> BodyMetrics:
    """Measure *body* under the text or bytes measurement law according to its type."""
    return measure_bytes(body) if isinstance(body, bytes) else measure_text(body)


class Version(BaseModel):
    """One version row, addressed by its owning file + version number.

    ``file`` references the owning file by its path — a reference, not this
    version's own address. ``payload_kind`` names what the row stores:
    ``"live"`` holds no payload (the live body stays in ``vfs_content`` /
    ``vfs_blobs``), ``"snapshot"`` holds a complete body in ``content`` or
    ``data``, ``"tail"`` holds an append delta slice in ``content`` or
    ``data``, and ``"diff"`` holds a unified ``version_diff``.
    ``content_hash``/``size_bytes``/``lines`` always describe the *full*
    content of this version — never just a stored diff or tail slice.
    """

    file: Path
    number: int
    payload_kind: PayloadKind = "snapshot"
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
        if self.payload_kind == "live":
            if self.content is not None or self.version_diff is not None or self.data is not None:
                msg = "a live-body version row must not carry a stored payload"
                raise ValueError(msg)
        elif self.payload_kind == "diff":
            if self.content is not None or self.data is not None:
                msg = "a diff version row must not carry content or data"
                raise ValueError(msg)
        elif self.version_diff is not None:
            msg = f"a {self.payload_kind} version row must not carry version_diff"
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
            payload_kind="snapshot" if record.is_snapshot else "diff",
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
        if self.payload_kind == "live":
            msg = f"Cannot read stored_payload on a live-body version row: {self.file} v{self.number}"
            raise ValueError(msg)
        payload = self.version_diff if self.payload_kind == "diff" else self.content
        if payload is None:
            msg = f"Version row missing stored payload: {self.file} v{self.number}"
            raise ValueError(msg)
        return payload
