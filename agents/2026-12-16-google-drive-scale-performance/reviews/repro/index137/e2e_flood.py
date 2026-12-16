"""Public verbs only: write N gate-passing hostile files, then time refresh() on SQLite."""
import asyncio, itertools, sys, time, os
from vfs import Authority, Entry, Path
from vfs.storage.backends.sqlite import SQLiteStorage
ALPH = "abcdefghijklmnopqrst"
async def main(db, n):
    if os.path.exists(db): os.remove(db)
    st = SQLiteStorage(path=db, posture="none")
    assert (await st.first_touch()).success
    gen = ("qzx" + "".join(p) for p in itertools.product(ALPH, repeat=5))
    ents = [Entry(path=Path(f"/u/f{i}.txt"), content=" ".join(itertools.islice(gen, 230_000))) for i in range(n)]
    r = await st.write(entries=ents, authority=Authority.system(), parents=True)
    assert r.success, r.errors
    t = time.perf_counter(); r = await st.rebuild(); took = time.perf_counter() - t
    print(f"files={n} refresh_ok={r.success} seconds={took:.1f}", r.errors[:2])
    await st.close()
asyncio.run(main(sys.argv[1], int(sys.argv[2])))
