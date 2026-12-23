"""Descent classification, bounded path fetches, and namespace scoping.

The shared idioms every database verb family leans on, named once.
:func:`classify_misses` is the shared descent ladder: a target that
missed resolution is classified by walking its ancestor chain
leftmost-first — a missing ancestor is ``not_found`` at that component,
an ancestor stored as a non-directory is ``wrong_kind`` there, and only
when the whole parent chain is sound is the miss the leaf's own
``not_found``. The first failing boundary wins and the walk never looks
ahead, so ancestor errors dominate leaf errors structurally.

A path holds at most one live row and any number of deleted ones, so
every lookup by path names its side. :func:`rows_by_path` is the one
bounded fetch: on the live side chunked ``path IN`` selects with the
live term, merged into a ``path → row`` map; on the deleted side a
statement driven by its list of targets, one seek of the deleted side's
path index for each, which reads the newest deleted row at each target
(:func:`newest_deleted`). No statement grows with batch size on any
engine. :func:`reached_deleted` is the deleted row a caller reaches at a
path it names: the newest there where the caller is admitted to it, and
otherwise the newest it owns, read by a second statement of the same
spelling for the refused targets alone. :func:`descendants` is the one
subtree predicate, on any path-valued key column: the open range
``root/ < path < root0`` where the profile declares bytewise keys, which
keeps its index condition in a plan cached without its values, and the
escaped ``LIKE`` on the generic floor. It owns the ROOT branch, where
naive prefix composition would produce ``//%``. :func:`subtree_filter`
and :func:`descendant_filter` apply it to the entry table, and
:func:`bound_descendants` is its form for a statement run once per root.
:func:`tombstone_side` is the one spelling of the tombstone term every
predicate carries, and :func:`tombstoned_roots` names the rows a delete
named.

:func:`liveness_filters` is the one-scope namespace filter enumeration
verbs apply: the tombstone term first — every live enumeration carries
``deleted_at IS NULL``, every trash-view enumeration its negation and
the newest deleted row at each path alone — then the ``/.vfs`` meta
subtree, excluded from default-scope enumeration unless the target is
anchored inside it. A miss reads the live side, and a refusal that
blames a path holding no live row asks the deleted side for the row the
caller reaches there (:func:`deleted_hints`): ``not_found`` then carries
the trashed hint (:func:`trashed_hint`), so an agent knows ``restore``
applies.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, TypeVar, cast

from sqlalchemy import BigInteger, Table, and_, bindparam, column, literal_column, not_, or_, select, true, values

from vfs.paths import (
    HOME_ROOT,
    MAX_PATH_LENGTH,
    METADATA_ROOT,
    ROOT,
    TMP_ROOT,
    TRASH_ROOT,
    Path,
    address_of,
    byte_length,
    trash_path_of,
)
from vfs.results import ErrorKind, ResultError, classified, wrong_kind
from vfs.results.kinds import DELETED_AT_KEY, TRASH_PATH_KEY, TRASHED_KEY
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.protocol import TOOL_HEADS

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from datetime import datetime

    from sqlalchemy import ColumnElement, FromClause, Select
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models import Row
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility

    # The judgment a caller passes on a deleted row it would reach: whether it is admitted to the row.
    Admits = Callable[[Mapping[Any, Any]], bool]

# The row of the verb whose rows are reported: a grep hit or a search hit.
R = TypeVar("R", bound="Row")

LIKE_ESCAPE: Final = "\\"

Side = Literal["live", "newest_deleted"]
"""The side of a lookup by path: the one live row at a path, or the newest deleted row there."""


class KeptApart(NamedTuple):
    """The directories of a root storage that a named caller's retention pass leaves to the system's."""

    folders: bool = False
    """Whether the storage keeps session folders, beneath ``/tmp``."""
    homes: bool = False
    """Whether the storage keeps homes, beneath ``/home``."""
    tools: bool = False
    """Whether the storage keeps tools, beneath ``/bin`` and ``/mcp``."""

    def roots(self) -> tuple[str, ...]:
        """The directories kept, each of whose rows a named caller's retention pass leaves alone."""
        held = ((TMP_ROOT, self.folders), (HOME_ROOT, self.homes), *((head, self.tools) for head in TOOL_HEADS))
        return tuple(root for root, kept in held if kept)


NOTHING_KEPT: Final = KeptApart()
"""A storage that keeps none of them, as every mount but a kernel's root is."""


