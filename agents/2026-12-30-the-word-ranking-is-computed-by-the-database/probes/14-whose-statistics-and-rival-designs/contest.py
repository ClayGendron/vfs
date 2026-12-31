"""One referee and one meter for every design of a word search, under both ways to count.

    contest.py prepare CORPUS                       what the whole corpus counts, beside the corpus's own tables
    contest.py build DESIGN CORPUS                  the design's own tables, with their size and the time they took
    contest.py check DESIGN [CASES] [SEED]          real files, clean and with 4 passes:  the rows and the scores the referee works out
    contest.py cost DESIGN CORPUS [callers=...] [words=...] [k=10,1000] [count=visible,corpus] [runs=5]

A design is `designs/NAME/design.py` with `design = <a subclass of Design>`, here or in the folder named by CONTEST_DESIGNS.
A corpus is a schema with the tables of `07-the-whole-design/tables.sql`. What a design builds from them stands in
a schema of its own, `NAME__CORPUS`, first on the search path. `visible` counts what the caller may read, and `corpus` the whole live index.
"""
from __future__ import annotations
import importlib.util, json, os, pickle, random, re, socket, statistics, subprocess, sys, threading, time
from pathlib import Path
import psycopg
HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "07-the-whole-design")]
from common import PORTS, SCRATCH
FOLDER = Path(os.environ.get("CONTEST_DESIGNS", HERE / "designs"))
QUERIES = {"one rare": ["fixed"], "one common": ["common_a"], "a rare and two common": ["fixed", "common_a", "common_b"], "three common": ["common_a", "common_b", "common_c"], "seven": ["common_a", "common_b", "common_c", "mid", "scarce", "rare", "fixed"]}

class Design:
    """One design over one corpus, on one connection. `build` makes what it needs, and `search` answers [(chunk, score)], best first."""
    server = int(os.environ.get("CONTEST_SERVER", 18))   # the key of the server in `common.PORTS`
    def __init__(self, name: str, corpus: str, port: int | None = None) -> None:
        self.name, self.corpus, self.port = name, corpus, port or PORTS[self.server]
        self.conn = psycopg.connect(f"postgresql://vfs:vfs@127.0.0.1:{self.port}/vfs", autocommit=True, application_name="contest")
        self.conn.execute(f'create schema if not exists "{name}__{corpus}"'); self.conn.execute(f"set search_path = \"{name}__{corpus}\", {corpus}, public"); self.conn.execute("set max_parallel_workers_per_gather = 0")
        self.opened()
    def opened(self) -> None: "What a new connection needs before its first search."
    def run(self, sql: str) -> list: cur = self.conn.execute(sql); return cur.fetchall() if cur.description else []
    def build(self) -> None: "Everything the design keeps, made again from the corpus's tables."
    def search(self, terms: list[str], k: int, lo: list[str] | None, hi: list[str] | None, corpus: bool) -> list[tuple[int, int]]: raise NotImplementedError

def load(name: str) -> type[Design]:
    spec = importlib.util.spec_from_file_location(f"design_{name}", (HERE / "designs" if name == "ranges" else FOLDER) / name / "design.py"); module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(Path(spec.origin).parent)); spec.loader.exec_module(module); return module.design

class Wire(threading.Thread):
    """A relay in front of the server that counts the bytes sent to the host and the round trips."""
    def __init__(self, to: int) -> None:
        super().__init__(daemon=True); self.to, self.bytes, self.trips, self.last = to, 0, 0, "server"
        self.gate = socket.create_server(("127.0.0.1", 0)); self.port = self.gate.getsockname()[1]; self.start()
    def run(self) -> None:
        while True:
            host, _ = self.gate.accept(); server = socket.create_connection(("127.0.0.1", self.to))
            for a, b, side in ((host, server, "host"), (server, host, "server")): threading.Thread(target=self.relay, args=(a, b, side), daemon=True).start()
    def relay(self, a: socket.socket, b: socket.socket, side: str) -> None:
        while data := a.recv(1 << 20):
            if side == "server": self.bytes += len(data)
            elif self.last == "server": self.trips += 1
            self.last = side; b.sendall(data)

def anon(pid: int | str) -> float:
    try: return int(re.search(r"RssAnon:\s+(\d+)", Path(f"/proc/{pid}/status").read_text())[1]) / 1024
    except (FileNotFoundError, ProcessLookupError, TypeError): return 0.0
