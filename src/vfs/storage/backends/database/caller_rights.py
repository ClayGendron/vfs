"""What the caller may do with each row a ``stat`` or an ``ls`` returns, when the call's ``columns`` asks.

``can_read`` and ``can_write`` are stored nowhere. A call that names either in ``columns`` runs under a
:class:`Stamping` view, even over the whole mount, and each row the view judges is stamped from the
rights columns it was judged on:

- a file may be read at ``read`` and overwritten at ``contribute``, the owner floor riding;
- a directory may be listed, and a fresh name beneath it is judged as a creation is: the ``add``
  compile's spans, or a label it may trust there, never the owner floor.

A directory no rule judged, a road or a head the verb supplies itself, is shown as listed and not
writable, since the gate refuses every create beneath a road. A whole view builds no range branch, so
it issues none of the dialect's range settings. A call that does not ask runs under the plain
:class:`~vfs.storage.backends.database.rights.Visibility`, and issues what it issued before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeVar

from vfs.models.entry import CALLER_FIELDS
from vfs.results import Rows
from vfs.storage.backends.database.descent import reported_path
from vfs.storage.backends.database.rights import Visibility

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models import EntryRow
    from vfs.ops import Rung
    from vfs.storage.backends.database.engine import EngineHost
    from vfs.storage.backends.database.rights import Resolution

A = TypeVar("A")

# ---------------------------------------------------------------------------
# The view a read runs under
# ---------------------------------------------------------------------------


def names_caller_fields(columns: frozenset[str] | None) -> bool:
    """Whether a projection asks what the caller may do with each row."""
    return columns is not None and bool(columns & CALLER_FIELDS)


def view_for(resolution: Resolution, rung: Rung, host: EngineHost, who: Authority, *, stamps: bool) -> Visibility:
    """The view a read verb's body runs under at *rung*: one that stamps when *stamps*, else the plain one."""
    kind = Stamping if stamps else Visibility
    owner = None if who.is_system else who.owner_subject
    budgets = (host.membership_budget, host.parameter_budget)
    return kind(resolution, rung, host.tables, host.profile, *budgets, road=not who.is_anonymous, owner=owner)


def stamped(answer: A, view: Visibility) -> A:
    """*answer* with each row stamped, when *view* is a :class:`Stamping` view and *answer* holds rows."""
    if not isinstance(view, Stamping) or not isinstance(answer, Rows):
        return answer
    return answer.model_copy(update={"rows": [view.stamp(row) for row in answer.rows]})


class Stamping(Visibility):
    """A view that keeps, as it judges each row, what the caller may do with it."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._judged: dict[str, tuple[bool, bool]] = {}

    def reads(self, mapping: Mapping[Any, Any]) -> bool:
        """The plain view's verdict, the row's two rights kept under the path it reports."""
        self._judged[reported_path(mapping)] = self._rights_of(mapping)  # ty: ignore[invalid-argument-type]
        return super().reads(mapping)

    def stamp(self, row: EntryRow) -> EntryRow:
        """*row* with ``can_read`` and ``can_write`` set and named in its mask; a file never judged is left."""
        rights = self._judged.get(row.path)
        if rights is None:
            if row.kind != "directory":
                return row
            rights = (True, False)
        can_read, can_write = rights
        update = {"can_read": can_read, "can_write": can_write, "populated": row.populated | CALLER_FIELDS}
        return row.model_copy(update=update)

    async def prepare(self, session: AsyncSession) -> None:
        """The plain view's settings, but none for a whole view, which builds no range branch."""
        if not self.rights.whole:
            await super().prepare(session)

    def _rights_of(self, mapping: Mapping[Any, Any]) -> tuple[bool, bool]:
        if mapping["kind"] == "directory":
            return True, self.resolution.at("add").admits(mapping["path"], None, mapping["everyone_level"])
        return self.holds(mapping, "read"), self.holds(mapping, "contribute")
