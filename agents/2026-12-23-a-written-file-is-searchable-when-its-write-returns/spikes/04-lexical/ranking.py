"""How each statistics rule ranks beside a full rebuild, scored by vfs's own builder and scorer.

    uv run python ranking.py          the main run
    uv run python ranking.py small    a base of 1,000 files, new files at 1, 5 and 20 times it (a young mount)

A base of 20,000 real files is built once. Fresh files then arrive (1, 5, 12 and 25% of the base): all new, all
rewrites of base files, or half and half. The truth is one full build of the final corpus, chunk ids kept. A rewrite
swaps a fifth of a file's lines for lines of an unseen file, or (one in four) takes the unseen file's body whole.
Every fresh file also gains one coined word every twentieth line: a term common in the fresh tier that the base lacks.

The rules, each scoring live chunks only:

- ``overlay``  today: a fresh file is one document of its whole body, under the base's idf and mean length.
- ``base``     fresh chunks under the base's idf and mean length; a term the base lacks takes its idf from the fresh.
- ``maxidf``   as ``base``, but a term the base lacks is weighed at df 0.
- ``summed``   df and N summed over base and fresh, superseded chunks still counted; the base's mean length.
- ``live_n``   as ``summed``, but N and the mean length count live chunks only; df still counts superseded chunks.
- ``exact``    df, N and mean length over live chunks alone: the truth reached from two tiers.
"""

from __future__ import annotations

import random
import sys
from collections import Counter, defaultdict

from common import Doc, File, corpus, counted, rewritten, save, split

from vfs.models.lexical import ScoreBlock, encode_block, idf, score_blocks

SMALL = sys.argv[1:] == ["small"]
BASE = 1_000 if SMALL else 20_000
SHARES = (1.0, 5.0, 20.0) if SMALL else (0.01, 0.05, 0.12, 0.25)
MODES = ("new",) if SMALL else ("new", "rewrite", "mix")
RULES = ("overlay", "base", "maxidf", "summed", "live_n", "exact")
CEILING = 1e9
K = 1_000
COINED = "quonsetry"


class Tier:
    """Postings of one set of documents: term to (id, tf, dl) in id order, with the totals beside."""

    def __init__(self, held: dict[int, Doc], wanted: set[str]) -> None:
        self.n, self.total = len(held), sum(d.dl for d in held.values())
        self.postings: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
        for doc_id in sorted(held):
            d = held[doc_id]
            for term in d.tfs.keys() & wanted:
                self.postings[term].append((doc_id, d.tfs[term], d.dl))

        self.cache: dict[tuple[str, bool], tuple[int, list[tuple[bytes, bytes, bytes]]]] = {}

    def held(self, term: str, without: set[int]) -> tuple[int, list[tuple[bytes, bytes, bytes]]]:
        """The term's count and encoded blocks outside *without* (one such set a tier), made once."""
        key = (term, bool(without))
        if key not in self.cache:
            kept = [p for p in self.postings.get(term, ()) if p[0] not in without]
            pages = [kept[at : at + 128] for at in range(0, len(kept), 128)]
            self.cache[key] = len(kept), [encode_block(*zip(*page, strict=True)) for page in pages]
        return self.cache[key]

    def df(self, term: str, without: set[int] = frozenset()) -> int:
        return self.held(term, without)[0]

    def blocks(self, terms: list[str], without: set[int]) -> list[ScoreBlock]:
        return [ScoreBlock(i, CEILING, *blobs) for i, t in enumerate(terms) for blobs in self.held(t, without)[1]]


def entries(ranked: list[tuple[int, float]], owner: dict[int, str]) -> list[str]:
    """MaxP to entries, min-max scaled and rounded, best first then by path, as the verb orders them."""
    best: dict[str, float] = {}
    for doc_id, score in ranked:
        best.setdefault(owner[doc_id], score)
    if not best:
        return []
    low, high = min(best.values()), max(best.values())
    span = high - low or 1.0
    return sorted(best, key=lambda path: (-round((best[path] - low) / span, 9), path))


