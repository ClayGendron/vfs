"""The rule of part 7 patched into `search.py` in memory, for the probes beside this file. No file of the tree changes.

`install()` rewrites the source of `search_rows`, `_entries_for_chunks` and `_vector_leg` and answers a `Counts`.
Part 6's value is stood in for by `SCOPE`: the folders or listed files of the next call, set by the probe.
"""

from __future__ import annotations

import inspect
from typing import Any

from sqlalchemy import and_, or_, select

from vfs.storage.backends.database import search as sm
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.rights import RIGHTS_FIELDS

FLOOR, SHARE = 10_000, 10_000


class Scope:
    folders: list[str] = []
    files: list[str] = []


class Counts:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.ranks, self.chunk_ids, self.depths, self.windows, self.rung, self.blocks = 0, 0, [], [], None, 0


COUNTS = Counts()


def tested(entry: Any) -> Any:
    """Part 6's tested spelling: a filter no path index serves."""
    text = entry.c.path + ""
    return or_(*(and_(text >= f"{f}/", text < f"{f}0") for f in Scope.folders))


async def scope_ids(session: Any, tables: Any, profile: Any, budget: int, ceiling: int, view: Any) -> list[int] | None:
    entry = tables.entry
    if Scope.files and not Scope.folders:
        rows: list[Any] = []
        for page in chunked(Scope.files, budget):
            stmt = select(entry.c.id, entry.c.path, *(entry.c[f] for f in sorted(RIGHTS_FIELDS)))
            rows += (await session.execute(stmt.where(membership(entry.c.path, page, profile)))).mappings().all()
        return sorted(m["id"] for m in rows if view is None or view.holds(m, view.need))
    if not Scope.folders:
        return None
    ranged = or_(*(and_(entry.c.path >= f"{f}/", entry.c.path < f"{f}0") for f in Scope.folders))
    stmt = select(entry.c.id).where(ranged, entry.c.deleted_at.is_(None)).order_by(entry.c.path).limit(ceiling + 1)
    ids = sorted((await session.execute(stmt)).scalars())
    if len(ids) <= ceiling:
        if view is None:
            return ids
        kept: list[int] = []
        for page in chunked(ids, budget):
            stmt = select(entry.c.id, entry.c.path, *(entry.c[f] for f in sorted(RIGHTS_FIELDS)))
            rows = (await session.execute(stmt.where(membership(entry.c.id, page, profile)))).mappings()
            kept += [m["id"] for m in rows if view.holds(m, view.need)]
        return sorted(kept)
    if view is None:
        return None
    visible = view.entries()
    if visible is None:
        return None
    joined = pinned_join(visible, entry, entry.c.entry_id == visible.c.entry_id, profile)
    stmt = select(entry.c.id).select_from(joined).where(tested(entry), entry.c.deleted_at.is_(None)).limit(ceiling + 1)
    ids = sorted((await session.execute(stmt)).scalars())
    return ids if len(ids) <= ceiling else None


def _swap(source: str, old: str, new: str) -> str:
    assert source.count(old) == 1, (source.count(old), old)
    return source.replace(old, new)


def install() -> Counts:
    rows = inspect.getsource(sm.search_rows)
    head, rest = rows.split("    if epoch is not None and present:\n", 1)
    _loop, tail = rest.split("    vector_hits: dict[EntryId, _Hit] = {}\n", 1)
    allow_at = head.index("    if (epoch is not None and present) or vector is not None:\n")
    head = head[:allow_at] + (
        "    _ceiling = max(_rule.FLOOR, stats.n_docs // _rule.SHARE)\n"
        "    allow = await _rule.scope_ids(session, tables, profile, membership_budget, _ceiling, view)\n"
        "    _rule.COUNTS.rung = 'wide' if allow is None else 'narrow'\n"
        "    if _rule.Scope.folders:\n"
        "        _term = _rule.tested(entry)\n"
        "        gated = gated._replace(pushdown=pushdown._replace(terms=(*pushdown.terms, _term), binds=pushdown.binds + 4))\n"
        "    deepening = Deadline.after(wall_seconds * 0.5)\n"
        "    wanted_entries = limit if allow is None else min(limit, len(allow))\n"
    )
    loop = '''    if epoch is not None and present:
        candidates = None
        if allow is not None:
            candidates = await chunk_ids_for(session, tables, live, allow, profile, membership_budget)
            _rule.COUNTS.chunk_ids = len(candidates)
        if lexicon is not None:
            candidates = lexicon.visible if candidates is None else sorted(set(candidates) & set(lexicon.visible))
        seen, depth = 0, FUSION_K
        while candidates is None or candidates:
            if lexicon is not None:
                ranking = score_blocks(lexicon.blocks, lexicon.idfs, stats.avg_dl, depth, candidates=candidates)
            else:
                ranking = await chunk_ranking(
                    session, tables, live, stats, present, depth, candidates, profile, membership_budget
                )
            _rule.COUNTS.depths.append(depth)
            _rule.COUNTS.ranks += len(ranking) - seen
            more, more_rows, completed = await _entries_for_chunks(
                session, tables, live, ranking[seen:], fetched, gated, profile, membership_budget, executor, deadline, view
            )
            for entry_id, hit in more.items():
                hits.setdefault(entry_id, _Hit(hit.score, [])).chunks.extend(hit.chunks)
                rows.setdefault(entry_id, more_rows[entry_id])
            if not completed:
                _record_wall(truncations)
                break
            if len(hits) >= wanted_entries or len(ranking) < depth:
                break
            if deepening.expired():
                _record_wall(truncations)
                break
            seen, depth = depth, depth * PROBE_DEEPEN

'''
    rows = head + loop + "    vector_hits: dict[EntryId, _Hit] = {}\n" + tail
    leg = inspect.getsource(sm._vector_leg)
    leg = _swap(leg, "narrow = allow is not None and len(allow) <= SCOPE_ID_BUDGET", "narrow = allow is not None")
    start = leg.index("    if narrow:\n")
    end = leg.index("    hits: dict[EntryId, _Hit] = {}\n")
    leg = leg[:start] + '''    if narrow:
        per_chunk = max(1, membership_budget - scope.pushdown.binds - kinds.binds)
        statements = [base.where(membership(entry.c.id, ids, profile)) for ids in chunked(list(allow), per_chunk)]
    wanted_entries = limit if allow is None else min(limit, len(allow))
    window = depth
    while statements:
        _rule.COUNTS.windows.append((window, len(statements)))
        lists = [
            list((await session.execute(window_of(statement, window=window, approximate=walked))).mappings().all())
            for statement in statements
        ]
        ranked = _nearest([mapping for found in lists for mapping in found], window)
        verdicts, completed = await scope.judge(executor, ranked, deadline)
        finished = finished and completed
        admitted = {mapping["entry_id"] for mapping in ranked if passes(mapping)}
        if not completed or len(admitted) >= wanted_entries or all(len(found) < window for found in lists):
            break
        window *= PROBE_DEEPEN
''' + leg[end:]
    import the_rule_in_memory as rule

    vars(sm)["_rule"] = rule
    for source in (rows, leg):
        exec(compile("from __future__ import annotations\n" + source, "<part 7>", "exec"), vars(sm))
    from vfs.storage.backends.database import backend

    backend.search_rows = sm.search_rows
    return COUNTS
