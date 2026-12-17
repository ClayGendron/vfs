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

A caller of many grants is not sent its pieces. Its statement is told
who the caller is (:class:`GrantsRead`) and reads the caller's rows of
the grants table itself, through the principal closure, once per
statement and never once per candidate row. The law is the same and so
are the branches; only the source of the caller's own pieces changes,
and with it nothing in the statement grows with the caller's grants.
The two engines hold what they read differently, and this module is
the one place that difference lives. Postgres aggregates the rows into
one multirange, sorted and disjoint, tests a candidate path against it
in memory, and drives one keyed read of the entries per range. SQLite
reads the prefixes once into a transient index, probes it with a
candidate's own path and each of its ancestors, and drives a point seek
and a subtree seek of the entries per prefix.

    read = GrantsRead(tables.grants, tables.principal_closure, "ann", ("read", "add", "contribute", "read_write"))
    visible = visible_entries_through(entry, read, rights.hole_pieces(), rights.need, profile)
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    ARRAY,
    Text,
    and_,
    any_,
    bindparam,
    case,
    cast,
    collate,
    false,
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
from sqlalchemy.sql import ColumnElement, Join
from sqlalchemy.sql.sqltypes import NullType
from sqlalchemy.sql.visitors import InternalTraversal

from vfs.models.rows import OWNER_PATH_INDEX, PATH_RANGE_TYPE
from vfs.storage.backends.database.descent import descendant_bounds
from vfs.storage.grants import GRANTABLE_LEVELS, Pieces, ancestors_and_self

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import CTE, BindParameter, Column, FromClause, ScalarSelect, Select, Subquery, Table
    from sqlalchemy.sql.compiler import SQLCompiler

    from vfs.storage.backends.database.dialects import DialectProfile, RangeSource
    from vfs.storage.grants import GrantLevel, Open, Ranges, Rank

VISIBLE_ALIAS = "visible"
"""The derived table's name in rendered SQL; its one column is ``entry_id``."""

INLINE_OPENS: Final = 8
"""The open ranges one piece set spells as terms of its own; past it they ride as one unpacked value."""

# The unpacked pieces' aliases: fixed, so the statement text never changes with the grants.
_POINTS_ALIAS = "pts"
_OPENS_ALIAS = "rng"

# Bounds and grant levels spelled in the statement text: a closed vocabulary, never a caller's value.
_SLASH: Final = literal_column("'/'", Text)
_ZERO: Final = literal_column("'0'", Text)
_LEVELS: Final = {level: literal_column(f"'{level}'") for level in GRANTABLE_LEVELS}

# ``OFFSET 0`` keeps a subquery whole on Postgres: the planner plans it alone and cannot flatten or turn it.
_FENCE: Final = literal_column("0")

NO_PIECES: Final = Pieces((), ())
"""No path at all."""


class GrantsRead(NamedTuple):
    """What a statement is told so that it reads one caller's grants itself, in place of being sent them.

    The caller's principals are *subject* and the ancestors its rows of
    *closure* name; its grants are those principals' rows of *grants*
    at one of *levels*. The statement's own pieces are the covers of
    those rows and *widened*, less *sealed*, and then *joined*: the
    three differences the resolver states between the final rights and
    the rows (:class:`~vfs.storage.grants.Rights`), each a few pieces
    sent as values. *nested* says a row's prefix may equal or lie
    beneath another's, so two covers may overlap; ``True`` is always
    safe, and ``False`` spares SQLite the pass that removes the overlap.
    """

    grants: Table
    closure: Table
    subject: str
    levels: tuple[GrantLevel, ...]
    widened: Pieces = NO_PIECES
    sealed: Pieces = NO_PIECES
    joined: Pieces = NO_PIECES
    nested: bool = True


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