ASSUMED_KEY: Final = "vfs_assumed_rows"
"""Where a proof's read session keeps the live rows it judges as though they stood: ``path → column → value``."""


# The trash view's heads as the descent ladder sees them: synthesized
# directories, never stored rows, so neither is ever the missing component.
_VIEW_HEADS: Final[dict[str, str]] = {METADATA_ROOT: "directory", TRASH_ROOT: "directory"}


# ---------------------------------------------------------------------------
# Miss classification — the shared descent ladder
# ---------------------------------------------------------------------------


async def classify_misses(
    session: AsyncSession,
    entry: Table,
    targets: Sequence[Path],
    profile: DialectProfile,
    membership_budget: int,
    *,
    admits: Admits | None = None,
    owner: str | None = None,
) -> list[ResultError]:
    """Classify every missed *target*; one chunked query of the live rows at the targets and their ancestors.

    A path that holds only deleted rows reads as absent: the miss is
    ``not_found`` at the leaf or at that component, and it carries the
    trashed hint where the deleted side holds a row the caller reaches
    there, judged by *admits* for the caller *owner*. That is one more
    statement, issued only when a miss is ``not_found``.
    """
    kinds: dict[str, str] = {}
    for chunk in chunked(sorted(targets_with_ancestors(targets)), membership_budget):
        stmt = select(entry.c.path, entry.c.kind).where(
            membership(entry.c.path, chunk, profile), tombstone_side(entry, trashed=False)
        )
        kinds.update({row.path: row.kind for row in await session.execute(stmt)})
    errors = [classify_miss(target, kinds) for target in targets]
    return await hinted(session, entry, errors, profile, membership_budget, admits=admits, owner=owner)


def classify_miss(target: Path, kinds: Mapping[str, str]) -> ResultError:
    """The descent ladder against an already-fetched ``path → kind`` map of live rows.

    The pure half of :func:`classify_misses`, for callers that classify
    against a pinned snapshot rather than live state — a first failing
    boundary in the ancestor chain wins, then the leaf's own miss. The
    trashed hint is added after, by :func:`hinted`.
    """
    for ancestor in ancestor_chain(target):
        kind = kinds.get(ancestor)
        if kind is None:
            return classified(ErrorKind.not_found, ancestor, target=target)
        if kind != "directory":
            return wrong_kind(kind, ancestor, target=target)
    return classified(ErrorKind.not_found, target)


def trashed_hint(deleted_at: datetime, *, path: str | None = None) -> dict[str, object]:
    """The fields a refusal at a tombstoned row carries: the flag, the time of the delete, and its trash path."""
    hint: dict[str, object] = {TRASHED_KEY: True, DELETED_AT_KEY: deleted_at.isoformat()}
    if path is not None:
        trashed = trash_path_of(path)
        if byte_length(trashed) > MAX_PATH_LENGTH:
            hint["vfs.overflow"] = {"trash_path": trashed}
        else:
            hint[TRASH_PATH_KEY] = trashed
    return hint


async def hinted(
    session: AsyncSession,
    entry: Table,
    errors: Sequence[ResultError],
    profile: DialectProfile,
    membership_budget: int,
    *,
    admits: Admits | None = None,
    owner: str | None = None,
) -> list[ResultError]:
    """*errors* with the trashed hint on each ``not_found`` whose path holds a deleted row the caller reaches.

    The deleted side is asked only for the paths the refusals blame, and
    only when one blames a path, so a call that refuses nothing or blames
    no path issues no statement. *admits* judges each row for the caller
    *owner*, at the ``list`` rung; with none, every row passes.
    """
    blamed = {str(e.path) for e in errors if e.kind == ErrorKind.not_found and e.path is not None and not _hinted(e)}
    if not blamed:
        return list(errors)
    found = await deleted_hints(session, entry, blamed, profile, membership_budget, admits=admits, owner=owner)
    return [_with_hint(error, found) for error in errors]


async def deleted_hints(
    session: AsyncSession,
    entry: Table,
    paths: Iterable[str],
    profile: DialectProfile,
    membership_budget: int,
    *,
    admits: Admits | None = None,
    owner: str | None = None,
) -> dict[str, datetime]:
    """``path → deleted_at`` of the deleted row the caller reaches at each of *paths*, where there is one."""
    columns = [entry.c.path, entry.c.deleted_at, entry.c.owner_id, entry.c.everyone_level]
    found = await reached_deleted(
        session, entry, paths, columns, profile, membership_budget, admits=admits, owner=owner
    )
    return {path: row["deleted_at"] for path, row in found.items()}


