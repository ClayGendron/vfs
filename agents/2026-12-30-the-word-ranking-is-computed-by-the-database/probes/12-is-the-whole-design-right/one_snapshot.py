"""Whether a search beside a writer answers from one state: a writer flips the store between two whole states, each in one transaction.

    one_snapshot.py VERSION|sqlite SECONDS

State A holds 100 readable chunks with the word and none dead; state B holds the same chunks with half of them dead.
"""
import json, sqlite3, subprocess, sys, threading, time
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; sys.path[:0] = [str(HERE), str(DESIGN), str(HERE.parent)]
engine, seconds = sys.argv[1], float(sys.argv[2]); sys.argv = [sys.argv[0], engine]
from common import ASK, SCRATCH, asked, connect
import small_stores as s
a = s.Store([s.folder("/a", 100, {"w": 1})]); b = s.Store([s.folder("/a", 100, {"w": 1})], set(range(1, 51))); want = [a.right(["w"], 1000, None), b.right(["w"], 1000, None)]
stop = threading.Event(); flips = 0
if engine == "sqlite":
    f = SCRATCH / "q/flip.db"; b.to_sqlite(f)
    def write() -> None:
        global flips
        db = sqlite3.connect(f, isolation_level=None); db.execute("pragma journal_mode = wal"); db.execute("pragma synchronous = off"); row = db.execute("select * from dead").fetchone(); ready.set()
        while not stop.is_set(): db.execute("begin immediate"); db.execute("delete from dead"); (flips % 2) or db.execute("insert into dead values (?, ?, ?, ?)", row); db.execute("commit"); flips += 1; time.sleep(0.0002)
    ready = threading.Event(); t = threading.Thread(target=write); t.start(); ready.wait()
    line = json.dumps({"terms": ["w"], "k": 1000, "lo": [], "hi": [], "everything": True}); got = []; end = time.time() + seconds
    p = subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(f)], input="\n".join([line] * int(1500 * seconds)), capture_output=True, text=True, timeout=100); assert p.returncode == 0, p.stderr[-300:]
    got = [(x["statistics"], [tuple(r) for r in x["rows"]]) for x in map(json.loads, p.stdout.splitlines())]
else:
    b.to_postgres(s.conn)
    def write() -> None:
        global flips
        w = connect(int(engine), "small"); w.execute("create temp table was as select * from dead")
        while not stop.is_set():
            with w.transaction(): w.execute("delete from dead"); (flips % 2) or w.execute("insert into dead select * from was")
            flips += 1
    t = threading.Thread(target=write); t.start(); got = []; end = time.time() + seconds
    while time.time() < end:
        rows = s.conn.execute(ASK, asked(["w"], 1000)).fetchall(); got.append(({x: rows[0][2][x] for x in ("n", "total_dl", "dfs")}, [(c, z) for c, z, _ in rows[1:]]))
stop.set(); t.join()
print(json.dumps({"engine": engine, "searches": len(got), "flips": flips, "state A": sum(g == want[0] for g in got), "state B": sum(g == want[1] for g in got), "neither": sum(g not in want for g in got)}))
