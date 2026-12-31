"""One collection's searches through each engine, one at a time on one core, all given the words vfs cut.

    engines.py DIR SCHEMA ENGINE[,ENGINE...] K ROUNDS [SEARCHES]     a file a run: id, middle time in ms, chunks best first with their scores. In DIR/runs for every search, in DIR/times for SEARCHES of them drawn once for all engines
    engines.py DIR SCHEMA ENGINE make                                builds the engine's index

`vfs` is the design, `vfs-exact` ranks every posting whatever it costs, and `vfs-POSTINGS` or `vfs-POSTINGS-SCORED` spends one budget of that many postings on every search and scores that many of the chunks found by every word. `tantivy`, `bm25s` and `fts5` (SQLite) run in this process.
`textsearch`, `paradedb` and `vectorchord` are extensions of Postgres on servers of their own.
"""
import json, os, random, shutil, sqlite3, statistics, sys, time
from pathlib import Path
import psycopg
PORTS = {"textsearch": 15503, "paradedb": 15501, "vectorchord": 15502}
class Vfs:
    def __init__(self, at, schema, name): from vfs_engine import Engine; self.e = Engine(schema); _, *rest = name.split("-"); self.how = {"exact": True} if rest == ["exact"] else {"below": 0, "keep": max([1000, *map(int, rest[1:])])} | dict(zip(("postings", "scored"), map(int, rest))) if rest else {}
    def search(self, words, k): return self.e.search(words[:64], k, **self.how)
class Tantivy:
    def __init__(self, at, schema, name): import tantivy as t; self.t = t; b = t.SchemaBuilder(); b.add_text_field("body", stored=False, tokenizer_name="whitespace", index_option="freq"); self.schema = b.build(); self.at = at / "tantivy"; self.on = at
    def make(self):
        shutil.rmtree(self.at, ignore_errors=True); self.at.mkdir(); w = (ix := self.t.Index(self.schema, path=str(self.at))).writer(heap_size=2_000_000_000, num_threads=1); n = 0
        for line in open(self.on / "words.txt"): n += 1; w.add_document(self.t.Document(body=line.rstrip("\n").split("\t")[1]))
        w.commit(); w.wait_merging_threads(); return sum(f.stat().st_size for f in self.at.iterdir()), n
    def open(self): self.ix = self.t.Index.open(str(self.at)); self.ix.reload(); self.s = self.ix.searcher(); self.first = [0]; assert self.s.num_segments == 1, self.s.num_segments
    def search(self, words, k):
        t = self.t; q = t.Query.boolean_query([(t.Occur.Should, t.Query.term_query(self.schema, "body", w, index_option="freq")) for w in words]); return [(d.doc + 1, s) for s, d in self.s.search(q, k, count=False).hits]
class Bm25s:
    def __init__(self, at, schema, name): self.on = at
    def open(self):
        import bm25s, numpy as np
        ids: dict[str, int] = {}; docs = [[ids.setdefault(w, len(ids)) for w in line.rstrip("\n").split("\t")[1].split(" ") if w] for line in open(self.on / "words.txt")]; self.ids = ids; self.np = np; self.r = bm25s.BM25(method="lucene", k1=1.2, b=0.75, dtype="float64"); self.r.index((docs, ids), show_progress=False)
    def make(self): t = self.open(); return 0, 0
    def search(self, words, k):
        q = [self.ids[w] for w in words if w in self.ids]
        if not q: return []
        s = self.r.get_scores_from_ids(q); k = min(k, len(s)); at = self.np.argpartition(-s, k - 1)[:k]; at = at[self.np.argsort(-s[at], kind="stable")]; return [(int(i) + 1, float(s[i])) for i in at if s[i] > 0]
def letters(n):
    o = ""
    while n: n, r = divmod(n, 26); o += chr(97 + r)
    return "w" + o + "q"
class Named:
    """An engine with a tokenizer of its own is given each word as letters that stand for its number, so that none is cut or folded."""
    def names(self, at): self.ids = {l.split("\t")[0]: i for i, l in enumerate(open(at / "corpus_words.txt"), 1)}
class Fts5(Named):
    def __init__(self, at, schema, name): self.on = at; self.names(at); self.c = sqlite3.connect(at / "fts5.db")
    def make(self):
        self.c.executescript("pragma journal_mode=off; pragma synchronous=off; drop table if exists t; create virtual table t using fts5(body, content='', detail=none, tokenize='ascii')")
        self.c.executemany("insert into t(rowid, body) values (?, ?)", ((i, " ".join(letters(self.ids[w]) for w in l.rstrip("\n").split("\t")[1].split(" ") if w)) for i, l in enumerate(open(self.on / "words.txt"), 1))); self.c.execute("insert into t(t) values ('optimize')"); self.c.commit(); return os.path.getsize(self.on / "fts5.db"), 0
    def open(self): self.c.execute("pragma mmap_size=2000000000"); self.c.execute("pragma cache_size=-1000000")
    def search(self, words, k):
        q = " OR ".join(letters(self.ids[w]) for w in words if w in self.ids); return [(i, -s) for i, s in self.c.execute("select rowid, rank from t where t match ? order by rank limit ?", (q, k))] if q else []
