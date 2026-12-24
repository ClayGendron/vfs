"""Where a file ranks while its vectors are pending, under six rules for the entry the vector leg cannot score.

    uv run python s2_fusion_rules.py golden            # 200 judged documents, 40 queries, each document pending once
    uv run python s2_fusion_rules.py corpus [files]    # an upload into a larger corpus, asked for four ways

The answers are the tree's own: the real search runs, both legs' hits are taken as they reach ``_fuse``, and each rule is applied
to those hits. ``settled`` is the same search again after the pending chunks were embedded.
"""

from __future__ import annotations

import asyncio
import math
import random
import re
import statistics
import sys

import kit
from corpus import document

from vfs import AsyncVirtualFileSystem, Entry
from vfs.embedding import HashEmbeddingProvider
from vfs.paths import Path
from vfs.storage.backends.database import search
from vfs.storage.ranking import SCORE_DECIMALS, min_max, unit_cosine

GOLD = kit.HERE.parents[3] / "tests/fixtures/ranking/vfs_native"
SEEN: list = []
_fuse = search._fuse


def seen_fuse(ranker, lexical, vector):
    SEEN[:] = [{e: h.score for e, h in lexical.items()}, {e: h.score for e, h in vector.items()}]
    return _fuse(ranker, lexical, vector)


search._fuse = seen_fuse


def ranked(lexical: dict, cosines: dict, pending: set, rule: str) -> list:
    """Entries best first under *rule*; a tie goes to the smaller id, as the real order breaks it by path."""
    lex, vec = min_max(lexical), {e: unit_cosine(s) for e, s in cosines.items()}
    scores = {e: 0.5 * lex.get(e, 0.0) + 0.5 * vec.get(e, 0.0) for e in {*lex, *vec}} if vec else dict(lex)
    held = [e for e in pending if e in lex and e not in vec] if vec else []
    if rule.endswith("floor for every absent") and vec:  # an entry outside the vector window is no worse than the window's last
        low = min(vec.values())
        scores |= {e: 0.5 * lex[e] + 0.5 * low for e in lex if e not in vec}
        held = []
    both = sorted((lex[e], vec[e]) for e in lex if e in vec)
    for e in held:
        if rule in ("zero (today)", "settled"):
            continue
        if rule == "lexical alone":
            guess = lex[e]
        elif rule == "leg floor":
            guess = min(vec.values())
        elif rule == "leg median":
            guess = statistics.median(vec.values())
        elif rule == "like its lexical peers":  # the mean cosine of the five scored entries nearest in lexical score
            near = sorted(both, key=lambda pair: abs(pair[0] - lex[e]))[:5]
            guess = statistics.fmean(v for _, v in near) if near else statistics.median(vec.values())
        elif rule == "same quantile":  # the cosine that stands where its lexical score stands, among the scored
            order = sorted(vec.values())
            below = sum(1 for other, _ in both if other < lex[e])
            guess = order[min(len(order) - 1, round(below / max(1, len(both)) * (len(order) - 1)))]
        scores[e] = 0.5 * lex[e] + 0.5 * guess
    return sorted(scores, key=lambda e: (-round(scores[e], SCORE_DECIMALS), e))


RULES = ("zero (today)", "lexical alone", "leg floor", "leg median", "like its lexical peers", "same quantile", "floor for every absent")
SETTLED = ("settled", "settled, floor for every absent")


async def ids_by_path(storage) -> dict[str, str]:
    entry = storage._host.tables.entry
    async with storage.engine.connect() as conn:
        rows = await conn.execute(kit.select(entry.c.path, entry.c.entry_id).where(entry.c.kind == "file"))
        return {str(row.path): row.entry_id for row in rows}


async def built(standing: list[Entry], pending: list[Entry]):
    storage = await kit.storage_on("sqlite", embedder=HashEmbeddingProvider(dimension=256), search_wall_seconds=60)
    fs = AsyncVirtualFileSystem(storage=storage)
    storage.indexing = False
    for at in range(0, len(standing), 1_000):
        assert (await fs.write(standing[at : at + 1_000], parents=True)).success
    assert (await storage.rebuild()).success
    storage.indexing = True
    for entry in pending:
        assert (await fs.write([entry], parents=True)).success
    return storage, fs


async def hits_of(fs, query: str):
    SEEN.clear()
    answer = await fs.search(query, limit=10)
    assert answer.success, answer.errors
    assert not any("wall" in str(e.message) for e in answer.errors), answer.errors
    return tuple(SEEN) if SEEN else ({}, {})


def ndcg(order: list, grades: dict, k: int = 10) -> float:
    gain = sum((2 ** grades.get(e, 0) - 1) / math.log2(i + 2) for i, e in enumerate(order[:k]))
    best = sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(sorted(grades.values(), reverse=True)[:k]))
    return gain / best if best else 0.0


def summary(ranks: list[int | None]) -> dict:
    out = [r or 10_000 for r in ranks]
    return {
        "n": len(out), "first": round(sum(r == 1 for r in out) / len(out), 3), "top 10": round(sum(r <= 10 for r in out) / len(out), 3),
        "median rank": statistics.median(out), "worst rank": max(out),
    }  # fmt: skip


