"""The three-seek predicate — a partial caller's visible entries in one statement, for any number of grants.

Visibility has three sources, each one index seek: the everyone level
on the row (``everyone_level >= :r`` through the ``(everyone_level,
path)`` index), the caller's own grants as sorted path pieces joined to
the ``path`` index (:meth:`~vfs.storage.grants.Rights.ranges`: exact
paths and open ranges, each kind one bound value unpacked by the
dialect's table function), and per member the rows it owns under its
owner pieces, through ``owner_id``. The branches are disjoint by
construction — the range and owner branches carry ``everyone_level <
:r``, and the owner pieces exclude the caller's own — so they merge by
``UNION ALL`` and no engine plans a deduplication. The statement text
never changes with the caller's grants.

While a posture row's relabel is in flight, the labels inside the
region it rewrites cannot be trusted, and the caller's rights carry it
as a hole (:attr:`~vfs.storage.grants.Ranges.holes`): the everyone leg
excludes the hole through the same unpacked pieces, and the parts of
the caller's own pieces and owner pieces that lie in it ride as two
more branches, admitted whatever the label says. The branches stay
disjoint, and the hole is one bound value like every other piece set.

A deleted row stays at its path with a tombstone, so it is judged
exactly as a live one: one form per piece branch, on ``path``. The
statement that joins the visible set carries the liveness term itself.

Each engine's planner misreads the extra term in its own way, so the
join keyword between the unpacked ranges and the entry table is a
dialect fact
(:class:`~vfs.storage.backends.database.dialects.DialectProfile`).
Statements that read chunk-side tables join the result as a derived
table on ``entry_id``; ``entry_id IN (...)`` over the same union was
measured to plan badly, so it is not offered.

    visible = visible_entries(entry, rights.ranges(), rights.need, profile)
    stmt = select(func.count()).select_from(docs.join(visible, visible.c.entry_id == docs.c.entry_id))
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    ARRAY,
    Text,
    and_,
    any_,
    bindparam,
    collate,
    func,
    literal,
    literal_column,
    not_,
    or_,
    select,
    true,
    union_all,
)
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql import Join
from sqlalchemy.sql.visitors import InternalTraversal

from vfs.storage.backends.database.descent import descendant_bounds

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import CTE, BindParameter, Column, ColumnElement, FromClause, Select, Subquery, Table
    from sqlalchemy.sql.compiler import SQLCompiler

    from vfs.storage.backends.database.dialects import DialectProfile, RangeSource
    from vfs.storage.backends.database.rights_materialization import MaterializedSpans
    from vfs.storage.grants import GrantLevel, Open, Pieces, Ranges, Rank

VISIBLE_ALIAS = "visible"
"""The derived table's name in rendered SQL; its one column is ``entry_id``."""

# The unpacked pieces' aliases: fixed, so the statement text never changes with the grants.
_POINTS_ALIAS = "pts"
_OPENS_ALIAS = "rng"


# ---------------------------------------------------------------------------
# The visible entries
# ---------------------------------------------------------------------------


def visible_entries(
    entry: Table, ranges: Ranges, need: Rank, profile: DialectProfile, scope: str | None = None
) -> Subquery | CTE:
    """The ``entry_id`` of every row the caller may see at level *need*, as a derived table.

    Branch one is the everyone leg; then one branch per piece kind of
    the caller's own pieces, and the same per owner arm under
    ``owner_id = owner`` — every branch disjoint, merged by ``UNION ALL``.
    *scope* narrows every branch to the strict descendants of that path,
    so a subtree read seeks the composite index once instead of walking
    every row everyone may see. Where the profile declares a fence, the
    union is a common table expression under that prefix, so the
    statement joining it computes it once instead of pushing its own
    table into every branch.
    """
    source = profile.range_source
    assert source is not None, "the clause fan serves a dialect without a range source"
    within = _scoped(entry, scope)
    unholed = hole_free(entry.c.path, ranges.holes, profile)
    everyone = select(entry.c.entry_id).where(entry.c.everyone_level >= need, unholed, *within)
    column = entry.c.path
    below = [entry.c.everyone_level < need, *within]
    holed = [entry.c.everyone_level >= need, *within]
    branches = [everyone]
    branches += _branches(entry, column, ranges.arms, profile, below)
    branches += _branches(entry, column, ranges.holed_arms, profile, holed)
    for owner, found in ranges.owners:
        branches += _branches(entry, column, found, profile, [entry.c.owner_id == owner, *below])
    for owner, found in ranges.holed_owners:
        branches += _branches(entry, column, found, profile, [entry.c.owner_id == owner, *holed])
    visible = union_all(*branches)
    if profile.range_fence is None:
        return visible.subquery(VISIBLE_ALIAS)
    return visible.cte(VISIBLE_ALIAS).prefix_with(profile.range_fence, dialect=profile.name)


