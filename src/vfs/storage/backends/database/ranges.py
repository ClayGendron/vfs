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

On Postgres a caller of many grants is not sent its pieces. Its
statement is told who the caller is (:class:`GrantsRead`) and reads the
caller's rows of the grants table itself, through the principal
closure, once per statement and never once per candidate row. The law
is the same and so are the branches; only the source of the caller's
own pieces changes, and with it nothing the statement is sent grows
with the caller's grants. The rows are aggregated into one multirange,
sorted and disjoint; a candidate path is tested against it in memory,
and each of its ranges drives one keyed read of the entries. SQLite
keeps the sent pieces for every caller: nothing crosses a network
there, and a statement that reads the grants does more work on every
candidate than one sent them. This module is the one place that
difference lives.

    read = GrantsRead(tables.grants, tables.principal_closure, "ann", ("read", "add", "contribute", "read_write"))
    visible = visible_entries_through(entry, read, rights.hole_pieces(), rights.need, profile)
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    ARRAY,
    Boolean,
    Text,
    and_,
    any_,
    bindparam,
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

from vfs.models.rows import PATH_RANGE_TYPE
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

# PostgreSQL names a range type's multirange by putting "multirange" where its name says "range".
_PATH_MULTIRANGE_TYPE: Final = PATH_RANGE_TYPE.replace("range", "multirange")

# ``OFFSET 0`` keeps a subquery whole on Postgres: the planner plans it alone and cannot flatten or turn it.
_FENCE: Final = literal_column("0")

NO_PIECES: Final = Pieces((), ())
"""No path at all."""

Span = tuple[str, str, bool]
"""Paths from a low bound, inclusive, up to a high one, inclusive when the flag is set and exclusive when not."""


class GrantsRead(NamedTuple):
    """What a statement is told so that it reads one caller's grants itself, in place of being sent them.

    The caller's principals are *subject* and the ancestors its rows of
    *closure* name; its grants are those principals' rows of *grants*
    at one of *levels*. The statement's own pieces are the covers of
    those rows and *widened*, less *sealed*, and then *joined*: the
    three differences the resolver states between the final rights and
    the rows (:class:`~vfs.storage.grants.Rights`), each a few pieces
    sent as values. Only a dialect whose range source is ``unnest``
    builds a statement from one.
    """

    grants: Table
    closure: Table
    subject: str
    levels: tuple[GrantLevel, ...]
    widened: Pieces = NO_PIECES
    sealed: Pieces = NO_PIECES
    joined: Pieces = NO_PIECES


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
) -> Subquery:
    """:func:`visible_entries` for a caller whose grants the statement reads itself: the same rows, nothing sent.

    The everyone leg is unchanged. The caller owns its rows wherever
    they lie outside the sealed region, so the owner leg is one keyed
    read. The grant leg is driven by what *read* names
    (:class:`GrantsRead`), narrowed to the rows at, above and beneath
    *scope*. The regions a relabel in flight widens and a session's
    folder ride as the few pieces they are. Each later leg leaves out
    what an earlier one returns, so the legs merge by ``UNION ALL``.
    """
    assert profile.range_source == "unnest", "a statement reads grants only where paths have a range type"
    within = _scoped(entry, scope)
    path = entry.c.path
    labelled = and_(entry.c.everyone_level >= need, hole_free(path, holes, profile))
    # Only the everyone leg is led by the label: elsewhere the test is spelled so that no index answers it.
    unlabelled = entry.c.everyone_level + _FENCE < need
    if holes.points or holes.opens:
        unlabelled = or_(unlabelled, not_(hole_free(path, holes, profile)))
    rest = [unlabelled, *_free_of(path, read.sealed, profile), *within]
    others = [entry.c.owner_id.is_distinct_from(read.subject), *rest]
    branches = [
        select(entry.c.entry_id).where(labelled, *within),
        select(entry.c.entry_id).where(entry.c.owner_id == read.subject, *rest),
    ]
    if read.widened.points or read.widened.opens:
        branches += _branches(entry, path, read.widened, profile, others)
        # The grant leg leaves the few widened pieces out: the other way round reads the grants once more a leg.
        others = [not_(in_pieces(path, read.widened, profile)), *others]
    branches.append(_granted(entry, read, scope, others))
    branches += _branches(entry, path, read.joined, profile, within)
    return union_all(*branches).subquery(VISIBLE_ALIAS)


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