async def miss_errors(
    session: AsyncSession,
    entry: Table,
    targets: Sequence[Path],
    found: Mapping[str, object],
    profile: DialectProfile,
    membership_budget: int,
) -> dict[Path, ResultError]:
    """Descent-classified errors for each *target* absent from *found* — the live rows — keyed by target."""
    misses = [target for target in dict.fromkeys(targets) if str(target) not in found]
    if not misses:
        return {}
    return dict(zip(misses, await classify_misses(session, entry, misses, profile, membership_budget), strict=True))


def ancestor_chain(path: Path) -> list[Path]:
    """Proper ancestors of *path*, shallowest first, root excluded."""
    chain: list[Path] = []
    cur = str(path)
    sep = cur.rfind("/")
    while sep > 0:
        cur = cur[:sep]
        chain.append(Path._brand(cur))
        sep = cur.rfind("/")
    chain.reverse()
    return chain


# ---------------------------------------------------------------------------
# Bounded fetch — the path-membership kernel
# ---------------------------------------------------------------------------


async def rows_by_path(
    session: AsyncSession,
    entry: Table,
    paths: Iterable[str],
    columns: Sequence[ColumnElement[Any]],
    profile: DialectProfile,
    membership_budget: int,
    *,
    side: Side,
    source: FromClause | None = None,
) -> dict[str, RowMapping]:
    """The row on *side* at each of *paths*, merged into a ``path → row`` map.

    The live side is chunked ``path IN`` selects with the live term, so a
    path yields its one live row by the key, and a row a proof's session
    assumes stands (:data:`ASSUMED_KEY`) answers where none is stored.
    The newest deleted side is :func:`newest_deleted`. *columns* must
    include ``entry.c.path`` — it keys the map. *source* replaces the
    implicit FROM when the projection joins another table (the content
    join). Deduplicated and sorted, so no statement grows with batch size
    and chunk boundaries are deterministic.
    """
    if side == "newest_deleted":
        return await newest_deleted(session, entry, paths, columns, profile, membership_budget, source=source)
    found: dict[str, RowMapping] = {}
    wanted = set(paths)
    for chunk in chunked(sorted(wanted), membership_budget):
        stmt = select(*columns).where(membership(entry.c.path, chunk, profile), tombstone_side(entry, trashed=False))
        if source is not None:
            stmt = stmt.select_from(source)
        found.update({mapping["path"]: mapping for mapping in (await session.execute(stmt)).mappings()})
    assumed: Mapping[str, Mapping[str, Any]] = session.info.get(ASSUMED_KEY, {})
    for path in (path for path in assumed if path in wanted and path not in found):
        found[path] = cast("RowMapping", {column.key: assumed[path].get(column.key) for column in columns})
    return found


async def newest_deleted(
    session: AsyncSession,
    entry: Table,
    paths: Iterable[str],
    columns: Sequence[ColumnElement[Any]],
    profile: DialectProfile,
    membership_budget: int,
    *,
    owner: str | None = None,
    source: FromClause | None = None,
) -> dict[str, RowMapping]:
    """The newest deleted row at each of *paths*, or the newest *owner* owns there: one driven seek a target.

    The list of targets drives the read, one bind a target, chunked by
    the budget: each target reads the last entry of the deleted side's
    path index for its path (with *owner*, of the owner index), so the
    cost is the targets' and never the deleted rows lying at them. The
    spelling is the profile's ``target_seek``: a lateral join, or a join
    to the row a scalar subquery names.
    """
    found: dict[str, RowMapping] = {}
    for chunk in chunked(sorted(set(paths)), membership_budget):
        stmt = _newest_statement(entry, chunk, columns, profile, owner=owner, source=source)
        found.update({mapping["path"]: mapping for mapping in (await session.execute(stmt)).mappings()})
    return found