def host_pid(server: int, backend: int) -> int:
    inside = subprocess.run(["docker", "inspect", "-f", "{{.State.Pid}}", f"bm25pg{server}"], capture_output=True, text=True, check=True).stdout.strip()
    for p in Path("/proc").glob("[0-9]*"):
        try:
            s = (p / "status").read_text()
            if re.search(rf"^PPid:\s{inside}$", s, re.M) and re.search(rf"^NSpid:.*\s{backend}$", s, re.M): return int(p.name)
        except (FileNotFoundError, ProcessLookupError): continue
    return 0
class Peak(threading.Thread):
    """The most anonymous memory the backend and this process held while a search ran, in MB. This process counts from where it started."""
    def __init__(self, backend: int) -> None: super().__init__(daemon=True); self.backend, self.go = backend, True; self.first = anon("self"); self.server_mb = anon(backend); self.host_mb = 0.0
    def run(self) -> None:
        while self.go: self.server_mb = max(self.server_mb, anon(self.backend)); self.host_mb = max(self.host_mb, anon("self") - self.first); time.sleep(0.001)
    def __enter__(self) -> Peak: self.start(); return self
    def __exit__(self, *_: object) -> None: self.go = False; self.join()

def pages(d: Design) -> int:
    d.run("select pg_stat_force_next_flush()")
    return int(d.run("select coalesce(sum(coalesce(hits, 0) + coalesce(reads, 0)), 0) from pg_stat_get_backend_io(pg_backend_pid())")[0][0])

def callers(d: Design, name: str) -> tuple[list[str] | None, list[str] | None]:
    """A folder holds ten files and 100 chunks. `folder` is one run of 1% of them, `one` a single folder, a number that many picked at random, and `files:N` N single files."""
    folders = d.run("select count(*) / 10 from files where base")[0][0]
    if name == "whole": return None, None
    if name in ("folder", "one"): a = folders // 2; b = a if name == "one" else a + folders // 100 - 1; return [f"/d{a:07d}"], [f"/d{b + 1:07d}"]
    if name.startswith("files:"): some = sorted(random.Random(7).sample(range(folders * 10), min(int(name[6:]), folders * 10))); return [f"/d{f // 10:07d}/f{f % 10}" for f in some], [f"/d{f // 10:07d}/f{f % 10}\x01" for f in some]
    some = sorted(random.Random(7).sample(range(folders), min(int(name), folders))); return [f"/d{f:07d}/" for f in some], [f"/d{f:07d}0" for f in some]

def built(name: str, corpus: str) -> dict[str, object]:
    d = load(name)(name, corpus); d.run(f'drop schema "{name}__{corpus}" cascade; create schema "{name}__{corpus}"'); t = time.time(); d.build(); seconds = round(time.time() - t, 1)
    size = d.run(f"select coalesce(sum(pg_total_relation_size(c.oid)), 0)::bigint from pg_class c join pg_namespace n on n.oid = c.relnamespace where n.nspname = '{name}__{corpus}' and c.relkind in ('r', 'm')")[0][0]
    return {"design": name, "corpus": corpus, "build_s": seconds, "own_tables_mb": round(int(size) / 1e6, 1)}

def check(name: str, cases: int, seed: int) -> None:
    from referee import Referee, granted
    for corpus in ("plain", "passes"):
        built(name, corpus); d = load(name)(name, corpus); ref, rng = Referee(SCRATCH / "w" / corpus / "shape.db"), random.Random(seed)
        dfs = ref.db.execute("select term, sum(df) from words group by term").fetchall(); bands = [[t for t, n in dfs if lo <= n < hi] for lo, hi in ((1, 9), (9, 200), (200, 3000), (3000, 10**9))]
        who = {"whole": None, "one folder": granted(ref, rng, 1, True), "40 folders": granted(ref, rng, 40, True), "300 files": granted(ref, rng, 300, False), "4,000 files": granted(ref, rng, 4000, False), "nothing": [("/no/such/", "/no/such0")]}
        seen = {n: ref.visible(r) for n, r in who.items()}; tally = {}; bad = []
        for case in range(cases):
            caller = list(who)[case % len(who)]; r = who[caller]; terms = list(dict.fromkeys(rng.choice(bands[rng.randrange(4)]) for _ in range(rng.randint(1, 6)))); k = rng.choice((1, 10, 100, 1000))
            if case % 11 == 0: terms.append("no_such_word_at_all")
            for corpus_wide in (False, True):
                try: got = [(int(c), int(s)) for c, s in d.search(terms, k, r and [a for a, _ in r], r and [b for _, b in r], corpus_wide)]
                except Exception as e: got = repr(e)[:300]
                want = ref.answer(terms, k, seen[caller], seen["whole"] if corpus_wide else None)[1]; mode = "corpus" if corpus_wide else "visible"
                tally[mode] = tally.get(mode, 0) + (got == want)
                if got != want: bad.append({"caller": caller, "count": mode, "terms": terms, "k": k, "got": str(got)[:200], "want": str(want)[:200]})
        print(json.dumps({"design": name, "real files": corpus, "cases": cases, "seed": seed, **{f"right, {m}": n for m, n in tally.items()}}), flush=True)
        for b in bad[:3]: print(json.dumps(b))