def rbo(a: list[str], b: list[str], depth: int, p: float = 0.9) -> float:
    """Rank-biased overlap to *depth*, normalised so equal lists score one."""
    seen_a, seen_b, total, norm = set(), set(), 0.0, 0.0
    for d in range(1, depth + 1):
        seen_a.update(a[d - 1 : d])
        seen_b.update(b[d - 1 : d])
        size = max(len(seen_a), len(seen_b), 1)
        total += p ** (d - 1) * len(seen_a & seen_b) / size
        norm += p ** (d - 1)
    return total / norm


def coined(file: File) -> File:
    lines = file.body.splitlines(keepends=True)
    return File(file.path, "".join(f"{COINED} {line}" if n % 20 == 0 else line for n, line in enumerate(lines)))


def sampled(rng: random.Random, sources: list[tuple[str, dict[int, Doc]]], df: Counter, count: int, need=None):
    """Queries of one to four terms from one chunk: some distinctive, some a run of neighbouring words."""
    out = []
    while len(out) < count:
        path, held = rng.choice(sources)
        if not held:
            continue
        d = rng.choice(list(held.values()))
        terms = [t for t in d.tfs if t.isascii() and t.replace("_", "").isalnum() and not t.isdigit() and len(t) > 2]
        if need is not None and not (absent := [t for t in terms if need(t)]):
            continue
        if len(terms) < 8:
            continue
        size = rng.choice((1, 2, 3, 4))
        if rng.random() < 0.5:
            pool = sorted(terms, key=lambda t: (df[t], t))[: size * 4]
            chosen = rng.sample(pool, size)
        else:
            at = rng.randrange(len(terms) - size + 1)
            chosen = terms[at : at + size]
        if need is not None and not any(need(t) for t in chosen):
            chosen[0] = rng.choice(absent)
        out.append((path, list(dict.fromkeys(chosen))))
    return out


def rank(rule: str, terms: list[str], base: Tier, fresh: Tier, whole: Tier, dead: set[int], dead_total: int, owners):
    base_avg = base.total / base.n
    if rule == "overlay":
        idfs = [idf(base.df(t), base.n) if base.postings.get(t) else idf(whole.df(t), base.n + whole.n) for t in terms]
        ranked = score_blocks(base.blocks(terms, dead), idfs, base_avg, K)
        ranked += score_blocks(whole.blocks(terms, set()), idfs, base_avg, 25_000)
        ranked.sort(key=lambda r: -r[1])
        return entries(ranked, owners)
    n, avg = base.n + fresh.n, base_avg
    if rule in ("base", "maxidf"):
        extra = fresh.df if rule == "base" else lambda _t: 0
        idfs = [idf(base.df(t), base.n) if base.postings.get(t) else idf(extra(t), n) for t in terms]
    else:
        gone = dead if rule == "exact" else frozenset()
        dfs = [base.df(t, gone) + fresh.df(t) for t in terms]
        if rule != "summed":
            n -= len(dead)
            avg = (base.total + fresh.total - dead_total) / n
        idfs = [idf(min(df, n), n) for df in dfs]
    ranked = score_blocks([*base.blocks(terms, dead), *fresh.blocks(terms, set())], idfs, avg, K)
    return entries(ranked, owners)


