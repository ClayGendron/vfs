"""The same kernel over plain statements: no stored function on Postgres (asyncpg), and SQLite. A read is cut at 4 MB a statement.
    plain.py copy CORPUS ; plain.py run pg|sqlite CORPUS"""
import asyncio, json, os, sqlite3, struct, sys, time
from pathlib import Path
sys.path[:0] = [str(Path.cwd())]
import contest
K = contest.load("kernel"); M = __import__("types").SimpleNamespace(**K.search.__globals__); S = Path(os.environ["SCRATCH"]); PART = 4 << 20
def ints(b): n = struct.unpack_from(">i", b, 12)[0] if len(b) > 12 else 0; return [struct.unpack_from(">i", b, 24 + 8 * i)[0] for i in range(n)]
def texts(b):
    n = struct.unpack_from(">i", b, 12)[0] if len(b) > 12 else 0; out, at = [], 20
    for _ in range(n): l = struct.unpack_from(">i", b, at)[0]; out.append(b[at + 4:at + 4 + l].decode()); at += 4 + l
    return out
def bigs(xs): return struct.pack(">iiiii", 1, 0, 20, len(xs), 1) + b"".join(struct.pack(">iq", 8, x) for x in xs)
class Plain:
    def __init__(self, name, corpus): self.corpus, self.statements, self.largest = corpus, 0, 0
    def search(self, terms, k, lo, hi):
        t, a, b = ("\0".join(x).encode() for x in (terms, lo or [], hi or [])); s = M.new(t, len(t), k, int(lo is None), a, len(a), b, len(b)); self.statements = self.bytes = 0
        try:
            while what := M.asking(s):
                p = [M.taken(M.param, s, i) for i in range(6 + (what == 3))]
                if what == 1: self.open(s, texts(p[0]), bool(p[1][0]), *(texts(x) for x in p[2:]))
                else:
                    page, first, off, ln, ga, gb = map(ints, p[:6])
                    g = 0
                    while g < len(ga):
                        h, size = g, 0
                        while h < len(ga) and size < PART: size += sum(ln[first[ga[h] - 1] - 1:first[gb[h]] - 1]); h += 1
                        a_, z_ = ga[g], gb[h - 1]; f0 = first[a_ - 1]
                        self.read(s, page[a_ - 1:z_], [x - f0 + 1 for x in first[a_ - 1:z_ + 1]], off[f0 - 1:first[z_] - 1], ln[f0 - 1:first[z_] - 1], [x - a_ + 1 for x in ga[g:h]], [x - a_ + 1 for x in gb[g:h]]); g = h
                    if what == 3: self.wide(s, texts(p[6]))
                M.sure(M.end(s))
            return list(struct.iter_unpack("<qq", M.taken(M.out, s)))
        finally: M.free(s)
    def feed(self, s, col, b): self.bytes += len(b); M.sure(M.feed(s, col, b, len(b)))
    def open(self, s, terms, everything, folders, files, lo, hi):
        stat = self.q("stat")[0]; self.feed(s, 0, struct.pack(">qq", int(stat[0]), int(stat[1])) + b"".join(struct.pack(">q", dict(self.q("df", terms)).get(t, 0)) for t in terms))
        self.feed(s, 1, bytes(self.q("info")[0][0])); at = {t: i for i, t in enumerate(terms, 1)}
        heads = self.q("words" if everything else "heads", terms); heads.sort(key=lambda r: (at[r[0]], r[1]))
        self.feed(s, 2, b"".join(struct.pack(">iiii", at[r[0]], r[1], len(r[2]), len(r[3] or b"")) + bytes(r[2]) + bytes(r[3] or b"") for r in heads))
        if everything: return
        if folders and (got := self.q("folders", folders)): self.feed(s, 3, b"".join(bytes(r[0]) for r in got))
        if files or lo:
            got = (self.q("files", files) if files else []) + (self.q("ranges", lo, hi) if lo else [])
            if got: self.feed(s, 4, bigs([r[0] << 32 | r[1] for r in got])); self.feed(s, 5, bigs([r[2] for r in got])); self.feed(s, 6, bigs([r[3] for r in got]))
    def wide(self, s, terms):
        at = {t: i for i, t in enumerate(terms, 1)}; got = [r for r in self.q("words", terms) if r[3]]; got.sort(key=lambda r: (at[r[0]], r[1]))
        if got: self.feed(s, 1, b"".join(struct.pack(">iii", at[r[0]], r[1], len(r[3])) + bytes(r[3]) for r in got))