def visible_span_entries(
    entry: Table,
    spans: Pieces,
    owners: Sequence[tuple[str, Pieces]],
    holes: Pieces,
    need: Rank,
    profile: DialectProfile,
    scope: str | None = None,
    *,
    caller_spans: Table | None = None,
    materialized: MaterializedSpans | None = None,
    level: GrantLevel | None = None,
) -> Subquery | CTE:
    """Disjoint ``entry_id`` union from raw span/owner/hole pieces without subtracting spans from owners.

    Every branch stays mutually disjoint for ``UNION ALL``: ``everyone`` takes
    unholed rows at ``everyone_level >= need``; span branches take rows in
    *spans* not admitted by ``everyone`` (joining server-side ``vfs_rights_spans``
    when *materialized* is present, otherwise binding client span arrays); owner
    branches seek ``owner_id`` directly and exclude ``everyone`` and *spans*
    instead of scanning the complement of *spans* across the table.
    """
    source = profile.range_source
    assert source is not None, "the clause fan serves a dialect without a range source"
    within = _scoped(entry, scope)
    column = entry.c.path
    has_holes = bool(holes.points or holes.opens)
    unholed = hole_free(column, holes, profile)
    everyone = select(entry.c.entry_id).where(entry.c.everyone_level >= need, unholed, *within)
    not_everyone: ColumnElement[bool] = (
        or_(entry.c.everyone_level < need, in_pieces(column, holes, profile))
        if has_holes
        else (entry.c.everyone_level < need)
    )
    mat_rank = (
        materialized.rank_for(level)
        if caller_spans is not None and materialized is not None and level is not None
        else 0
    )
    branches: list[Select[Any]] = [everyone]
    if spans.points:
        if mat_rank and caller_spans is not None and materialized is not None:
            pt_rows = (
                select(caller_spans.c.lo)
                .where(
                    caller_spans.c.principal_id == materialized.principal_id,
                    caller_spans.c.stamp == materialized.stamp,
                    caller_spans.c.keeps_folders == materialized.keeps_folders,
                    caller_spans.c.level_rank == mat_rank,
                    caller_spans.c.kind == "pt",
                )
                .subquery("m_pts")
            )
            branches.append(
                _range_select(
                    entry, pt_rows, and_(column == pt_rows.c.lo, not_everyone, *within), profile, entry.c.entry_id
                )
            )
        elif source == "unnest":
            pts = bindparam(None, list(spans.points), type_=ARRAY(Text))
            branches.append(select(entry.c.entry_id).where(column == any_(pts), not_everyone, *within))
        else:
            rows, value = point_rows(spans.points, source)
            branches.append(
                _range_select(entry, rows, and_(column == value, not_everyone, *within), profile, entry.c.entry_id)
            )
    if spans.opens:
        if mat_rank and caller_spans is not None and materialized is not None:
            rng_rows = (
                select(caller_spans.c.lo, caller_spans.c.hi)
                .where(
                    caller_spans.c.principal_id == materialized.principal_id,
                    caller_spans.c.stamp == materialized.stamp,
                    caller_spans.c.keeps_folders == materialized.keeps_folders,
                    caller_spans.c.level_rank == mat_rank,
                    caller_spans.c.kind == "rng",
                )
                .subquery("m_rng")
            )
            branches.append(
                _range_select(
                    entry,
                    rng_rows,
                    and_(column > rng_rows.c.lo, column < rng_rows.c.hi, not_everyone, *within),
                    profile,
                    entry.c.entry_id,
                )
            )
        else:
            rows, lo, hi = open_rows(spans.opens, source)
            branches.append(
                _range_select(
                    entry, rows, and_(column > lo, column < hi, not_everyone, *within), profile, entry.c.entry_id
                )
            )
    if owners:
        not_in_spans: ColumnElement[bool] | None = None
        if spans.points or spans.opens:
            if mat_rank and caller_spans is not None and materialized is not None:
                in_mat, _ = _in_materialized_spans_counted(
                    column,
                    caller_spans,
                    materialized,
                    mat_rank,
                    has_points=bool(spans.points),
                    has_opens=bool(spans.opens),
                )
                not_in_spans = not_(in_mat)
            else:
                not_in_spans = not_(in_pieces(column, spans, profile))
        grouped: dict[Pieces, list[str]] = {}
        for owner, found in owners:
            if found.points or found.opens:
                grouped.setdefault(found, []).append(owner)
        for found, group_owners in grouped.items():
            conds: list[ColumnElement[bool]] = [_owner_in(entry.c.owner_id, group_owners, profile), not_everyone]
            conds.extend(within)
            if not_in_spans is not None:
                conds.append(not_in_spans)
            if (found.points, found.opens) != _FULL_PIECES_TUPLE:
                conds.append(in_pieces(column, found, profile))
            branches.append(select(entry.c.entry_id).where(*conds))
    visible = union_all(*branches)
    if profile.range_fence is None:
        return visible.subquery(VISIBLE_ALIAS)
    return visible.cte(VISIBLE_ALIAS).prefix_with(profile.range_fence, dialect=profile.name)