def visible_entries_through(
    entry: Table, read: GrantsRead, holes: Pieces, need: Rank, profile: DialectProfile, scope: str | None = None
) -> Subquery | CTE:
    """:func:`visible_entries` for a caller whose grants the statement reads itself: the same rows, nothing sent.

    The everyone leg is unchanged. The caller owns its rows wherever
    they lie outside the sealed region, so the owner leg is one keyed
    read. The grant leg is driven by what *read* names
    (:class:`GrantsRead`), narrowed to the rows at, above and beneath
    *scope*. The regions a relabel in flight widens and a session's
    folder ride as the few pieces they are. Each later leg leaves out
    what an earlier one returns, so the legs merge by ``UNION ALL``.
    """
    assert profile.range_source is not None, "a statement reads grants only where the dialect unpacks ranges"
    within = _scoped(entry, scope)
    path = entry.c.path
    labelled = and_(entry.c.everyone_level >= need, hole_free(path, holes, profile))
    # Only the everyone leg is led by the label: elsewhere the test is spelled so that no index answers it.
    unlabelled = entry.c.everyone_level + _FENCE < need
    if holes.points or holes.opens:
        unlabelled = or_(unlabelled, not_(hole_free(path, holes, profile)))
    rest = [unlabelled, *_free_of(path, read.sealed, profile), *within]
    others = [entry.c.owner_id.is_distinct_from(read.subject), *rest]
    owned = select(entry.c.entry_id).where(entry.c.owner_id == read.subject, *rest)
    if profile.live_index_hint is not None:
        # Statistics that count the ownerless rows as one owner's would have this leg scan the table.
        owned = owned.with_hint(entry, profile.live_index_hint.format(index=OWNER_PATH_INDEX), profile.name)
    branches = [
        select(entry.c.entry_id).where(labelled, *within),
        owned,
        *_granted(entry, read, profile, scope, others),
    ]
    if read.widened.points or read.widened.opens:
        ungranted = not_(_in_grants(path, read, profile, scope))
        branches += _branches(entry, path, read.widened, profile, [ungranted, *others])
    branches += _branches(entry, path, read.joined, profile, within)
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
    if len(opens) > INLINE_OPENS:
        prefix_roots, opens = _split_pieces(found)
        if prefix_roots:
            same_as_points = prefix_roots == found.points
            shared_pg = pg_points if same_as_points else None
            shared_json = sqlite_points_json if same_as_points else None
            terms.append(_ancestor_in(path, prefix_roots, source, shared_pg, shared_json))
            if shared_pg is None:
                binds += 1
    if opens:
        if len(opens) <= INLINE_OPENS:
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
    read: GrantsRead | None = None,
) -> tuple[ColumnElement[bool], int]:
    """Row-level visibility predicate on *entry* and its exact bind count, without materializing ``visible_entries``.

    Evaluates the exact same law as :meth:`~vfs.storage.grants.Rights.admits`
    directly on already-selected rows, ordering scalar short-circuits before
    table-function membership tests. When *include_directories* is true,
    hidden directories are also admitted for the caller's road check. With
    *read*, the caller's own pieces are what the statement reads of its
    grants (:class:`GrantsRead`) and *span_pieces* is not sent.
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
        terms.append(_one_of(entry.c.owner_id, full_owners, profile))
        binds += 1
    if include_directories:
        terms.append(entry.c.kind == "directory")
        binds += 1
    if has_holes:
        terms.append(and_(entry.c.everyone_level >= need, hole_free(entry.c.path, holes, profile)))
        binds += 1 + _hole_free_binds(holes, profile)
    for found, owners in partial_groups.items():
        pred, pred_binds = in_pieces_counted(entry.c.path, found, profile)
        terms.append(and_(_one_of(entry.c.owner_id, owners, profile), pred))
        binds += 1 + pred_binds
    if read is not None:
        pred, pred_binds = _in_restated_grants(entry.c.path, read, profile)
        terms.append(pred)
        binds += pred_binds
    elif span_pieces.points or span_pieces.opens:
        pred, pred_binds = in_pieces_counted(entry.c.path, span_pieces, profile)
        terms.append(pred)
        binds += pred_binds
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


class _PathRange(ColumnElement[Any]):
    """One range of paths, of the range type the grants table's schema holds: ``vfs_path_range(lo, hi, '[)')``."""

    type = NullType()
    # The schema and the bounds join the cache key: two mounts on one engine never share a compiled statement.
    _traverse_internals = [  # noqa: RUF012
        ("lower", InternalTraversal.dp_clauseelement),
        ("upper", InternalTraversal.dp_clauseelement),
        ("bounds", InternalTraversal.dp_string),
        ("schema", InternalTraversal.dp_string),
    ]

    def __init__(self, lower: ColumnElement[Any], upper: ColumnElement[Any], bounds: str, schema: str | None) -> None:
        self.lower = lower
        self.upper = upper
        self.bounds = bounds
        self.schema = schema


