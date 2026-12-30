"""The real corpus in every engine: bytes a posting, time, and whether a caller with few grants gets the right answer.

    real_corpus.py load ENGINE            92,278 chunks of real files, each as its stored words in stored counts
    real_corpus.py ask [CASES] [SEED]     the same searches in each engine beside the ranges shape on Postgres 18
    real_corpus.py trap [CASES] [SEED]    ParadeDB alone, with the caller's grants written as `folder = 7 or folder = 9`

A word is written as letters that stand for its number, so no engine cuts or stems it: the postings are the same everywhere.
A search is 2 to 5 words drawn from one chunk the caller may read. The right answer is the shipped scorer's over what the
caller reads. `folder` is the file's place in path order. One grant is one range of it and many are one list, since ParadeDB adds the
BM25 score of `folder = 7` itself to a row and adds the same constant to every row for a range or a list.
"""
import json, math, random, sqlite3, statistics, sys, time
from pathlib import Path
HERE = Path(__file__).parent; sys.path[:0] = [str(HERE), str(HERE.parent / "07-the-whole-design"), str(HERE.parent)]
from common import ASK, SCRATCH, asked, connect
from engines import INDEX_OF_TEXT, opened, query, settle
from referee import Referee, granted, varints
TRAP = sys.argv[1] == "trap"
ENGINES = ("paradedb",) if TRAP else ("textsearch", "paradedb", "vectorchord", "newest")
def letters(n: int) -> str:
    out = ""
    while n: n, r = divmod(n, 26); out += chr(97 + r)
    return "w" + out + "q"
ref = Referee(SCRATCH / "w/plain/shape.db")
numbers = {t: i + 1 for i, (t,) in enumerate(ref.db.execute("select distinct term from words order by term"))}

def load(engine: str) -> None:
    held: list[list[str]] = [[] for _ in range(max(ref.lengths) + 1)]; postings = long = 0
    for term, ids, tfs in ref.db.execute("select term, doc_ids, tfs from postings order by term, block_no"):
        at, n = 0, numbers[term]; word = letters(n) + " "
        for d, tf in zip(varints(ids)[1:], varints(tfs)): at += d; held[at].append(f"{n}:{tf}" if engine == "vectorchord" else word * tf); postings += 1; long += tf > 255
    conn = opened(engine); conn.execute("drop schema if exists real cascade; create schema real"); conn = opened(engine, "real")
    conn.execute(f"create {"" if engine == "newest" else "unlogged "}table docs (chunk int not null, folder int not null, body {'bm25vector' if engine == 'vectorchord' else 'text'}) {'with (autovacuum_enabled = off)' if engine == 'newest' else ''}")
    with conn.cursor().copy("copy docs from stdin") as copy:
        for i, (_, a, b) in enumerate(sorted(ref.files)):
            for c in range(a, b + 1): copy.write(f"{c}\t{i}\t{'{' + ', '.join(held[c]) + '}' if engine == 'vectorchord' else ''.join(held[c]).strip()}\n")
    if engine != "paradedb": conn.execute("create unique index docs_key on docs (chunk)"); conn.execute("create index docs_folder on docs (folder)")
    t = time.time(); conn.execute(INDEX_OF_TEXT[engine]); built = time.time() - t; engine == "newest" or conn.execute("vacuum analyze docs")
    size = conn.execute("select pg_relation_size('docs_bm25')").fetchone()[0]
    print(json.dumps({"engine": engine, "corpus": "real", "chunks": len(ref.lengths), "postings": postings, "words": len(numbers), "postings_over_255": long, "build_s": round(built, 1), "index_mb": round(size / 1e6, 1), "bytes_a_posting": round(size / postings, 2)}), flush=True)

def given(tally: dict, key: tuple[str, int, str], ids: list[int], right: list[int], ms: float) -> None:
    r = tally.setdefault(key, {"asked": 0, "same_chunks_in_order": 0, "rows_due": 0, "rows_given": 0, "right_rows_given": 0, "ms": []})
    r["asked"] += 1; r["same_chunks_in_order"] += ids == right; r["rows_due"] += len(right); r["rows_given"] += len(ids); r["right_rows_given"] += len(set(ids) & set(right)); r["ms"].append(ms)
