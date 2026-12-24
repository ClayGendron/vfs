"""What drawing the road costs a caller with N single-file grants, shipped and under three alternatives.

Run from the repository root after the visible-set probe has created ``probe_grants`` in the world:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_road_costs_by_strategy.py sqlite many_grants_1m 1000000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_road_costs_by_strategy.py postgres many_grants_1m 1000000

The road is the set of hidden directories a caller is shown as bare names because a row it may name
lies beneath them (``Visibility.road``). Three candidate sets are asked, the ones the baseline's calls
ask: the children of ``/home`` (``ls /home``), the subdirectories of the project directory holding the
first shared file (``ls`` of that directory), and ``/home`` alone (every write into ben's home and
every ``ls /home/ben`` judges its hidden ancestor). The variants, each run as a subclass of the
shipped ``Visibility`` built from the shipped compile, nothing in ``src/`` changed:

- ``shipped``: ``Visibility.road`` as it is;
- ``owner prefixes``: the owner-floor step tests each arm's own prefixes (for a single subject, the
  whole mount: one ``owner_id`` test) instead of the arm minus the caller's spans, which only the
  disjoint ``UNION ALL`` of the visible set needs;
- ``owner prefixes + paged roots``: as above, and the existing-roots step asks, per candidate, only the
  roots beneath it, 64 at a time, stopping at the first that holds a row;
- ``owner prefixes + grants join``: as above, and the existing-roots step is one ``EXISTS`` per chunk
  of candidates joining the caller's grant rows (``probe_grants``) to the entry table, with no root
  bound at all.

Every variant must name the same directories as the shipped road; the script says when one does not.
Statements and bind values come from a listener; times are medians of five. The script carries its
own deadline.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from bisect import bisect_left
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.paths import ROOT
from vfs.storage.backends.database import rights as rights_module
from vfs.storage.backends.database.descent import rows_by_path
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.grants import GrantRow, ancestors_and_self, cover_all, pieces

DEADLINE_SECONDS = 2 * 3600
NS = tuple(int(n) for n in os.environ.get("PROBE_NS", "1000,10000,50000").split(","))
RUNS = 5
PAGE = 64


class OwnerPrefixes(Visibility):
    """The road with the owner step testing each arm's prefixes, not the arm less the spans."""

    principal = "ben"

    async def road(self, session: AsyncSession, candidates: Any, *, trashed: bool = False) -> set[str]:
        wanted = set(candidates)
        found = wanted & {ROOT}
        wanted -= found
        if not wanted:
            return found
        entry, budget, listing = self._tables.entry, self._membership_budget, self._listing
        found |= await self._roots_step(session, wanted, trashed=trashed)
        rest = wanted - found
        for arm in listing.owner_arms:
            if not rest:
                break
            held = pieces(cover_all(arm.prefixes))
            owned = await rights_module._owned_beneath(
                session, entry, self._profile, budget, arm.owner, held, rest, trashed=trashed
            )
            found |= owned
            rest -= owned
        if rest:
            found |= await rights_module._open_beneath(
                session, entry, self._profile, budget, listing, rest, trashed=trashed
            )
        return found

    async def _roots_step(self, session: AsyncSession, wanted: set[str], *, trashed: bool) -> set[str]:
        found: set[str] = set()
        for root in await self._existing_roots(session, trashed=trashed):
            found.update(a for a in ancestors_and_self(root)[1:] if a in wanted)
        return found


class PagedRoots(OwnerPrefixes):
    """Owner prefixes, and per candidate only the roots beneath it, paged, stopping at the first that exists."""

    async def _roots_step(self, session: AsyncSession, wanted: set[str], *, trashed: bool) -> set[str]:
        roots = sorted(prefix for prefix in self._listing.roots if prefix != ROOT)
        side = "newest_deleted" if trashed else "live"
        entry = self._tables.entry
        found: set[str] = set()
        for door in sorted(wanted):
            lo, hi = bisect_left(roots, door + "/"), bisect_left(roots, door + "0")
            for page in chunked(roots[lo:hi], PAGE):
                hit = await rows_by_path(
                    session, entry, list(page), [entry.c.path], self._profile, self._membership_budget, side=side
                )
                if hit:
                    found.add(door)
                    break
        return found