async def reached_deleted(
    session: AsyncSession,
    entry: Table,
    paths: Iterable[str],
    columns: Sequence[ColumnElement[Any]],
    profile: DialectProfile,
    membership_budget: int,
    *,
    admits: Admits | None = None,
    owner: str | None = None,
    source: FromClause | None = None,
    hidden: dict[str, RowMapping] | None = None,
) -> dict[str, RowMapping]:
    """The deleted row the caller reaches at each of *paths*: found in at most two steps, a seek a target each.

    The first step reads the newest deleted row at each path, and
    *admits* judges it. Rows at one path share the path's grants and
    posture, so a caller refused the newest is admitted to no row there
    but its own: for those paths alone, and for a named caller *owner*
    alone, a second step reads the newest row it owns, judged the same
    way. *columns* carry what *admits* reads; with no *admits* the newest
    is reached by every caller. *hidden*, where given, gathers the newest
    row at each path where the caller reaches none.
    """
    found = await newest_deleted(session, entry, paths, columns, profile, membership_budget, source=source)
    if admits is None:
        return found
    reached = {path: row for path, row in found.items() if admits(row)}
    refused = [path for path in found if path not in reached]
    if refused and owner is not None:
        owned = await newest_deleted(
            session, entry, refused, columns, profile, membership_budget, owner=owner, source=source
        )
        reached.update({path: row for path, row in owned.items() if admits(row)})
    if hidden is not None:
        hidden.update({path: found[path] for path in refused if path not in reached})
    return reached


def targets_with_ancestors(targets: Iterable[Path]) -> set[str]:
    """Every target plus its proper ancestors and the root, as stored path strings."""
    out: set[str] = {ROOT}
    for target in targets:
        cur = str(target)
        while cur not in out:
            out.add(cur)
            sep = cur.rfind("/")
            cur = cur[:sep] if sep > 0 else ROOT
    return out


def body_join_guard(
    entry: Table,
    need: int,
    covered: Sequence[str],
    owner_ids: Sequence[str],
    profile: DialectProfile,
) -> ColumnElement[bool]:
    """Conservative row-level guard for body LEFT JOINs so unreadable rows never fetch body bytes."""
    terms: list[ColumnElement[bool]] = [entry.c.everyone_level >= need]
    if covered:
        terms.append(membership(entry.c.path, covered, profile))
    if owner_ids:
        terms.append(membership(entry.c.owner_id, owner_ids, profile))
    return or_(*terms)


# ---------------------------------------------------------------------------
# Namespace scoping — subtree predicates and the meta liveness filter
# ---------------------------------------------------------------------------


def subtree_filter(entry: Table, root: str, profile: DialectProfile) -> ColumnElement[bool]:
    """*root* itself or any strict descendant, on the entry table's path."""
    return or_(entry.c.path == root, descendant_filter(entry, root, profile))


def outside_tmp(entry: FromClause, profile: DialectProfile, *, keeps_folders: bool) -> list[ColumnElement[bool]]:
    """The terms that leave out every row beneath ``/tmp``: one where the storage keeps session folders, else none.

    Every reader of the index carries them, so no body beneath ``/tmp`` is posted, ranked or returned
    by a search whatever flags its row holds. The term compares a path each statement already reads.
    """
    return [not_(descendants(entry.c.path, TMP_ROOT, profile))] if keeps_folders else []


def outside_kept(entry: FromClause, profile: DialectProfile, kept: KeptApart) -> list[ColumnElement[bool]]:
    """The terms that leave out ``/tmp``, ``/home`` and the tool heads with every row beneath, one for each kept.

    A named caller's retention pass judges no right per row, so it carries them and destroys
    nothing a session, a home or a tool head holds, the deleted head itself with what went with
    it included; the system's pass carries none. Each term compares a path the statement
    already reads.
    """
    return [not_(or_(entry.c.path == root, descendants(entry.c.path, root, profile))) for root in kept.roots()]


def descendant_filter(entry: FromClause, root: str, profile: DialectProfile) -> ColumnElement[bool]:
    """Strict descendants of *root*, on the entry table's path."""
    return descendants(entry.c.path, root, profile)


def descendants(column: ColumnElement[Any], root: str, profile: DialectProfile) -> ColumnElement[bool]:
    """Strict descendants of *root* on a path-valued key *column*: a key range, or the floor's ``LIKE``.

    Owns the ROOT branch: naive prefix composition would produce
    ``//%``, which matches nothing — under the root, every row but the
    root itself is a descendant.
    """
    if root == ROOT:
        return column != str(ROOT)
    if profile.bytewise_keys:
        low, high = descendant_bounds(root)
        return and_(column > low, column < high)
    return column.like(descendant_pattern(root, profile), escape=LIKE_ESCAPE)