FULL_PIECES_TUPLE: tuple[tuple[str, ...], tuple[tuple[str, str], ...]] = (("/",), (("/", "0"),))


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
        if (found.points, found.opens) == FULL_PIECES_TUPLE:
            full_owners.append(owner)
        elif found.points or found.opens:
            partial_groups.setdefault(found, []).append(owner)
    terms: list[ColumnElement[bool]] = []
    binds = 0
    if not has_holes:
        terms.append(entry.c.everyone_level >= need)
        binds += 1
    if full_owners:
        terms.append(one_of(entry.c.owner_id, full_owners, profile))
        binds += 1
    if include_directories:
        terms.append(entry.c.kind == "directory")
        binds += 1
    if has_holes:
        terms.append(and_(entry.c.everyone_level >= need, hole_free(entry.c.path, holes, profile)))
        binds += 1 + _hole_free_binds(holes, profile)
    for found, owners in partial_groups.items():
        pred, pred_binds = in_pieces_counted(entry.c.path, found, profile)
        terms.append(and_(one_of(entry.c.owner_id, owners, profile), pred))
        binds += 1 + pred_binds
    if read is not None:
        pred, pred_binds = in_restated_grants(entry.c.path, read, profile)
        terms.append(pred)
        binds += pred_binds
    elif span_pieces.points or span_pieces.opens:
        pred, pred_binds = in_pieces_counted(entry.c.path, span_pieces, profile)
        terms.append(pred)
        binds += pred_binds
    return or_(*terms), binds


def held_between(read: GrantsRead, lo: ColumnElement[Any], hi: ColumnElement[Any]) -> Select[Any]:
    """The prefixes the caller's principals hold strictly between *lo* and *hi*, one column ``prefix``.

    One range of the grants key per principal, so the read costs what
    the caller holds between the bounds and nothing for what it holds
    elsewhere.
    """
    prefix = read.grants.c.path_prefix
    return _held_where(read, [prefix > lo, prefix < hi])


def restated_hulls(read: GrantsRead) -> FromClause:
    """The caller's spans as *read* restates them, one hull a grant, one range of paths a row in column ``r``.

    A grant's hull runs from its prefix up to, and not including, the
    prefix with a ``0`` for its trailing ``/``: the prefix, its subtree,
    and the siblings that sort between them, such as ``P.bak``. The
    widened pieces are added, the sealed ones taken out and the joined
    ones added, in the resolver's order, so the ranges hold every path
    the caller may read and perhaps some it may not: a statement seeks
    each once without being sent the caller's pieces, and tests what it
    must hold exactly with :func:`in_restated_grants`.
    """
    schema = read.grants.schema
    held = _held(read, None).subquery("mine")
    stem = func.rtrim(held.c.prefix, _SLASH, type_=Text)
    hulls = func.range_agg(_PathRange(held.c.prefix, stem.concat(_ZERO), "[)", schema))
    return _restated(read, select(hulls).select_from(held).scalar_subquery(), name="restated")


def restated_pieces(read: GrantsRead) -> FromClause:
    """The caller's pieces as *read* restates them, exactly, one range of paths a row in column ``r``.

    Each grant is its prefix, a range of one path, and its subtree, the
    paths from the prefix and a ``/`` up to the prefix and a ``0``; no
    sibling that sorts between them, such as ``P.bak``, is held. The
    widened, sealed and joined pieces are applied as by
    :func:`restated_hulls`, so the ranges are the caller's own pieces,
    sorted and disjoint.
    """
    return _restated(read, _multirange(read, None), name="exact")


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


class _PathMultirange(ColumnElement[Any]):
    """Ranges of paths as one multirange of the grants table's schema: ``vfs_path_multirange(r1, r2, ...)``."""

    type = NullType()
    _traverse_internals = [  # noqa: RUF012
        ("ranges", InternalTraversal.dp_clauseelement_tuple),
        ("schema", InternalTraversal.dp_string),
    ]

    def __init__(self, ranges: tuple[_PathRange, ...], schema: str | None) -> None:
        self.ranges = ranges
        self.schema = schema


@compiles(_PathMultirange)
def _render_path_multirange(element: _PathMultirange, compiler: SQLCompiler, **kw: Any) -> str:
    owner = "" if element.schema is None else f"{compiler.preparer.quote_schema(element.schema)}."
    ranges = ", ".join(compiler.process(found, **kw) for found in element.ranges)
    return f"{owner}{_PATH_MULTIRANGE_TYPE}({ranges})"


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