class GrantsJoin(OwnerPrefixes):
    """Owner prefixes, and the roots step as one EXISTS per chunk of candidates over the caller's grant rows."""

    async def _roots_step(self, session: AsyncSession, wanted: set[str], *, trashed: bool) -> set[str]:
        pg = self._profile.name == "postgresql"
        door = "CAST(:d{} AS text)" if pg else ":d{}"
        c = ' COLLATE "C"' if pg else ""
        pinned = "" if pg else " INDEXED BY sqlite_autoindex_probe_grants_1"
        live = "e.deleted_at IS NOT NULL" if trashed else "e.deleted_at IS NULL"
        found: set[str] = set()
        for chunk in chunked(sorted(wanted), 500):
            rows = ", ".join(f"({door.format(i)})" for i in range(len(chunk)))
            sql = (
                f"WITH doors(p) AS (VALUES {rows}) SELECT doors.p FROM doors WHERE EXISTS ("
                f"SELECT 1 FROM probe_grants g{pinned} JOIN vfs_entries e ON e.path = g.path_prefix AND {live} "
                "WHERE g.principal_id = :principal AND g.level IN ('list', 'read', 'add', 'contribute', 'read_write') "
                f"AND g.path_prefix > (doors.p || '/'){c} AND g.path_prefix < (doors.p || '0'){c})"
            )
            params = {"principal": self.principal, **{f"d{i}": p for i, p in enumerate(chunk)}}
            found.update((await session.execute(text(sql), params)).scalars())
        return found


async def measure(session: AsyncSession, counter: world.Counter, view: Visibility, wanted: list[str]) -> tuple[float, set[str], dict[str, int]]:
    samples: list[float] = []
    found: set[str] = set()
    for _ in range(RUNS):
        view._roots = {}
        counter.reset()
        counter.armed = True
        started = time.perf_counter()
        found = await view.road(session, wanted)
        samples.append(time.perf_counter() - started)
        counter.armed = False
    return round(statistics.median(samples) * 1000, 2), found, counter.summary()


async def main(engine: str, name: str, total: int) -> None:
    url = world.pg_url(name) if engine == "postgres" else world.sqlite_url(name)
    fs, storage = world.open_fs(url)
    host = storage._host
    counter = world.Counter()
    counter.attach(storage)
    order = world.shared_order(total)
    project = order[0].rsplit("/", 2)[0]
    print(f"# The road by strategy, {engine}, {name}\n")
    try:
        await fs.stat(path="/home", authority=world.SYSTEM)
        async with storage.engine.connect() as conn:
            session = AsyncSession(bind=conn)
            homes = [r[0] for r in (await conn.execute(text(
                "SELECT path FROM vfs_entries WHERE path > '/home/' AND path < '/home0' AND path NOT LIKE '/home/%/%' "
                "AND kind = 'directory' AND deleted_at IS NULL"))).all()]
            subdirs = [f"{project}/s{k}" for k in range(world.SUBDIRS)]
            asks = {"children of /home": homes, f"subdirectories of {project}": subdirs, "/home alone": ["/home"]}
            for n in NS:
                rows = [GrantRow("ben", "/home/ben", "read_write"), *(GrantRow("ben", p, "read") for p in order[:n])]
                resolution = Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=())
                print(f"\n## N = {n}\n")
                print("| candidates | variant | ms | statements | binds | bind bytes | doors named | agrees |")
                print("|---|---|---|---|---|---|---|---|")
                for ask, asked in asks.items():
                    # A road candidate is a directory the caller cannot see, as every caller of road passes.
                    wanted = [path for path in asked if not resolution.at("list").covers(path)]
                    reference: set[str] | None = None
                    for label, kind in (("shipped", Visibility), ("owner prefixes", OwnerPrefixes),
                                        ("owner prefixes + paged roots", PagedRoots),
                                        ("owner prefixes + grants join", GrantsJoin)):
                        view = kind(resolution, "list", host.tables, host.profile, host.membership_budget,
                                    host.parameter_budget, owner="ben")
                        if isinstance(view, GrantsJoin):
                            view.principal = f"b{n}"
                        ms, found, summary = await measure(session, counter, view, wanted)
                        reference = found if reference is None else reference
                        print(f"| {ask} | {label} | {ms} | {summary['statements']} | {summary['binds']} | "
                              f"{summary['bind_bytes']} | {len(found)} | {found == reference} |")
            await session.close()
    finally:
        await fs.close()


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg), DEADLINE_SECONDS))
