"""The rule of part 7 as amended after its review, patched into `search.py` in memory. No file of the tree changes.

It changes four things of `../the_rule_in_memory.py`: the readable ids of a scope, the one end of an exact read, the
second deadline read between the statements of a deeper probe, and what a stopped probe keeps. `Planted` stands in for
the second deadline: it passes after a set number of readings, so no clock is read. Part 6's value is stood in for by
`Scope`: folders, and joins of a folder with the names of folders beneath it.
"""

from __future__ import annotations

import inspect
from typing import Any

from sqlalchemy import and_, func, or_, select

from vfs.storage.backends.database import search as sm
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.rights import RIGHTS_FIELDS

FLOOR, SHARE = 10_000, 10_000


class Scope:
    folders: list[str] = []
    joins: list[tuple[str, tuple[str, ...]]] = []


class Counts:
    def reset(self) -> None:
        self.rung, self.depths, self.windows, self.resolved, self.ids = "", [], [], [], 0


COUNTS = Counts()
COUNTS.reset()


class Planted:
    """A second deadline that passes after *left* readings; `None` never passes."""

    left: int | None = None

    def expired(self) -> bool:
        if Planted.left is None:
            return False
        Planted.left -= 1
        return Planted.left < 0


def inside(column: Any, folder: str) -> Any:
    return and_(column >= f"{folder}/", column < f"{folder}0")


async def scope_ids(session: Any, tables: Any, profile: Any, budget: int, ceiling: int, view: Any) -> list[int] | None:
    COUNTS.ids = 0

    async def sent(stmt: Any) -> list[Any]:
        COUNTS.ids += 1
        return list((await session.execute(stmt)).mappings())

    entry, live = tables.entry, tables.entry.c.deleted_at.is_(None)
    if not Scope.folders and not Scope.joins:
        return None
    if not Scope.joins:
        held: list[int] = []
        for some in chunked(Scope.folders, 200):
            ranged = or_(*(inside(entry.c.path, f) for f in some))
            stmt = select(entry.c.id).where(ranged, live).order_by(entry.c.path).limit(ceiling + 1)
            held += [m["id"] for m in await sent(stmt)]
            if len(held) > ceiling:
                break
        if view is None:
            return sorted(held) if len(held) <= ceiling else None
        if len(held) <= ceiling:
            kept: list[int] = []
            for page in chunked(sorted(held), budget):
                stmt = select(entry.c.id, entry.c.path, *(entry.c[f] for f in sorted(RIGHTS_FIELDS)))
                rows = await sent(stmt.where(membership(entry.c.id, page, profile)))
                kept += [m["id"] for m in rows if view.holds(m, view.need)]
            return sorted(kept)
    assert view is not None, "the joins are run here for a partial caller alone"
    found: set[int] = set()
    visible, predicate = view.entries(), view.row_predicate()
    source = entry if visible is None else pinned_join(visible, entry, entry.c.entry_id == visible.c.entry_id, profile)
    rights = [predicate[0]] if visible is None else []
    for some in chunked(Scope.folders, 200):
        tested = or_(*(inside(entry.c.path + "", f) for f in some))
        stmt = select(entry.c.id).select_from(source).where(tested, live, *rights).limit(ceiling + 1)
        found.update(m["id"] for m in await sent(stmt))
        if len(found) > ceiling:
            return None
    segments = tables.segments
    for folder, terms in Scope.joins:
        priced = select(segments.c.segment, func.count().label("n")).where(segments.c.segment.in_(terms))
        counts = dict.fromkeys(terms, 0) | {m["segment"]: m["n"] for m in await sent(priced.group_by(segments.c.segment))}
        ranked = sorted(terms, key=lambda t: counts[t])
        anchor = segments.alias()
        joined = anchor.join(entry, anchor.c.entry_id == entry.c.entry_id)
        where = [anchor.c.segment == ranked[0], inside(entry.c.path, folder), live, predicate[0]]
        for term in ranked[1:4]:
            other = segments.alias()
            joined = joined.join(other, other.c.entry_id == anchor.c.entry_id)
            where.append(other.c.segment == term)
        where += [(entry.c.path + "").contains(f"/{term}/", autoescape=True) for term in ranked[4:]]
        stmt = select(entry.c.id).select_from(joined).where(*where).limit(ceiling + 1)
        found.update(m["id"] for m in await sent(stmt))
        if len(found) > ceiling:
            return None
    return sorted(found)


