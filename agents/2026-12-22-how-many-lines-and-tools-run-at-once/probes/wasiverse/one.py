"""One call at a time: a new session opened from a snapshot, one turn, closed. Wall and processor time."""

import faulthandler
import json
import os
import statistics as st
import sys
import time

import wasiverse

faulthandler.dump_traceback_later(int(os.environ.get("DUMP", "50")), exit=True)
SNAPS, wanted = sys.argv[1], sys.argv[2:]
MB = 1 << 20
N = int(os.environ.get("N", "20"))
CSV = "\\n".join(f"{i},{i % 7},{(i * 37) % 101}" for i in range(2000))
JSONL = [{"path": f"/f{i}", "size": (i * 37) % 9001, "kind": "ab"[i % 2]} for i in range(2000)]
PY_REAL = f"""
import json, collections
rows = json.loads({json.dumps(json.dumps(JSONL))})
by = collections.defaultdict(int)
for r in rows: by[r["kind"]] += r["size"]
print(json.dumps(sorted(by.items())))
"""
JS_REAL = f"""
const rows = JSON.parse({json.dumps(json.dumps(JSONL))}); const by = {{}};
for (const r of rows) by[r.kind] = (by[r.kind] || 0) + r.size;
console.log(JSON.stringify(Object.entries(by).sort()));
"""
PERL_REAL = f"""
my $rows = JSON::PP::decode_json({json.dumps(json.dumps(JSONL)).replace('$', chr(92) + '$').replace('@', chr(92) + '@')}); my %by;
$by{{$_->{{kind}}}} += $_->{{size}} for @$rows;
print join(",", map {{ "$_=$by{{$_}}" }} sort keys %by), "\\n";
"""
PANDAS = f"""
import io, pandas as pd
df = pd.read_csv(io.StringIO("a,b,c\\n{CSV}"))
print(df.groupby("b").c.agg(["mean", "max"]).round(2).to_string())
"""
CASES = {
    "py-stdlib": ("python", [("print", "print(1)"), ("json 2,000 rows", PY_REAL)]),
    "py-all": ("python", [("print", "print(1)"), ("json 2,000 rows", PY_REAL), ("pandas groupby", PANDAS)]),
    "js": ("js", [("print", "console.log(1)"), ("json 2,000 rows", JS_REAL)]),
    "perl": ("perl", [("print", 'print "1\\n"'), ("json 2,000 rows", PERL_REAL)]),
}


def turn(program: str, snap: object, code: str) -> tuple[float, float, float]:
    t0 = time.perf_counter()
    session = wasiverse.open_session(program, snapshot=snap, root=ROOTED[snap_name], shutdown_timeout_s=0)
    t1 = time.perf_counter()
    done = session.run(code)
    t2 = time.perf_counter()
    session.close()
    t3 = time.perf_counter()
    if done.exit_code != 0 or done.stopped is not None if hasattr(done, "stopped") else done.exit_code != 0:
        raise SystemExit(f"{program}: {done!r}"[:1500])
    return t1 - t0, t2 - t1, t3 - t2


ROOTED = {"py-stdlib": False, "py-all": True, "js": False, "perl": False}
for snap_name in wanted:
    program, tasks = CASES[snap_name]
    t = time.perf_counter()
    snap = wasiverse.Snapshot.load(f"{SNAPS}/{snap_name}.snap")
    load = time.perf_counter() - t
    for label, code in tasks:
        first = sum(turn(program, snap, code))
        runs, c0 = [], time.process_time()
        for _ in range(N):
            runs.append(turn(program, snap, code))
        cpu = (time.process_time() - c0) / N
        o, r, c = (1000 * st.median(x) for x in zip(*runs))
        tot = sorted(1000 * sum(x) for x in runs)
        print(f"{snap_name:10} {label:16} load {load*1000:6.0f} ms first {first*1000:7.0f} ms | open {o:5.1f} run {r:6.1f} close {c:5.1f} = p50 {tot[N // 2]:6.1f} p95 {tot[int(N * 0.95)]:6.1f} ms, cpu {cpu*1000:6.1f} ms", flush=True)
