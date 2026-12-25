"""The read the part decides, as a prototype: a page of a subtree as one ordered, limited seek per source of rights.

Each branch selects the wanted columns itself, so nothing joins the entries again. A term that must hold for a row
to be visible stands inside a branch's limit. A term that only keeps two branches from returning the same row
stands outside it, because every row inside is one the caller may see. Under a depth bound one statement reads one
level, and no bound is sent when the store holds nothing deeper. A window that one of the caller's own ranges covers
is read as the system actor's.
"""

from __future__ import annotations

from sqlalchemy import Text, collate, func, literal, not_, or_, select, tuple_, union_all
from sqlalchemy import true as always
from world import STEP, SYSTEM, TICKS, recorded, work_of

from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.descent import descendant_bounds, liveness_filters
from vfs.storage.backends.database.ranges import (
    _FENCE,
    INLINE_OPENS,
    _free_of,
    _multirange,
    hole_free,
    in_pieces,
    open_rows,
    pinned_join,
    point_rows,
)
from vfs.storage.grants import LEVEL_RANK, Pieces

LIVE_PATH, LIVE_DEPTH = "ix_vfs_entries_live_path", "ix_vfs_entries_live_depth_path"
LIVE_EVERYONE, LIVE_OWNER = "ix_vfs_entries_live_everyone_path", "ix_vfs_entries_live_owner_path"


def clip(found, lo, hi):
    points = tuple(p for p in found.points if lo < p < hi)
    opens = tuple((max(a, lo), min(b, hi)) for a, b in found.opens if max(a, lo) < min(b, hi))
    return Pieces(points, opens)


class Seeks:
    """The branches of one statement, each a bounded read of one index."""

    def __init__(self, entry, columns, profile, limit):
        self.entry, self.columns, self.profile, self.limit = entry, columns, profile, limit
        self.branches = []

    def _kept(self, stmt, outside):
        read = stmt.subquery()
        return select(*[read.c[c.key] for c in self.columns]).where(*[term(read.c) for term in outside])

    def one(self, terms, index, outside=()):
        stmt = select(*self.columns).where(*terms).order_by(self.entry.c.path).limit(self.limit)
        self.branches.append(self._kept(stmt.with_hint(self.entry, f"INDEXED BY {index}", "sqlite"), outside))

    def led(self, lead, value, lo, hi, terms, index, outside=()):
        """The first rows past (value, lo) in the index *lead* leads; the value and *hi* are tested past the limit.

        Ordered by both columns, the read has one index that answers it without a sort, statistics or none.
        """
        path = self.entry.c.path
        if self.limit is None:
            self.one([lead == value, path > lo, path < hi, *terms], index, outside)
            return
        value = literal(value, lead.type)
        after = tuple_(lead, path) > tuple_(value, literal(lo, path.type))
        stmt = select(*self.columns, lead.label("lead")).where(after, *terms).order_by(lead, path).limit(self.limit)
        kept = [lambda c: c.lead == value, lambda c: c.path < hi, *outside]
        self.branches.append(self._kept(stmt.with_hint(self.entry, f"INDEXED BY {index}", "sqlite"), kept))

    def each(self, rows, terms, index, outside=(), extra=0, low=None):
        limit = None if self.limit is None else self.limit + extra
        path = self.entry.c.path
        if self.profile.range_source == "unnest":
            inner = select(*self.columns).where(*terms).order_by(path).limit(limit).correlate(rows).lateral("read")
            stmt = select(*[inner.c[c.key] for c in self.columns]).select_from(rows.join(inner, always()))
            self.branches.append(stmt.where(*[term(inner.c) for term in outside]))
            return
        one = self.entry.alias("one")
        ids = select(self.entry.c.id).where(*terms).order_by(path).limit(limit).correlate(rows)
        ids = ids.with_hint(self.entry, f"INDEXED BY {index}", "sqlite")
        stmt = select(*[one.c[c.key] for c in self.columns])
        # True of every row read, and unindexable: it only ties the two sides for SQLAlchemy's check of the FROM list.
        tied = one.c.path.concat("") > low
        stmt = stmt.select_from(pinned_join(rows, one, one.c.id.in_(ids) & tied, self.profile))
        self.branches.append(stmt.where(*[term(one.c) for term in outside]))

    def within(self, found, terms, index, outside=()):
        path, source = self.entry.c.path, self.profile.range_source
        if found.points:
            rows, value = point_rows(found.points, source)
            stmt = select(*self.columns).select_from(pinned_join(rows, self.entry, path == value, self.profile))
            stmt = stmt.with_hint(self.entry, f"INDEXED BY {LIVE_PATH}", "sqlite")
            self.branches.append(self._kept(stmt.where(*terms), outside))
        if len(found.opens) <= INLINE_OPENS:
            for lo, hi in found.opens:
                self.one([path > lo, path < hi, *terms], index, outside)
        else:
            rows, lo, hi = open_rows(found.opens, source)
            self.each(rows, [path > lo, path < hi, *terms], index, outside, low=lo)