def main() -> None:
    files = corpus()
    texts = split(files)
    base_files, spare = files[:BASE], files[BASE:]
    base_docs: dict[int, Doc] = {}
    base_of: list[dict[int, Doc]] = []
    owner: dict[int, str] = {}
    for file, pieces in zip(base_files, texts[:BASE], strict=True):
        mine = {}
        for piece in pieces:
            doc_id = len(base_docs) + 1
            mine[doc_id] = base_docs[doc_id] = counted(piece)
            owner[doc_id] = file.path
        base_of.append(mine)
    base_df = Counter(t for d in base_docs.values() for t in d.tfs)
    print("base", len(base_docs), "chunks", len(base_df), "terms", flush=True)
    report = []
    for mode in MODES:
        for share in SHARES:
            rng = random.Random(f"{mode}{share}")
            count = int(BASE * share)
            edits = {"new": 0, "rewrite": count, "mix": count // 2}[mode]
            targets = rng.sample(range(BASE), edits)
            fresh_files = [rewritten(base_files[i], rng.choice(spare), rng, whole=0.25) for i in targets]
            fresh_files += rng.sample(spare, count - edits)
            fresh_files = [coined(f) for f in fresh_files]
            edited = set(targets)
            dead = {doc_id for i in targets for doc_id in base_of[i]}
            owners, fresh_docs, fresh_of, whole = dict(owner), {}, [], {}
            next_id = len(base_docs) + 1
            for number, (file, pieces) in enumerate(zip(fresh_files, split(fresh_files), strict=True)):
                mine = {}
                for piece in pieces:
                    mine[next_id] = fresh_docs[next_id] = counted(piece)
                    owners[next_id] = file.path
                    next_id += 1
                fresh_of.append((file.path, mine))
                whole[10_000_000 + number] = counted(file.body)
                owners[10_000_000 + number] = file.path
            live = {k: v for k, v in base_docs.items() if k not in dead} | fresh_docs
            survivors = [
                (f.path, m) for i, (f, m) in enumerate(zip(base_files, base_of, strict=True)) if i not in edited
            ]
            fresh_df = Counter(t for d in fresh_docs.values() for t in d.tfs)
            all_df = base_df + fresh_df
            sets = {
                "source_in_base": sampled(rng, survivors, all_df, 150),
                "source_fresh": sampled(rng, fresh_of, all_df, 150),
                "term_not_in_base": sampled(
                    rng, fresh_of, all_df, 100, need=lambda t: t != COINED and t not in base_df
                ),
            }
            sets["coined_term"] = [(p, [COINED, *terms[:2]]) for p, terms in sampled(rng, fresh_of, all_df, 50)]
            wanted = {t for group in sets.values() for _p, terms in group for t in terms}
            base, fresh = Tier(base_docs, wanted), Tier(fresh_docs, wanted)
            bodies, truth = Tier(whole, wanted), Tier(live, wanted)
            dead_total = sum(base_docs[i].dl for i in dead)
            for kind, group in sets.items():
                cells = {r: Counter() for r in RULES}
                found_true = 0
                for path, terms in group:
                    idfs = [idf(truth.df(t), truth.n) for t in terms]
                    right = entries(score_blocks(truth.blocks(terms, set()), idfs, truth.total / truth.n, K), owners)
                    found_true += path in right[:10]
                    for rule in RULES:
                        got = rank(rule, terms, base, fresh, bodies, dead, dead_total, owners)
                        cell = cells[rule]
                        for k in (10, 50):
                            cell[f"overlap{k}"] += len(set(got[:k]) & set(right[:k])) / max(1, min(k, len(right)))
                        cell["rbo50"] += rbo(got, right, 50)
                        cell["top1_changed"] += got[:1] != right[:1]
                        cell["source_in_top10"] += path in got[:10]
                row = {
                    "mode": mode,
                    "share": share,
                    "kind": kind,
                    "queries": len(group),
                    "truth_source_in_top10": found_true,
                }
                for rule, cell in cells.items():
                    q = len(group)
                    row[rule] = {k: round(v / q, 4) if k.startswith(("overlap", "rbo")) else v for k, v in cell.items()}
                report.append(row)
                print(
                    mode,
                    share,
                    kind,
                    {r: (row[r]["overlap10"], row[r]["rbo50"], row[r].get("top1_changed", 0)) for r in RULES},
                    flush=True,
                )
            save("ranking_small.json" if SMALL else "ranking.json", report)


main()