def open_rows(
    opens: Sequence[Open], source: RangeSource, *, alias: str = _OPENS_ALIAS
) -> tuple[FromClause, ColumnElement[Any], ColumnElement[Any]]:
    """*opens* as rows from one bind (two on Postgres), and the columns holding each bound."""
    if source == "unnest":
        lows = bindparam(None, [lo for lo, _ in opens], type_=ARRAY(Text))
        highs = bindparam(None, [hi for _, hi in opens], type_=ARRAY(Text))
        rows = func.unnest(lows, highs).table_valued("lo", "hi", name=alias).render_derived()
        return rows, collate(rows.c.lo, "C"), collate(rows.c.hi, "C")
    rows = func.json_each(json.dumps([list(pair) for pair in opens])).table_valued("value", name=alias)
    return rows, func.json_extract(rows.c.value, "$[0]"), func.json_extract(rows.c.value, "$[1]")


def span_rows(
    spans: Sequence[Span], source: RangeSource, *, alias: str
) -> tuple[FromClause, ColumnElement[Any], ColumnElement[Any], ColumnElement[Any]]:
    """*spans* as rows from one bind (three on Postgres), and the columns of each bound and of its closed flag."""
    if source == "unnest":
        lows = bindparam(None, [lo for lo, _hi, _closed in spans], type_=ARRAY(Text))
        highs = bindparam(None, [hi for _lo, hi, _closed in spans], type_=ARRAY(Text))
        shut = bindparam(None, [closed for _lo, _hi, closed in spans], type_=ARRAY(Boolean))
        rows = func.unnest(lows, highs, shut).table_valued("lo", "hi", "closed", name=alias).render_derived()
        return rows, collate(rows.c.lo, "C"), collate(rows.c.hi, "C"), rows.c.closed
    packed = json.dumps([[lo, hi, int(closed)] for lo, hi, closed in spans])
    rows = func.json_each(packed).table_valued("value", name=alias)
    value = rows.c.value
    return rows, func.json_extract(value, "$[0]"), func.json_extract(value, "$[1]"), func.json_extract(value, "$[2]")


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


def pinned(stmt: Select[Any], entry: Table, profile: DialectProfile, index: str) -> Select[Any]:
    """*stmt* held to *index*, a partial index over its side of the tombstone, where the profile declares a hint.

    The statement reads *entry* itself: SQLite's compiler renders the
    hint of a table and drops that of an alias.
    """
    if profile.live_index_hint is None:
        return stmt
    return stmt.with_hint(entry, profile.live_index_hint.format(index=index), profile.name)


def _range_select(
    entry: Table, rows: FromClause, on: ColumnElement[bool], profile: DialectProfile, *columns: ColumnElement[Any]
) -> Select[Any]:
    """``SELECT columns`` from the unpacked *rows* joined to *entry* on *on*, in the profile's keyword."""
    return select(*columns).select_from(pinned_join(rows, entry, on, profile))


def one_of(column: ColumnElement[Any], values: Sequence[str], profile: DialectProfile) -> ColumnElement[bool]:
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


def in_restated_grants(
    path: ColumnElement[Any], read: GrantsRead, profile: DialectProfile
) -> tuple[ColumnElement[bool], int]:
    """*path* lies in the caller's own pieces as *read* restates them, and the values the term binds.

    The rows' covers and the widened pieces, less the sealed ones, and
    then the joined ones: in that order, as the resolver builds them.
    """
    inside, binds = _in_grants(path, read, None), _HELD_BINDS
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


def _held(read: GrantsRead, scope: str | None) -> Select[Any]:
    """The prefixes the caller's principals hold at the read's levels, one column ``prefix``, read once.

    Under *scope* only the prefixes that can cover a strict descendant
    of it are read: the prefixes beneath it as one range of the key,
    and the scope itself and its ancestors as one point of it each.
    """
    if scope is None:
        return _held_where(read, [])
    prefix = read.grants.c.path_prefix
    lo, hi = descendant_bounds(scope)
    return _held_where(read, [prefix > lo, prefix < hi], at=ancestors_and_self(scope))