def hole_free(path: ColumnElement[Any], holes: Pieces, profile: DialectProfile) -> ColumnElement[bool]:
    """``path`` lies in none of *holes* — true outright when there are none.

    Through a range source the hole is one bound value and the test is a
    ``NOT EXISTS`` over its unpacked pieces; the generic floor spells the
    literal negation, which the number of pieces bounds.
    """
    if not holes.points and not holes.opens:
        return true()
    source = profile.range_source
    if source is None:
        points = [path == point for point in holes.points]
        opens = [and_(path > lo, path < hi) for lo, hi in holes.opens]
        return not_(or_(*points, *opens))
    terms: list[ColumnElement[bool]] = []
    if holes.points:
        rows, value = point_rows(holes.points, source)
        terms.append(not_(select(literal(1)).select_from(rows).where(path == value).exists()))
    if holes.opens:
        rows, lo, hi = open_rows(holes.opens, source)
        terms.append(not_(select(literal(1)).select_from(rows).where(path > lo, path < hi).exists()))
    return and_(*terms)


_FULL_PIECES_TUPLE: tuple[tuple[str, ...], tuple[tuple[str, str], ...]] = (("/",), (("/", "0"),))
_INLINE_OPEN_LIMIT = 8


def in_pieces(path: ColumnElement[Any], found: Pieces, profile: DialectProfile) -> ColumnElement[bool]:
    """``path`` lies in one of *found*'s pieces — unpacked once through the dialect's range source."""
    return in_pieces_counted(path, found, profile)[0]


def in_pieces_counted(
    path: ColumnElement[Any], found: Pieces, profile: DialectProfile
) -> tuple[ColumnElement[bool], int]:
    """Like :func:`in_pieces`, also returning the exact bind-parameter count emitted."""
    source = profile.range_source
    assert source is not None, "in_pieces requires a dialect range source"
    pg_points: BindParameter[Any] | None = None
    sqlite_points_json: str | None = None
    terms: list[ColumnElement[bool]] = []
    binds = 0
    if found.points:
        if source == "unnest":
            pg_points = bindparam(None, list(found.points), type_=ARRAY(Text))
            terms.append(path == any_(pg_points))
        else:
            sqlite_points_json = json.dumps(list(found.points))
            rows = func.json_each(sqlite_points_json).table_valued("value", name=_POINTS_ALIAS)
            terms.append(path.in_(select(rows.c.value).select_from(rows)))
        binds += 1
    opens = found.opens
    if len(opens) > _INLINE_OPEN_LIMIT:
        prefix_roots, opens = _split_pieces(found)
        if prefix_roots:
            same_as_points = prefix_roots == found.points
            shared_pg = pg_points if same_as_points else None
            shared_json = sqlite_points_json if same_as_points else None
            terms.append(_ancestor_in(path, prefix_roots, source, shared_pg, shared_json))
            if shared_pg is None:
                binds += 1
    if opens:
        if len(opens) <= _INLINE_OPEN_LIMIT:
            terms.extend(and_(path > lo, path < hi) for lo, hi in opens)
            binds += 2 * len(opens)
        else:
            rows, lo, hi = open_rows(opens, source)
            if source == "json_each":
                cte = (
                    select(lo.label("lo"), hi.label("hi"))
                    .select_from(rows)
                    .cte()
                    .prefix_with("MATERIALIZED", dialect="sqlite")
                )
                terms.append(
                    select(literal_column("1")).select_from(cte).where(path > cte.c.lo, path < cte.c.hi).exists()
                )
                binds += 3
            else:
                terms.append(select(literal_column("1")).select_from(rows).where(path > lo, path < hi).exists())
                binds += 2
    return or_(*terms), binds


