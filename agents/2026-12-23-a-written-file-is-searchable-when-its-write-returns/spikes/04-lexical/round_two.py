"""Whether the live tree's own two-round ``chunk_ranking`` equals scoring every block of the query's terms.

    uv run python round_two.py

A SQLite mount takes 8,000 real files and one ``rebuild``. Each query runs through the shipped ``chunk_ranking`` at the
shipped depth, then through ``score_blocks`` over every block the shipped ``_all_blocks`` reads. Nothing is replayed.
"""

from __future__ import annotations

import asyncio
import random
from collections import Counter

from common import SCRATCH, corpus, counted, save, split

from vfs.authority import Authority
from vfs.models import Entry
from vfs.models.lexical import ScoreBlock, decode_summary, score_blocks
from vfs.native import extension
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.indexing import current_epoch, live_set
from vfs.storage.backends.database.lexical import _all_blocks, chunk_ranking, lexical_stats
from vfs.storage.backends.database.search import FUSION_K


def explained(terms, present, stats, held, got, right) -> dict[str, object]:
    """The best chunk the shipped rounds mis-score, with each term's block that holds it and what the rounds knew."""
    scores = dict(got)
    chunk, score = next((i, s) for i, s in right if round(scores.get(i, 0.0), 9) != round(s, 9))
    blocks = {}
    for (_epoch, term), rows in held.items():
        maxima = decode_summary(stats.terms[term].blocks).max_weights
        for b in rows:
            if chunk in extension().candidate_ids([[bytes(b.doc_ids)]], None, 128)[0]:
                blocks[term] = {"block_no": b.block_no, "block_max": round(maxima[b.block_no], 4)}
    return {
        "terms": terms,
        "term_df": {t: stats.terms[t].df for t in present},
        "term_max": {t: round(stats.terms[t].max_weight, 4) for t in present},
        "chunk": chunk,
        "true_score": round(score, 6),
        "true_rank": [i for i, _ in right].index(chunk) + 1,
        "score_from_two_rounds": scores.get(chunk) and round(scores[chunk], 6),
        "score_at_1000": round(right[-1][1], 6),
        "blocks_holding_it": blocks,
    }


async def main() -> None:
    target = SCRATCH / "round_two.db"
    target.unlink(missing_ok=True)
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{target}")
    files = corpus(8_000)
    for at in range(0, len(files), 2_000):
        entries = [Entry(path=Path(f"/c/{at + i}.txt"), content=f.body) for i, f in enumerate(files[at : at + 2_000])]
        result = await storage.write(entries=entries, parents=True, authority=Authority.system())
        assert result.success, result.errors
    assert (await storage.rebuild()).success
    rng = random.Random(4)
    texts = [t for pieces in split(files[:2_000]) for t in pieces]
    df = Counter(t for text in texts for t in counted(text).tfs)
    common = [t for t, _n in df.most_common(300)]
    groups = {"phrase of 2 to 4 words": [], "3 common words": [rng.sample(common, 3) for _ in range(100)]}
    while len(groups["phrase of 2 to 4 words"]) < 200:
        words = [t for t in counted(rng.choice(texts)).tfs if len(t) > 2]
        if len(words) > 6:
            at = rng.randrange(len(words) - 4)
            groups["phrase of 2 to 4 words"].append(words[at : at + rng.choice((2, 3, 4))])
    host, out = storage._host, {}
    async with host.session_factory() as session:
        live = await live_set(session, host.tables, await current_epoch(session, host.tables))
        for name, queries in groups.items():
            cell = Counter(queries=len(queries))
            for terms in queries:
                stats = await lexical_stats(session, host.tables, host.profile, live, terms, 30_000)
                present = [t for t in terms if t in stats.terms]
                got = await chunk_ranking(
                    session, host.tables, live, stats, present, FUSION_K, None, host.profile, 30_000
                )
                held = await _all_blocks(session, host.tables, host.profile, live, present, 30_000)
                at = {t: i for i, t in enumerate(present)}
                blocks = [
                    ScoreBlock(at[t], 1e9, bytes(b.doc_ids), bytes(b.tfs), bytes(b.dls))
                    for (_e, t), rows in held.items()
                    for b in rows
                ]
                right = score_blocks(blocks, [stats.terms[t].idf for t in present], stats.avg_dl, FUSION_K)
                key = lambda ranked: [(i, round(s, 9)) for i, s in ranked]  # noqa: E731
                a, b = key(got), key(right)
                cell["overflowing_terms_2_or_more"] += sum(stats.terms[t].df > 1_024 for t in present) > 1
                cell["any_of_1000_differs"] += a != b
                cell["top_10_differs"] += a[:10] != b[:10]
                cell["top_10_set_differs"] += {i for i, _ in a[:10]} != {i for i, _ in b[:10]}
                cell["top_1_differs"] += a[:1] != b[:1]
                cell["chunks_missing_from_1000"] += len({i for i, _ in b} - {i for i, _ in a})
                if a[:10] != b[:10] and "example" not in out:
                    out["example"] = explained(terms, present, stats, held, got, right)
            out[name] = dict(cell)
            print(name, out[name], flush=True)
    await storage.close()
    save("round_two.json", out)


asyncio.run(main())