HEAD = '''    _ceiling = max(_rule.FLOOR, stats.n_docs // _rule.SHARE)
    allow = await _rule.scope_ids(session, tables, profile, membership_budget, _ceiling, view)
    _rule.COUNTS.rung = "wide" if allow is None else "exact"
    if 0 < len(_rule.Scope.folders) <= 200:
        _term = or_(*(_rule.inside(entry.c.path + "", f) for f in _rule.Scope.folders))
        gated = gated._replace(pushdown=pushdown._replace(terms=(*pushdown.terms, _term), binds=pushdown.binds + 400))
    deepening = _rule.Planted()
    wanted_entries = limit if allow is None else min(limit, len(allow))
'''
LOOP = '''    if epoch is not None and present:
        candidates = None
        if allow is not None:
            candidates = await chunk_ids_for(session, tables, live, allow, profile, membership_budget)
        if lexicon is not None:
            candidates = lexicon.visible if candidates is None else sorted(set(candidates) & set(lexicon.visible))
        seen, depth = 0, FUSION_K
        while candidates is None or candidates:
            if seen and deepening.expired():
                _record_wall(truncations)
                break
            if lexicon is not None:
                ranking = score_blocks(lexicon.blocks, lexicon.idfs, stats.avg_dl, depth, candidates=candidates)
            else:
                ranking = await chunk_ranking(
                    session, tables, live, stats, present, depth, candidates, profile, membership_budget
                )
            _rule.COUNTS.depths.append(depth)
            more, more_rows, completed = await _entries_for_chunks(
                session, tables, live, ranking[seen:], fetched, gated, profile, membership_budget, executor, deadline,
                view, deepening if seen else None,
            )
            for entry_id, hit in more.items():
                hits.setdefault(entry_id, _Hit(hit.score, [])).chunks.extend(hit.chunks)
                rows.setdefault(entry_id, more_rows[entry_id])
            if not completed:
                _record_wall(truncations)
                break
            if len(hits) >= wanted_entries or len(ranking) < depth:
                break
            seen, depth = depth, depth * PROBE_DEEPEN

'''
LEG = '''    if narrow:
        per_chunk = _rule.PER_IDS or max(1, membership_budget - scope.pushdown.binds - kinds.binds)
        statements = [base.where(membership(entry.c.id, ids, profile)) for ids in chunked(list(allow), per_chunk)]
    wanted_entries = limit if allow is None else min(limit, len(allow))
    window, deepening = depth, _rule.Planted()
    while statements and any(vector.query):
        found, stopped = [], False
        for statement in statements:
            if window > depth and deepening.expired():
                stopped = True
                break
            found += (await session.execute(window_of(statement, window=window, approximate=walked))).mappings().all()
        _rule.COUNTS.windows.append((window, len(found)))
        if stopped and not found:
            finished = False
            break
        ranked = _nearest([*ranked, *found], window)
        verdicts, completed = await scope.judge(executor, ranked, deadline)
        finished = finished and completed and not stopped
        admitted = {mapping["entry_id"] for mapping in ranked if passes(mapping)}
        if stopped or not completed or len(admitted) >= wanted_entries or len(ranked) < window:
            break
        window *= PROBE_DEEPEN
'''


def _swap(source: str, old: str, new: str) -> str:
    assert source.count(old) == 1, (source.count(old), old)
    return source.replace(old, new)


def install(rule: Any) -> Counts:
    rows = inspect.getsource(sm.search_rows)
    head, rest = rows.split("    if epoch is not None and present:\n", 1)
    _loop, tail = rest.split("    vector_hits: dict[EntryId, _Hit] = {}\n", 1)
    head = head[: head.index("    if (epoch is not None and present) or vector is not None:\n")] + HEAD
    rows = head + LOOP + "    vector_hits: dict[EntryId, _Hit] = {}\n" + tail
    leg = _swap(
        inspect.getsource(sm._vector_leg), "narrow = allow is not None and len(allow) <= SCOPE_ID_BUDGET", "narrow = allow is not None"
    )
    leg = leg[: leg.index("    if narrow:\n")] + LEG + leg[leg.index("    hits: dict[EntryId, _Hit] = {}\n") :]
    owners = inspect.getsource(sm._entries_for_chunks)
    owners = _swap(owners, "    view: Visibility | None = None,\n)", "    view: Visibility | None = None,\n    stop=None,\n)")
    owners = _swap(owners, "membership_budget - scope.pushdown.binds - kinds.binds)\n", "membership_budget - scope.pushdown.binds - kinds.binds)\n    cut = False\n    per_chunk = _rule.PER_CHUNK or per_chunk\n")
    owners = _swap(owners, "per_chunk):\n        stmt = (", "per_chunk):\n        if stop is not None and stop.expired():\n            cut = True\n            break\n        _rule.COUNTS.resolved.append((chunk[0], len(chunk)))\n        stmt = (")
    owners = _swap(owners, "in hits}, completed\n", "in hits}, completed and not cut\n")
    vars(sm)["_rule"], vars(sm)["or_"] = rule, or_
    for source in (owners, rows, leg):
        exec(compile("from __future__ import annotations\n" + source, "<part 7 amended>", "exec"), vars(sm))
    from vfs.storage.backends.database import backend

    backend.search_rows = sm.search_rows
    return COUNTS


PER_CHUNK: int | None = None
PER_IDS: int | None = None
