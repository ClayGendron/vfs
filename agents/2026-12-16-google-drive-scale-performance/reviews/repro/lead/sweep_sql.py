"""Print the SQL the stale-projection sweep issues, to check how its subqueries correlate."""
import asyncio
from sqlalchemy import event
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.database.rights_materialization import sweep_stale_caller_spans

async def main():
    st = InMemoryStorage()
    await st.ls(path="/") if False else None
    host = st._host
    await host.ensure_ready()
    seen = []
    async with host.session_factory() as s:
        conn = await s.connection()
        event.listen(conn.sync_connection, "before_cursor_execute", lambda c, cur, stmt, p, ctx, many: seen.append(stmt))
        await sweep_stale_caller_spans(s, host.tables)
    print(seen[-1])
    await st.close()
asyncio.run(main())