def cost(name: str, corpus: str, opt: dict[str, str]) -> None:
    answers = SCRATCH / f"answers_{corpus}.pickle"; kept = pickle.loads(answers.read_bytes()) if answers.exists() else {}
    d, wire, base = load(name)(name, corpus), Wire(PORTS[load(name).server]), load("ranges")("ranges", corpus)
    relayed = load(name)(name, corpus, wire.port); backend = host_pid(d.server, d.run("select pg_backend_pid()")[0][0]); runs = int(opt.get("runs", 5))
    for d_ in (d, relayed): d_.conn.execute("set statement_timeout = '60s'")
    for caller in opt.get("callers", "whole,folder,one,1000,10000").split(","):
        lo, hi = callers(d, caller)
        for words in opt.get("words", ",".join(QUERIES)).split(","):
            for k in map(int, opt.get("k", "10,1000").split(",")):
                for mode in opt.get("count", "visible,corpus").split(","):
                    ask = (QUERIES[words], k, lo, hi, mode == "corpus"); out = {"design": name, "corpus": corpus, "caller": caller, "words": words, "k": k, "count": mode}; ms = []
                    try:
                        with Peak(backend) as peak: got = d.search(*ask)
                        first = pages(d); d.search(*ask); used = pages(d) - first
                        for _ in range(runs): t = time.perf_counter(); d.search(*ask); ms.append((time.perf_counter() - t) * 1000)
                        relayed.search(*ask); wire.bytes = wire.trips = 0; relayed.search(*ask)
                    except psycopg.Error as e: print(json.dumps({**out, "stopped": str(e).splitlines()[0][:90]}), flush=True); d.conn.rollback(); continue
                    key = json.dumps([corpus, caller, words, k, mode])         # the baseline's own run leaves its answers, so it is not run again beside each rival
                    if name == "ranges": kept[key] = got; right = None
                    else: right = got == (kept[key] if key in kept else base.search(*ask))
                    print(json.dumps({**out, "ms": round(statistics.median(ms), 1), "pages": used, "server_mb": round(peak.server_mb, 1), "host_mb": round(peak.host_mb, 1), "kb_to_host": round(wire.bytes / 1024, 1), "round_trips": wire.trips, "rows": len(got), "right": right}), flush=True)
    if name == "ranges": answers.write_bytes(pickle.dumps(kept))

if __name__ == "__main__":
    verb, *rest = sys.argv[1:]
    if verb == "prepare":
        server = int(rest[1]) if len(rest) > 1 else 18
        with psycopg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORTS[server]}/vfs", autocommit=True) as c:
            c.execute(f"set search_path = {rest[0]}, public"); sql = (HERE / "corpus_statistics.sql").read_text()
            for statement in sql.split(";\n"): [c.execute(s) for s in statement.split("; ") if s.strip()] if "vacuum" in statement else c.execute(statement)
            print(json.dumps({"corpus": rest[0], "chunks_and_words": [int(x) for x in c.execute("select * from corpus_statistics").fetchone()], "words": c.execute("select count(*) from corpus_words").fetchone()[0]}))
    elif verb == "build": print(json.dumps(built(rest[0], rest[1])))
    elif verb == "check": check(rest[0], int(rest[1]) if len(rest) > 1 else 60, int(rest[2]) if len(rest) > 2 else 1)
    elif verb == "cost": cost(rest[0], rest[1], dict(a.split("=", 1) for a in rest[2:]))