def row_visible(
    entry: Table,
    span_pieces: Pieces,
    owner_pieces: Sequence[tuple[str, Pieces]],
    holes: Pieces,
    need: Rank,
    profile: DialectProfile,
    *,
    include_directories: bool = False,
    caller_spans: Table | None = None,
    materialized: MaterializedSpans | None = None,
    level: GrantLevel | None = None,
) -> tuple[ColumnElement[bool], int]:
    """Row-level visibility predicate on *entry* and its exact bind count, without materializing ``visible_entries``.

    Evaluates the exact same law as :meth:`~vfs.storage.grants.Rights.admits`
    directly on already-selected rows, ordering scalar short-circuits before
    table-function or materialized-span membership tests. When *include_directories*
    is true, hidden directories are also admitted for the caller's road check.
    """
    has_holes = bool(holes.points or holes.opens)
    full_owners: list[str] = []
    partial_groups: dict[Pieces, list[str]] = {}
    for owner, found in owner_pieces:
        if (found.points, found.opens) == _FULL_PIECES_TUPLE:
            full_owners.append(owner)
        elif found.points or found.opens:
            partial_groups.setdefault(found, []).append(owner)
    terms: list[ColumnElement[bool]] = []
    binds = 0
    if not has_holes:
        terms.append(entry.c.everyone_level >= need)
        binds += 1
    if full_owners:
        terms.append(_owner_in(entry.c.owner_id, full_owners, profile))
        binds += 1
    if include_directories:
        terms.append(entry.c.kind == "directory")
        binds += 1
    if has_holes:
        terms.append(and_(entry.c.everyone_level >= need, hole_free(entry.c.path, holes, profile)))
        binds += 1 + _hole_free_binds(holes, profile)
    for found, owners in partial_groups.items():
        pred, pred_binds = in_pieces_counted(entry.c.path, found, profile)
        terms.append(and_(_owner_in(entry.c.owner_id, owners, profile), pred))
        binds += 1 + pred_binds
    if span_pieces.points or span_pieces.opens:
        mat_rank = (
            materialized.rank_for(level)
            if caller_spans is not None and materialized is not None and level is not None
            else 0
        )
        if mat_rank and caller_spans is not None and materialized is not None:
            pred, pred_binds = _in_materialized_spans_counted(
                entry.c.path,
                caller_spans,
                materialized,
                mat_rank,
                has_points=bool(span_pieces.points),
                has_opens=bool(span_pieces.opens),
            )
        else:
            pred, pred_binds = in_pieces_counted(entry.c.path, span_pieces, profile)
        terms.append(pred)
        binds += pred_binds
    return or_(*terms), binds


def _in_materialized_spans_counted(
    path: ColumnElement[Any],
    caller_spans: Table,
    materialized: MaterializedSpans,
    rank: int,
    *,
    has_points: bool,
    has_opens: bool,
) -> tuple[ColumnElement[bool], int]:
    """Server-side point/range membership against ``vfs_rights_spans`` — strictly 2-valued for ``NOT (...)``."""
    terms: list[ColumnElement[bool]] = []
    binds = 0
    if has_points:
        pt_hit = (
            select(literal_column("1"))
            .where(
                caller_spans.c.principal_id == materialized.principal_id,
                caller_spans.c.stamp == materialized.stamp,
                caller_spans.c.keeps_folders == materialized.keeps_folders,
                caller_spans.c.level_rank == rank,
                caller_spans.c.kind == "pt",
                caller_spans.c.lo == path,
            )
            .exists()
        )
        terms.append(pt_hit)
        binds += 5
    if has_opens:
        # Normalized open ranges are disjoint and sorted by lo, so the largest lo < path decides membership.
        rng_hi = (
            select(caller_spans.c.hi)
            .where(
                caller_spans.c.principal_id == materialized.principal_id,
                caller_spans.c.stamp == materialized.stamp,
                caller_spans.c.keeps_folders == materialized.keeps_folders,
                caller_spans.c.level_rank == rank,
                caller_spans.c.kind == "rng",
                caller_spans.c.lo < path,
            )
            .order_by(caller_spans.c.lo.desc())
            .limit(1)
            .scalar_subquery()
        )
        terms.append(func.coalesce(rng_hi > path, literal(False)))
        binds += 7
    return or_(*terms), binds


