import asyncio, sys, sqlite3, sqlite_vec
from sqlalchemy import event
from vfs.storage.backends.database import DatabaseStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.authority import Authority, Principal
DB, CALLER, QUERY, MATCH = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].split(",")
async def main():
    st = DatabaseStorage(url="sqlite+aiosqlite:///" + DB, embedder=HashEmbeddingProvider(64))
    rec = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda _c, _cur, s, p, _x, _m: rec.append((s, p)))
    r = await st.search(query=QUERY, limit=10, authority=Authority.of(Principal(CALLER)))
    print("ok", r.success, len(r.rows)); await st.close()
    c = sqlite3.connect(DB); c.enable_load_extension(True); sqlite_vec.load(c)
    for s, p in rec:
        if any(m in s for m in MATCH):
            print("=" * 80); print(s[:200].replace("\n", " "), "| binds", len(p))
            for row in c.execute("EXPLAIN QUERY PLAN " + s, p): print("   ", row[1], row[3])
asyncio.run(main())
