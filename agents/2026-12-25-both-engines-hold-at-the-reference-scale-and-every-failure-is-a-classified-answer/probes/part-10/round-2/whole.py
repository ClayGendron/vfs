"""The whole call the part decides: ``amended.py``'s page with no limit, one statement for each stream.

Every branch is the branch of a page without its limit. Past eight ranges, SQLite joins the unpacked ranges to the
entries by the profile's keyword, held to the live path index by the hint, and Postgres drives one ``LATERAL`` select a
range, ordered by the path and kept whole by ``OFFSET 0``. Without the order a store with no statistics read the
live rows whole for each range, through another live index (``ORDERED`` turns the order off, to show it).
"""

from __future__ import annotations

import sys
from pathlib import Path as OsPath

sys.path[:0] = [str(OsPath(__file__).resolve().parents[1] / "round-1"), str(OsPath(__file__).resolve().parents[1])]

import amended
import world
from amended import Seeks, amended_schema, page
from sqlalchemy import literal_column, select
from sqlalchemy import true as always

world.decided_schema = amended_schema
from world import STEP, SYSTEM, TICKS, recorded, work_of

from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.ranges import pinned_join


ORDERED = [True]


class WholeSeeks(Seeks):
    """The branches of a page, or of a whole call where the limit is ``None``."""

    def each(self, rows, leads, lo, hi, terms, index, outside=(), extra=0, shut=False, low=None):
        if self.limit is not None:
            super().each(rows, leads, lo, hi, terms, index, outside, extra, shut, low)
            return
        bounds, order = self.between(leads, lo, hi, shut=shut)
        if self.profile.range_source == "unnest":
            inner = select(*self.columns).where(*bounds, *terms).offset(literal_column("0"))
            inner = (inner.order_by(*order) if ORDERED[0] else inner).correlate(rows).lateral("read")
            stmt = select(*[inner.c[c.key] for c in self.columns]).select_from(rows.join(inner, always()))
            self.branches.append(stmt.where(*[term(inner.c) for term in outside]))
            return
        held, *rest = bounds
        joined = pinned_join(rows, self.entry, held, self.profile)
        stmt = select(*self.columns).select_from(joined).where(*rest, *terms, *[term(self.entry.c) for term in outside])
        self.branches.append(stmt.with_hint(self.entry, f"INDEXED BY {index}", "sqlite"))


amended.Seeks = WholeSeeks


async def whole(storage, who, root, *, after=None, max_depth=None, reshape=None, shapes=None):
    """The rows of a whole call, how many statements read them, and their work."""
    host = storage._host
    async with host.session_factory() as session:
        view = None
        if who is not SYSTEM:
            view = view_for(await storage._resolution(session, who), "list", host, who, stamps=False)
            await view.prepare(session)
            if reshape is not None:
                view.rights = reshape(view.rights)
        entry, base = host.tables.entry, 0 if root == "/" else root.count("/")
        wanted = [entry.c.path, entry.c.kind, entry.c.owner_id, entry.c.size_bytes]
        depths = [None]
        if max_depth is not None:
            deepest = select(entry.c.depth).where(entry.c.deleted_at.is_(None))
            deepest = deepest.order_by(entry.c.depth.desc(), entry.c.path.desc()).limit(1)
            deepest = (await session.execute(deepest)).scalar_one()
            depths = range(base + 1, base + max_depth + 1) if base + max_depth < deepest else [None]
        got: list[str] = []
        with recorded(storage) as seen:
            TICKS[0] = 0
            for depth in depths:
                stmt = page(entry, wanted, host.profile, root, after, None, depth, view)
                got += [row.path for row in await session.execute(stmt)]
            steps = TICKS[0] * STEP
        kept = list(seen)
    if shapes is not None:
        shapes += kept
    return sorted(got), len(kept), await work_of(storage, kept, steps)
