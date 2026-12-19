"""Hidden numbers inside a caller's reach: does a partial caller's answer come up short when hidden hits outrank visible ones?

usage: crowd.py <sqlite|pg> <scenario: moved|trashed|none> <hidden count>
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

import vfs
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
DATA = "/tmp/claude-0/s/364334608314/scratchpad/review140d/data"
PG = os.environ.get("PGBASE", "postgresql://vfs:vfs@127.0.0.1:5432")


async def store(engine: str, tag: str):
    if engine == "sqlite":
        p = f"{DATA}/{tag}_{os.getpid()}.sqlite"
        return DatabaseStorage(url=f"sqlite+aiosqlite:///{p}"), p
    db = f"rev140d_{tag}_{os.getpid()}"
    c = await asyncpg.connect(f"{PG}/vfs")
    await c.execute(f"CREATE DATABASE {db}")
    await c.close()
    c = await asyncpg.connect(f"{PG}/{db}")
    await c.execute("CREATE EXTENSION IF NOT EXISTS vector")
    await c.close()
    return DatabaseStorage(url=f"postgresql+asyncpg://{PG.split('://')[1]}/{db}"), db


async def drop(engine, handle):
    if engine == "sqlite":
        for s in ("", "-wal", "-shm"):
            if os.path.exists(handle + s):
                os.remove(handle + s)
        return
    c = await asyncpg.connect(f"{PG}/vfs")
    await c.execute(f"DROP DATABASE IF EXISTS {handle} WITH (FORCE)")
    await c.close()


async def main(engine: str, scenario: str, n: int):
    st, handle = await store(engine, "crowd")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        weak = "alpha " + " ".join(f"filler{i}" for i in range(60))
        files = [Entry(path=Path(f"/team/v{i:02}.txt"), content=weak + "\n") for i in range(12)]
        files += [Entry(path=Path(f"/team/h/f{i:05}.txt"), content="alpha alpha alpha\n") for i in range(n)]
        files += [Entry(path=Path("/secret/keep.txt"), content="other\n")]
        for i in range(0, len(files), 2000):
            r = await st.write(entries=files[i : i + 2000], parents=True, authority=SYSTEM)
            assert r.success, r.errors
        assert (await st.rebuild()).success
        if scenario == "moved":
            r = await st.move(operations=[ResolvedPair(Path("/team/h"), Path("/secret/h"))], authority=SYSTEM)
            assert r.success, r.errors
        elif scenario == "trashed":
            r = await st.delete(path=Path("/team/h"), authority=SYSTEM)
            assert r.success, r.errors
        for phase in ("after-change", "after-refresh"):
            if phase == "after-refresh":
                assert (await st.refresh()).success
            res = await st.search(query="alpha", limit=10, authority=BOB)
            paths = [str(r.path) for r in res.rows]
            errs = [e.data for e in res.errors if e.kind != "vfs.unavailable"]
            print(engine, scenario, n, phase, "bob rows", len(paths), "errors", errs, "legs", res.legs.get("lexical") if res.legs else None)
        assert (await st.write(entries=[Entry(path=Path("/secret/dirty.txt"), content="dirty\n")], authority=SYSTEM)).success
        assert (await st.rebuild()).success
        sysres = await st.search(query="alpha", limit=200, authority=SYSTEM)
        print("system rows", len(sysres.rows), sorted(str(r.path) for r in sysres.rows)[:3])
        res = await st.search(query="alpha", limit=10, authority=BOB)
        print(engine, scenario, n, "after-rebuild", "bob rows", len(res.rows), [str(r.path) for r in res.rows][:3])
    finally:
        await st.close()
        await drop(engine, handle)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