def page(entry, wanted, profile, root, after, limit, depth, view):
    lo, hi = descendant_bounds(root)
    lo = max(lo, after) if after else lo
    path, level = entry.c.path, entry.c.everyone_level
    columns = list({c.key: c for c in [*wanted, path, entry.c.owner_id, level]}.values())
    live = [*liveness_filters(entry, profile, include_meta=False)]
    side = [*live]
    side += [] if depth is None else [entry.c.depth == depth]
    inside, by_path = [path > lo, path < hi, *side], LIVE_PATH if depth is None else LIVE_DEPTH
    reads = Seeks(entry, columns, profile, limit)
    # Where one range of the caller's own holds the whole window, every row in it is the caller's to see.
    if view is not None and clip(view.rights.span_pieces(), lo, hi).opens == ((lo, hi),):
        view = None
    if view is None:
        if depth is None:
            reads.one(inside, by_path)
        else:
            reads.led(entry.c.depth, depth, lo, hi, live, by_path)
    else:
        rights, read, need = view.rights, view.grants_read, int(view.rights.need)
        holes = rights.hole_pieces()
        free = [hole_free(path, holes, profile)] if holes.points or holes.opens else []
        if depth is None and limit is None:
            reads.one([level >= need, *free, *inside], LIVE_EVERYONE)
        elif depth is None:
            for rank in range(need, max(LEVEL_RANK.values()) + 1):
                if free:
                    reads.one([level == rank, *free, *inside], LIVE_EVERYONE)
                else:
                    reads.led(level, rank, lo, hi, live, LIVE_EVERYONE)
        else:
            # Fenced, so the depth leads the seek and the label is only a filter.
            reads.one([level + _FENCE >= need, *free, *inside], LIVE_DEPTH)

        def unlabelled(c):
            low = c.everyone_level < need
            return or_(low, not_(hole_free(c.path, holes, profile))) if free else low

        if read is None:
            spans = clip(rights.span_pieces(), lo, hi)
            reads.within(spans, side, by_path, [unlabelled])
            apart = [unlabelled]
            if spans.points or spans.opens:
                apart.append(lambda c: not_(in_pieces(c.path, spans, profile)))
            for owner, found in rights.owner_road_pieces():
                here = clip(found, lo, hi)
                if depth is None and here.opens == ((lo, hi),):
                    reads.led(entry.c.owner_id, owner, lo, hi, live, LIVE_OWNER, apart)
                else:
                    reads.within(here, [entry.c.owner_id == owner, *side], LIVE_OWNER, apart)
        else:
            sealed = _free_of(path, read.sealed, profile)
            if depth is None and not sealed:
                reads.led(entry.c.owner_id, read.subject, lo, hi, live, LIVE_OWNER, [unlabelled])
            else:
                reads.one([entry.c.owner_id == read.subject, *sealed, *inside], LIVE_OWNER, [unlabelled])
            others = [unlabelled, lambda c: c.owner_id.is_distinct_from(read.subject)]
            if read.widened.points or read.widened.opens:
                reads.within(clip(read.widened, lo, hi), [*sealed, *side], by_path, others)
                others.append(lambda c: not_(in_pieces(c.path, read.widened, profile)))
            found = func.unnest(_multirange(read, root)).table_valued("r").render_derived(name="granted")
            low, high = collate(func.lower(found.c.r), "C"), collate(func.upper(found.c.r), "C")
            a, b = func.greatest(low, literal(lo, Text)), func.least(high, literal(hi, Text))
            others.append(lambda c: or_(func.upper_inc(found.c.r), c.path < high))
            # One row more than the page: the row at an open upper bound is read and dropped.
            reads.each(found, [path >= a, path <= b, *sealed, *inside], by_path, others, extra=1)
            reads.within(clip(read.joined, lo, hi), side, by_path)
    merged = (union_all(*reads.branches) if len(reads.branches) > 1 else reads.branches[0]).subquery("visible")
    stmt = select(*[merged.c[c.key] for c in wanted]).order_by(merged.c.path)
    return stmt if limit is None else stmt.limit(limit)


async def run(storage, who, root, *, after=None, limit=11, max_depth=None, explain=False):
    """The candidate's paths for one page, and its work, on the session a verb would read with."""
    host = storage._host
    async with host.session_factory() as session:
        view = None
        if who is not SYSTEM:
            found = await storage._resolution(session, who)
            view = view_for(found, "list", host, who, stamps=False)
            await view.prepare(session)
        entry, base = host.tables.entry, 0 if root == "/" else root.count("/")
        got: list[str] = []
        with recorded(storage) as seen:
            TICKS[0] = before = 0
            depths = [None]
            if max_depth is not None:
                deepest = select(entry.c.depth).where(entry.c.deleted_at.is_(None))
                deepest = deepest.order_by(entry.c.depth.desc(), entry.c.path.desc()).limit(1)
                deepest = (await session.execute(deepest)).scalar_one()
                depths = range(base + 1, base + max_depth + 1) if base + max_depth < deepest else [None]
            for depth in depths:
                wanted = [entry.c.path, entry.c.kind, entry.c.owner_id, entry.c.size_bytes]
                stmt = page(entry, wanted, host.profile, root, after, limit, depth, view)
                await session.execute(stmt)
                ticks = TICKS[0]
                got += [row.path for row in await session.execute(stmt)]
                TICKS[0] -= ticks - before
                before = TICKS[0]
            steps = TICKS[0] * STEP
        if explain and host.engine.dialect.name == "sqlite":
            for sql, bound in seen:
                rows = await (await session.connection()).exec_driver_sql("EXPLAIN QUERY PLAN " + sql, bound)
                print("    ", [row[-1] for row in rows.all() if "vfs_entries" in row[-1] or " one " in row[-1]])
    # Each page ran twice, so the count is a warm run's; the first run of each is dropped here.
    once = list(dict.fromkeys((sql, repr(bound)) for sql, bound in seen))
    kept = [next(s for s in seen if (s[0], repr(s[1])) == key) for key in once]
    return sorted(got)[:limit], await work_of(storage, kept, steps)
