"""The read the amended part decides, as a prototype: ``candidate.py`` with the index of every branch held on Postgres.

What differs from ``candidate.py``. The everyone index and the owner index hold the generation between the leading
value and the path, so the two older indexes on the same pair do not answer the order. Every branch led by a value
compares and orders by the whole key, and a level leads every branch it bounds but the own leg. A branch is closed
above as well as below inside its limit. Points drive one seek each on Postgres. A whole call is read in pages.
"""

from __future__ import annotations

import sys
from pathlib import Path as OsPath

sys.path.insert(0, str(OsPath(__file__).resolve().parents[1]))

from candidate import LIVE_DEPTH, LIVE_EVERYONE, LIVE_OWNER, LIVE_PATH, clip
from sqlalchemy import (
    Column,
    Computed,
    Index,
    SmallInteger,
    Text,
    collate,
    func,
    literal,
    literal_column,
    not_,
    or_,
    select,
    tuple_,
    union_all,
)
from sqlalchemy import true as always
from world import SLASHES, STEP, SYSTEM, TICKS, recorded, work_of

from vfs.models.rows import _on_side
from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.descent import descendant_bounds, live_generation, liveness_filters
from vfs.storage.backends.database.ranges import (
    INLINE_OPENS,
    _free_of,
    _multirange,
    hole_free,
    in_pieces,
    open_rows,
    pinned_join,
    point_rows,
)
from vfs.storage.grants import LEVEL_RANK, NO_SPANS

FILL = 10_000
# Trials: whether a led branch is closed above inside its limit, and how the two live keys keep the older indexes out.
CLOSED, KEY = [True], ["expression"]


def everyone_key(entry):
    return literal_column("0") + entry.c.everyone_level


def owner_key(entry):
    return literal_column("''").concat(entry.c.owner_id)


def amended_schema(storage) -> None:
    """``depth``, and three live indexes, two of them with the generation in the middle."""
    table = storage._host.tables.entry
    if "depth" in table.c:
        return
    table.append_column(Column("depth", SmallInteger, Computed(SLASHES, persisted=True), nullable=False))
    live = _on_side(trashed=False)
    Index(LIVE_DEPTH, table.c.depth, table.c.path, **live)
    if KEY[0] == "expression":
        Index(LIVE_EVERYONE, everyone_key(table), table.c.path, **live)
        Index(LIVE_OWNER, owner_key(table), table.c.path, **live)
        return
    Index(LIVE_EVERYONE, table.c.everyone_level, table.c.name_generation, table.c.path, **live)
    Index(LIVE_OWNER, table.c.owner_id, table.c.name_generation, table.c.path, **live)


