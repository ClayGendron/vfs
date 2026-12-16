"""What the rights verbs and ``rungs_at`` answer with: grants, memberships, and per-path rungs.

``grant``, ``revoke``, ``grants``, ``set_posture``, ``add_member`` and
``remove_member`` answer a :class:`Grants`; ``rungs_at`` answers a
:class:`Rungs`. Neither holds namespace rows:

    listed = fs.grants("/docs")
    [(g.principal_id, g.level) for g in listed.grants or ()]
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 — Pydantic needs this at runtime for field resolution
from typing import TYPE_CHECKING, Any, ClassVar, Final, NoReturn, Self

from pydantic import BaseModel, ConfigDict

from vfs.ops import Rung  # noqa: TC001 — Pydantic needs this at runtime for field resolution
from vfs.paths import (
    Path,
    is_face_trash_path,
    is_seam_view_path,
    is_trash_path,
    rebase_face_overflows,
    rebase_face_path,
    resolve_path,
    unrebase_face_path,
)
from vfs.results.envelope import Outcome, _validated_each
from vfs.results.kinds import Severity
from vfs.results.projection import validate_projection
from vfs.results.render import render_grants

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vfs.results.envelope import ResultError

_NO_MERGE: Final = "a Grants is not merged: a rights verb is answered by one mount, and its grants are not joined"
_NO_RUNGS_MERGE: Final = "a Rungs is not merged: rungs_at is asked of one storage, and its mappings are not joined"

# ---------------------------------------------------------------------------
# What a rights verb wrote, removed or listed
# ---------------------------------------------------------------------------


class Grant(BaseModel):
    """One grant: what *principal_id* holds at *path_prefix* and everything beneath it.

    ``level`` is the level granted, and ``None`` on the answer of a
    ``revoke``, whose grant is gone. ``granted_by`` and ``granted_at``
    say who wrote the grant and when, and ``revision`` is the revision
    of the rights the write was made at; a ``revoke`` carries none of
    the three, and a listing carries no ``revision``.
    """

    model_config = ConfigDict(frozen=True)

    principal_id: str
    path_prefix: str
    level: str | None = None
    granted_by: str | None = None
    granted_at: datetime | None = None
    revision: int | None = None


class Membership(BaseModel):
    """One membership: *principal_id* is a member of the group *group_id*.

    ``granted_by`` and ``granted_at`` say who added the member and when;
    the answer of a ``remove_member`` carries neither.
    """

    model_config = ConfigDict(frozen=True)

    principal_id: str
    group_id: str
    granted_by: str | None = None
    granted_at: datetime | None = None


class RelabelReport(BaseModel):
    """What a posture change's relabel did before the call answered.

    ``rows`` is the entries whose level it changed, ``statements`` the
    updates it ran, and ``transactions`` the chunks it committed.
    """

    model_config = ConfigDict(frozen=True)

    rows: int
    statements: int
    transactions: int = 0


# ---------------------------------------------------------------------------
# The answer of a rights verb
# ---------------------------------------------------------------------------


class Grants(Outcome):
    """The answer of a rights verb: the grants or the memberships it wrote, removed or listed.

    ``grant``, ``revoke``, ``grants`` and ``set_posture`` fill ``grants``;
    ``add_member`` and ``remove_member`` fill ``members``; ``set_posture``
    also fills ``relabel`` once its relabel has run. A field the verb
    does not fill is ``None``, and a listing that found nothing holds an
    empty tuple. The answer has no rows and no length: a grant is not an
    entry of the namespace.
    """

    grants: tuple[Grant, ...] | None = None
    members: tuple[Membership, ...] | None = None
    relabel: RelabelReport | None = None

    # -------------------------------------------------------------------
    # Merge policy
    # -------------------------------------------------------------------

    @classmethod
    def merge(cls, results: Iterable[Outcome], *, op: str | None = None) -> NoReturn:
        """Raise ``TypeError``: a ``Grants`` has no merge, and so no fan-out merge either.

        A rights verb is answered by the one mount that holds its path,
        so no two answers are joined, and a join that dropped the grants
        would read as a verb that filled nothing. :meth:`Outcome.merge`
        still joins the envelopes of rights answers.
        """
        raise TypeError(_NO_MERGE)

    # -------------------------------------------------------------------
    # Mount rebasing
    # -------------------------------------------------------------------

    def with_mount(self, mount: str) -> Self:
        """New answer with *mount* put in front of each grant's prefix, and every error rebased.

        A membership names no path and is left as it is. Mount-local seam
        trash prefixes (``/.vfs/trash/...``) translate to face ``/trash/...``
        addresses on every mount, ``/`` included, and root seam view prefixes
        (``/.vfs/bin/...``, ``/.vfs/mcp/...``) translate to ``/bin/...`` and
        ``/mcp/...`` on ``/``. A prefix that is not a valid path is left as the
        storage sent it.
        """
        rebased = super().with_mount(mount)
        if not mount or rebased.grants is None:
            return rebased
        mount_path = Path(mount)
        if mount_path == "/" and not any(
            is_trash_path(grant.path_prefix) or is_seam_view_path(grant.path_prefix) for grant in rebased.grants
        ):
            return rebased
        return rebased.model_copy(update={"grants": tuple(_under(grant, mount_path) for grant in rebased.grants)})

    def without_mount(self, mount: str) -> Self:
        """New answer with the *mount* prefix stripped from each grant's prefix and every error."""
        stripped = super().without_mount(mount)
        if not mount or stripped.grants is None:
            return stripped
        mount_path = Path(mount)
        if mount_path == "/" and not any(is_face_trash_path(grant.path_prefix) for grant in stripped.grants):
            return stripped
        return stripped.model_copy(update={"grants": tuple(_outside(grant, mount_path) for grant in stripped.grants)})

    # -------------------------------------------------------------------
    # Serialization
    # -------------------------------------------------------------------

    def to_str(
        self,
        *,
        projection: tuple[str, ...] | list[str] | None = None,
        budget: int | None = None,
        max_errors: int | None = None,
    ) -> str:
        """The grants or the memberships as a table, then the errors.

        The table has one arrangement, so a *projection* changes nothing; one that names an unknown
        field raises ``ValueError``, as it does on every answer.

        *budget* cuts the table's rows at the end of a line and adds one marker line that names the
        characters removed and the grants or memberships remaining. The errors section is never cut, and
        it grows with the distinct failures. When *max_errors* is given and the errors outnumber it, they
        print rolled up as :meth:`to_payload` rolls them, at most two lines for each kind. The answer's
        own grants, members and errors are unchanged.
        """
        validate_projection(projection)
        return render_grants(self._errors_rolled_beyond(max_errors), budget=budget)

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    @classmethod
    def _validated_items(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError]]:
        """The grants, members and relabel of *data* one at a time, a bad one quarantined, then the errors.

        A field the payload does not hold stays unfilled, and a relabel
        report that does not validate is quarantined alone.
        """
        kept: dict[str, Any] = {}
        bad: list[ResultError] = []
        for name, model, what in (("grants", Grant, "grant"), ("members", Membership, "member")):
            raw = data.pop(name, None)
            if raw is not None:
                kept[name], quarantined = _validated_each(raw, model, what)
                bad += quarantined
        relabel = data.pop("relabel", None)
        if relabel is not None:
            reports, quarantined = _validated_each([relabel], RelabelReport, "relabel report")
            kept["relabel"] = reports[0] if reports else None
            bad += quarantined
        _, errors = super()._validated_items(data)
        return kept, bad + errors


