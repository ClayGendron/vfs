"""P2: back-to-back background materializations vs a concurrent single-file writer in another process (SQLite)."""
import asyncio, os, sys, time, subprocess, json
sys.path.insert(0, os.path.dirname(__file__))
from vfs import Path, Entry
from vfs.storage.backends.sqlite import SQLiteStorage
from seed import seed_files, grant_direct, grant_paths, counts, who, SYSTEM

DB = "/tmp/claude-0/s/369549116152/scratchpad/agents/matscale138/p2.db"
HERE = os.path.dirname(os.path.abspath(__file__))

WRITER = r'''
import asyncio, sys, time, json
sys.path.insert(0, "%s")
from vfs import Path, Entry
from vfs.storage.backends.sqlite import SQLiteStorage
from seed import SYSTEM
async def main(dur, tag, batch):
    st = SQLiteStorage(path="%s")
    lat=[]; errs=[]
    end = time.perf_counter()+dur; i=0
    while time.perf_counter() < end:
        t=time.perf_counter()
        r = await st.write(entries=[Entry(path=Path(f"/w/{tag}/f{i}_{k}.txt"), content="z") for k in range(batch)], parents=True, authority=SYSTEM)
        lat.append(time.perf_counter()-t)
        if not r.success: errs.append(str(r.errors[0])[:200])
        i+=1
    await st.close()
    lat.sort()
    print(json.dumps(dict(n=len(lat), p50=lat[len(lat)//2]*1000, p99=lat[int(len(lat)*.99)]*1000, max=lat[-1]*1000, errors=len(errs), first_err=errs[:2])))
asyncio.run(main(float(sys.argv[1]), sys.argv[2], int(sys.argv[3])))
''' % (HERE, DB)

async def main(callers: int, n: int, batch: int):
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(DB + suf): os.remove(DB + suf)
    st = SQLiteStorage(path=DB)
    await seed_files(st, n)
    for c in range(callers):
        await grant_direct(st, f"u{c}", grant_paths(n))
    wpath = os.path.join(HERE, "_writer.py"); open(wpath, "w").write(WRITER)
    # baseline writer alone
    base = subprocess.run([sys.executable, wpath, "8", "base", str(batch)], capture_output=True, text=True, timeout=120)
    print("writer alone:", base.stdout.strip() or base.stderr[-500:])
    # resolve every caller once (read path; enqueues), then let the queue drain while the writer runs
    proc = subprocess.Popen([sys.executable, wpath, "12", "cont", str(batch)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    await asyncio.sleep(1.0)
    t0 = time.perf_counter()
    for c in range(callers):
        await st.stat(path=Path("/org"), authority=who(f"u{c}"))
    t1 = time.perf_counter()
    await st._host.settle_rights_materialization()
    t2 = time.perf_counter()
    out, err = proc.communicate(timeout=120)
    print(f"{callers} callers x {n} grants: reads {1000*(t1-t0):.0f}ms, drain {1000*(t2-t1):.0f}ms (from first enqueue {1000*(t2-t0):.0f}ms)")
    print("writer during:", out.strip() or err[-800:])
    print("rows:", await counts(st))
    await st.close()

asyncio.run(main(int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])))