def range_counts(entry: Table, opens: Sequence[Open], profile: DialectProfile) -> Select[Any]:
    """``(lo, hi, rows)`` for every open range of *opens* — the ranges drive, one seek each.

    A relabel sizes its chunks from this before it writes.
    """
    source = profile.range_source
    assert source is not None, "the generic floor counts one range at a time"
    rows, lo, hi = open_rows(opens, source)
    on = and_(entry.c.path > lo, entry.c.path < hi)
    stmt = _range_select(entry, rows, on, profile, lo, hi, func.count())
    return stmt.group_by(lo, hi)


# ---------------------------------------------------------------------------
# Table functions and the join keyword the compilers do not spell
# ---------------------------------------------------------------------------


class _RangeJoin(Join):
    """A join whose keyword the profile declares — ``CROSS JOIN`` on SQLite, ``JOIN`` elsewhere."""

    # The keyword joins the cache key: two profiles on one dialect never share a compiled statement.
    _traverse_internals = [*Join._traverse_internals, ("keyword", InternalTraversal.dp_string)]  # noqa: RUF012

    def __init__(self, left: FromClause, right: FromClause, onclause: ColumnElement[bool], keyword: str) -> None:
        super().__init__(left, right, onclause)
        self.keyword = keyword


@compiles(_RangeJoin)
def _render_range_join(element: _RangeJoin, compiler: SQLCompiler, **kw: Any) -> str:
    froms = {**kw, "asfrom": True}
    rest = {key: value for key, value in kw.items() if key != "asfrom"}
    left, right = compiler.process(element.left, **froms), compiler.process(element.right, **froms)
    assert element.onclause is not None
    return f"{left} {element.keyword} {right} ON {compiler.process(element.onclause, **rest)}"


# ---------------------------------------------------------------------------
# The range-source rows
# ---------------------------------------------------------------------------


def point_rows(
    points: Sequence[str], source: RangeSource, *, alias: str = _POINTS_ALIAS
) -> tuple[FromClause, ColumnElement[Any]]:
    """*points* as rows from one bind, and the column holding each path."""
    if source == "unnest":
        unpacked = func.unnest(bindparam(None, list(points), type_=ARRAY(Text)))
        rows = unpacked.table_valued("value", name=alias).render_derived()
        return rows, collate(rows.c.value, "C")
    rows = func.json_each(json.dumps(list(points))).table_valued("value", name=alias)
    return rows, rows.c.value


def open_rows(opens: Sequence[Open], source: RangeSource) -> tuple[FromClause, ColumnElement[Any], ColumnElement[Any]]:
    """*opens* as rows from one bind (two on Postgres), and the columns holding each bound."""
    if source == "unnest":
        lows = bindparam(None, [lo for lo, _ in opens], type_=ARRAY(Text))
        highs = bindparam(None, [hi for _, hi in opens], type_=ARRAY(Text))
        rows = func.unnest(lows, highs).table_valued("lo", "hi", name=_OPENS_ALIAS).render_derived()
        return rows, collate(rows.c.lo, "C"), collate(rows.c.hi, "C")
    rows = func.json_each(json.dumps([list(pair) for pair in opens])).table_valued("value", name=_OPENS_ALIAS)
    return rows, func.json_extract(rows.c.value, "$[0]"), func.json_extract(rows.c.value, "$[1]")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _hole_free_binds(holes: Pieces, profile: DialectProfile) -> int:
    """Exact bind-parameter count emitted by :func:`hole_free` for non-empty *holes*."""
    source = profile.range_source
    if source is None:
        return len(holes.points) + 2 * len(holes.opens)
    binds = 2 if holes.points else 0
    if holes.opens:
        binds += 4 if source == "json_each" else 3
    return binds


def _split_pieces(found: Pieces) -> tuple[tuple[str, ...], tuple[Open, ...]]:
    """Partition *found*'s opens into uncarved prefix roots (whose root lies in ``found.points``) and carved opens."""
    point_set = frozenset(found.points)
    prefix_roots: list[str] = []
    carved_opens: list[Open] = []
    for lo, hi in found.opens:
        if lo.endswith("/") and len(lo) > 1 and hi == lo[:-1] + "0":
            root = lo[:-1]
            if root in point_set:
                prefix_roots.append(root)
                continue
        carved_opens.append((lo, hi))
    return tuple(prefix_roots), tuple(carved_opens)


