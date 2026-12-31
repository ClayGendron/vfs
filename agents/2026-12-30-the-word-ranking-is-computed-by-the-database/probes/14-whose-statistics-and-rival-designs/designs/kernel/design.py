"""The arithmetic is done by compiled code in the host's process, and the database hands over only the bytes that can matter."""
import ctypes, os, struct
from pathlib import Path
import psycopg
from psycopg import errors, generators
from psycopg.pq import ExecStatus
from contest import Design
HERE = Path(__file__).parent; FLAGS = int(os.environ.get("KERNEL_FLAGS", 0))
LIB = ctypes.CDLL(str(HERE / "target/release/libranker.so"))
P, N, U = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32
def shape(name, gives, *takes): f = getattr(LIB, name); f.restype, f.argtypes = gives, takes; return f
new = shape("search_new", P, ctypes.c_char_p, N, N, U, ctypes.c_char_p, N, ctypes.c_char_p, N); asking = shape("search_asking", U, P); param = shape("search_param", P, P, N, ctypes.POINTER(N))
feed = shape("search_feed", U, P, N, ctypes.c_char_p, N); end = shape("search_end", U, P); out = shape("search_out", P, P, ctypes.POINTER(N)); notes = shape("search_notes", P, P, ctypes.POINTER(N)); free = shape("search_free", None, P)
b_new = shape("build_new", P, ctypes.c_double, N, ctypes.POINTER(U), N); b_resume = shape("build_resume", U, P, ctypes.c_char_p, N, U, ctypes.POINTER(U), N); b_feed = shape("build_feed", U, P, U, ctypes.c_char_p, N); b_end = shape("build_end", U, P, U); b_rows = shape("build_rows", P, P, U, ctypes.POINTER(N))
b_clear = shape("build_clear", None, P, U); b_finish = shape("build_finish", P, P, ctypes.POINTER(N)); b_free = shape("build_free", None, P)
def taken(f, *a) -> bytes: n = N(); p = f(*a, ctypes.byref(n)); return ctypes.string_at(p, n.value) if n.value else b""
def sure(code: int) -> None:
    if code: raise RuntimeError("the kernel stopped")

ASK = {1: (b"k_open", b"select * from k_open($1::text[], $2::boolean, $3::text[], $4::text[], $5::text[], $6::text[])"),
       2: (b"k_read", b"select k_read($1::int[], $2::int[], $3::int[], $4::int[], g.a, g.b) from unnest($5::int[], $6::int[]) g(a, b)"),
       3: (b"k_wide", b"select k_read($1::int[], $2::int[], $3::int[], $4::int[], g.a, g.b), null::bytea from unnest($5::int[], $6::int[]) g(a, b) union all select null, k_tiers($7::text[])")}

