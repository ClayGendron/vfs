"""The design of the spec with one fixed budget a search, over one collection in Postgres.

    vfs_engine.py DIR SCHEMA     loads what `words.py` and the index maker wrote, and the text of every chunk
"""
import ctypes, json, os, struct, sys, time
from itertools import chain
from pathlib import Path
import psycopg
from psycopg import errors, generators
from psycopg.pq import ExecStatus
from vfs.native import extension
RANKER = Path(os.environ["RANKER"]); HERE = Path(__file__).parent
LIB = ctypes.CDLL(str(RANKER / "target/release/libranker.so")); P, N, U = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32; L = ctypes.c_uint64; PORT = int(os.environ.get("PORT", 15418))
def shape(name, gives, *takes): f = getattr(LIB, name); f.restype, f.argtypes = gives, takes; return f
new = shape("search_new", P, ctypes.c_char_p, N, N, U, ctypes.c_char_p, N, ctypes.c_char_p, N); asking = shape("search_asking", U, P); param = shape("search_param", P, P, N, ctypes.POINTER(N)); spend = shape("search_spend", None, P, L, N, N, L, L); above = shape("search_tiers_above", None, P, L); whole = shape("search_exact", U, P)
feed = shape("search_feed", U, P, N, ctypes.c_char_p, N); end = shape("search_end", U, P); out = shape("search_out", P, P, ctypes.POINTER(N)); notes = shape("search_notes", P, P, ctypes.POINTER(N)); free = shape("search_free", None, P)
def taken(f, *a) -> bytes: n = N(); p = f(*a, ctypes.byref(n)); return ctypes.string_at(p, n.value) if n.value else b""
def sure(code: int) -> None:
    if code: raise RuntimeError("the kernel stopped")
ASK = {1: (b"k_open", b"select * from k_open($1::text[], $2::boolean, $3::text[], $4::text[], $5::text[], $6::text[], $7::boolean)", 7),
       2: (b"k_read", b"select k_read($1::int[], $2::int[], $3::int[], $4::int[], g.a, g.b) from unnest($5::int[], $6::int[]) g(a, b)", 6),
       3: (b"k_wide", b"select k_read($1::int[], $2::int[], $3::int[], $4::int[], g.a, g.b), null::bytea from unnest($5::int[], $6::int[]) g(a, b) union all select null, k_tiers($7::text[], $8::boolean)", 8),
       4: (b"k_texts", b"select chunk, content from chunk_text where chunk = any ($1::int[])", 1)}
ASK[5] = ASK[4]
POSTINGS, KEEP, SCORED, EXACT, SLICES, TIERS = 10_000_000, 1000, 1000, 1_000_000, 20_000, 1_000_000

class Engine:
    def __init__(self, schema: str) -> None:
        self.conn = psycopg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORT}/vfs", autocommit=True); self.conn.execute(f"set search_path = {schema}, public"); self.known: set[bytes] = set(); self.said = ""; self.exact = True; self.sent = 0; self.asked = 0; self.count = extension().overlay_postings
    def ask(self, what: int, params: list[bytes], s: int, terms: list[str]) -> None:
        pg = self.conn.pgconn; name, text, _ = ASK[what]; self.asked += 1
        if name not in self.known:
            r = pg.prepare(name, text)
            if r.status != ExecStatus.COMMAND_OK: raise errors.error_from_result(r)
            self.known.add(name)
        pg.send_query_prepared(name, params, [1] * len(params), 1); pg.set_single_row_mode(); wrong = None; texts = []; self.conn.wait(generators.send(pg))
        while (r := self.conn.wait(generators.fetch(pg))) is not None:
            if r.status == ExecStatus.SINGLE_TUPLE:
                got = [r.get_value(0, i) for i in range(r.nfields)]; self.sent += sum(len(v) for v in got if v is not None)
                if what > 3: texts.append((int.from_bytes(got[0], "big"), got[1].decode())); continue
                for i, v in enumerate(got):
                    if v is not None: sure(feed(s, i, v, len(v)))
            elif r.status != ExecStatus.TUPLES_OK: wrong = errors.error_from_result(r)
        if wrong: raise wrong
        if what > 3:
            held = self.count(texts, terms, budget=None)[0]
            b = struct.pack(f"<{len(terms) + 1}I", len(texts), *map(len, held)) if what == 4 else b"".join(struct.pack(f"<{3 * len(x) + 1}I", len(x), *chain.from_iterable(x)) for x in held); sure(feed(s, 0, b, len(b)))
    def search(self, terms, k, lo=None, hi=None, *, exact=False, postings=POSTINGS, keep=KEEP, scored=SCORED, below=EXACT, slices=SLICES, tiers=TIERS, flags=0) -> list[tuple[int, int]]:
        """Chunks and their scores, best first. `exact` ranks every posting whatever it costs. Otherwise a search above `below` postings spends one budget."""
        self.sent = self.asked = 0; t, a, b = ("\0".join(x).encode() for x in (terms, lo or [], hi or [])); s = new(t, len(t), k, (lo is None) + flags, a, len(a), b, len(b))
        if exact: above(s, tiers)
        else: spend(s, postings, keep, scored, below, slices)
        try:
            while what := asking(s): self.ask(what, [taken(param, s, i) for i in range(ASK[what][2])], s, terms); sure(end(s))
            self.said = taken(notes, s).decode(); self.exact = bool(whole(s)); return list(struct.iter_unpack("<qq", taken(out, s)))
        finally: free(s)

def load(at: Path, schema: str, texts: bool = True) -> dict[str, object]:
    t = time.time(); c = psycopg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORT}/vfs", autocommit=True); c.execute(f"create extension if not exists vector; drop schema if exists {schema} cascade; create schema {schema}; set search_path = {schema}, public; set maintenance_work_mem = '512MB'"); c.execute((HERE / "tables.sql").read_text())
    c.execute('create unlogged table files (base boolean, path text collate "C", first_chunk int, last_chunk int not null, words_before bigint not null, words int not null); create unlogged table corpus_words (term varchar(64) collate "C" primary key, df bigint not null); create unlogged table chunk_text (chunk int primary key, path text not null, content text not null); create unlogged table corpus_statistics (chunks bigint, words bigint)')
    for table, name, how in (("store", "store.copy", "(format binary)"), ("words", "words.copy", "(format binary)"), ("folders", "folders.copy", "(format binary)"), ("files", "files.txt", ""), ("corpus_words", "corpus_words.txt", ""), ("chunk_text", "chunks.tsv", ""))[:None if texts else -1]:
        with c.cursor().copy(f"copy {table} from stdin {how}") as o, open(at / name, "rb") as f:
            while x := f.read(1 << 20): o.write(x)
    c.execute("alter table files add primary key (base, path, first_chunk) include (last_chunk, words_before, words); insert into corpus_statistics select max(last_chunk), sum(words) from files"); c.execute("insert into info values (1, %b)", ((at / "info.bin").read_bytes(),))
    for x in ("store", "words", "folders", "files", "info", "corpus_words", "corpus_statistics", "chunk_text"): c.execute(f"vacuum analyze {x}")
    size = lambda *n: round(sum(c.execute(f"select pg_total_relation_size('{x}')").fetchone()[0] for x in n) / 1e6, 1)
    return {"schema": schema, "index mb": size("store", "words", "folders", "info", "corpus_words"), "text mb": size("chunk_text"), "load s": round(time.time() - t, 1)}
if __name__ == "__main__": print(json.dumps(load(Path(sys.argv[1]), sys.argv[2])))
