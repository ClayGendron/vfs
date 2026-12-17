import asyncio, hashlib, sys
from sqlalchemy import event
from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
async def main():
    s = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_travscale139", schema=sys.argv[1])
    for d in range(1000, 1003):
        await s.grant(path=Path(f"/g/d{d:05d}"), principal="erin", level="read", authority=Authority.system())
    texts = []
    event.listen(s._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, st, p, ctx, em: texts.append(st) if "RECURSIVE" in st else None)
    for who in ("bob", "carol", "dave", "erin"):
        for m in ("outbound", "neighborhood"):
            texts.clear()
            await s.traverse(method=m, path=Path("/g/d01000/f0100000.md"), depth=2, authority=Authority.of(Principal(who)))
            print(who, m, [ (hashlib.sha1(t.encode()).hexdigest()[:10], len(t)) for t in texts])
    import gc
    from vfs.storage.backends.database.traverse import _CTE_STMT_CACHE_KEY
    print("app cache entries", len(s._host.tables.entry.info.get(_CTE_STMT_CACHE_KEY, {})))
    await s.close()
asyncio.run(main())
