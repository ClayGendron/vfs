"""A directory's children and the roads through its hidden ones, settled by the statement that reads them.

A hidden child directory shows in a listing as a bare name when a live
row the caller may name lies beneath it: it is on the road to that row.
Three kinds of row make a road: one a grant of the caller's names, one
the caller owns, and one everyone may list. Asking each hidden child
about each kind is a probe per child per kind, which on a directory of
thousands of hidden homes is most of what a listing costs.

:func:`children_with_roads` reads the children once and settles their
roads in the same statement, in work that follows the hidden children
and not the directory:

- the caller's grants inside the directory are read once through the
  principal closure and grouped by the child they lie beneath;
- the rows the caller owns, and the rows at each level everyone may
  list, are walked in their own indexes, each walk jumping from one
  child to the next (:func:`walk_step`) and stopping after as many
  steps as there are hidden children;
- a hidden child whose subtree reaches past the point a walk stopped is
  asked alone for the first key beneath it (:func:`first_beneath`).
  It is the subtree that is compared, not the child's own path:
  everything beneath ``a`` sorts after ``a!`` and all beneath that, so
  a walk can stop inside a later sibling before it reached ``a/``.

A page of the children is read the same way: the children after a
name, at most so many of them, and the grants and the walks between
the first and the last child the page read, so a page costs what the
page holds.

Nothing but the read of the children runs when none of them is hidden.
Every read of the entries is one of two shapes that leave the planner
a single index: the first key at or after a point in an index's own
order, and the rows at one path. The verdict is a third column value
beside true and false: NULL where the statement did not judge the
child, because the row itself shows it or because a trashed row stood
first beneath it. The statement judges by the rows alone, so the caller
decides which verdicts it may use
(:meth:`~vfs.storage.grants.Rights.judged_by_rows`).

    stmt = children_with_roads(entry, read, parent_id, "/users", columns, sided)
    page = children_with_roads(entry, read, parent_id, "/users", columns, sided, after="u0100", limit=101)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import (
    Integer,
    SmallInteger,
    Text,
    case,
    cast,
    column,
    false,
    func,
    literal,
    literal_column,
    null,
    or_,
    select,
    true,
    tuple_,
    union_all,
    values,
)
from sqlalchemy.dialects.postgresql import JSONB

from vfs.paths import ROOT
from vfs.storage.backends.database.descent import live_generation
from vfs.storage.backends.database.ranges import held_between
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import ColumnElement, FromClause, ScalarSelect, Select, Subquery, Table
    from sqlalchemy.types import TypeEngine

    from vfs.models.rows import EntryId
    from vfs.storage.backends.database.ranges import GrantsRead

ROAD: Final = "road"
"""The verdict column: true on the road, false off it, NULL where the statement did not judge the child."""

# Spelled in the statement text: a closed vocabulary, never a caller's value.
_SLASH: Final = literal_column("'/'", Text)
_DIRECTORY: Final = literal_column("'directory'", Text)
_ZERO: Final = literal_column("'0'", Text)
_ONE: Final = literal_column("1", Integer)
_NO_KEYS: Final = literal_column("'{}'::jsonb", JSONB)

# The cheap test of a child the statement must judge, and the name the children sort by.
_HIDDEN: Final = "road_hidden"
_NAME: Final = "road_name"
_PATH: Final = "road_path"


class Inside(NamedTuple):
    """One directory as the statement spells it: the bounds of what lies inside it, and where a child's name starts.

    Every path inside the directory lies strictly between *lo*, the
    directory's path and a slash, and *hi*, the same with the slash
    replaced by the byte after it. *start* is the position of the first
    character after *lo*. What a statement reads of the directory lies
    between *first* and *last*: the whole of it, or one page.
    """

    lo: ColumnElement[Any]
    hi: ColumnElement[Any]
    start: ColumnElement[int]
    first: ColumnElement[Any]
    last: ColumnElement[Any]

    @classmethod
    def of(cls, directory: str, kind: TypeEngine[Any], after: ColumnElement[Any] | None = None) -> Inside:
        """The directory at the stored path *directory*, its bounds bound as values of the path column's *kind*.

        With *after*, a child's name, what is read starts at that
        child's path, spelled from *lo* and the name: its later
        siblings sort after it, and so does everything beneath them.
        """
        stem = "" if directory == ROOT else directory
        lo, hi = literal(stem + "/", kind), literal(stem + "0", kind)
        return cls(lo, hi, literal(len(stem) + 2), lo if after is None else lo.concat(after), hi)


# ---------------------------------------------------------------------------
# The statement
# ---------------------------------------------------------------------------


def children_with_roads(
    entry: Table,
    read: GrantsRead,
    parent_id: EntryId,
    directory: str,
    columns: Sequence[ColumnElement[Any]],
    sided: Sequence[ColumnElement[bool]],
    *,
    after: str | None = None,
    limit: int | None = None,
) -> Select[Any]:
    """The live children of *directory* in name order: *columns*, and each one's :data:`ROAD` verdict.

    *parent_id* is the directory's own row and *sided* the liveness
    terms of its side. With *after* the children are those whose name
    sorts after it, and with *limit* the first so many of them: the
    grants are then read, and the indexes walked, no further than the
    last child read. A child is judged when it is a directory that
    neither its label nor its owner shows the caller and no grant of
    the caller's names it; every other child carries NULL. A judged
    child is on the road when a live row lies strictly beneath it that
    a grant of the caller's names, that the caller owns, or that
    everyone may list. A child no walk reached, whose first key beneath
    it is a trashed row and which nothing else puts on the road,
    carries NULL as well: it is left to the caller.
    """
    follows = None if after is None else literal(after, entry.c.name.type)
    inside = Inside.of(directory, entry.c.path.type, follows)
    subject = literal(read.subject, entry.c.owner_id.type)
    ranks = sorted(LEVEL_RANK[level] for level in read.levels)
    shown = list(dict.fromkeys(columns))
    unshown = (entry.c.kind == _DIRECTORY) & (entry.c.everyone_level < literal_column(str(ranks[0]), SmallInteger))
    page = (
        select(
            *shown,
            entry.c.path.label(_PATH),
            entry.c.name.label(_NAME),
            (unshown & entry.c.owner_id.is_distinct_from(subject)).label(_HIDDEN),
        )
        .where(entry.c.parent_id == parent_id, *sided)
        # Ordered as the plain read of the children is, so the planner is left the same index for it.
        .order_by(entry.c.parent_id, entry.c.name)
    )
    if follows is not None:
        page = page.where(entry.c.name > follows)
    kids = (page if limit is None else page.limit(limit)).cte("kids").prefix_with("MATERIALIZED")
    child = kids.c[_PATH]
    if limit is not None:
        # The greatest bound, not the last child's: beneath ``a`` sorts after ``a!`` and everything beneath that.
        inside = inside._replace(last=select(func.max(child.concat(_ZERO))).scalar_subquery())

    granted = _granted(read, inside, select(_ONE).select_from(kids).where(kids.c[_HIDDEN]).exists())
    beneath_it = granted.op("->")(child)
    named = func.coalesce(beneath_it.op("@>")(func.to_jsonb(cast(child, Text))), false())
    hidden = (
        select(func.count().label("n"))
        .select_from(kids)
        .where(kids.c[_HIDDEN], ~named)
        .cte("hidden")
        .prefix_with("MATERIALIZED")
    )
    count = select(hidden.c.n).scalar_subquery()

    levels = values(column("lead", SmallInteger), name="levels", literal_binds=True).data([(rank,) for rank in ranks])
    owner = select(subject.label("lead")).subquery("owner")
    own = _walk(entry, "owner_id", owner, inside, count, "own")
    opened = _walk(entry, "everyone_level", levels, inside, count, "opened")
    walked = _walked([own, opened], inside)
    own_stop = select(func.max(own.c.p)).where(own.c.n > count).scalar_subquery()
    stops = (
        select(func.max(opened.c.p).label("stop")).where(opened.c.n > count).group_by(opened.c.lead).subquery("stops")
    )
    open_stop = select(func.min(stops.c.stop)).scalar_subquery()

    prefixes = func.jsonb_array_elements_text(beneath_it).table_valued("prefix").render_derived(name="prefixes")
    at_a_live_path = on_live_row(entry, prefixes.c.prefix, "name_generation").is_not(None)
    a_live_grant = select(_ONE).select_from(prefixes).where(at_a_live_path).correlate_except(prefixes)
    # A stopped walk settles a child only once all beneath it lies before the stop: ``a/`` sorts after ``a!/``.
    end = child.concat(_ZERO)
    past_own = case((end > own_stop, first_beneath(entry, "owner_id", owner, child)), else_=false())
    past_open = case((end > open_stop, first_beneath(entry, "everyone_level", levels, child)), else_=false())
    # Three-valued: a trashed row standing first leaves a probe NULL, and the verdict with it unless another is true.
    on_road = or_(walked.op("->")(child).is_not(None), past_own, past_open, a_live_grant.exists())
    verdict = case((~kids.c[_HIDDEN], null()), (named, null()), else_=on_road)
    return select(*tuple(kids.c)[: len(shown)], verdict.label(ROAD)).order_by(kids.c[_NAME])


# ---------------------------------------------------------------------------
# The parts
# ---------------------------------------------------------------------------


def child_of(path: ColumnElement[Any], inside: Inside) -> tuple[ColumnElement[Any], ColumnElement[bool]]:
    """The child of the directory that *path* is or lies beneath, and whether *path* lies strictly beneath it."""
    rest = func.substr(path, inside.start)
    return inside.lo.concat(func.split_part(rest, _SLASH, _ONE)), func.strpos(rest, _SLASH) > literal_column("0")


def walk_step(
    entry: Table, lead: str, value: ColumnElement[Any], bound: ColumnElement[Any], before: ColumnElement[Any]
) -> Select[Any]:
    """The first key of *value* at or after the path *bound* and before the path *before*: its path ``p``, and ``live``.

    *lead* is the column the walked index leads with, the owner or the
    everyone level, and *value* the one owner or level walked. No row
    comes back once the index has passed *before* or left the value.
    The index holds tombstones beside live rows, so a key may hold no
    live row: ``live`` says whether one of *value* stands at the path.
    """
    first = _first_key(entry, lead, value, bound)
    within = (first.c.lead == value) & (first.c.path < before)
    live = func.coalesce(on_live_row(entry, first.c.path, lead) == value, false())
    return select(first.c.path.label("p"), live.label("live")).where(within).correlate_except(first)


def first_beneath(entry: Table, lead: str, leads: FromClause, child: ColumnElement[Any]) -> ScalarSelect[Any]:
    """What the first key of each of *leads* strictly beneath the path *child* says of a live row there.

    True when the first key of one of them holds a live row, and false
    when none has a key beneath the child. NULL when a trashed row
    stood first for one of them and no other found a live one: a live
    row may lie behind it, and this probe does not look further.
    """
    step = walk_step(entry, lead, leads.c.lead, child.concat(_SLASH), child.concat(_ZERO)).correlate(leads)
    found = step.lateral("s")
    said = case((func.count() == literal_column("0"), false()), (func.bool_or(found.c.live), true()))
    return select(said).select_from(leads.join(found, true())).correlate_except(leads, found).scalar_subquery()


def on_live_row(entry: Table, path: ColumnElement[Any], column: str) -> ScalarSelect[Any]:
    """The value of *column* on the live row at *path*; no value where no live row stands there.

    The live side is named by the generation
    (:func:`~vfs.storage.backends.database.descent.live_generation`),
    so this is one seek of the unique key of the path and the
    generation and reads no tombstone. Asking for a row with no
    deletion time instead would offer the planner every index that
    holds live rows alone, and with no statistics it believes each of
    those nearly empty: it then reads whichever it lists first, whole.
    """
    row = entry.alias("r")
    live = (row.c.path == path) & live_generation(row)
    return select(row.c[column]).where(live).correlate_except(row).scalar_subquery()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _first_key(entry: Table, lead: str, value: ColumnElement[Any], bound: ColumnElement[Any]) -> Subquery:
    """The first row at or after (*value*, *bound*) in the index *lead* leads, live or not: its ``path`` and ``lead``.

    The two columns are compared as one row value and ordered by both,
    so the index that holds them in that order is the only one that
    answers without a sort. Nothing else filters the read: a filter
    here that the planner believes few rows pass makes it sort the
    table for the one row, so liveness is asked of the path found. The
    read has no upper bound either, since a row value is no stop for
    the index: the caller tests the row it gets.
    """
    row = entry.alias("o")
    after = tuple_(row.c[lead], row.c.path) >= tuple_(value, bound)
    ordered = select(row.c.path, row.c[lead].label("lead")).where(after).order_by(row.c[lead], row.c.path)
    return ordered.limit(_ONE).correlate_except(row).subquery("f")


def _beyond(path: ColumnElement[Any], live: ColumnElement[bool], inside: Inside) -> ColumnElement[Any]:
    """The least bound above every key a walk has settled once it found *path*.

    A live row strictly beneath a child settles the child, so the walk
    jumps past everything beneath it. Any other key settles only
    itself, so the walk goes on from the least text above its path: the
    path followed by the byte 1.
    """
    child, beneath = child_of(path, inside)
    return case((beneath & live, child.concat(_ZERO)), else_=path.concat(func.chr(_ONE)))


def _walk(entry: Table, lead: str, leads: FromClause, inside: Inside, count: ScalarSelect[Any], name: str) -> Any:
    """One walk per row of *leads* over the index *lead* leads: ``lead``, each key's ``p`` and ``live``, and ``n``.

    A walk starts only when a child is hidden, and takes one step more
    than there are hidden children: a walk that found a key at that
    step was stopped, and the children past that key are not settled.
    """
    first = walk_step(entry, lead, leads.c.lead, inside.first, inside.last).correlate(leads).lateral("s")
    start = select(leads.c.lead, first.c.p, first.c.live, _ONE.label("n")).select_from(leads.join(first, true()))
    walk = start.where(count > literal_column("0")).cte(name, recursive=True)
    following = walk_step(entry, lead, walk.c.lead, _beyond(walk.c.p, walk.c.live, inside), inside.last)
    step = following.correlate(walk).lateral("s")
    return walk.union_all(
        select(walk.c.lead, step.c.p, step.c.live, walk.c.n + _ONE)
        .select_from(walk.join(step, true()))
        .where(walk.c.n <= count)
    )


def _walked(walks: Sequence[Any], inside: Inside) -> ScalarSelect[Any]:
    """The children a walk found a live row strictly beneath, as the keys of one JSON object, computed once."""
    found = []
    for walk in walks:
        child, beneath = child_of(walk.c.p, inside)
        found.append(select(child.label("child")).where(walk.c.live, beneath))
    children = union_all(*found).subquery("found")
    keys = func.coalesce(func.jsonb_object_agg(children.c.child, true()), _NO_KEYS)
    walked = select(keys.label("j")).cte("walked").prefix_with("MATERIALIZED")
    return select(walked.c.j).scalar_subquery()


def _granted(read: GrantsRead, inside: Inside, wanted: ColumnElement[bool]) -> ScalarSelect[Any]:
    """The caller's grants in what is read of the directory, by child: a JSON object of child to the prefixes there.

    The grants are read once, through the closure, and only when *wanted*.
    """
    held = held_between(read, inside.first, inside.last).where(wanted).subquery("inside")
    child, _ = child_of(held.c.prefix, inside)
    placed = select(child.label("child"), held.c.prefix).subquery("placed")
    by_child = select(placed.c.child, func.jsonb_agg(placed.c.prefix).label("prefixes")).group_by(placed.c.child)
    grouped = by_child.subquery("grouped")
    keys = func.coalesce(func.jsonb_object_agg(grouped.c.child, grouped.c.prefixes), _NO_KEYS)
    granted = select(keys.label("j")).cte("granted").prefix_with("MATERIALIZED")
    return select(granted.c.j).scalar_subquery()