class Seeks:
    """The branches of one statement, each a bounded read of one index."""

    def __init__(self, entry, columns, profile, limit):
        self.entry, self.columns, self.profile, self.limit = entry, columns, profile, limit
        self.branches = []

    def _kept(self, stmt, outside):
        read = stmt.subquery()
        return select(*[read.c[c.key] for c in self.columns]).where(*[term(read.c) for term in outside])

    def _key(self, leads):
        """The key columns and the values that lead them, spelled so that a value takes its column's type."""
        columns = [column for column, _ in leads]
        values = [literal(value, column.type) if not hasattr(value, "compile") else value for column, value in leads]
        return columns, values

    def between(self, leads, lo, hi, *, shut=False):
        """The terms that hold one value of each lead and a path between *lo* and *hi*, and the order they answer."""
        path = self.entry.c.path
        lo, hi = (literal(v, path.type) if isinstance(v, str) else v for v in (lo, hi))
        if not leads:
            return ([path >= lo, path <= hi] if shut else [path > lo, path < hi]), [path]
        columns, values = self._key(leads)
        key = tuple_(*columns, path)
        low, high = tuple_(*values, lo), tuple_(*values, hi)
        return ([key >= low, key <= high] if shut else [key > low, key < high]), [*columns, path]

    def one(self, leads, lo, hi, terms, index, outside=()):
        bounds, order = self.between(leads, lo, hi)
        if not CLOSED[0] and leads:
            # The trial of the open form: the value and the upper bound are tested past the limit.
            held = [lambda c, k=f"lead{at}", v=value: c[k] == v for at, (_, value) in enumerate(leads)]
            extra = [column.label(f"lead{at}") for at, (column, _) in enumerate(leads)]
            stmt = select(*self.columns, *extra).where(bounds[0], *terms).order_by(*order).limit(self.limit)
            outside = [*held, lambda c: c.path < hi, *outside]
        else:
            stmt = select(*self.columns).where(*bounds, *terms).order_by(*order).limit(self.limit)
        self.branches.append(self._kept(stmt.with_hint(self.entry, f"INDEXED BY {index}", "sqlite"), outside))

    def each(self, rows, leads, lo, hi, terms, index, outside=(), extra=0, shut=False, low=None):
        bounds, order = self.between(leads, lo, hi, shut=shut)
        limit = self.limit + extra
        if self.profile.range_source == "unnest":
            inner = select(*self.columns).where(*bounds, *terms).order_by(*order).limit(limit)
            inner = inner.correlate(rows).lateral("read")
            stmt = select(*[inner.c[c.key] for c in self.columns]).select_from(rows.join(inner, always()))
            self.branches.append(stmt.where(*[term(inner.c) for term in outside]))
            return
        one = self.entry.alias("one")
        ids = select(self.entry.c.id).where(*bounds, *terms).order_by(*order).limit(limit).correlate(rows)
        ids = ids.with_hint(self.entry, f"INDEXED BY {index}", "sqlite")
        tied = one.c.path.concat("") > low
        stmt = select(*[one.c[c.key] for c in self.columns])
        stmt = stmt.select_from(pinned_join(rows, one, one.c.id.in_(ids) & tied, self.profile))
        self.branches.append(stmt.where(*[term(one.c) for term in outside]))

    def points(self, points, terms, outside):
        path, source = self.entry.c.path, self.profile.range_source
        rows, value = point_rows(points, source)
        if source == "unnest":
            inner = select(*self.columns).where(path == value, live_generation(self.entry), *terms)
            inner = inner.offset(literal_column("0")).correlate(rows).lateral("at")
            stmt = select(*[inner.c[c.key] for c in self.columns]).select_from(rows.join(inner, always()))
            self.branches.append(stmt.where(*[term(inner.c) for term in outside]))
            return
        stmt = select(*self.columns).select_from(pinned_join(rows, self.entry, path == value, self.profile))
        stmt = stmt.with_hint(self.entry, f"INDEXED BY {LIVE_PATH}", "sqlite")
        self.branches.append(self._kept(stmt.where(*terms), outside))

    def within(self, found, leads, terms, index, outside=()):
        """*found*'s pieces; *leads* is the key the index holds before the path."""
        if found.points:
            self.points(found.points, [*(column == value for column, value in leads), *terms], outside)
        if len(found.opens) <= INLINE_OPENS:
            for lo, hi in found.opens:
                self.one(leads, lo, hi, terms, index, outside)
        else:
            rows, lo, hi = open_rows(found.opens, self.profile.range_source)
            self.each(rows, leads, lo, hi, terms, index, outside, low=lo)