class Lite(Plain):
    SQL = {"stat": "select chunks, words from corpus_statistics", "info": "select info from info", "df": "select term, df from corpus_words where term in (select value from json_each(?))", "words": "select term, segment, head, tiers from words where term in (select value from json_each(?))",
        "heads": "select term, segment, head, null from words where term in (select value from json_each(?))", "folders": "select place from json_each(?) j cross join folders f where f.path = j.value",
        "files": "select first_chunk, last_chunk, words_before, words from json_each(?) j cross join files f where f.path = j.value",
        "ranges": """select a.first_chunk, b.last_chunk, a.words_before, b.words_before + b.words - a.words_before from json_each(?1) l cross join json_each(?2) h on h.key = l.key
            cross join files a on a.rowid = (select rowid from files where base = 1 and path >= l.value and path < h.value order by path limit 1)
            cross join files b on b.rowid = (select rowid from files where base = 1 and path >= l.value and path < h.value order by path desc limit 1)
            union all select f.first_chunk, f.last_chunk, f.words_before, f.words from json_each(?1) l cross join json_each(?2) h on h.key = l.key cross join files f on f.base = 0 and f.path >= l.value and f.path < h.value""",
        "read": "select j.g, substr(s.data, j.o, j.n) from (select value ->> 0 p, value ->> 1 o, value ->> 2 n, value ->> 3 g from json_each(?)) j cross join store s on s.page = j.p"}
    def __init__(self, name, corpus):
        super().__init__(name, corpus); self.c = sqlite3.connect(f"file:{S}/spec/{corpus}.db?mode=ro", uri=True); self.c.execute("pragma mmap_size=0"); self.c.execute("pragma cache_size=-65536")
    def q(self, what, *a): self.statements += 1; return self.c.execute(self.SQL[what], [json.dumps(x) for x in a]).fetchall()
    def read(self, s, pages, first, off, ln, ga, gb):
        page, mark = [], []
        for g, (a, b) in enumerate(zip(ga, gb)):
            for i in range(a, b + 1): page += [pages[i - 1]] * (first[i] - first[i - 1]); mark += [g] * (first[i] - first[i - 1])
        self.statements += 1; buf, on = [], mark[0]
        for g, d in self.c.execute(self.SQL["read"], (json.dumps(list(zip(page, off, ln, mark))),)):
            if g != on: self.feed(s, 0, b"".join(buf)); buf, on = [], g
            buf.append(d)
        self.feed(s, 0, b"".join(buf))
class Pg(Plain):
    SQL = {"stat": "select chunks::bigint, words::bigint from corpus_statistics", "info": "select info from info", "df": "select term, df::bigint from corpus_words where term = any($1::text[])", "words": "select term, segment, head, tiers from words where term = any($1::text[])", "heads": "select term, segment, head, null::bytea from words where term = any($1::text[])",
        "folders": "select place from folders where path = any($1::text[])", "files": "select first_chunk, last_chunk, words_before::bigint, words::bigint from files where path = any($1::text[])",
        "ranges": """select a.first_chunk, b.last_chunk, a.words_before::bigint, (b.words_before + b.words - a.words_before)::bigint from unnest($1::text[], $2::text[]) g(lo, hi),
            lateral (select first_chunk, words_before from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path, first_chunk limit 1) a,
            lateral (select last_chunk, words_before, words from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path desc, first_chunk desc limit 1) b
            union all select x.first_chunk, x.last_chunk, x.words_before::bigint, x.words::bigint from unnest($1::text[], $2::text[]) g(lo, hi), lateral (select * from files where not base and path >= g.lo collate "C" and path < g.hi collate "C" offset 0) x""",
        "read": """select x.d from unnest($5::int[], $6::int[]) g(a, b) cross join lateral (select string_agg(y.d, '') d from generate_series(g.a, g.b) i cross join lateral (
            select (select string_agg(substr(s.data, ($3::int[])[j], ($4::int[])[j]), '') from generate_series(($2::int[])[i], ($2::int[])[i + 1] - 1) j) d from store s where s.page = ($1::int[])[i] offset 0) y) x"""}
    def __init__(self, name, corpus):
        import asyncpg
        super().__init__(name, corpus); self.loop = asyncio.new_event_loop(); port = int(os.environ.get("PGPORT_", 15418))
        self.c = self.loop.run_until_complete(asyncpg.connect(host="127.0.0.1", port=port, user="vfs", password="vfs", database="vfs", server_settings={"search_path": f"kernel__{corpus}, {corpus}, public", "jit": "off", "enable_seqscan": "off", "enable_hashjoin": "off", "enable_mergejoin": "off", "plan_cache_mode": "force_generic_plan"}))
    def q(self, what, *a): self.statements += 1; return [tuple(r) for r in self.loop.run_until_complete(self.c.fetch(self.SQL[what], *a))]
    def read(self, s, pages, first, off, ln, ga, gb):
        self.statements += 1
        for r in self.loop.run_until_complete(self.c.fetch(self.SQL["read"], pages, first, off, ln, ga, gb)):
            if r[0] is not None: self.feed(s, 0, bytes(r[0]))
