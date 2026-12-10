"""The cut a ranged read serves: the range gate, the outward UTF-8 snap, and the cut of an ordinary read.

A ranged read asks for the bytes ``[offset, offset + length)`` of each
body. Raw ``data`` is served as those bytes, cut short at the end. Text
``content`` is served as the smallest run of whole UTF-8 characters that
covers them, so each edge moves outward by at most three bytes, and the
row says where the served bytes start and how many there are::

    read(
        "/a.txt", range=(2, 1)
    )  # "a😀z": serves "😀", range_start=1, range_length=4

A storage that cuts in its engine fetches the window :func:`text_window`
names and snaps it with :func:`snap_text`. Any other storage serves one
ordinary read and :func:`slice_rows` cuts it, through the same snap, so
both paths give one answer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.ops import ByteRange
from vfs.storage.protocol import SupportsTraits

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from vfs.authority import Authority
    from vfs.models import EntryRow
    from vfs.results import Rows
    from vfs.storage.protocol import SupportsRead

RANGE_FIELDS: Final[frozenset[str]] = frozenset({"range_start", "range_length"})
"""The two row fields that say which bytes of the body a ranged read served."""

# A UTF-8 character's edge moves past at most three continuation bytes.
_LOOKAROUND: Final = 3


class Snapped(NamedTuple):
    """The whole-character bytes a text window serves, and the body offset they start at."""

    body: bytes
    start: int


# ---------------------------------------------------------------------------
# The range and its windows
# ---------------------------------------------------------------------------


def range_violation(value: object, ceiling: int) -> str | None:
    """Why *value* is no range: two integers, never booleans, each from 0 to *ceiling*; ``None`` when it is one."""
    if not isinstance(value, (tuple, list)) or len(value) != len(ByteRange._fields):
        return f"must be a pair of integers (offset, length), got {type(value).__name__}"
    for name, item in zip(ByteRange._fields, value, strict=True):
        if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item <= ceiling:
            return f"{name} must be an integer >= 0 and <= {ceiling}, got {item!r}"
    return None


def one_body_violation(columns: Iterable[object] | None) -> str | None:
    """Why a ranged read's *columns* name no single body: exactly one of ``content`` and ``data``, or none given."""
    if columns is None or len(frozenset(columns) & {"content", "data"}) == 1:
        return None
    return "a ranged read projects exactly one of content and data"


def text_window(offset: int, length: int, ceiling: int) -> ByteRange:
    """The bytes a text read fetches: the request widened by three bytes on each side, held inside *ceiling*."""
    if length == 0:
        return ByteRange(offset, 0)
    start = max(0, offset - _LOOKAROUND)
    return ByteRange(start, min(ceiling, offset + length + _LOOKAROUND) - start)


def snap_text(window: bytes, base: int, offset: int, length: int) -> Snapped:
    """The whole characters of *window*, which starts at body byte *base*, that cover ``[offset, offset+length)``.

    The start retreats to its character's lead byte and the end advances
    past its character's continuation bytes, inside the window. A request
    that is empty or starts past the window serves no bytes at *offset*.
    The bytes are not decoded here; a malformed window fails its decode.
    """
    start = offset - base
    if length == 0 or start >= len(window):
        return Snapped(b"", offset)
    while start > 0 and _continues(window[start]):
        start -= 1
    end = min(offset - base + length, len(window))
    while end < len(window) and _continues(window[end]):
        end += 1
    return Snapped(window[start:end], base + start)


# ---------------------------------------------------------------------------
# The cut of a whole read
# ---------------------------------------------------------------------------


async def read_through(storage: SupportsRead, authority: Authority, kwargs: Mapping[str, Any]) -> Rows[EntryRow]:
    """Read from *storage*: strip ``verify`` when default or unchecked, and cut ranges when ``read_range`` is absent."""
    asked = dict(kwargs)
    if "verify" in asked and (
        asked["verify"] is True or not (isinstance(storage, SupportsTraits) and "read_check" in storage.traits())
    ):
        asked.pop("verify")
    span = asked.pop("range", None)
    if span is None:
        return await storage.read(authority=authority, **asked)
    if isinstance(storage, SupportsTraits) and storage.traits().get("read_range") == "engine":
        return await storage.read(authority=authority, range=span, **asked)
    return slice_rows(await storage.read(authority=authority, **asked), ByteRange(*span))


def served_window(body: bytes) -> bytes:
    """Accounting seam for the pre-cut body bytes moved by a ranged read; returns *body* unchanged."""
    return body


def slice_rows(result: Rows[EntryRow], span: ByteRange) -> Rows[EntryRow]:
    """*result* with each served body cut to *span*; errors, masks, paths and order stay as they were."""
    seen: set[Any] = set()
    cut: list[EntryRow] = []
    for row in result.rows:
        first = row.path not in seen
        seen.add(row.path)
        cut.append(cut_row(row, span, account=first))
    return result.model_copy(update={"rows": tuple(cut)})


def cut_row(row: EntryRow, span: ByteRange, *, account: bool = True) -> EntryRow:
    """One row's served body cut to *span* with its two range fields; a row with no body passes untouched."""
    offset, length = span
    if row.data is not None:
        raw = served_window(row.data) if account else row.data
        body, start, served = raw[offset : offset + length], offset, "data"
        value: object = body
    elif row.content is not None:
        encoded = row.content.encode()
        synthesized_empty = row.source == "bytes" and row.render_status == "empty" and row.content == ""
        raw = served_window(encoded) if (account and not synthesized_empty) else encoded
        snapped = snap_text(raw, 0, offset, length)
        body, start, served = snapped.body, snapped.start, "content"
        value = body.decode()
    else:
        return row
    update = {served: value, "range_start": start, "range_length": len(body), "populated": row.populated | RANGE_FIELDS}
    return row.model_copy(update=update)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _continues(byte: int) -> bool:
    """Whether *byte* continues a UTF-8 character rather than leading one."""
    return byte & 0xC0 == 0x80