def _held_where(read: GrantsRead, narrowed: Sequence[ColumnElement[bool]], at: Sequence[str] = ()) -> Select[Any]:
    """The prefixes the caller's principals hold at the read's levels that *narrowed* admits, and those among *at*.

    The caller and its ancestors in the closure each drive one read of
    the grants key, fenced so the planner cannot turn it. Each path of
    *at* is asked of the key alone, a principal and a prefix, which
    holds one row at most: a list of prefixes in one term would leave
    the planner a read of the whole table wherever it believes the
    table small.

    The read is index-only, so until a vacuum has marked the grants'
    pages all-visible it costs about one heap block a grant row, and the
    low figure holds once one has: 50,000 grants over 100 principals were
    measured at 50,749 blocks before and 837 after.
    """
    grants, closure = read.grants, read.closure
    own = select(literal(read.subject, closure.c.ancestor_id.type).label("id"))
    who = union_all(own, select(closure.c.ancestor_id).where(closure.c.member_id == read.subject)).subquery("who")
    theirs = grants.c.principal_id == who.c.id
    levelled = grants.c.level.in_([_LEVELS[level] for level in read.levels])
    ranged = select(grants.c.path_prefix.label("prefix")).where(theirs, levelled, *narrowed)
    if not at:
        rows = ranged.offset(_FENCE).lateral("held")
        return select(rows.c.prefix).select_from(who.join(rows, true()))
    points = func.unnest(bindparam(None, list(at), type_=ARRAY(Text))).table_valued("at").render_derived(name="points")
    at_it = select(grants.c.path_prefix).where(theirs, levelled, grants.c.path_prefix == points.c.at)
    held_at = select(at_it.correlate(who, points).scalar_subquery().label("prefix")).select_from(points)
    rows = union_all(ranged, held_at).offset(_FENCE).lateral("held")
    # A point no principal holds comes back as no value, and a range built from none would be unbounded.
    return select(rows.c.prefix).select_from(who.join(rows, true())).where(rows.c.prefix.is_not(None))


def _in_grants(path: ColumnElement[Any], read: GrantsRead, scope: str | None) -> ColumnElement[bool]:
    """*path* is a prefix the caller holds or lies beneath one: two-valued, the grants read once per statement.

    The read is one multirange and the test a search of it in memory.
    """
    return func.coalesce(_multirange(read, scope).bool_op("@>")(cast(path, Text)), false())


def _multirange(read: GrantsRead, scope: str | None) -> ScalarSelect[Any]:
    """The caller's grants as one multirange of paths, sorted and disjoint: a subquery the executor runs once.

    Each prefix is the point it names and the subtree beneath it; the
    root's subtree starts at the root. Ranges that overlap or touch
    merge, so a range's bounds say nothing of which prefix it came from.
    """
    held = _held(read, scope).subquery("mine")
    prefix, schema = held.c.prefix, read.grants.schema
    stem = func.rtrim(prefix, _SLASH, type_=Text)
    points = func.range_agg(_PathRange(prefix, prefix, "[]", schema))
    beneath = func.range_agg(_PathRange(stem.concat(_SLASH), stem.concat(_ZERO), "[)", schema))
    return select(points.op("+")(beneath)).select_from(held).scalar_subquery()


def _restated(read: GrantsRead, covers: ColumnElement[Any], *, name: str) -> FromClause:
    """*covers*, a multirange of the caller's grants, with the resolver's three differences applied, unnested."""
    schema = read.grants.schema
    spans = func.coalesce(covers, _PathMultirange((), schema))
    if read.widened.points or read.widened.opens:
        spans = spans.op("+")(_pieces_multirange(read.widened, schema))
    if read.sealed.points or read.sealed.opens:
        spans = spans.op("-")(_pieces_multirange(read.sealed, schema))
    if read.joined.points or read.joined.opens:
        spans = spans.op("+")(_pieces_multirange(read.joined, schema))
    return func.unnest(spans).table_valued("r").render_derived(name=name)


def _pieces_multirange(found: Pieces, schema: str | None) -> _PathMultirange:
    """*found* as one multirange: each point a closed range of itself, each open range open at both ends."""
    points = [_PathRange(literal(point, Text), literal(point, Text), "[]", schema) for point in found.points]
    opens = [_PathRange(literal(lo, Text), literal(hi, Text), "()", schema) for lo, hi in found.opens]
    return _PathMultirange((*points, *opens), schema)


def _granted(entry: Table, read: GrantsRead, scope: str | None, extra: Sequence[ColumnElement[bool]]) -> Select[Any]:
    """The entries the caller's grants cover and *extra* admits, each once, the grants driving keyed reads.

    Every range of the multirange drives one read between its bounds,
    fenced so the planner cannot turn it; an open upper bound is tested
    outside the fence, where it costs one row. One leg reads every
    range, whatever its bounds.
    """
    path = entry.c.path
    found = func.unnest(_multirange(read, scope)).table_valued("r").render_derived(name="granted")
    lo, hi = collate(func.lower(found.c.r), "C"), collate(func.upper(found.c.r), "C")
    inside = select(entry.c.entry_id, path).where(path >= lo, path <= hi, *extra).offset(_FENCE).lateral("covered")
    closed = or_(func.upper_inc(found.c.r), inside.c.path < hi)
    return select(inside.c.entry_id).select_from(found.join(inside, true())).where(closed)
