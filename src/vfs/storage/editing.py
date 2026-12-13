"""The edit verb's shared semantics — one meaning for every backend.

Every storage backend adjudicates an edit identically: the target must be
a content-bearing row, the edit sequence threads through the replacement
engine, and the result re-enters ``Entry`` validation so edits obey the
same content invariants writes do. That agreement lives here rather than
in each backend, so it cannot drift.

An append's body is composed here for the same reason: which source a
row keeps when a tail is added is one rule, never a backend's choice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from pydantic import ValidationError

from vfs.models import CONTENT_KINDS, MEASURED_BODY, Entry
from vfs.results import ErrorKind, ResultError, classified, validation_message
from vfs.storage.replace import apply_edits

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.models import BodyMetrics
    from vfs.paths import ObjectKind, Path
    from vfs.storage.replace import EditOperation


def applied_text(
    target: Path,
    *,
    kind: str,
    content: str | None,
    edits: Sequence[EditOperation],
    max_bytes: int | None = None,
) -> str | ResultError:
    """Apply *edits* to one target's text without constructing or hashing the final ``Entry``."""
    if kind not in CONTENT_KINDS or content is None:
        return classified(ErrorKind.wrong_kind, target, detail="no editable content", data={"kind": kind})
    outcome = apply_edits(content, edits, max_bytes=max_bytes)
    if not outcome.success or outcome.content is None:
        data = {"new_present": True} if outcome.new_present else None
        return classified(ErrorKind.invalid, target, detail=outcome.error or "the edit did not apply", data=data)
    return outcome.content


def validated_edit(target: Path, *, kind: str, content: str, metrics: BodyMetrics | None = None) -> Entry | ResultError:
    """Validate an edited *content* through ``Entry``, reusing pre-measured *metrics* when provided."""
    fields = {"path": target, "kind": cast("ObjectKind", kind), "content": content}
    context = {MEASURED_BODY: metrics} if metrics is not None else None
    try:
        return Entry.model_validate(fields, context=context)
    except ValidationError as exc:
        return classified(ErrorKind.invalid, target, detail=validation_message(exc))


def edited_entry(
    target: Path, *, kind: str, content: str | None, edits: Sequence[EditOperation]
) -> Entry | ResultError:
    """Apply *edits* to one target: a validated ``Entry`` or a classified error.

    A non-content kind or absent content is ``wrong_kind``; a failed
    replacement is ``invalid``; and the edited content is ``invalid``
    when ``Entry`` — owner of every content invariant — rejects it.
    """
    text = applied_text(target, kind=kind, content=content, edits=edits)
    if isinstance(text, ResultError):
        return text
    return validated_edit(target, kind=kind, content=text)


def appended(stored: str | bytes, tail: str | bytes) -> str | bytes:
    """The body an append leaves: *stored*, then *tail*, as text when the row was text and the result still is.

    A row keeps its source when the joined body allows it. A bytes body
    takes the tail as bytes, a text tail as its UTF-8. A text body takes
    a text tail as it is, and a bytes tail when those bytes are UTF-8 and
    hold no NUL. Any other bytes tail turns the row into a bytes row,
    since the joined body is no longer text. The type of the result is
    the source of the row it leaves.
    """
    if isinstance(stored, bytes):
        return stored + (tail if isinstance(tail, bytes) else tail.encode())
    if isinstance(tail, str):
        return stored + tail
    try:
        text = tail.decode()
    except UnicodeDecodeError:
        return stored.encode() + tail
    return stored.encode() + tail if "\x00" in text else stored + text