class Kernel(Design):
    def opened(self) -> None: self.known: set[int] = set(); self.said = ""
    def ask(self, what: int, params: list[bytes], s: int) -> None:
        """One statement. Its rows go to the kernel as they arrive, so no answer is held whole here."""
        pg = self.conn.pgconn; name, text = ASK[what]
        if what not in self.known:
            r = pg.prepare(name, text)
            if r.status != ExecStatus.COMMAND_OK: raise errors.error_from_result(r)
            self.known.add(what)
        pg.send_query_prepared(name, params, [1] * len(params), 1); pg.set_single_row_mode(); wrong = None; self.conn.wait(generators.send(pg))
        while (r := self.conn.wait(generators.fetch(pg))) is not None:
            if r.status == ExecStatus.SINGLE_TUPLE:
                for i in range(r.nfields):
                    if (v := r.get_value(0, i)) is not None: sure(feed(s, i, v, len(v)))
            elif r.status != ExecStatus.TUPLES_OK: wrong = errors.error_from_result(r)
        if wrong: raise wrong
    def search(self, terms, k, lo, hi, corpus):
        t, a, b = ("\0".join(x).encode() for x in (terms, lo or [], hi or [])); s = new(t, len(t), k, (lo is None) + 2 * bool(corpus) + FLAGS, a, len(a), b, len(b))
        try:
            while what := asking(s): self.ask(what, [taken(param, s, i) for i in range(6 + (what == 3))], s); sure(end(s))
            self.said = taken(notes, s).decode(); return list(struct.iter_unpack("<qq", taken(out, s)))
        finally: free(s)
    def build(self) -> None:
        self.run((HERE / "tables.sql").read_text()); chunks, words = self.run("select chunks, words from corpus_statistics")[0]
        segs = [x for r in self.run("select segment, first_range, last_range from segments order by first_range") for x in r]
        b = b_new(float(words) / max(int(chunks), 1), int(os.environ.get("TIERS_FROM", 4096)), (U * len(segs))(*segs), len(segs)); read = type(self)(self.name, self.corpus).conn; also = type(self)(self.name, self.corpus).conn
        def through(what: int, text: str) -> None:
            with read.cursor().copy(f"copy ({text}) to stdout (format binary)") as c:
                some, size = [], 0
                for d in c:
                    some.append(bytes(d)); size += len(some[-1])
                    if size > 1 << 22: sure(b_feed(b, what, x := b"".join(some), len(x))); some, size = [], 0; drain()
                sure(b_feed(b, what, x := b"".join(some), len(x)))
            sure(b_end(b, what)); drain()
        def drain() -> None:
            for to, i in ((store, 0), (wordy, 1)): to.write(taken(b_rows, b, i)); b_clear(b, i)
        with self.conn.cursor().copy("copy store from stdin (format binary)") as store, also.cursor().copy("copy words from stdin (format binary)") as wordy:
            through(0, "select range_no, n, dls from ranges order by range_no"); through(1, "select range_no, held from dead order by range_no")
            through(2, "select h.term, h.range_no, h.held from heavy h order by term, range_no"); through(3, "select term, segment, chunks, packed from light order by term, segment")
            info = taken(b_finish, b); drain()
            for c in (store, wordy): c.write(struct.pack(">h", -1))
        self.conn.execute("insert into info values (1, %b)", (info,))
        with self.conn.cursor().copy("copy folders from stdin (format binary)") as store:
            def drain() -> None: store.write(taken(b_rows, b, 2)); b_clear(b, 2)
            through(4, "select path, first_chunk, last_chunk, words_before, words from files order by first_chunk"); store.write(struct.pack(">h", -1))
        b_free(b); read.close(); also.close()
        for t in ("store", "words", "folders", "info"): self.run(f"vacuum analyze {t}")
    def index_pass(self, segment: int, died: list[int], dead: str = "dead") -> int:
        """One partial pass, in one transaction: rows of its own for its segment, the dead lists of the grids where the ranges `died` lie, and the one row of `info`."""
        first, last = self.run(f"select first_range, last_range from segments where segment = {segment}")[0]; chunks, words = self.run("select chunks, words from corpus_statistics")[0]
        grids = sorted({g for r in died for g in (r * 16000 >> 18, (r * 16000 + 15999) >> 18)}); b = b_new(float(words) / int(chunks), int(os.environ.get("TIERS_FROM", 4096)), (U * 3)(segment, first, last), 3); size = 0
        with self.conn.transaction(), self.conn.cursor() as c:
            info, page = c.execute("select info, (select max(page) + 1 from store) from info for update").fetchone(); sure(b_resume(b, info, len(info), page, (U * max(len(grids), 1))(*grids), len(grids)))
            near = " or ".join(f"range_no between {(g << 18) // 16000} and {((g + 1 << 18) - 1) // 16000}" for g in grids) or "false"
            for what, text in ((0, f"select range_no, n, dls from ranges where range_no between {first} and {last} order by 1"), (1, f"select range_no, held from {dead} where {near} order by 1"),
                               (2, f"select term, range_no, held from heavy where range_no between {first} and {last} order by 1, 2"), (3, f"select term, segment, chunks, packed from light where segment = {segment} order by 1"),
                               (4, f"select path, first_chunk, last_chunk, words_before, words from files where not base and first_chunk between {first * 16000 + 1} and {(last + 1) * 16000} order by 2")):
                with c.copy(f"copy ({text}) to stdout (format binary)") as out_: x = b"".join(bytes(d) for d in out_)
                sure(b_feed(b, what, x, len(x))); sure(b_end(b, what))
            info = taken(b_finish, b)
            for i, t in enumerate(("store", "words", "folders")):
                x = taken(b_rows, b, i) + struct.pack(">h", -1); size += len(x)
                with c.copy(f"copy {t} from stdin (format binary)") as in_: in_.write(x)
            c.execute("update info set info = %b", (info,))
        b_free(b); return size
design = Kernel
