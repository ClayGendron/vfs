"""How a search slows as passes stand: words x segments. `pt_pass__c100m`: the base's index copied, then passes of 2 ranges made of copies of the base's own first ranges."""
import sys, json, time, contest, statistics
from contest import *
S = "pt_pass__c100m"; K = contest.load("kernel"); d = K("pt_pass", "c100m"); steps = [int(x) for x in sys.argv[1].split(",")]; dead_per_pass = int(sys.argv[2]) if len(sys.argv) > 2 else 0
d.run(f'drop schema "{S}" cascade; create schema "{S}"'); d.conn.execute((contest.FOLDER / "kernel" / "tables.sql").read_text()); t = time.time()
for x in ("store", "words", "folders", "info"): d.run(f'insert into {x} select * from kernel__c100m.{x}'); d.run(f"vacuum analyze {x}")
print("copied in %.0f s" % (time.time() - t), flush=True)
# the tables a pass reads, as a pass would find them
R0 = 6250
d.run(f'create table "{S}".segments (segment int primary key, first_range int, last_range int); create table "{S}".ranges (like c100m.ranges including all); create table "{S}".heavy (like c100m.heavy including all); create table "{S}".light (like c100m.light including all); create table "{S}".dead (like c100m.dead including all); create table "{S}".files (like c100m.files including all)')
base_dead = 0
def land(i):
    a = R0 + 2 * (i - 1)
    d.run(f"insert into segments values ({i}, {a}, {a + 1}); insert into ranges select {a} + (range_no % 2), n, total_dl, dls from c100m.ranges where range_no in ({2 * i}, {2 * i + 1}); insert into heavy select term, {a} + (range_no % 2), df, top, held from c100m.heavy where range_no in ({2 * i}, {2 * i + 1})")
    d.run(f"insert into files select false, '/p{i:04d}' || path, first_chunk - {2 * i * 16000} + {a * 16000}, last_chunk - {2 * i * 16000} + {a * 16000}, 0, words from c100m.files where base and first_chunk between {2 * i * 16000 + 1} and {(2 * i + 2) * 16000}")
    died = []
    if dead_per_pass:
        rows = d.run(f"insert into dead select range_no, 160 * {dead_per_pass}, 0, (select ('{{' || string_agg(p || ':201', ',' order by p) || '}}/16000')::sparsevec(16000) from (select 1 + (g * 100 + o) % 16000 p from generate_series(0, 159) g, generate_series(0, {dead_per_pass - 1}) o group by 1) x) from generate_series(0, 6249) range_no on conflict (range_no) do nothing returning range_no"); died = list(range(0, 6250))
    d.run("analyze segments; analyze ranges; analyze heavy; analyze files; analyze dead"); t = time.perf_counter(); size = d.index_pass(i, died); return (time.perf_counter() - t) * 1000, size
w = Wire(PORTS[18]); r = K("pt_pass", "c100m", w.port); done = 0
for n in steps:
    ms = []; 
    while done < n: done += 1; ms.append(land(done))
    if ms: print(f"passes {done}: one pass takes {statistics.median(m[0] for m in ms):.0f} ms, writes {statistics.median(m[1] for m in ms) / 1024:.0f} KB; store {d.run('select pg_total_relation_size($$store$$)')[0][0] / 1e6:.0f} MB", flush=True)
    for who in ("whole", "folder", "1000"):
        for words in ("one common", "three common", "seven"):
            ask = (QUERIES[words], 10, *callers(K("kernel", "c100m"), who), False); r.search(*ask); w.bytes = w.trips = 0; ts = []; r.search(*ask); b, tr = w.bytes, w.trips
            for _ in range(5): t = time.perf_counter(); d.search(*ask); ts.append((time.perf_counter() - t) * 1000)
            print(json.dumps({"passes": done, "caller": who, "words": words, "ms": round(statistics.median(ts), 1), "kb": round(b / 1024), "trips": tr}), flush=True)