@compiles(_PathRange)
def _render_path_range(element: _PathRange, compiler: SQLCompiler, **kw: Any) -> str:
    owner = "" if element.schema is None else f"{compiler.preparer.quote_schema(element.schema)}."
    lower, upper = compiler.process(element.lower, **kw), compiler.process(element.upper, **kw)
    return f"{owner}{PATH_RANGE_TYPE}({lower}, {upper}, '{element.bounds}')"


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


def _one_of(column: ColumnElement[Any], values: Sequence[str], profile: DialectProfile) -> ColumnElement[bool]:
    """*column* matches one of *values*: one bound value however many there are."""
    if len(values) == 1:
        return column == values[0]
    source = profile.range_source
    assert source is not None
    if source == "unnest":
        return column == any_(bindparam(None, list(values), type_=ARRAY(Text)))
    rows, value = point_rows(values, source, alias="own")
    return column.in_(select(value).select_from(rows))


def _scoped(entry: Table, scope: str | None) -> list[ColumnElement[bool]]:
    """The strict descendants of *scope* as a path range, or nothing."""
    if scope is None:
        return []
    lo, hi = descendant_bounds(scope)
    return [entry.c.path > lo, entry.c.path < hi]


def _free_of(path: ColumnElement[Any], found: Pieces, profile: DialectProfile) -> list[ColumnElement[bool]]:
    """The term that keeps *path* out of *found*, or no term where *found* is empty."""
    return [hole_free(path, found, profile)] if found.points or found.opens else []


# The values one read of a caller's grants binds: the caller, once as itself and once as the closure's member.
_HELD_BINDS: Final = 2


def _in_restated_grants(
    path: ColumnElement[Any], read: GrantsRead, profile: DialectProfile
) -> tuple[ColumnElement[bool], int]:
    """*path* lies in the caller's own pieces as *read* restates them, and the values the term binds.

    The rows' covers and the widened pieces, less the sealed ones, and
    then the joined ones: in that order, as the resolver builds them.
    """
    inside, binds = _in_grants(path, read, profile, None), _HELD_BINDS
    if read.widened.points or read.widened.opens:
        widened, more = in_pieces_counted(path, read.widened, profile)
        inside, binds = or_(inside, widened), binds + more
    if read.sealed.points or read.sealed.opens:
        inside = and_(inside, hole_free(path, read.sealed, profile))
        binds += _hole_free_binds(read.sealed, profile)
    if read.joined.points or read.joined.opens:
        joined, more = in_pieces_counted(path, read.joined, profile)
        inside, binds = or_(inside, joined), binds + more
    return inside, binds


def _held(read: GrantsRead, profile: DialectProfile, scope: str | None) -> Select[Any]:
    """The prefixes the caller's principals hold at the read's levels, one column ``prefix``, read once.

    The caller and its ancestors in the closure each drive one read of
    the grants key. Under *scope* only the prefixes that can cover a
    strict descendant of it are read: the scope itself, its ancestors
    and the prefixes beneath it, each kind one range of the key.
    """
    grants, closure = read.grants, read.closure
    own = select(literal(read.subject, closure.c.ancestor_id.type).label("id"))
    who = union_all(own, select(closure.c.ancestor_id).where(closure.c.member_id == read.subject)).subquery("who")
    theirs = grants.c.principal_id == who.c.id
    levelled = grants.c.level.in_([_LEVELS[level] for level in read.levels])
    narrowed: list[list[ColumnElement[bool]]] = [[]]
    if scope is not None:
        lo, hi = descendant_bounds(scope)
        above = _one_of(grants.c.path_prefix, ancestors_and_self(scope), profile)
        narrowed = [[above], [grants.c.path_prefix > lo, grants.c.path_prefix < hi]]
    prefix = grants.c.path_prefix.label("prefix")
    if profile.range_source == "unnest":
        # The fence keeps each principal's read a seek of the grants key that the planner cannot turn.
        arms = [select(prefix).where(theirs, levelled, *narrow) for narrow in narrowed]
        rows = (arms[0] if len(arms) == 1 else union_all(*arms)).offset(_FENCE).lateral("held")
        return select(rows.c.prefix).select_from(who.join(rows, true()))
    arms = [
        select(prefix).select_from(pinned_join(who, grants, and_(theirs, *narrow), profile)).where(levelled)
        for narrow in narrowed
    ]
    return arms[0] if len(arms) == 1 else select(union_all(*arms).subquery("held").c.prefix)


