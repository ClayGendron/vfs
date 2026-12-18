"""Build the one-hop measurement world in database <db>, schema s, with the checkout it is run from.

Usage: perf_build.py <db>
"""

import asyncio
import sys
import os
import time

from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
HUB_N = 100_000


def nb(i: int) -> str:
    return f"/p/nb/d{i // 1000:03d}/x{i:06d}.md"


async def main(db: str) -> None:
    t0 = time.time()
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{os.environ.get('PGPORT', '15416')}/{db}", schema="s")
    try:
        hubs = ["/p/leaf.md", "/p/n10.md", "/p/n1k.md", "/p/hub.md"] + [f"/p/r/r{i:03d}.md" for i in range(256)]
        r = await st.write(entries=[Entry(path=Path(p), content=p) for p in hubs], parents=True, authority=SYSTEM)
        assert r.success, r.errors
        for start in range(0, HUB_N, 10_000):
            r = await st.write(entries=[Entry(path=Path(nb(i)), content="x") for i in range(start, start + 10_000)], parents=True, authority=SYSTEM)
            assert r.success, r.errors
        print("files", time.time() - t0, flush=True)
        edges = [Edge(source=Path("/p/n1k.md"), target=Path("/p/leaf.md"), edge_type="refs")]
        edges += [Edge(source=Path("/p/n10.md"), target=Path(nb(i * 7919 % HUB_N)), edge_type="refs", weight=1.0, distance=0.5) for i in range(10)]
        edges += [Edge(source=Path("/p/n1k.md"), target=Path(nb(i * 97 % HUB_N)), edge_type="refs", weight=1.0, distance=0.5) for i in range(1000)]
        edges += [Edge(source=Path(f"/p/r/r{k:03d}.md"), target=Path(nb((k * 10 + j) * 31 % HUB_N)), edge_type="imports") for k in range(256) for j in range(10)]
        for start in range(0, HUB_N, 10_000):
            batch = [Edge(source=Path("/p/hub.md"), target=Path(nb(i)), edge_type="refs", weight=0.5, distance=0.25) for i in range(start, start + 10_000)]
            r = await st.mkedge(edges=batch, authority=SYSTEM)
            assert r.success, r.errors
        r = await st.mkedge(edges=edges, authority=SYSTEM)
        assert r.success, r.errors
        print("edges", time.time() - t0, flush=True)
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        for p in hubs:
            if not p.startswith("/p/r/"):
                assert (await st.grant(path=Path(p), principal="g250", level="read", authority=SYSTEM)).success
            assert (await st.grant(path=Path(p), principal="g10k", level="read", authority=SYSTEM)).success
        for i in range(246):
            assert (await st.grant(path=Path(nb(i * 401 % HUB_N)), principal="g250", level="read", authority=SYSTEM)).success
        for i in range(10_000):
            assert (await st.grant(path=Path(nb(i * 10 % HUB_N)), principal="g10k", level="read", authority=SYSTEM)).success
        print("grants", time.time() - t0, flush=True)
    finally:
        await st.close()


asyncio.run(main(sys.argv[1]))