def copy(corpus):
    p = S / f"spec/{corpus}.db"; p.unlink(missing_ok=True); c = sqlite3.connect(p); c.execute("pragma journal_mode=off"); c.execute("pragma synchronous=off"); t = time.time()
    c.executescript("create table store(page integer primary key, data blob); create table words(term text, segment int, df int, head blob, tiers blob, primary key(term, segment)); create table folders(path text, segment int, place blob, primary key(path, segment)) without rowid; create table info(one int, info blob); create table files(path text, first_chunk int, last_chunk int, words_before int, words int, base int); create table corpus_statistics(chunks int, words int); create table corpus_words(term text primary key, df int)")
    d = K("kernel", corpus)
    for name, cols in (("store", "page, data"), ("words", "term, segment, df, head, tiers"), ("folders", "path, segment, place"), ("info", "one, info"), ("files", "path, first_chunk, last_chunk, words_before::bigint, words::bigint, base::int"), ("corpus_statistics", "chunks::bigint, words::bigint"), ("corpus_words", "term, df::bigint")):
        with d.conn.transaction(), d.conn.cursor(name="c", binary=True) as q:
            q.itersize = 5000; q.execute(f"select {cols} from {name}")
            while rows := q.fetchmany(5000): c.executemany(f"insert into {name} values ({', '.join('?' * len(rows[0]))})", rows)
    c.execute("create index files_path on files(path)"); c.commit(); print(corpus, "copied", round(time.time() - t), "s", round(p.stat().st_size / 1e6), "MB")
if __name__ == "__main__":
    if sys.argv[1] == "copy": [copy(x) for x in sys.argv[2:]]; sys.exit()
    corpus = sys.argv[3]; ref = K("kernel", corpus); d = (Lite if sys.argv[2] == "sqlite" else Pg)("kernel", corpus); same = asked = 0
    if corpus == "c100m": asks = [(c, w, k, contest.QUERIES[w]) for c in ("whole", "folder", "one", "1000", "10000", "files:1000") for w in ("one common", "a rare and two common", "three common", "seven") for k in (10, 1000)]
    for c, w, k, words in asks:
        lo, hi = contest.callers(ref, c); d.search(words, k, lo, hi); t = time.perf_counter(); got = d.search(words, k, lo, hi); ms = (time.perf_counter() - t) * 1000; t = time.perf_counter(); want = ref.search(words, k, lo, hi, False); ms0 = (time.perf_counter() - t) * 1000
        asked += 1; same += got == want; print(json.dumps({"engine": sys.argv[2], "caller": c, "words": w, "k": k, "ms": round(ms, 1), "ms with stored functions": round(ms0, 1), "statements": d.statements, "mb": round(d.bytes / 1e6, 2), "same": got == want}), flush=True)
    print(json.dumps({"engine": sys.argv[2], "asked": asked, "same": same}))