def bound_descendants(column: ColumnElement[Any], profile: DialectProfile) -> ColumnElement[bool]:
    """:func:`descendants` with its root bound per execution, the values from :func:`descendant_binds`.

    For a statement run once per root of a batch. The root is never
    ``/``: that form is a comparison with no bound root.
    """
    if profile.bytewise_keys:
        return and_(column > bindparam("b_lo"), column < bindparam("b_hi"))
    return column.like(bindparam("b_pattern"), escape=LIKE_ESCAPE)


def descendant_binds(root: str, profile: DialectProfile) -> dict[str, str]:
    """The values :func:`bound_descendants` takes for *root*."""
    if profile.bytewise_keys:
        low, high = descendant_bounds(root)
        return {"b_lo": low, "b_hi": high}
    return {"b_pattern": descendant_pattern(root, profile)}


def descendant_bounds(root: str) -> tuple[str, str]:
    """The open key range of *root*'s strict descendants: ``/`` (0x2F) sorts just before ``0`` (0x30)."""
    return (str(ROOT), "0") if root == ROOT else (root + "/", root + "0")


def descendant_pattern(root: str, profile: DialectProfile) -> str:
    """The escaped ``LIKE`` pattern of *root*'s strict descendants, the generic floor's form."""
    return escape_like(root, profile) + "/%"


def tombstone_side(entry: FromClause, *, trashed: bool) -> ColumnElement[bool]:
    """The side of the tombstone a predicate wants its rows on: live, or tombstoned under the trash view. No bind."""
    return entry.c.deleted_at.is_not(None) if trashed else entry.c.deleted_at.is_(None)


def live_generation(entry: FromClause) -> ColumnElement[bool]:
    """The live side named by the generation: a live row's name generation is zero, a deleted row's its own id.

    The table's own check holds the two together, so beside a path
    this term is one seek of the unique key of the path and the
    generation. :func:`tombstone_side` names the same rows by their
    deletion time, which every index over the live rows alone answers
    too: a planner that believes those indexes empty may read one whole.
    """
    return entry.c.name_generation == literal_column("0", BigInteger)


def tombstoned_roots(entry: FromClause) -> ColumnElement[bool]:
    """The rows a delete named: a tombstoned root is its own ``trash_root_id``."""
    return entry.c.trash_root_id == entry.c.entry_id


def liveness_filters(
    entry: FromClause, profile: DialectProfile, *, include_meta: bool, trashed: bool = False
) -> list[ColumnElement[bool]]:
    """Enumeration-scope predicates: the tombstone term, then meta hidden unless anchored inside it.

    *trashed* flips the term for the trash view, which enumerates the
    newest deleted row at each path alone; the meta exclusion keeps its
    meaning either way. The newest term carries no rights, so it reads
    the deleted side's path index's last entry for the path whoever asks.
    """
    terms: list[ColumnElement[bool]] = [tombstone_side(entry, trashed=trashed)]
    if trashed:
        terms.append(entry.c.id == _newest_id(entry, entry.c.path))
    if not include_meta:
        terms += [entry.c.path != METADATA_ROOT, ~descendant_filter(entry, METADATA_ROOT, profile)]
    return terms


def escape_like(text: str, profile: DialectProfile) -> str:
    """Escape LIKE metacharacters so *text* matches only itself as a prefix.

    The escape character, ``%`` and ``_`` are the metacharacters on both
    supported engines and the floor. *profile* is the slot for an
    engine's own escaping, which the callers of this chain pass through.
    """
    del profile
    return (
        text.replace(LIKE_ESCAPE, LIKE_ESCAPE + LIKE_ESCAPE)
        .replace("%", LIKE_ESCAPE + "%")
        .replace("_", LIKE_ESCAPE + "_")
    )