def _in_grants(
    path: ColumnElement[Any], read: GrantsRead, profile: DialectProfile, scope: str | None
) -> ColumnElement[bool]:
    """*path* is a prefix the caller holds or lies beneath one: two-valued, the grants read once per statement.

    On Postgres the read is one multirange and the test a search of it
    in memory. Elsewhere the prefixes are read once into the engine's
    transient index, and the path itself, each of its ancestors and the
    root are probed in it from one place.
    """
    if profile.range_source == "unnest":
        return func.coalesce(_multirange(read, profile, scope).bool_op("@>")(cast(path, Text)), false())
    zero, one, two = literal_column("0"), literal_column("1"), literal_column("2")
    # The walk starts at the root, steps to each ancestor in turn, and ends on the path itself.
    start = select(zero.label("pos")).cte("anc", recursive=True, nesting=True)
    step, whole = func.instr(func.substr(path, start.c.pos + two), _SLASH), func.length(path)
    walk = start.union_all(
        select(case((step > zero, start.c.pos + step), else_=whole).label("pos"))
        .select_from(start)
        .correlate_except(start)
        .where(start.c.pos < whole)
    )
    probe = case((walk.c.pos == zero, _SLASH), else_=func.substr(path, one, walk.c.pos))
    held = _held(read, profile, scope)
    return select(one).select_from(walk).correlate_except(walk).where(probe.in_(held)).exists()


def _multirange(read: GrantsRead, profile: DialectProfile, scope: str | None) -> ScalarSelect[Any]:
    """The caller's grants as one multirange of paths, sorted and disjoint: a subquery the executor runs once.

    Each prefix is the point it names and the subtree beneath it; the
    root's subtree starts at the root. Ranges that overlap or touch
    merge, so a range's bounds say nothing of which prefix it came from.
    """
    held = _held(read, profile, scope).subquery("mine")
    prefix, schema = held.c.prefix, read.grants.schema
    stem = func.rtrim(prefix, _SLASH, type_=Text)
    points = func.range_agg(_PathRange(prefix, prefix, "[]", schema))
    beneath = func.range_agg(_PathRange(stem.concat(_SLASH), stem.concat(_ZERO), "[)", schema))
    return select(points.op("+")(beneath)).select_from(held).scalar_subquery()


def _granted(
    entry: Table, read: GrantsRead, profile: DialectProfile, scope: str | None, extra: Sequence[ColumnElement[bool]]
) -> list[Select[Any]]:
    """The entries the caller's grants cover and *extra* admits, each once, the grants driving keyed reads.

    On Postgres every range of the multirange drives one read between
    its bounds, fenced so the planner cannot turn it; an open upper
    bound is tested outside the fence, where it costs one row. One leg
    reads every range, whatever its bounds. Elsewhere every prefix
    drives a point seek and a subtree seek, after one ordered pass has
    removed the prefixes another covers where any can be.
    """
    path = entry.c.path
    if profile.range_source == "unnest":
        found = func.unnest(_multirange(read, profile, scope)).table_valued("r").render_derived(name="granted")
        lo, hi = collate(func.lower(found.c.r), "C"), collate(func.upper(found.c.r), "C")
        inside = select(entry.c.entry_id, path).where(path >= lo, path <= hi, *extra).offset(_FENCE).lateral("covered")
        closed = or_(func.upper_inc(found.c.r), inside.c.path < hi)
        return [select(inside.c.entry_id).select_from(found.join(inside, true())).where(closed)]
    held = _held(read, profile, scope).subquery("mine")
    stem = func.rtrim(held.c.prefix, _SLASH, type_=Text)
    tops = select(held.c.prefix, stem.label("stem")).select_from(held)
    if read.nested:
        # With "/" mapped below every path byte a subtree follows its prefix at once in key order.
        key = func.replace(stem, _SLASH, literal_column("char(1)"), type_=Text)
        reach = func.max(key.concat(literal_column("char(2)"))).over(order_by=key, rows=(None, -1))
        keyed = select(held.c.prefix, stem.label("stem"), key.label("k"), reach.label("reach")).subquery("keyed")
        tops = select(keyed.c.prefix, keyed.c.stem).where(or_(keyed.c.reach.is_(None), keyed.c.k >= keyed.c.reach))
    top = tops.cte("granted")
    if profile.range_fence is not None:
        top = top.prefix_with(profile.range_fence, dialect=profile.name)
    beneath = and_(path > top.c.stem.concat(_SLASH), path < top.c.stem.concat(_ZERO))
    return [
        _range_select(entry, top, and_(on, *extra), profile, entry.c.entry_id) for on in (path == top.c.prefix, beneath)
    ]
