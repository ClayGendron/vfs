import asyncio, sys
from sqlalchemy.util import await_only
from sqlalchemy import event
from vfs import Authority, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.sqlite import SQLiteStorage
where, who = sys.argv[1], sys.argv[2]
cap = []; steps = {}
async def main():
    s = SQLiteStorage(path=where, embedder=HashEmbeddingProvider(dimension=64), posture="none")
    cur = {"sql": None}
    def before(conn, cursor, statement, parameters, context, executemany):
        cur["sql"] = statement
        if "vec_distance" in statement or "AS distance" in statement:
            cap.append((statement, parameters))
    def on_connect(dbapi, rec):
        def prog():
            k = cur["sql"] and ("VEC" if ("AS distance" in cur["sql"]) else cur["sql"][:50])
            steps[k] = steps.get(k, 0) + 1000
            return 0
        await_only(dbapi._connection.set_progress_handler(prog, 1000))
    event.listen(s.engine.sync_engine, "connect", on_connect)
    event.listen(s.engine.sync_engine, "before_cursor_execute", before)
    a = Authority.of(Principal(who))
    await s.search(query="zephyr quartz beacon", limit=10, authority=a)
    steps.clear(); cap.clear()
    await s.search(query="zephyr quartz beacon", limit=10, authority=a)
    for k, v in sorted(steps.items(), key=lambda x: -x[1])[:6]: print(v, k)
    sql, params = cap[0]
    async with s.engine.connect() as c:
        raw = await c.get_raw_connection()
        rows = await c.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, tuple(params))
        for r in rows: print(r)
    await s.close()
asyncio.run(main())
