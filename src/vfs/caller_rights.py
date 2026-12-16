"""The router's word on what a caller may do with each row of a ``stat`` or an ``ls``.

A storage stamps ``can_read`` and ``can_write`` from the caller's grants alone, and only when the call's
``columns`` names them. The router then lowers ``can_write`` wherever its own write gate would refuse:
on a mount that does not serve writes, in the reserved space, and where a permission map says read. A
directory row no storage judged, one the router supplies between mounts, is shown as listed and not
writable:

    rows = shown_rights(routed, columns, listing)

This module is not public. ``vfs.base`` calls it after routing ``stat`` and ``ls``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs.models.entry import CALLER_FIELDS
from vfs.paths import check_target_path
from vfs.permissions import check_writable_composed

if TYPE_CHECKING:
    from vfs.listing import MountListing
    from vfs.models import EntryRow
    from vfs.results import Rows

# ---------------------------------------------------------------------------
# Shown rights
# ---------------------------------------------------------------------------


def shown_rights(result: Rows[EntryRow], columns: frozenset[str] | None, listing: MountListing) -> Rows[EntryRow]:
    """*result* with each row's ``can_write`` as the router's write gate leaves it, when ``columns`` asks."""
    if columns is None or not CALLER_FIELDS.intersection(columns):
        return result
    rows = [_judged_row(row, listing) for row in result.rows]
    return result.model_copy(update={"rows": rows})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _judged_row(row: EntryRow, listing: MountListing) -> EntryRow:
    """One row's two fields: a bare directory's stamped, a storage's ``can_write`` lowered where refused."""
    if "can_read" not in row.populated:
        if row.kind != "directory":
            return row
        shown = {"can_read": True, "can_write": False, "populated": row.populated | CALLER_FIELDS}
        return row.model_copy(update=shown)
    if not row.can_write:
        return row
    holder = listing.holder(row.path)
    assert holder is not None, "a routed row lies under a mount"
    refused = (
        "write" not in holder.caps
        or not check_target_path(row.path, verb="write", at_root=True)[0]
        or not check_target_path(row.path.without_mount(holder.path), verb="write")[0]
        or check_writable_composed(listing.permission_layers(row.path), "write") is not None
    )
    return row.model_copy(update={"can_write": False}) if refused else row