def page(entry, wanted, profile, root, after, limit, depth, view):
    lo, hi = descendant_bounds(root)
    lo = max(lo, after) if after else lo
    path, label, owned = entry.c.path, entry.c.everyone_level, entry.c.owner_id
    columns = list({c.key: c for c in [*wanted, path, owned, label]}.values())
    live = [*liveness_filters(entry, profile, include_meta=False)]
    level = [] if depth is None else [(entry.c.depth, depth)]
    at_level = [entry.c.depth == depth] if level else []
    by_path = LIVE_DEPTH if level else LIVE_PATH
    zero = [] if KEY[0] == "expression" else [(entry.c.name_generation, 0)]
    labels, owners = (everyone_key(entry), owner_key(entry)) if KEY[0] == "expression" else (label, owned)
    reads = Seeks(entry, columns, profile, limit)
    if view is not None and clip(view.rights.span_pieces(), lo, hi).opens == ((lo, hi),):
        view = None
    if view is None:
        reads.one(level, lo, hi, live, by_path)
    else:
        rights, read, need = view.rights, view.grants_read, int(view.rights.need)
        holes = rights.hole_pieces()
        free = [hole_free(path, holes, profile)] if holes.points or holes.opens else []
        if level:
            reads.one(level, lo, hi, [label + literal_column("0") >= need, *free, *live], LIVE_DEPTH)
        else:
            for rank in range(need, max(LEVEL_RANK.values()) + 1):
                reads.one([(labels, rank), *zero], lo, hi, [*free, *live], LIVE_EVERYONE)

        def unlabelled(c):
            low = c.everyone_level < need
            return or_(low, not_(hole_free(c.path, holes, profile))) if free else low

        if read is None:
            spans = clip(rights.span_pieces(), lo, hi)
            reads.within(spans, level, live, by_path, [unlabelled])
            apart = [unlabelled]
            if spans.points or spans.opens:
                apart.append(lambda c: not_(in_pieces(c.path, spans, profile)))
            for owner, found in rights.owner_road_pieces():
                here = clip(found, lo, hi)
                reads.within(here, [(owners, owner), *zero], [*at_level, *live], LIVE_OWNER, apart)
        else:
            sealed = _free_of(path, read.sealed, profile)
            reads.one([(owners, read.subject), *zero], lo, hi, [*sealed, *at_level, *live], LIVE_OWNER, [unlabelled])
            others = [unlabelled, lambda c: c.owner_id.is_distinct_from(read.subject)]
            if read.widened.points or read.widened.opens:
                reads.within(clip(read.widened, lo, hi), level, [*sealed, *live], by_path, others)
                others.append(lambda c: not_(in_pieces(c.path, read.widened, profile)))
            found = func.unnest(_multirange(read, root)).table_valued("r").render_derived(name="granted")
            low, high = collate(func.lower(found.c.r), "C"), collate(func.upper(found.c.r), "C")
            a, b = func.greatest(low, literal(lo, Text)), func.least(high, literal(hi, Text))
            others.append(lambda c: or_(func.upper_inc(found.c.r), c.path < high))
            strict = [path > lo, path < hi]
            reads.each(found, level, a, b, [*strict, *sealed, *live], by_path, others, extra=1, shut=True)
            reads.within(clip(read.joined, lo, hi), level, live, by_path)
    merged = (union_all(*reads.branches) if len(reads.branches) > 1 else reads.branches[0]).subquery("visible")
    return select(*[merged.c[c.key] for c in wanted]).order_by(merged.c.path).limit(limit)


async def run(storage, who, root, *, after=None, limit=11, max_depth=None, hole=None, fill=FILL, shapes=None):
    """The amended read's paths for one page, or a whole call in pages of *fill*, and its work."""
    host = storage._host
    async with host.session_factory() as session:
        view = None
        if who is not SYSTEM:
            found = await storage._resolution(session, who)
            view = view_for(found, "list", host, who, stamps=False)
            await view.prepare(session)
            # The rights are cached, so each call states its hole or that it has none.
            object.__setattr__(view.rights, "holes", NO_SPANS if hole is None else hole)
        entry, base = host.tables.entry, 0 if root == "/" else root.count("/")
        wanted = [entry.c.path, entry.c.kind, entry.c.owner_id, entry.c.size_bytes]
        got: list[str] = []
        with recorded(storage) as seen:
            TICKS[0] = 0
            depths = [None]
            if max_depth is not None:
                deepest = select(entry.c.depth).where(entry.c.deleted_at.is_(None))
                deepest = deepest.order_by(entry.c.depth.desc(), entry.c.path.desc()).limit(1)
                deepest = (await session.execute(deepest)).scalar_one()
                depths = range(base + 1, base + max_depth + 1) if base + max_depth < deepest else [None]
            for depth in depths:
                size, key = fill if limit is None else limit, after
                while True:
                    stmt = page(entry, wanted, host.profile, root, key, size, depth, view)
                    rows = [row.path for row in await session.execute(stmt)]
                    got += rows
                    if limit is not None or len(rows) < size:
                        break
                    key = rows[-1]
            steps = TICKS[0] * STEP
        kept = list(seen)
    if shapes is not None:
        shapes += kept
    return sorted(got)[:limit], await work_of(storage, kept, steps)
