"""Small stores built by hand to break the ranking, and random ones, each asked on Postgres and on SQLite and worked out by brute force.

    small_stores.py VERSION|sqlite [RANDOM_STORES] [SEED]

A store is a list of segments, each a list of files (path, [(length, {word: count}), ..]), and the chunk numbers that are dead.
"""
import json, math, os, random, sqlite3, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; sys.path[:0] = [str(HERE), str(DESIGN), str(HERE.parent)]
import common
from common import ASK, SCRATCH, asked, connect
engine = sys.argv[1]; WIDTH = 16000; UNIT = 4294967296
def varint(v: int) -> bytes:
    out = bytearray()
    while v > 127: out.append(v & 127 | 128); v >>= 7
    out.append(v); return bytes(out)
def packed(tf: int, dl: int) -> int: return 4096 * math.ceil(4095 * tf / (tf + 1.2 * (0.25 + 0.75 * dl / 256))) + tf

class Store:
    def __init__(self, segments, dead=()) -> None:
        self.files, self.chunks, self.live, self.ranges = [], {}, [], {}; self.dead = set(dead); first = 0
        for s, files in enumerate(segments):
            at, words = first * WIDTH, 0
            for path, chunks in files:
                self.files.append((s == 0, path, at + 1, at + len(chunks), words, sum(dl for dl, _ in chunks)))
                for dl, held in chunks: at += 1; words += dl; self.chunks[at] = (dl, held)
            last = max(first, (at - 1) // WIDTH); self.live.append((s, first, last)); first = last + 1
        self.dead &= self.chunks.keys(); self.words = {}
        for c, (dl, held) in self.chunks.items():
            self.ranges.setdefault((c - 1) // WIDTH, []).append(c)
            for w, tf in held.items(): self.words.setdefault(w, {})[c] = (tf, dl)
        for s, a, b in self.live:
            for no in range(a, b + 1): self.ranges.setdefault(no, [])
    def right(self, terms, k, grants):
        """The answer due: every readable, living chunk scored by the formula in whole numbers."""
        seen = {c for _, p, a, b, _, _ in self.files if grants is None or any(lo <= p < hi for lo, hi in grants) for c in range(a, b + 1)} - self.dead
        n, total = len(seen), sum(self.chunks[c][0] for c in seen); dfs, idfs, scores = [], [], {}
        for w in terms:
            held = {c: x for c, x in self.words.get(w, {}).items() if c in seen}; df = len(held)
            idf = max(1, math.floor(math.log(1 + (n - df + 0.5) / (df + 0.5)) * 1048576 + 0.5)) / 1048576 if df else 0.0; dfs.append(df); idfs.append(idf)
            for c, (tf, dl) in held.items(): scores[c] = scores.get(c, 0) + math.floor(idf * tf * 2.2 / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dl / (total / n))) * UNIT + 0.5)
        return {"n": n, "total_dl": total, "dfs": dfs}, sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:k]
    def placed(self):
        for w, held in self.words.items():
            for s, a, b in self.live:
                mine = sorted((c, *x) for c, x in held.items() if a * WIDTH < c <= (b + 1) * WIDTH)
                if mine: yield w, s, mine, len(mine) > 8 * (b - a + 1)
    def to_sqlite(self, path: Path) -> None:
        path.unlink(missing_ok=True); db = sqlite3.connect(path)
        db.executescript("""create table segments(segment integer primary key, first_range int, last_range int); create table ranges(range_no integer primary key, n int, total_dl int, dls blob);
            create table dead(range_no integer primary key, n int, total_dl int, dls blob); create table files(base int, path text, first_chunk int, last_chunk int, primary key(base, path, first_chunk)) without rowid;
            create table words(term text, segment int, df int, bounds blob, primary key(term, segment)) without rowid;
            create table postings(term text, segment int, block_no int, first_chunk int, last_chunk int, doc_ids blob, tfs blob, dls blob, primary key(term, segment, block_no)) without rowid;""")
        db.executemany("insert into segments values (?, ?, ?)", self.live); db.executemany("insert into files values (?, ?, ?, ?)", ((int(b), p, x, y) for b, p, x, y, _, _ in self.files))
        for no, held in self.ranges.items():
            db.execute("insert into ranges values (?, ?, ?, ?)", (no, len(held), sum(self.chunks[c][0] for c in held), b"".join(self.chunks[c][0].to_bytes(2, "little") for c in held)))
            gone = [c for c in held if c in self.dead]; blob = bytearray(2 * WIDTH)
            for c in gone: p = (c - 1) % WIDTH; blob[2 * p:2 * p + 2] = (self.chunks[c][0] + 1).to_bytes(2, "little")
            if gone: db.execute("insert into dead values (?, ?, ?, ?)", (no, len(gone), sum(self.chunks[c][0] for c in gone), bytes(blob)))
        for w, s, mine, _ in self.placed():
            bounds = b""
            for no, i in enumerate(range(0, len(mine), 128)):
                part, last, ids = mine[i:i + 128], 0, varint(len(mine[i:i + 128]))
                for c, _, _ in part: ids += varint(c - last); last = c
                bounds += part[0][0].to_bytes(4, "little") + max(packed(tf, dl) // 4096 for _, tf, dl in part).to_bytes(2, "little")
                db.execute("insert into postings values (?, ?, ?, ?, ?, ?, ?, ?)", (w, s, no, part[0][0], last, ids, b"".join(varint(tf) for _, tf, _ in part), b"".join(varint(dl) for _, _, dl in part)))
            db.execute("insert into words values (?, ?, ?, ?)", (w, s, len(mine), bounds))
        db.commit(); db.close()
    def to_postgres(self, conn) -> None:
        conn.execute("truncate segments, ranges, dead, heavy, light, files"); sparse = lambda pairs: "{" + ",".join(f"{p}:{v}" for p, v in pairs) + "}/16000"
        def copy(table, rows):
            with conn.cursor().copy(f"copy {table} from stdin") as c:
                for r in rows: c.write_row(r)
        copy("segments", self.live); copy("files", ((b, p, x, y, w0, w) for b, p, x, y, w0, w in self.files))
        copy("ranges", ((no, len(h), sum(self.chunks[c][0] for c in h), "[" + ",".join(map(str, [self.chunks[c][0] for c in h] + [0] * (WIDTH - len(h)))) + "]") for no, h in self.ranges.items()))
        copy("dead", ((no, len(g), sum(self.chunks[c][0] for c in g), sparse(((c - 1) % WIDTH + 1, self.chunks[c][0] + 1) for c in g)) for no, h in self.ranges.items() if (g := [c for c in h if c in self.dead])))
        heavy, light = [], []
        for w, s, mine, many in self.placed():
            if not many: light.append((w, s, len(mine), [c for c, _, _ in mine], [packed(tf, dl) for _, tf, dl in mine])); continue
            for no in sorted({(c - 1) // WIDTH for c, _, _ in mine}):
                part = [((c - 1) % WIDTH + 1, packed(tf, dl)) for c, tf, dl in mine if (c - 1) // WIDTH == no]; heavy.append((w, no, len(part), max(v for _, v in part), sparse(part)))
        copy("heavy", heavy); copy("light", light)

if engine != "sqlite":
    common.PORTS.setdefault(int(engine), 15400 + int(engine)); s = os.environ.get("SMALL", "small"); conn = connect(int(engine)); conn.execute("create extension if not exists vector"); conn.execute(f"drop schema if exists {s} cascade; create schema {s}; set search_path = {s}, public"); conn.execute((DESIGN / "tables.sql").read_text()); conn.execute(Path(os.environ.get("RANK_WORDS", DESIGN / "rank_words.sql")).read_text())
def ask(store: Store, questions):
    if engine == "sqlite":
        f = SCRATCH / "q/small.db"; store.to_sqlite(f)
        lines = "\n".join(json.dumps({"terms": t, "k": k, "lo": g and [a for a, _ in g] or [], "hi": g and [b for _, b in g] or [], "everything": g is None}) for t, k, g in questions)
        out = subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(f)], input=lines, capture_output=True, text=True, timeout=60); assert out.returncode == 0, out.stderr[-400:]
        return [(a["statistics"], [tuple(r) for r in a["rows"]]) for a in map(json.loads, out.stdout.splitlines())]
    store.to_postgres(conn); got = []
    for t, k, g in questions:
        rows = conn.execute(ASK, asked(t, k, None if g is None else [a for a, _ in g], None if g is None else [b for _, b in g])).fetchall(); got.append(({x: rows[0][2][x] for x in ("n", "total_dl", "dfs")}, [(c, s) for c, s, _ in rows[1:]]))
    return got
def check(name: str, store: Store, questions) -> None:
    good = sum(got == store.right(*q) for got, q in zip(ask(store, questions), questions, strict=True)); tally[0] += good; tally[1] += len(questions)
    if name: print(json.dumps({"engine": engine, "store": name, "asked": len(questions), "right": good}), flush=True)
tally = [0, 0]; plain = {"w": 1}
def folder(name, count, held, dl=300): return [(f"{name}{i:05d}", [(dl, held)] * 10) for i in range(count // 10)]
def main() -> None:
    nested = Store([folder("/a/a", 2000, {"x": 1}) + folder("/a/b/", 6000, {"x": 1}) + folder("/a/c", 2000, {"x": 1}) + folder("/h/", 6000, {"secret": 2})])
    check("one grant inside another", nested, [(t, k, g) for t in (["secret"], ["x"], ["x", "secret"]) for k in (3, 1000) for g in ([("/a/", "/a0"), ("/a/b/", "/a/b0")], [("/a/", "/a/b5"), ("/a/b/", "/a0")], [("/a/b/", "/a/b0"), ("/a/b/", "/a/b0")], [("/a/a", "/a/b"), ("/a/b", "/a/d")], [])])
    def even(hidden: bool):
        chunks = [(256, plain)] * 40000; chunks[100] = chunks[20000] = (368, {"w": 17})
        for i in range(30000, 30224): chunks[i] = (255, plain)
        files = [(f"/f{i:05d}", chunks[i * 10:i * 10 + 10]) for i in range(4000)]
        return Store([files[:2500] + ([("/f02500", [(100, {"w": 50})] * 10)] if hidden else []) + [("/f1" + p[2:], c) for p, c in files[2500:]]])
    half = [("/f00000", "/f02500"), ("/f10000", "/f2")]
    check("a word in every chunk, two best alike, a hidden file above both", even(True), [(["w"], k, half) for k in (1, 2, 3, 50)]); check("the same, no hidden file", even(False), [(["w"], k, half) for k in (1, 2, 3, 50)])
    short = [(256, plain)] * 40000
    for i in range(6): short[i * 5000] = (173, plain)
    for i in range(30000, 30498): short[i] = (257, plain)
    check("a word in every chunk, the best close together", Store([[(f"/f{i:05d}", short[i * 10:i * 10 + 10]) for i in range(4000)]]), [(["w"], k, None) for k in (1, 3, 6, 7, 1000)])
    check("long dead chunks beside a few living ones", Store([[(f"/f{i:05d}", [(2001 + (i * i + j) % 47 + (i + j == 0), plain) for j in range(10)]) for i in range(1598)] + [("/g", [(300, plain)] * 10)] + folder("/z", 100, plain)], set(range(1, 15981))), [(["w"], 10, [("/f", "/h")]), (["w"], 10, None)])
    check("everything dead", Store([folder("/a", 200, plain)], set(range(1, 201))), [(["w"], 10, None), (["w"], 10, [("/a", "/b")])])
    check("a word in each of 1,100,000 chunks", Store([[("/a", [(1, plain)] * 1099999 + [(2, {"w": 1, "rare": 1})])]]), [(["w"], 10, None), (["w", "rare"], 10, None)])
    if engine != "sqlite":
        refused = 0
        for arguments in ((["x"], 0, [], [], True), (["x"], None, [], [], True), (["x"], 5, None, None, False), (["x"], 5, ["/a"], [], False), (None, 5, [], [], True)):
            try: conn.execute(ASK, arguments).fetchall()
            except Exception as e: refused += getattr(e, "sqlstate", "") == "22023"
        print(json.dumps({"engine": engine, "refused of five that name no caller, no words or no count": refused}))
    rng, before = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 1), tally[:]
    for _ in range(int(sys.argv[2]) if len(sys.argv) > 2 else 0):
        mean, words, segments = rng.choice((2, 40, 256, 900)), [f"w{i}" for i in range(12)], []; common = {w: rng.choice((0.0005, 0.01, 0.3, 1.0)) for w in words}
        for s in range(rng.choice((1, 1, 3))):
            files = []
            for i in range(rng.choice((30, 300, 2500))):
                chunks = [(min(2048, int(rng.expovariate(1 / mean))), {w: min(2048, 1 + int(rng.expovariate(1))) for w in words if rng.random() < common[w]}) for _ in range(rng.randint(1, 12))]
                files.append((f"/d{rng.randint(0, 5)}/e{rng.randint(0, 5)}/f{s}{i:05d}", [(max(dl, sum(h.values())), h) for dl, h in chunks]))
            segments.append(sorted(files))
        store = Store(segments); store.dead = {c for c in store.chunks if rng.random() < rng.choice((0, 0.02, 0.5))}
        def grants():
            if rng.random() < 0.25: return None
            out = []
            for _ in range(rng.randint(0, 6)): p = f"/d{rng.randint(0, 6)}" + (f"/e{rng.randint(0, 6)}" if rng.random() < 0.6 else ""); out.append(rng.choice(((p + "/", p + "0"), (p, p + "~"))))
            return out
        check("", store, [(rng.sample(words, rng.randint(1, 6)), rng.choice((1, 5, 50, 1000, 20000)), grants()) for _ in range(20)])
    print(json.dumps({"engine": engine, "random_stores_asked": tally[1] - before[1], "right": tally[0] - before[0]}))

if __name__ == "__main__": main()
