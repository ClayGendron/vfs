"""P17: SQLite EXPLAIN QUERY PLAN of the materialized ls statements (1,000-grant caller)."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from vfs import Path
from vfs.storage.backends.sqlite import SQLiteStorage
from seed import who
from explain import Capture, explain_all
async def main():
    st = SQLiteStorage(path=os.path.join(os.path.dirname(__file__), "p1.db"))
    await st.ls(path=Path("/org/a1"), authority=who("alice")); await st._host.settle_rights_materialization()
    with Capture(st) as cap:
        await st.ls(path=Path("/org/a1"), authority=who("alice"))
    for ms, sql, lines in await explain_all(st, cap, pg=False):
        if "vfs_own_skip" in sql or "_vfs_road_hint" in sql:
            print("===", sql[:60].replace("\n"," "))
            for l in lines: print("   ", l[:170])
    await st.close()
asyncio.run(main())