def _ancestor_in(
    path: ColumnElement[Any],
    roots: tuple[str, ...],
    source: RangeSource,
    pg_array: BindParameter[Any] | None = None,
    sqlite_json: str | None = None,
) -> ColumnElement[bool]:
    """Whether any proper path-segment ancestor of *path* lies in *roots* — O(depth) hash/Bloom probes."""
    pos_fn = func.strpos if source == "unnest" else func.instr
    two, slash, zero, one = literal_column("2"), literal_column("'/'"), literal_column("0"), literal_column("1")
    base = (
        select(pos_fn(func.substr(path, two), slash).label("pos"))
        .correlate_except()
        .cte("anc", recursive=True, nesting=True)
    )
    nxt = pos_fn(func.substr(path, base.c.pos + two), slash)
    rec = base.union_all(
        select((base.c.pos + nxt).label("pos"))
        .select_from(base)
        .correlate_except(base)
        .where(base.c.pos > zero, nxt > zero)
    )
    prefix = func.substr(path, one, rec.c.pos)
    if source == "unnest":
        arr = pg_array if pg_array is not None else bindparam(None, list(roots), type_=ARRAY(Text))
        matched = prefix == any_(arr)
    else:
        payload = sqlite_json if sqlite_json is not None else json.dumps(list(roots))
        rows = func.json_each(payload).table_valued("value", name="pfx")
        matched = prefix.in_(select(rows.c.value).select_from(rows))
    return select(one).select_from(rec).correlate_except(rec).where(rec.c.pos > zero, matched).exists()


def _branches(
    entry: Table,
    column: Column[Any],
    found: Pieces,
    profile: DialectProfile,
    extra: Sequence[ColumnElement[bool]],
) -> list[Select[Any]]:
    """One ``SELECT entry_id`` per non-empty piece kind, the unpacked pieces driving a seek of *column*'s index."""
    source = profile.range_source
    assert source is not None
    kinds: list[tuple[FromClause, ColumnElement[bool]]] = []
    if found.points:
        rows, value = point_rows(found.points, source)
        kinds.append((rows, column == value))
    if found.opens:
        rows, lo, hi = open_rows(found.opens, source)
        kinds.append((rows, and_(column > lo, column < hi)))
    return [_range_select(entry, rows, and_(on, *extra), profile, entry.c.entry_id) for rows, on in kinds]


def pinned_join(left: FromClause, right: FromClause, on: ColumnElement[bool], profile: DialectProfile) -> Join:
    """*left* joined to *right* on *on* in the profile's declared keyword — the plan pin every seek join carries.

    The ranges join and the graph walk's hop share it: both drive a seek
    of an index from a small left side, and a plain ``JOIN`` let SQLite
    plan the probe from the wrong table. No hint rides it; the callers
    that need one add it to the statement.
    """
    return _RangeJoin(left, right, on, profile.range_join)


def _range_select(
    entry: Table, rows: FromClause, on: ColumnElement[bool], profile: DialectProfile, *columns: ColumnElement[Any]
) -> Select[Any]:
    """``SELECT columns`` from the unpacked *rows* joined to *entry* on *on*, in the profile's keyword."""
    return select(*columns).select_from(pinned_join(rows, entry, on, profile))


def _owner_in(owner_col: ColumnElement[Any], owners: Sequence[str], profile: DialectProfile) -> ColumnElement[bool]:
    """``owner_col`` matches one of *owners*, using a single bound parameter for multi-group callers."""
    if len(owners) == 1:
        return owner_col == owners[0]
    source = profile.range_source
    assert source is not None
    if source == "unnest":
        return owner_col == any_(bindparam(None, list(owners), type_=ARRAY(Text)))
    rows, value = point_rows(owners, source, alias="own")
    return owner_col.in_(select(value).select_from(rows))


def _scoped(entry: Table, scope: str | None) -> list[ColumnElement[bool]]:
    """The strict descendants of *scope* as a path range, or nothing."""
    if scope is None:
        return []
    lo, hi = descendant_bounds(scope)
    return [entry.c.path > lo, entry.c.path < hi]
