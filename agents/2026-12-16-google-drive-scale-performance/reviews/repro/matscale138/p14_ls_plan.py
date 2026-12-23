"""P14: EXPLAIN every SELECT of a warm materialized ls /org/a1 for the 1,000-grant caller (Postgres)."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from vfs import Path
from vfs.storage.backends.database import DatabaseStorage
from seed import who
from explain import Capture, explain_all
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matscale138"
async def main():
    st = DatabaseStorage(url=URL)
    await st.ls(path=Path("/org/a1"), authority=who("alice")); await st._host.settle_rights_materialization()
    await st.ls(path=Path("/org/a1"), authority=who("alice"))
    with Capture(st) as cap:
        await st.ls(path=Path("/org/a1"), authority=who("alice"))
    for ms, sql, lines in await explain_all(st, cap, pg=True):
        print(f"=== exec {ms}ms planning={[l for l in lines if 'Planning Time' in l]} :: {sql[:90]!r}")
        if ms > 2:
            for l in lines:
                if "actual" in l and ("loops" in l): print("   ", l[:200])
    await st.close()
asyncio.run(main())