def with_everybodys_statistics(words: list[str], seen: set[int]) -> list[int]:
    """The visible chunks in the order of exact scores whose statistics count every chunk, hidden ones too."""
    n = len(ref.lengths); avg = sum(ref.lengths.values()) / n; scores: dict[int, float] = {}
    for t in words:
        held = ref.postings(t); idf = math.log(1 + (n - len(held) + 0.5) / (len(held) + 0.5))
        for c, (tf, dl) in held.items():
            if c in seen: scores[c] = scores.get(c, 0.0) + idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * dl / avg))
    return [c for c, _ in sorted(scores.items(), key=lambda x: (-x[1], x[0]))]
def ask(cases: int, seed: int) -> None:
    rng = random.Random(seed); files = sorted(ref.files); ours = connect(18, "real", work_mem="4MB")
    df = dict(ref.db.execute("select term, sum(df) from words group by term"))
    of: dict[int, list[str]] = {}
    callers = {"whole": None, "one folder": granted(ref, rng, 1, True), "40 folders": granted(ref, rng, 40, True), "300 files": granted(ref, rng, 300, False)}
    seen = {c: ref.visible(r) for c, r in callers.items()}; conns = {e: opened(e, "real") for e in ENGINES}
    asks = []
    for caller, ranges in callers.items():
        for c in rng.sample(sorted(seen[caller]), min(cases, len(seen[caller]))): asks.append((caller, ranges, c)); of[c] = []
    for term, ids in ref.db.execute("select term, doc_ids from postings"):
        at = 0
        for d in varints(ids)[1:]:
            at += d
            if at in of: of[at].append(term)
    tally: dict = {}
    for caller, ranges, c in asks:
        some = [t for t in of[c] if df[t] > 1]
        if len(some) < 5: continue
        words = rng.sample(some, rng.randint(2, 5)); places = [[i for i, f in enumerate(files) if lo <= f[0] < hi] for lo, hi in ranges or []]
        where = "" if ranges is None else f"folder between {places[0][0]} and {places[0][-1]}" if len(places) == 1 else f"folder = any('{{{','.join(str(i) for p in places for i in p)}}}')"
        if TRAP and ranges: where = "(" + " or ".join(f"folder = {i}" for p in places for i in p) + ")"
        shared = with_everybodys_statistics(words, seen[caller])
        for k in (10, 100):
            args = asked(words, k, ranges and [a for a, _ in ranges], ranges and [b for _, b in ranges]); right = [r[0] for r in ours.execute(ASK, args).fetchall()[1:]]
            for engine in ("ranges", "exact scores, statistics of all chunks", *ENGINES):
                if engine.startswith("exact"): given(tally, (caller, k, engine), shared[:k], right, 0.0); continue
                if engine == "ranges": conn, sql = ours, ASK
                else: conn, args = conns[engine], None; settle(conn, engine, k); sql = query(engine, "real", [str(numbers[t]) if engine == "vectorchord" else letters(numbers[t]) for t in words], k, where, True)
                t = time.perf_counter(); conn.execute(sql, args).fetchall(); ms = []
                for _ in range(3): t = time.perf_counter(); got = conn.execute(sql, args).fetchall(); ms.append((time.perf_counter() - t) * 1000)
                ids = [r[0] for r in (got[1:] if engine == "ranges" else got) if engine == "ranges" or r[1] < 0]; given(tally, (caller, k, engine), ids, right, statistics.median(ms))
    for (caller, k, engine), r in tally.items(): ms = sorted(r.pop("ms")); print(json.dumps({"caller": caller, "chunks_read": len(seen[caller]), "k": k, "engine": engine, **r, "share_right": round(r["right_rows_given"] / r["rows_due"], 3), "ms_middle": round(statistics.median(ms), 2), "ms_slowest": round(ms[-1], 1)}), flush=True)
if sys.argv[1] == "load": load(sys.argv[2])
else: ask(int(sys.argv[2]) if len(sys.argv) > 2 else 40, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
