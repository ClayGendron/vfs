"""What SQLite's FTS5 and Postgres's GIN do for the same words: rows visited, temporary bytes, bytes a posting, and the order they give.

    what_they_visit.py sqlite|VERSION

Both are built from the postings of the real corpus, so both hold the same tokens: word 17 of the store is written w17.
FTS5 ranks by its own bm25(). Postgres's GIN holds no counts, so it only finds the chunks and the rank is worked out over them.
"""
import json, sqlite3, sys, time
from pathlib import Path
HERE = Path(__file__).parent; sys.path[:0] = [str(HERE.parent / "07-the-whole-design"), str(HERE.parent)]
from common import SCRATCH, connect, counts, plan
from referee import Referee
ref = Referee(SCRATCH / "w/plain/shape.db"); store = sqlite3.connect(SCRATCH / "w/plain/shape.db")
def varints(b: bytes) -> list[int]:
    out, v, s = [], 0, 0
    for x in b:
        v |= (x & 127) << s; s += 7
        if x < 128: out.append(v); v = s = 0
    return out
def bags(limit: int):
    """Each chunk's tokens, from the postings of every word, for chunk numbers up to *limit*."""
    held: dict[int, list[tuple[int, int]]] = {}; number: dict[str, int] = {}
    for term, first, ids, tfs in store.execute("select term, first_chunk, doc_ids, tfs from postings where first_chunk <= ? order by term, block_no", (limit,)):
        w = number.setdefault(term, len(number)); at = 0
        for d, tf in zip(varints(ids)[1:], varints(tfs)):
            at += d
            if at <= limit: held.setdefault(at, []).append((w, tf))
    return held, number
LIMIT = 16000 * 2
t = time.time(); held, number = bags(LIMIT); postings = sum(len(x) for x in held.values())
QUERIES = {"one rare": ["levenshtein"], "rare and two common": ["levenshtein", "the", "int"], "three common": ["the", "int", "return"]}
def right_order(words: list[str]) -> list[int]:
    """The ten best by the shipped formula over the same chunks."""
    import math
    dl = {c: sum(tf for _, tf in x) for c, x in held.items()}; avg = sum(dl.values()) / len(dl); score: dict[int, float] = {}
    for w in words:
        hits = [(c, tf) for c, x in held.items() for v, tf in x if v == number[w]]; idf = math.log(1 + (len(dl) - len(hits) + 0.5) / (len(hits) + 0.5))
        for c, tf in hits: score[c] = score.get(c, 0.0) + idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * dl[c] / avg))
    return [c for c, _ in sorted(score.items(), key=lambda x: (-x[1], x[0]))[:10]]
if sys.argv[1] == "sqlite":
    f = SCRATCH / "q/fts.db"; f.unlink(missing_ok=True); db = sqlite3.connect(f); db.execute("create virtual table t using fts5(body, content='', tokenize='ascii')")
    t = time.time(); db.executemany("insert into t(rowid, body) values (?, ?)", ((c, " ".join(" ".join([f"w{w}"] * tf) for w, tf in x)) for c, x in sorted(held.items()))); db.execute("insert into t(t) values ('optimize')"); db.commit(); built = time.time() - t
    print(json.dumps({"engine": "fts5 " + sqlite3.sqlite_version, "chunks": len(held), "postings": postings, "bytes_a_posting": round(f.stat().st_size / postings, 2), "build_s": round(built, 1)}))
    for name, words in QUERIES.items():
        match = " OR ".join(f"w{number[w]}" for w in words); n = db.execute("select count(*) from t where t match ?", (match,)).fetchone()[0]
        t = time.time(); got = [r for r, in db.execute("select rowid from t where t match ? order by bm25(t), rowid limit 10", (match,))]; ms = (time.time() - t) * 1000; want = right_order(words)
        print(json.dumps({"words": name, "rows_scored": n, "share_of_the_corpus": round(n / len(held), 2), "ms": round(ms, 1), "of_the_right_ten": len(set(got) & set(want)), "same_order": got == want}))
else:
    v = int(sys.argv[1]); conn = connect(v, work_mem="4MB", jit="off"); conn.execute("drop schema if exists gin cascade; create schema gin; create unlogged table gin.t (chunk int primary key, words tsvector not null)")
    t = time.time()
    with conn.cursor().copy("copy gin.t from stdin") as c:
        for k, x in sorted(held.items()):
            at, parts = 1, []
            for w, tf in x: parts.append(f"w{w}:" + ",".join(str(min(16383, at + i)) for i in range(min(tf, 255)))); at += tf
            c.write_row((k, " ".join(parts)))
    conn.execute("create index words on gin.t using gin (words)"); conn.execute("vacuum analyze gin.t"); built = time.time() - t
    b = conn.execute("select pg_total_relation_size('gin.t'), pg_relation_size('gin.words')").fetchone()
    print(json.dumps({"engine": f"gin, postgres {v}", "chunks": len(held), "postings": postings, "bytes_a_posting": round(b[0] / postings, 2), "of_which_the_index": round(b[1] / postings, 2), "build_s": round(built, 1)}))
    for name, words in QUERIES.items():
        match = " | ".join(f"w{number[w]}" for w in words); q = "select chunk from gin.t where words @@ %s::tsquery order by ts_rank(words, %s::tsquery) desc, chunk limit 10"
        n = conn.execute("select count(*) from gin.t where words @@ %s::tsquery", (match,)).fetchone()[0]; t = time.time(); got = [r for r, in conn.execute(q, (match, match))]; ms = (time.time() - t) * 1000; p = counts(plan(conn, q, (match, match))); want = right_order(words)
        print(json.dumps({"words": name, "rows_scored": n, "share_of_the_corpus": round(n / len(held), 2), "pages": p["pages"], "ms": round(ms, 1), "of_the_right_ten": len(set(got) & set(want))}))
    conn.execute("drop schema gin cascade")