async def golden() -> dict:
    files = sorted((GOLD / "corpus").rglob("*.md"))
    names = ["/" + str(f.relative_to(GOLD / "corpus")) for f in files]
    entries = [Entry(path=Path(n), content=f.read_text()) for n, f in zip(names, files, strict=True)]
    queries = [line.split("\t")[:2] for line in (GOLD / "queries.tsv").read_text().splitlines()[1:]]
    grades: dict[str, dict[str, int]] = {}
    for line in (GOLD / "qrels.txt").read_text().splitlines():
        qid, _, doc, grade = line.split()
        grades.setdefault(qid, {})["/" + doc] = int(grade)
    order = list(range(len(entries)))
    random.Random(11).shuffle(order)
    folds = [set(order[k::8]) for k in range(8)]
    quality: dict[str, list[float]] = {}
    pended: dict[str, list] = {}
    others: dict[str, list] = {}
    for fold in folds:
        storage, fs = await built([e for i, e in enumerate(entries) if i not in fold], [entries[i] for i in sorted(fold)])
        ids = await ids_by_path(storage)
        pending = {ids[names[i]] for i in fold}
        before = {qid: await hits_of(fs, q) for qid, q in queries}
        done = await kit.settle(storage, sorted(pending), timeout=60)
        assert done.failure is None and done.landed == done.asked
        after = {qid: await hits_of(fs, q) for qid, q in queries}
        for qid, _ in queries:
            graded = {ids[p]: g for p, g in grades[qid].items()}
            for rule in (*RULES, *SETTLED):
                lex, cos = after[qid] if rule in SETTLED else before[qid]
                listed = ranked(lex, cos, pending, rule)
                quality.setdefault(rule, []).append(ndcg(listed, graded))
                place = {e: i + 1 for i, e in enumerate(listed)}
                for e, g in graded.items():
                    if g == 3:
                        (pended if e in pending else others).setdefault(rule, []).append(place.get(e))
        await fs.close()
    return {
        "documents": len(entries), "queries": len(queries), "pending at once": 25,
        "ndcg@10": {rule: round(statistics.fmean(v), 4) for rule, v in quality.items()},
        "the best document, pending": {rule: summary(v) for rule, v in pended.items()},
        "the best document, not pending": {rule: summary(v) for rule, v in others.items()},
    }  # fmt: skip


def questions(text: str, word: str, rng: random.Random) -> dict[str, str]:
    lines = [line for line in text.splitlines()[1:] if line.strip()]
    at = rng.randrange(max(1, len(lines) - 11))
    passage = "\n".join(lines[at : at + 11])[:1200]
    words = sorted({w.lower() for w in re.findall(r"[A-Za-z]{5,12}", passage)})
    return {
        "its own word": word, "eleven of its lines": passage,
        "one of its lines": max(lines[at : at + 11], key=len)[:200], "five of its words": " ".join(rng.sample(words, min(5, len(words)))),
    }  # fmt: skip


async def corpus(count: int) -> dict:
    standing = [Entry(path=Path(p), content=t) for p, t in (document(i, 0) for i in range(count))]
    made = [document(i, 9) for i in range(400)]
    uploads = [(p, t) for p, t in made if len(t) > 1_500][:60]
    storage, fs = await built(standing, [Entry(path=Path(p), content=t) for p, t in uploads])
    ids = await ids_by_path(storage)
    pending = {ids[p] for p, _ in uploads}
    rng = random.Random(3)
    standing_asked = [(str(e.path), e.content) for e in standing[100:400] if len(e.content) > 1_500][:60]
    asked = [
        (kind, who, ids[p], q)
        for who, group in (("upload", uploads), ("standing", standing_asked))
        for p, t in group
        for kind, q in questions(t, re.search(r"zq[a-z]{10}", t)[0], rng).items()
        if len(re.findall(r"\w{3}", q)) and p in ids
    ]
    before = [await hits_of(fs, q) for *_, q in asked]
    done = await kit.settle(storage, sorted(pending), timeout=60)
    assert done.failure is None and done.landed == done.asked, done
    after = [await hits_of(fs, q) for *_, q in asked]
    out: dict = {"files": count, "uploads": len(uploads), "settle": done._asdict(), "ranks": {}}
    for rule in (*RULES, *SETTLED):
        cells: dict[str, list] = {}
        for (kind, who, target, _), first, second in zip(asked, before, after, strict=True):
            lex, cos = second if rule in SETTLED else first
            listed = ranked(lex, cos, pending, rule)
            cells.setdefault(f"{who} | {kind}", []).append(listed.index(target) + 1 if target in listed else None)
        out["ranks"][rule] = {k: summary(v) for k, v in cells.items()}
    await fs.close()
    return out


async def main() -> None:
    which = sys.argv[1]
    out = await golden() if which == "golden" else await corpus(int(sys.argv[2]) if len(sys.argv) > 2 else 5_000)
    kit.save(f"s2_{which}", out)
    print(kit.json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