async def classify_unresolved(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    rows: Mapping[str, RowMapping],
    gone: Mapping[str, str],
    targets: Sequence[Path],
    view: Visibility | None,
) -> dict[Path, ResultError]:
    """The descent ladder for every target no row answered, walked on the side each addresses.

    *rows* is the point fetch of the live side, and *gone* the kind of each
    path the trash shows the caller among the targets and their ancestors:
    a deleted row's, or a directory above one. The live side climbs the
    live rows the view shows, and only its refusals ask the deleted side
    for the hint, at a row the view lets the caller list. The trash side
    climbs *gone*, keyed at the view addresses beneath the synthesized
    heads, so the first missing component is named in the caller's own
    coordinates and a hidden row reads as an absent one.
    """
    if not targets:
        return {}
    kinds = {p: row["kind"] for p, row in rows.items()} if view is None else await view.seen_kinds(session, rows)
    trash_kinds = _VIEW_HEADS | {TRASH_ROOT + path: kind for path, kind in gone.items()}
    misses = {target: classify_miss(target, trash_kinds) for target in targets if address_of(str(target)).trashed}
    live = [target for target in targets if target not in misses]
    plain = [classify_miss(target, kinds) for target in live]
    asked = view.hint(session, plain) if view is not None else hinted(session, entry, plain, profile, membership_budget)
    refusals = await asked
    misses.update(zip(live, refusals, strict=True))
    return {target: misses[target] for target in targets}


# ---------------------------------------------------------------------------
# Reported paths — where a row of either side is shown
# ---------------------------------------------------------------------------


def reported_path(mapping: RowMapping) -> str:
    """The path a fetched row reports: its own, or for a deleted row its trash path."""
    return mapping["path"] if mapping.get("deleted_at") is None else trash_path_of(mapping["path"])


def reported_rows(rows: list[R], *, trashed: bool) -> list[R]:
    """*rows* of one side as reported: a trash-view row at its trash path, a live row as it is."""
    if not trashed:
        return rows
    return [row.model_copy(update={"path": Path._brand(trash_path_of(row.path))}) for row in rows]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _hinted(error: ResultError) -> bool:
    """Whether *error* already carries the trashed hint."""
    return bool(error.data and error.data.get(TRASHED_KEY))


def _with_hint(error: ResultError, found: Mapping[str, datetime]) -> ResultError:
    """*error* with the trashed hint where it is a ``not_found`` at a path *found* names."""
    deleted_at = found.get(str(error.path)) if error.kind == ErrorKind.not_found and not _hinted(error) else None
    if deleted_at is None:
        return error
    path = str(error.path) if error.path is not None else None
    return error.model_copy(update={"data": {**(error.data or {}), **trashed_hint(deleted_at, path=path)}})


_NEWEST_ALIAS_KEY: Final = "vfs_newest_alias"


def _newest_id(entry: FromClause, path: ColumnElement[Any], owner: str | None = None) -> ColumnElement[Any]:
    """The id of the newest deleted row at *path*, or the newest *owner* owns there: one ordered, limited select."""
    if isinstance(entry, Table):
        newest = entry.info.get(_NEWEST_ALIAS_KEY)
        if newest is None:
            newest = entry.alias("newest")
            entry.info[_NEWEST_ALIAS_KEY] = newest
    else:
        # An alias of the entries holds no info to keep a second alias in.
        newest = entry.alias("newest")
    terms = [newest.c.path == path, newest.c.deleted_at.is_not(None)]
    if owner is not None:
        terms.append(newest.c.owner_id == owner)
    stmt = select(newest.c.id).where(*terms).order_by(newest.c.deleted_at.desc(), newest.c.name_generation.desc())
    return stmt.limit(1).scalar_subquery()


def _newest_statement(
    entry: Table,
    chunk: Sequence[str],
    columns: Sequence[ColumnElement[Any]],
    profile: DialectProfile,
    *,
    owner: str | None,
    source: FromClause | None,
) -> Select[Any]:
    """One driven lookup of the newest deleted row at each target of *chunk*, in the profile's spelling."""
    targets = values(column("p", entry.c.path.type), name="targets").data([(path,) for path in chunk]).cte("targets")
    if profile.target_seek == "lateral":
        terms = [entry.c.path == targets.c.p, entry.c.deleted_at.is_not(None)]
        if owner is not None:
            terms.append(entry.c.owner_id == owner)
        inner = select(*columns).where(*terms)
        if source is not None:
            inner = inner.select_from(source)
        order = (entry.c.deleted_at.desc(), entry.c.name_generation.desc())
        newest = inner.order_by(*order).limit(1).lateral("reached")
        return select(newest).select_from(targets).join(newest, true())
    rows = entry if source is None else source
    return select(*columns).select_from(targets.join(rows, entry.c.id == _newest_id(entry, targets.c.p, owner)))
