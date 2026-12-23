"""Two mounts on one database: A serves a caller from its rights cache, B commits a rights change.

After each kind of rights change, check A answers from settled state (never too generous).
Usage: stale.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system() if hasattr(Authority, "system") else None
PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_rights137"


async def make(engine: str):
    if engine == "sqlite":
        d = tempfile.mkdtemp(dir="/tmp/claude-0/s/369549116152/scratchpad/agents/rights137")
        url = f"sqlite+aiosqlite:///{d}/db.sqlite"
        a = DatabaseStorage(url=url)
        b = DatabaseStorage(url=url)
        return a, b, None
    schema = f"st_{uuid.uuid4().hex[:8]}"
    eng = create_async_engine(PG)
    async with eng.begin() as c:
        await c.execute(text(f"CREATE SCHEMA {schema}"))
    await eng.dispose()
    return PostgresStorage(url=PG, schema=schema), PostgresStorage(url=PG, schema=schema), schema


async def can_read(s, who, path) -> bool:
    r = await s.read(paths=[Path(path)], authority=who)
    return bool(r.success)


async def main(engine: str) -> None:
    SYS = Authority.system()

    a, b, schema = await make(engine)
    ann = Authority.of(Principal("ann"))
    try:
        files = ["/d/f.txt", "/e/g.txt", "/p/h.txt", "/m/k.txt"]
        assert (await b.write(entries=[Entry(path=Path(p), content="x") for p in files], parents=True, authority=SYS)).success
        assert (await b.set_posture(path=Path("/"), posture="none", authority=SYS)).success
        assert (await b.grant(path=Path("/d"), principal="ann", level="read", authority=SYS)).success
        assert (await b.grant(path=Path("/e"), principal="group:g", level="read", authority=SYS)).success
        assert (await b.add_member(group="group:g", member="ann", authority=SYS)).success
        assert (await b.set_posture(path=Path("/p"), posture="read", authority=SYS)).success
        # nested group: ann in group:g, group:g in group:h; h has /m
        assert (await b.grant(path=Path("/m"), principal="group:h", level="read", authority=SYS)).success
        assert (await b.add_member(group="group:h", member="group:g", authority=SYS)).success

        results = {}
        # warm A's cache
        results["warm d,e,p,m"] = [await can_read(a, ann, p) for p in ("/d/f.txt", "/e/g.txt", "/p/h.txt", "/m/k.txt")]
        assert (await b.revoke(path=Path("/d"), principal="ann", authority=SYS)).success
        results["after revoke ann /d (expect False)"] = await can_read(a, ann, "/d/f.txt")
        assert (await b.revoke(path=Path("/e"), principal="group:g", authority=SYS)).success
        results["after revoke group:g /e (expect False)"] = await can_read(a, ann, "/e/g.txt")
        assert (await b.set_posture(path=Path("/p"), posture="none", authority=SYS)).success
        results["after posture /p none (expect False)"] = await can_read(a, ann, "/p/h.txt")
        assert (await b.remove_member(group="group:h", member="group:g", authority=SYS)).success
        results["after remove nested g from h (expect False)"] = await can_read(a, ann, "/m/k.txt")
        # re-add, re-warm, then remove ann from g directly
        assert (await b.add_member(group="group:h", member="group:g", authority=SYS)).success
        results["re-add (expect True)"] = await can_read(a, ann, "/m/k.txt")
        assert (await b.remove_member(group="group:g", member="ann", authority=SYS)).success
        results["after remove ann from g (expect False)"] = await can_read(a, ann, "/m/k.txt")
        assert (await b.grant(path=Path("/d"), principal="ann", level="read", authority=SYS)).success
        results["after grant /d back (expect True)"] = await can_read(a, ann, "/d/f.txt")
        # anonymous posture cache
        anon = Authority.anonymous() if hasattr(Authority, "anonymous") else None
        if anon is not None:
            assert (await b.set_posture(path=Path("/p"), posture="read", authority=SYS)).success
            results["anon warm /p (expect True)"] = await can_read(a, anon, "/p/h.txt")
            assert (await b.set_posture(path=Path("/p"), posture="none", authority=SYS)).success
            results["anon after /p none (expect False)"] = await can_read(a, anon, "/p/h.txt")
        for k, v in results.items():
            print(f"{engine}: {k}: {v}")
    finally:
        await a.close()
        await b.close()
        if schema:
            eng = create_async_engine(PG)
            async with eng.begin() as c:
                await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            await eng.dispose()


asyncio.run(main(sys.argv[1]))