class Extension(Named):
    INDEX = {"textsearch": "using bm25 (body) with (text_config = 'simple')", "paradedb": "using bm25 (chunk, (body::pdb.whitespace)) with (key_field = 'chunk')", "vectorchord": "using bm25 (body bm25_ops)"}
    def __init__(self, at, schema, name):
        self.on, self.name, self.schema = at, name, schema; self.names(at); self.c = psycopg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORTS[name]}/vfs", autocommit=True); self.c.execute(f"set search_path = {schema}, public" + (", bm25_catalog" if name == "vectorchord" else "") + "; set max_parallel_workers_per_gather = 0")
    def make(self):
        v = self.name == "vectorchord"; c = self.c; c.execute(f"drop schema if exists {self.schema} cascade; create schema {self.schema}; set maintenance_work_mem = '1GB'"); c.execute(f"create unlogged table docs (chunk int not null, body {'bm25vector' if v else 'text'} not null)")
        with c.cursor().copy("copy docs from stdin") as o:
            for i, l in enumerate(open(self.on / "words.txt"), 1):
                w = [self.ids[x] for x in l.rstrip("\n").split("\t")[1].split(" ") if x]
                if v: n = {}; [n.__setitem__(x, n.get(x, 0) + 1) for x in w]; body = "{" + ", ".join(f"{x}:{n[x]}" for x in sorted(n)) + "}"
                else: body = " ".join(map(letters, w))
                o.write(f"{i}\t{body}\n")
        c.execute(f"create index docs_bm25 on docs {self.INDEX[self.name]}"); c.execute("vacuum analyze docs"); return c.execute("select pg_relation_size('docs_bm25')").fetchone()[0], 0
    def open(self): pass
    def search(self, words, k):
        ids = [self.ids[w] for w in words if w in self.ids]
        if not ids: return []
        text = " ".join(map(letters, ids))
        if self.name == "textsearch": q = f"to_bm25query('{text}', '{self.schema}.docs_bm25')"; sql = f"select chunk, 0 from docs order by body <@> {q} limit {k}"  # a score asked for beside the order is worked out again for every row
        elif self.name == "paradedb": sql = f"select chunk, pdb.score(chunk) from docs where body ||| '{text}' order by pdb.score(chunk) desc limit {k}"
        else: self.c.execute(f"set bm25_catalog.bm25_limit = {k}"); q = f"to_bm25query('{self.schema}.docs_bm25', '{{{', '.join(f'{i}:1' for i in sorted(ids))}}}'::bm25vector)"; sql = f"select chunk, 0 from docs order by body <&> {q} limit {k}"
        return self.c.execute(sql, prepare=False).fetchall()
KINDS = {"tantivy": Tantivy, "bm25s": Bm25s, "fts5": Fts5}
def made(at, schema, name): return (Vfs if name.startswith("vfs") else KINDS.get(name, Extension))(at, schema, name)
if __name__ == "__main__":
    at, schema, names = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(",")
    if sys.argv[4] == "make": t = time.time(); size, _ = made(at, schema, names[0]).make(); print(json.dumps({"engine": names[0], "schema": schema, "build s": round(time.time() - t, 1), "index mb": round(size / 1e6, 1)})); sys.exit()
    k, rounds = int(sys.argv[4]), int(sys.argv[5]); asks = [json.loads(x) for x in open(at / "queries.jsonl")]; folder = at / ("times" if len(sys.argv) > 6 else "runs"); folder.mkdir(exist_ok=True)
    if len(sys.argv) > 6: asks = random.Random(5).sample(asks, min(int(sys.argv[6]), len(asks)))
    for name in names:
        e = made(at, schema, name); hasattr(e, "open") and e.open(); ms, mb = [], []; [e.search(a["words"], k) for a in asks[:100]]
        with open(folder / f"{name}.{k}", "w") as o:
            for a in asks:
                if rounds > 1: e.search(a["words"], k)
                some = []
                for _ in range(rounds): t = time.perf_counter(); got = e.search(a["words"], k); some.append((time.perf_counter() - t) * 1e3)
                ms.append(statistics.median(some)); mb.append(e.e.sent / 1e6 if hasattr(e, "e") else 0); o.write(f"{a['id']}\t{ms[-1]:.3f}\t{' '.join(f'{c}:{s}' for c, s in got)}\n")
        ms.sort(); print(json.dumps({"engine": name, "k": k, "searches": len(ms), "middle ms": round(ms[len(ms) // 2], 2), "95 of 100 ms": round(ms[int(len(ms) * .95)], 2), "slowest ms": round(ms[-1], 1)} | ({"middle mb": round(statistics.median(mb), 2), "most mb": round(max(mb), 2)} if mb[0] else {})), flush=True)