class Rungs(Outcome):
    """The answer of ``rungs_at``: each distinct path asked mapped to the highest rung the caller holds there.

    ``rungs`` holds the mapping in first-input order when the whole read
    succeeded, or ``None`` when the lookup failed (a failed lookup never
    publishes a partial or empty mapping). Success means only that the
    question was answered, and it authorizes nothing: every path asked is
    present as a key, including ``"none"`` (a non-empty string), so
    neither ``path in answer.rungs`` nor ``bool(answer.rungs[path])``
    says the caller holds anything. Compare
    ``vfs.storage.grants.LEVEL_RANK[rungs[path]]`` against the rank
    required instead. The answer has no rows, no length, and no merge.
    """

    _envelope_quarantine_severity: ClassVar[Severity] = Severity.error

    rungs: dict[Path, Rung] | None = None

    @classmethod
    def merge(cls, results: Iterable[Outcome], *, op: str | None = None) -> NoReturn:
        """Raise ``TypeError``: a ``Rungs`` has no merge, and so no fan-out merge either."""
        raise TypeError(_NO_RUNGS_MERGE)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _under(grant: Grant, mount: Path) -> Grant:
    """*grant* with *mount* in front of its prefix (mapping seam trash to ``/trash``); invalid/overflowing kept."""
    local = resolve_path(grant.path_prefix).path
    if local is None or rebase_face_overflows(mount, local):
        return grant
    return grant.model_copy(update={"path_prefix": str(rebase_face_path(local, mount))})


def _outside(grant: Grant, mount: Path) -> Grant:
    """*grant* with *mount* stripped from its prefix (mapping face trash to seam); invalid prefix kept."""
    local = resolve_path(grant.path_prefix).path
    return grant if local is None else grant.model_copy(update={"path_prefix": str(unrebase_face_path(local, mount))})
