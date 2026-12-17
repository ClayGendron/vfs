import asyncio, os, sys, time
from sqlalchemy import event
if os.environ.get("DISABLE_PR137"):
    from vfs.storage.backends.database import reads as _reads, rights as _rights
    _rights.Visibility.row_predicate = lambda self, *, include_directories=False: None
    _reads._direct_child_parent = lambda glob, *, fold, trashed: None
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage
async def main(url, who, pats):
    s = DatabaseStorage(url=url); rec=[]
    auth = Authority.system() if who == "system" else Authority.of(Principal(who))
    try:
        await s.glob(patterns=tuple(pats), authority=auth)
        event.listen(s._host.engine.sync_engine, "before_cursor_execute", lambda c,cu,st,p,ctx,em: rec.append((st,p)))
        t=time.time(); r = await s.glob(patterns=tuple(pats), authority=auth); el=time.time()-t
        print(who, pats, "rows", len(r.rows), "stmts", len(rec), f"{el*1000:.0f}ms")
        st,p = [x for x in rec if "vfs_entries" in x[0] and x[0].lstrip().startswith("SELECT")][0]
        async with s._host.engine.connect() as c:
            pre = "EXPLAIN (ANALYZE, BUFFERS) " if "postgres" in url else "EXPLAIN QUERY PLAN "
            for row in await c.exec_driver_sql(pre+st, p):
                line=" | ".join(str(x) for x in row)[:170]
                if "postgres" not in url or any(k in line for k in ("Scan","Execution","Removed")): print(line)
    finally:
        await s.close()
asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3:]))
