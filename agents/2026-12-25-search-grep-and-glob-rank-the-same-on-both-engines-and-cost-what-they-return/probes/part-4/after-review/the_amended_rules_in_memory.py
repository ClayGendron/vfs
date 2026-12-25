"""Decisions 9, 10, 12 and 16 put into the product in memory, by editing the source text of its functions.

The other probes of round one import it. It is also a pytest plugin: `-p the_amended_rules_in_memory` with this
folder on PYTHONPATH runs an existing test under the amended rules. Nothing on disk is changed.
"""

from __future__ import annotations

import inspect

from sqlalchemy import literal_column

from vfs.storage.backends.database import backend
from vfs.storage.backends.database import lexical as lex
from vfs.storage.backends.database import search as search_module

NAMES = ("_visible_corpus", "_visible_chunks", "chunk_ids_for", "visible_lexicon", "chunk_ranking")
SHIPPED = {name: getattr(lex, name) for name in NAMES}
SEARCH = search_module.search_rows


def edited(function, module, *edits):
    source = inspect.getsource(function)
    for old, new in edits:
        assert source.count(old) == 1, (function.__name__, old, source.count(old))
        source = source.replace(old, new)
    exec(source, module.__dict__)


WAITS = "entry.c.encoded, entry.c.indexable"
ENTRY_FIRST = """held = pinned_join(visible, entry, entry.c.entry_id == visible.c.entry_id, profile)
            on_visible = pinned_join(held, docs, docs.c.entry_id == entry.c.entry_id, profile)
"""
FENCED = """on_visible = _docs_of_visible(visible, entry, docs, profile)
            stmt = select(*aggregate).select_from(on_visible).where(membership(docs.c.epoch, epochs, profile))
"""
HELPER = '''

def _docs_of_visible(visible, entry, docs, profile):
    current = and_(entry.c.entry_id == visible.c.entry_id, entry.c.encoded, entry.c.indexable)
    held = pinned_join(visible, entry, current, profile)
    if profile.range_source != "unnest":
        return pinned_join(held, docs, docs.c.entry_id == entry.c.entry_id, profile)
    judged = select(entry.c.entry_id).select_from(held).offset(_FENCE).subquery("judged")
    return pinned_join(judged, docs, docs.c.entry_id == judged.c.entry_id, profile)
'''


def corpus(shape):
    """`_visible_corpus` as drafted before the review, or with the fence of decision 10."""
    lex._FENCE = literal_column("0")
    exec(HELPER, lex.__dict__)
    body = ENTRY_FIRST + "            stmt = select(*aggregate).select_from(on_visible).where(in_live)\n" if shape == "drafted" else FENCED
    edited(
        SHIPPED["_visible_corpus"], lex,
        ("in_live = membership(docs.c.epoch, epochs, profile)", f"in_live = and_(membership(docs.c.epoch, epochs, profile), {WAITS})"),
        (
            "on_visible = pinned_join(visible, docs, docs.c.entry_id == visible.c.entry_id, profile)\n"
            "            stmt = select(*aggregate).select_from(on_visible).where(in_live)\n",
            body,
        ),
    )


def bounds():
    """Decision 12: a partial caller's bound is the idf's own ceiling."""
    edited(
        SHIPPED["visible_lexicon"], lex,
        ("    lift = max(1.0, avg_dl / stats.avg_dl) if stats.avg_dl else 1.0\n", ""),
        ("first.max_weight * term_idf / first.idf * lift", "term_idf * (BM25_K1 + 1.0)"),
        ("            maxima, scale = decode_summary(row.blocks).max_weights, term_idf / row.idf * lift\n", ""),
        ("maxima[b.block_no] * scale", "term_idf * (BM25_K1 + 1.0)"),
    )
    search_module.visible_lexicon = lex.visible_lexicon


ROUND_ONE = '''

def _tail_wanted(blocks, idfs, avg_dl, k, candidates, summaries, slots):
    scored = score_blocks(blocks, idfs, avg_dl, 10**9, candidates=candidates)
    theta = scored[k - 1][1] if len(scored) >= k else 0.0
    score_of = dict(scored)
    ids = sorted(score_of)
    overflowing = [slot for slot in slots if len(summaries[slot].first_ids) > HEAD_BLOCKS]
    selected = select_blocks([summaries[slot] for slot in overflowing], ids, [score_of[i] for i in ids], theta)
    return {s: [no for no in found if no >= HEAD_BLOCKS] for s, found in zip(overflowing, selected, strict=True)}
'''


def rounds():
    """Decision 16: both scorings off the loop, and the wall read before each statement of round two."""
    exec(ROUND_ONE, lex.__dict__)
    source = inspect.getsource(SHIPPED["chunk_ranking"])
    start, end = source.index("    scored = score_blocks("), source.index("    for statement in tail_block_statements(")
    source = source[:start] + "    wanted = await call_offloaded(executor, partial(_tail_wanted, blocks, idfs, stats.avg_dl, k, candidates, summaries, slots))\n    completed = True\n" + source[end:]
    for old, new in (
        ("    membership_budget: int,\n) -> ChunkRanking:", "    membership_budget: int,\n    executor,\n    deadline,\n):"),
        ("        blocks += as_blocks((await session.execute(statement)).all())\n", "        if deadline.expired():\n            completed = False\n            break\n        blocks += as_blocks((await session.execute(statement)).all())\n"),
        ("    return score_blocks(blocks, idfs, stats.avg_dl, k, candidates=candidates)", "    return await call_offloaded(executor, partial(score_blocks, blocks, idfs, stats.avg_dl, k, candidates=candidates)), completed"),
    ):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    exec(source, lex.__dict__)
    search_module.chunk_ranking = lex.chunk_ranking
    edited(
        SEARCH, search_module,
        ("ranking = score_blocks(lexicon.blocks, lexicon.idfs, stats.avg_dl, depth, candidates=candidates)", "ranking = await call_offloaded(executor, partial(score_blocks, lexicon.blocks, lexicon.idfs, stats.avg_dl, depth, candidates=candidates))"),
        ("ranking = await chunk_ranking(", "ranking, whole = await chunk_ranking("),
        ("                        membership_budget,\n                    )\n", "                        membership_budget,\n                        executor,\n                        deadline,\n                    )\n                    if not whole:\n                        _record_wall(truncations)\n"),
    )


def flags():
    """Decision 9 in the two joins that `corpus` does not edit."""
    edited(SHIPPED["_visible_chunks"], lex, ("membership(docs.c.chunk_id, chunk, profile))", f"membership(docs.c.chunk_id, chunk, profile), {WAITS})"))
    edited(SHIPPED["chunk_ids_for"], lex, ("membership(entry.c.id, chunk, profile))", f"membership(entry.c.id, chunk, profile), {WAITS})"))
    search_module.chunk_ids_for = lex.chunk_ids_for


def amended():
    corpus("fenced")
    flags()
    bounds()
    rounds()
    backend.search_rows = search_module.search_rows


def shipped():
    lex.__dict__.update(SHIPPED)
    for name in ("visible_lexicon", "chunk_ids_for", "chunk_ranking"):
        setattr(search_module, name, SHIPPED[name])
    search_module.search_rows = backend.search_rows = SEARCH


def pytest_configure(config):
    """As a plugin: before any test module is collected, so a name imported from a module is the amended one."""
    amended()
