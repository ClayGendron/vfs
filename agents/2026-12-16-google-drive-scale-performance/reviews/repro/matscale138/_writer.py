
import asyncio, sys, time, json
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/matscale138")
from vfs import Path, Entry
from vfs.storage.backends.sqlite import SQLiteStorage
from seed import SYSTEM
async def main(dur, tag, batch):
    st = SQLiteStorage(path="/tmp/claude-0/s/369549116152/scratchpad/agents/matscale138/p2.db")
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
