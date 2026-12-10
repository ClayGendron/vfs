"""Pure slice-marker formatting for ranged ``read`` output.

Draws ``[slice: bytes A-B...]`` (with an en-dash) using only facts carried on an
:class:`~vfs.models.EntryRow`, leaving unsliced reads unchanged.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vfs.models import EntryRow


def slice_marker(row: EntryRow) -> str | None:
    """Format the ``[slice: ...]`` footer line for a ranged row, or ``None`` when unsliced."""
    if row.range_start is None or row.range_length is None:
        return None
    start = row.range_start
    end = start + row.range_length
    total = _known_total(row)
    parts = f"bytes {start}\u2013{end}"
    if total is not None:
        parts = f"{parts} of {total}"
    if total is not None and end >= total:
        parts = f"{parts}; end"
    elif row.range_length > 0:
        parts = f"{parts}; next offset={end}"
    if row.range_verified is False:
        parts = f"{parts}, source hash unverified"
    return f"[slice: {parts}]"


def _known_total(row: EntryRow) -> int | None:
    """Return ``size_bytes`` only when it demonstrably measures *row*'s served body on one coherent snapshot."""
    if "size_bytes" not in row.populated or row.size_bytes is None:
        return None
    if "version" in row.populated and row.version is None:
        return None
    is_raw = row.data is not None and row.content is None
    is_text_source = row.content is not None and row.data is None and row.source == "text" and row.version is not None
    if is_raw or is_text_source:
        return row.size_bytes
    return None
